"""CramKit — study guide generator web app."""

import json
import os
import shutil
import threading
from datetime import datetime

import logging

from flask import Flask, render_template, request, jsonify, send_file, session

import config
from extractor import extract_file
from generator import generate_docx
from models import init_db, create_job, update_job, get_job, check_quota, use_quota, activate_code
from prompts import (
    SYSTEM_PROMPT,
    EXAM_ANALYSIS_PROMPT,
    MATCH_PROMPT,
    FINAL_JSON_PROMPT,
)

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler('/var/log/cramkit/app.log'),
        logging.StreamHandler(),
    ]
)

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.config['MAX_CONTENT_LENGTH'] = config.MAX_CONTENT_LENGTH

# Ensure directories exist
os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
os.makedirs(config.OUTPUT_FOLDER, exist_ok=True)
os.makedirs(os.path.dirname(config.DATABASE_PATH), exist_ok=True)

init_db()


# ── Helpers ───────────────────────────────────────────────────

def get_client_ip() -> str:
    if request.headers.get('X-Forwarded-For'):
        return request.headers.get('X-Forwarded-For', '').split(',')[0].strip()
    return request.remote_addr or '127.0.0.1'


def _log(job_id: str, msg: str):
    """Write to job-specific log file."""
    import logging
    logger = logging.getLogger('cramkit')
    logger.info(f'[{job_id}] {msg}')
    print(f'[{job_id}] {msg}', flush=True)


def _call_llm(prompt: str, job_id: str = '') -> dict:
    """Call DeepSeek API and return parsed JSON response."""
    from openai import OpenAI
    client = OpenAI(
        api_key=config.DEEPSEEK_API_KEY,
        base_url=config.DEEPSEEK_BASE_URL,
    )

    # Log prompt size
    prompt_len = len(prompt)
    _log(job_id, f'LLM call: prompt={prompt_len} chars, truncated={prompt_len > 100000}')

    max_tokens = 8192 if 'FINAL_JSON_PROMPT' not in prompt else 16384

    try:
        response = client.chat.completions.create(
            model=config.DEEPSEEK_MODEL,
            max_tokens=max_tokens,
            temperature=0.2,
            messages=[
                {'role': 'system', 'content': SYSTEM_PROMPT},
                {'role': 'user', 'content': prompt},
            ],
            timeout=180,  # 3 min timeout
        )
        content = response.choices[0].message.content.strip()
        _log(job_id, f'LLM response: {len(content)} chars')
    except Exception as e:
        _log(job_id, f'LLM API error: {e}')
        raise

    # Strip markdown code fences
    if content.startswith('```'):
        content = content.lstrip('`')
        if content.startswith('json'):
            content = content[4:]
        content = content.rstrip('`').strip()

    try:
        return json.loads(content)
    except json.JSONDecodeError as e:
        # Log the problematic content for debugging
        _log(job_id, f'JSON parse error at pos {e.pos}: {e.msg}')
        _log(job_id, f'Content preview (first 500): {content[:500]}')
        _log(job_id, f'Content preview (around error): {content[max(0,e.pos-100):e.pos+100]}')
        raise


# ── Processing pipeline ──────────────────────────────────────

