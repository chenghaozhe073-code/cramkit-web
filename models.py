"""SQLite models for cramkit — job tracking, quota, and activation codes."""

import hashlib
import sqlite3
import uuid
from datetime import datetime, timedelta

from config import DATABASE_PATH, ACTIVATION_HASH_SALT, FREE_GENERATIONS_PER_IP, JOB_RETENTION_HOURS


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    return conn


def init_db():
    """Create tables if they don't exist."""
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            ip TEXT NOT NULL,
            subject TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            -- status: pending | extracting | analyzing | generating | done | failed
            progress TEXT NOT NULL DEFAULT '',
            error TEXT,
            n_exams INTEGER DEFAULT 0,
            n_refs INTEGER DEFAULT 0,
            total_chars INTEGER DEFAULT 0,
            scanned_count INTEGER DEFAULT 0,
            docx_path TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS activations (
            code_hash TEXT PRIMARY KEY,
            plan TEXT NOT NULL DEFAULT 'single',
            -- plan: single | semester
            ip TEXT,
            used_at TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS quota (
            ip TEXT PRIMARY KEY,
            used INTEGER NOT NULL DEFAULT 0,
            max_free INTEGER NOT NULL DEFAULT 1,
            unlimited INTEGER NOT NULL DEFAULT 0,
            -- unlimited: 0=no, 1=yes (activation code set this)
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
    ''')
    conn.commit()
    conn.close()


# ── Jobs ─────────────────────────────────────────────────────

def create_job(ip: str, subject: str = '') -> str:
    job_id = str(uuid.uuid4())[:8]
    conn = get_db()
    conn.execute(
        'INSERT INTO jobs (id, ip, subject) VALUES (?, ?, ?)',
        (job_id, ip, subject)
    )
    conn.commit()
    conn.close()
    return job_id


def update_job(job_id: str, **kwargs):
    allowed = {'status', 'progress', 'error', 'n_exams', 'n_refs',
               'total_chars', 'scanned_count', 'docx_path'}
    updates = {k: v for k, v in kwargs.items() if k in allowed}
    if not updates:
        return
    updates['updated_at'] = datetime.now().isoformat()
    set_clause = ', '.join(f'{k}=?' for k in updates)
    conn = get_db()
    conn.execute(
        f'UPDATE jobs SET {set_clause} WHERE id=?',
        list(updates.values()) + [job_id]
    )
    conn.commit()
    conn.close()


def get_job(job_id: str) -> dict | None:
    conn = get_db()
    row = conn.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def cleanup_old_jobs():
    cutoff = (datetime.now() - timedelta(hours=JOB_RETENTION_HOURS)).isoformat()
    conn = get_db()
    conn.execute('DELETE FROM jobs WHERE created_at < ?', (cutoff,))
    conn.commit()
    conn.close()


# ── Quota ────────────────────────────────────────────────────

def check_quota(ip: str) -> dict:
    """Check remaining free generations for an IP. Returns {can_generate, remaining, unlimited}."""
    conn = get_db()
    row = conn.execute('SELECT * FROM quota WHERE ip=?', (ip,)).fetchone()
    conn.close()

    if not row:
        return {'can_generate': True, 'remaining': FREE_GENERATIONS_PER_IP, 'unlimited': False}

    r = dict(row)
    if r['unlimited']:
        return {'can_generate': True, 'remaining': -1, 'unlimited': True}

    remaining = max(0, r['max_free'] - r['used'])
    return {'can_generate': remaining > 0, 'remaining': remaining, 'unlimited': False}


def use_quota(ip: str):
    """Increment used quota for an IP. Creates row if first use."""
    conn = get_db()
    row = conn.execute('SELECT * FROM quota WHERE ip=?', (ip,)).fetchone()

    if not row:
        conn.execute(
            'INSERT INTO quota (ip, used, max_free) VALUES (?, 1, ?)',
            (ip, FREE_GENERATIONS_PER_IP)
        )
    else:
        conn.execute(
            'UPDATE quota SET used=used+1, updated_at=? WHERE ip=?',
            (datetime.now().isoformat(), ip)
        )
    conn.commit()
    conn.close()


# ── Activation codes ─────────────────────────────────────────

def hash_code(code: str) -> str:
    return hashlib.sha256(f'{code}{ACTIVATION_HASH_SALT}'.encode()).hexdigest()


def generate_codes(count: int, plan: str = 'single') -> list[str]:
    """Generate activation codes and store their hashes. Returns plaintext codes."""
    conn = get_db()
    codes = []
    for _ in range(count):
        raw = str(uuid.uuid4()).replace('-', '')[:12].upper()
        conn.execute(
            'INSERT OR IGNORE INTO activations (code_hash, plan) VALUES (?, ?)',
            (hash_code(raw), plan)
        )
        codes.append(raw)
    conn.commit()
    conn.close()
    return codes


def activate_code(code: str, ip: str) -> tuple[bool, str]:
    """Validate and activate a code for an IP. Returns (success, message)."""
    code_h = hash_code(code.strip().upper())

    conn = get_db()
    row = conn.execute(
        'SELECT * FROM activations WHERE code_hash=?',
        (code_h,)
    ).fetchone()

    if not row:
        conn.close()
        return False, '激活码无效，请检查是否输入正确'

    r = dict(row)
    if r['used_at']:
        conn.close()
        return False, '该激活码已被使用'

    # Mark code as used
    conn.execute(
        'UPDATE activations SET ip=?, used_at=? WHERE code_hash=?',
        (ip, datetime.now().isoformat(), code_h)
    )

    # Grant unlimited to this IP
    existing = conn.execute('SELECT * FROM quota WHERE ip=?', (ip,)).fetchone()
    if existing:
        conn.execute(
            'UPDATE quota SET unlimited=1, updated_at=? WHERE ip=?',
            (datetime.now().isoformat(), ip)
        )
    else:
        conn.execute(
            'INSERT INTO quota (ip, used, max_free, unlimited) VALUES (?, 0, ?, 1)',
            (ip, FREE_GENERATIONS_PER_IP)
        )

    conn.commit()
    conn.close()

    plan_name = '学期无限' if r['plan'] == 'semester' else '单次'
    return True, f'激活成功！套餐：{plan_name}，感谢支持'
