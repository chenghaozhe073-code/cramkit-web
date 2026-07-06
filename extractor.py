"""Extract text from uploaded files. Web-adapted from cramkit/scripts/extract.py."""

import os
import subprocess
import tempfile
from pathlib import Path


# ── .docx ────────────────────────────────────────────────────

def extract_docx(filepath: str) -> str:
    """Extract from .docx using python-docx, fallback to textutil."""
    try:
        from docx import Document
        doc = Document(filepath)
        parts = []
        for para in doc.paragraphs:
            if para.text.strip():
                parts.append(para.text.strip())
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for para in cell.paragraphs:
                        if para.text.strip():
                            parts.append(para.text.strip())
        return '\n\n'.join(parts)
    except ImportError:
        pass

    # Fallback: macOS textutil (works on .docx too)
    result = subprocess.run(
        ['textutil', '-convert', 'txt', '-stdout', filepath],
        capture_output=True, text=True, timeout=30
    )
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    raise RuntimeError('Cannot extract .docx. Install: pip install python-docx')


# ── .doc ─────────────────────────────────────────────────────

def extract_doc(filepath: str) -> str:
    """Extract from .doc via textutil (macOS) or antiword."""
    try:
        result = subprocess.run(
            ['textutil', '-convert', 'txt', '-stdout', filepath],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    try:
        result = subprocess.run(
            ['antiword', filepath],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    # Last resort: try python-docx (sometimes works)
    try:
        return extract_docx(filepath)
    except RuntimeError:
        pass

    raise RuntimeError('Cannot extract .doc. Install textutil (macOS) or antiword.')


# ── .pdf ─────────────────────────────────────────────────────

def _command_exists(cmd: str) -> bool:
    """Check if command exists on PATH."""
    try:
        subprocess.run([cmd, '--version'], capture_output=True, timeout=5)
        return True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def _is_scanned(filepath: str, threshold: float = 50.0) -> bool:
    """Check if PDF is image-based by testing first 3 pages."""
    # Try PyPDF2 first
    try:
        from PyPDF2 import PdfReader
        reader = PdfReader(filepath)
        check_pages = min(3, len(reader.pages))
        total = 0
        for i in range(check_pages):
            text = reader.pages[i].extract_text()
            if text:
                total += len(text.strip())
        return (total / check_pages) < threshold
    except ImportError:
        pass

    # Fallback: pdftotext
    if _command_exists('pdftotext'):
        result = subprocess.run(
            ['pdftotext', '-f', '1', '-l', '3', filepath, '-'],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode == 0:
            return len(result.stdout.strip()) < threshold * 3

    raise RuntimeError('Install PyPDF2 or pdftotext to process PDFs')


def _extract_text_pdf(filepath: str) -> str:
    """Extract text from text-based PDF."""
    try:
        from PyPDF2 import PdfReader
        reader = PdfReader(filepath)
        pages = []
        for page in reader.pages:
            text = page.extract_text()
            if text:
                pages.append(text.strip())
        return '\n\n'.join(pages)
    except ImportError:
        pass

    if _command_exists('pdftotext'):
        result = subprocess.run(
            ['pdftotext', '-layout', filepath, '-'],
            capture_output=True, text=True, timeout=60
        )
        if result.returncode == 0:
            return result.stdout.strip()

    raise RuntimeError('Cannot extract PDF text. Install PyPDF2 or pdftotext.')


def _ocr_pdf(filepath: str, lang: str = 'chi_sim') -> str:
    """OCR a scanned PDF using ocrmypdf."""
    if not _command_exists('ocrmypdf'):
        raise RuntimeError(
            'OCR requires ocrmypdf. Install: apt install ocrmypdf or brew install ocrmypdf'
        )

    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
        tmp_path = f.name

    try:
        result = subprocess.run(
            ['ocrmypdf', '-l', lang, '--quiet', filepath, tmp_path],
            capture_output=True, text=True, timeout=600
        )
        if result.returncode != 0:
            raise RuntimeError(f'ocrmypdf failed: {result.stderr[:200]}')
        return _extract_text_pdf(tmp_path)
    except subprocess.TimeoutExpired:
        raise RuntimeError('OCR timed out (10 min limit)')
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def extract_pdf(filepath: str, lang: str = 'chi_sim') -> dict:
    """Extract PDF text, with OCR fallback. Returns {text, is_scanned, error}."""
    try:
        if _is_scanned(filepath):
            text = _ocr_pdf(filepath, lang)
            return {'text': text, 'is_scanned': True, 'error': None}
        else:
            text = _extract_text_pdf(filepath)
            return {'text': text, 'is_scanned': False, 'error': None}
    except Exception as e:
        return {'text': '', 'is_scanned': False, 'error': str(e)}


# ── .txt / .md ───────────────────────────────────────────────

def extract_plain(filepath: str) -> str:
    with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
        return f.read()


# ── Main API ─────────────────────────────────────────────────

def extract_file(filepath: str, lang: str = 'chi_sim') -> dict:
    """Extract text from any supported file.
    Returns: {filename, text, char_count, is_scanned, error}
    """
    ext = Path(filepath).suffix.lower()
    filename = os.path.basename(filepath)

    result = {
        'filename': filename,
        'text': '',
        'char_count': 0,
        'is_scanned': False,
        'error': None,
    }

    try:
        if ext == '.docx':
            result['text'] = extract_docx(filepath)
        elif ext == '.doc':
            result['text'] = extract_doc(filepath)
        elif ext == '.pdf':
            r = extract_pdf(filepath, lang)
            result['text'] = r['text']
            result['is_scanned'] = r['is_scanned']
            result['error'] = r['error']
        elif ext in ('.txt', '.md', '.markdown'):
            result['text'] = extract_plain(filepath)
        else:
            result['error'] = f'Unsupported format: {ext}'

        result['char_count'] = len(result['text'])
    except Exception as e:
        result['error'] = str(e)

    return result