def process_job(job_id: str):
    """Run the full analysis pipeline in a background thread."""
    job_dir = os.path.join(config.UPLOAD_FOLDER, job_id)
    files = sorted(
        f for f in os.listdir(job_dir)
        if not f.startswith('.') and os.path.isfile(os.path.join(job_dir, f))
    )

    # ── Step 1: Extract all files ─────────────────────────────
    update_job(job_id, status='extracting', progress='正在提取文件文本...')
    extracted = []
    scanned_count = 0
    for fname in files:
        filepath = os.path.join(job_dir, fname)
        result = extract_file(filepath)
        extracted.append(result)
        if result['is_scanned']:
            scanned_count += 1
        if result['error']:
            update_job(job_id, progress=f'警告：{fname} 提取出错 — {result["error"]}')

    total_chars = sum(e['char_count'] for e in extracted)
    non_empty = [e for e in extracted if e['char_count'] > 0]
    update_job(
        job_id,
        status='analyzing',
        progress=f'已提取 {len(non_empty)}/{len(files)} 个文件，共 {total_chars:,} 字',
        n_exams=len(files),  # will be refined by LLM
        n_refs=len(files),
        total_chars=total_chars,
        scanned_count=scanned_count,
    )

    if not non_empty:
        update_job(job_id, status='failed', error='所有文件提取后为空，请检查文件内容')
        return

    # ── Step 2: Separate exams vs references ──────────────────
    # Simple heuristic: files with years/answers/keywords → exams, rest → references
    exam_keywords = ['答案', '真题', '试卷', '考试', 'A卷', 'B卷', '202']
    exam_texts = []
    ref_texts = []
    for e in non_empty:
        fname = e['filename']
        if any(kw in fname for kw in exam_keywords):
            exam_texts.append(f'=== {fname} ===\n{e["text"]}')
        else:
            ref_texts.append(f'=== {fname} ===\n{e["text"]}')
    # If classification fails (all or none classified as exam), treat first half as exam
    if not exam_texts or not ref_texts:
        mid = max(1, len(non_empty) // 2)
        for i, e in enumerate(non_empty):
            header = f'=== {e["filename"]} ===\n{e["text"]}'
            if i < mid:
                exam_texts.append(header)
            else:
                ref_texts.append(header)

    n_exams = len(exam_texts)
    n_refs = len(ref_texts)
    update_job(job_id, n_exams=n_exams, n_refs=n_refs)

    combined_exams = '\n\n'.join(exam_texts)
    combined_refs = '\n\n'.join(ref_texts)

    if len(combined_exams) > 150_000:
        combined_exams = combined_exams[:150_000]
    if len(combined_refs) > 150_000:
        combined_refs = combined_refs[:150_000]

    # ── Step 3: Phase 1 — Exam analysis ───────────────────────
    update_job(job_id, progress='AI 正在分析题型和考点频率...')
    try:
        analysis = _call_llm(
            f"{EXAM_ANALYSIS_PROMPT}\n\n=== 真题内容 ===\n{combined_exams}",
            job_id=job_id
        )
    except Exception as e:
        update_job(job_id, status='failed', error=f'题型分析失败: {e}')
        return

    # ── Step 4: Phase 2 — Knowledge matching ──────────────────
    update_job(job_id, progress='AI 正在匹配考点与参考资料...')
    try:
        knowledge_points = json.dumps(
            analysis.get('exam_analysis', {}).get('knowledge_points', []),
            ensure_ascii=False
        )
        match_input = (
            f"{MATCH_PROMPT}\n\n"
            f"### 真题知识点列表 ###\n{knowledge_points}\n\n"
            f"### 参考资料内容 ###\n{combined_refs}"
        )
        matched = _call_llm(match_input, job_id=job_id)
    except Exception as e:
        update_job(job_id, status='failed', error=f'考点匹配失败: {e}')
        return

    # ── Step 5: Phase 3 — Final JSON ──────────────────────────
    update_job(job_id, progress='AI 正在打分排序并生成最终清单...')
    try:
        matched_content = json.dumps(
            matched.get('matched_content', []),
            ensure_ascii=False
        )
        final_input = (
            f"{FINAL_JSON_PROMPT}\n\n"
            f"### 已匹配的知识点 ###\n{matched_content}"
        )
        final_data = _call_llm(final_input, job_id=job_id)
    except Exception as e:
        update_job(job_id, status='failed', error=f'最后生成失败: {e}')
        return

    # ── Step 6: Generate docx ─────────────────────────────────
    update_job(job_id, progress='正在生成 docx 文档...')
    try:
        subject = get_job(job_id).get('subject', '')
        # Add metadata the generate expects
        final_data['n_exams'] = n_exams
        final_data['n_refs'] = n_refs
        buf = generate_docx(subject, final_data)

        docx_path = os.path.join(config.OUTPUT_FOLDER, f'{job_id}.docx')
        with open(docx_path, 'wb') as f:
            f.write(buf.getvalue())
        update_job(job_id, status='done', docx_path=docx_path,
                   progress='生成完成！点击下载按钮获取文件。')
    except Exception as e:
        update_job(job_id, status='failed', error=f'docx 生成失败: {e}')


# ── Routes ────────────────────────────────────────────────────

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/upload', methods=['POST'])
def api_upload():
    """Upload files. Creates a job, saves files, returns job_id."""
    files = request.files.getlist('files')
    if not files or all(f.filename == '' for f in files):
        return jsonify({'error': '请选择文件'}), 400

    subject = request.form.get('subject', '').strip()
    ip = get_client_ip()

    # Check quota BEFORE creating job
    q = check_quota(ip)
    if not q['can_generate']:
        return jsonify({
            'error': 'free_quota_exhausted',
            'message': '免费额度已用完，请输入激活码继续使用',
        }), 402

    job_id = create_job(ip, subject)
    job_dir = os.path.join(config.UPLOAD_FOLDER, job_id)
    os.makedirs(job_dir, exist_ok=True)

    saved = []
    for f in files:
        if f.filename:
            # Sanitize filename
            safe_name = f.filename.replace('/', '_').replace('\\', '_')
            f.save(os.path.join(job_dir, safe_name))
            saved.append(safe_name)

    if not saved:
        return jsonify({'error': '没有成功保存的文件'}), 400

    return jsonify({
        'job_id': job_id,
        'files': saved,
        'quota': q,
    })


@app.route('/api/process', methods=['POST'])
def api_process():
    """Start processing a job in background thread."""
    data = request.get_json() or {}
    job_id = data.get('job_id', '')

    job = get_job(job_id)
    if not job:
        return jsonify({'error': '任务不存在'}), 404

    if job['status'] not in ('pending',):
        return jsonify({'error': f'任务状态异常: {job["status"]}'}), 400

    # Deduct quota
    ip = get_client_ip()
    q = check_quota(ip)
    if not q['can_generate']:
        return jsonify({
            'error': 'free_quota_exhausted',
            'message': '免费额度已用完',
        }), 402

    use_quota(ip)

    # Start processing in background
    thread = threading.Thread(target=process_job, args=(job_id,), daemon=True)
    thread.start()

    return jsonify({'status': 'started', 'job_id': job_id})


@app.route('/api/status/<job_id>')
def api_status(job_id):
    """Poll job status for progress updates."""
    job = get_job(job_id)
    if not job:
        return jsonify({'error': '任务不存在'}), 404

    return jsonify({
        'status': job['status'],
        'progress': job['progress'],
        'error': job.get('error'),
        'n_exams': job.get('n_exams', 0),
        'n_refs': job.get('n_refs', 0),
        'total_chars': job.get('total_chars', 0),
        'scanned_count': job.get('scanned_count', 0),
    })


@app.route('/api/download/<job_id>')
def api_download(job_id):
    """Download generated docx."""
    job = get_job(job_id)
    if not job or job['status'] != 'done':
        return jsonify({'error': '文件尚未生成完毕'}), 404

    docx_path = job.get('docx_path')
    if not docx_path or not os.path.exists(docx_path):
        return jsonify({'error': '文件不存在，可能已被清理'}), 404

    subject = job.get('subject', 'study')
    filename = f'{subject}背诵清单_{datetime.now().strftime("%m%d")}.docx'
    return send_file(
        docx_path,
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    )


@app.route('/api/activate', methods=['POST'])
def api_activate():
    """Validate and activate a code."""
    data = request.get_json() or {}
    code = data.get('code', '').strip()

    if not code:
        return jsonify({'success': False, 'message': '请输入激活码'}), 400

    ip = get_client_ip()
    success, message = activate_code(code, ip)
    # 200 for both success and failure — we handle UI-side
    return jsonify({'success': success, 'message': message})


@app.route('/api/quota')
def api_quota():
    """Check remaining quota for current IP."""
    q = check_quota(get_client_ip())
    return jsonify(q)


# ── Error handlers ────────────────────────────────────────────

@app.errorhandler(413)
def too_large(e):
    return jsonify({'error': '文件总大小超过限制（最大 100MB）'}), 413


# ── Cleanup cron (called via cron job or manual) ──────────────

@app.route('/api/cleanup')
def api_cleanup():
    """Clean up old files and jobs. Protect with simple token."""
    token = request.args.get('token', '')
    if token != config.SECRET_KEY[:8]:
        return jsonify({'error': 'unauthorized'}), 403

    from models import cleanup_old_jobs
    cleanup_old_jobs()

    # Also clean up orphaned files
    import time
    cutoff = time.time() - (config.JOB_RETENTION_HOURS * 3600)
    for folder in [config.UPLOAD_FOLDER, config.OUTPUT_FOLDER]:
        for fname in os.listdir(folder):
            fpath = os.path.join(folder, fname)
            try:
                if os.path.getmtime(fpath) < cutoff:
                    if os.path.isdir(fpath):
                        shutil.rmtree(fpath, ignore_errors=True)
                    else:
                        os.remove(fpath)
            except OSError:
                pass

    return jsonify({'status': 'ok'})


# ── Main ──────────────────────────────────────────────────────

if __name__ == '__main__':
    app.run(debug=config.DEBUG, host='0.0.0.0', port=8080)
