"""Generate .docx study guide. Adapted from cramkit/scripts/generate.py."""

from datetime import datetime
from io import BytesIO

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn


def _set_font(run, name='等线', size=12, bold=False, color=None):
    run.font.size = Pt(size)
    run.font.name = name
    run._element.rPr.rFonts.set(qn('w:eastAsia'), name)
    run.bold = bold
    if color:
        run.font.color.rgb = RGBColor(*color)


def _para(doc, text, font_name='等线', font_size=12, bold=False,
          space_after=6, space_before=0, color=None):
    para = doc.add_paragraph()
    para.paragraph_format.space_after = Pt(space_after)
    para.paragraph_format.space_before = Pt(space_before)
    run = para.add_run(text)
    _set_font(run, name=font_name, size=font_size, bold=bold, color=color)
    return para


def _header(doc, text):
    _para(doc, text, font_name='黑体', font_size=14, bold=True,
          space_before=16, space_after=8)


def _sep(doc):
    para = doc.add_paragraph()
    para.paragraph_format.space_after = Pt(2)
    para.paragraph_format.space_before = Pt(2)
    run = para.add_run('─' * 50)
    _set_font(run, size=8, color=(180, 180, 180))


def generate_docx(subject: str, data: dict) -> BytesIO:
    """Generate study guide docx. Returns BytesIO buffer ready for download."""
    doc = Document()

    for section in doc.sections:
        section.top_margin = Cm(2.0)
        section.bottom_margin = Cm(2.0)
        section.left_margin = Cm(2.5)
        section.right_margin = Cm(2.5)

    # Title
    title = f'{subject}考前背诵清单' if subject else '考前背诵清单'
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(12)
    run = p.add_run(title)
    _set_font(run, name='黑体', size=18, bold=True)

    # Section 1: Usage
    _header(doc, '一、使用说明')
    n_exams = data.get('n_exams', '?')
    n_refs = data.get('n_refs', '?')
    ts = datetime.now().strftime('%Y-%m-%d %H:%M')
    _para(doc, f'基于 {n_exams} 份真题和 {n_refs} 份参考资料自动生成，适用于{subject}期末复习。')
    _para(doc, '知识点按考试频率和题型权重综合排序，Tier 1 为最优先背诵内容。')
    _para(doc, f'生成时间：{ts}')

    # Sections 2-4: Tiers
    tiers = data.get('tiers', {})
    for tier_key, tier_title in [
        ('tier1', '二、Tier 1 最优先背诵（必须掌握）'),
        ('tier2', '三、Tier 2 次优先背诵（重点掌握）'),
        ('tier3', '四、Tier 3 一般了解（通读即可）'),
    ]:
        _header(doc, tier_title)
        items = tiers.get(tier_key, [])
        if not items:
            _para(doc, '（暂无该优先级的知识点）')
            continue

        for i, item in enumerate(items):
            name = item.get('name', f'知识点{i+1}')
            content = item.get('content', '')
            exam_types = item.get('exam_types', [])
            frequency = item.get('frequency', 0)
            source = item.get('source', '')
            note = item.get('note', '')

            _para(doc, f'{i+1}. {name}', bold=True)
            meta = [f'考试出现：{frequency}次']
            if exam_types:
                meta.append(f'题型：{", ".join(exam_types)}')
            if source:
                meta.append(f'出处：{source}')
            _para(doc, ' | '.join(meta), font_size=11)
            if content:
                _para(doc, content)
            if note:
                _para(doc, f'⚠ {note}', font_size=11, bold=True)
            if i < len(items) - 1:
                _sep(doc)

    # Section 5: Glossary
    _header(doc, '五、名词解释速查表')
    glossary = data.get('glossary', [])
    if glossary:
        table = doc.add_table(rows=1 + len(glossary), cols=2)
        table.style = 'Table Grid'
        for j, h in enumerate(['名词', '解释']):
            cell = table.rows[0].cells[j]
            cell.text = ''
            run = cell.paragraphs[0].add_run(h)
            _set_font(run, name='黑体', size=11, bold=True)
        for r, g in enumerate(glossary):
            for c, key in enumerate(['term', 'definition']):
                cell = table.rows[r + 1].cells[c]
                cell.text = ''
                run = cell.paragraphs[0].add_run(str(g.get(key, '')))
                _set_font(run, size=11)
        doc.add_paragraph()
    else:
        _para(doc, '（无名词解释数据）')

    # Section 6: Templates
    _header(doc, '六、论述题答题模板')
    templates = data.get('essay_templates', [])
    if templates:
        for i, t in enumerate(templates):
            _para(doc, f'{i+1}. {t.get("name", "")}', bold=True)
            if t.get('scenario'):
                _para(doc, f'适用场景：{t["scenario"]}', font_size=11)
            if t.get('framework'):
                _para(doc, t['framework'])
            if i < len(templates) - 1:
                _sep(doc)
    else:
        _para(doc, '（无答题模板数据）')

    # Section 7: Predictions
    _header(doc, '七、考点预测')
    predictions = data.get('predictions', [])
    if predictions:
        for i, p in enumerate(predictions):
            if isinstance(p, dict):
                _para(doc, f'{i+1}. {p.get("topic", "")}', bold=True)
                if p.get('reason'):
                    _para(doc, f'   理由：{p["reason"]}', font_size=11)
            else:
                _para(doc, f'{i+1}. {p}')
    else:
        _para(doc, '（无预测数据）')

    # Section 8: Quick review
    _header(doc, '八、考前10分钟速记')
    quick = data.get('quick_review', [])
    if quick:
        for i, item in enumerate(quick):
            if isinstance(item, dict):
                _para(doc, f'{i+1}. {item.get("name", "")}：{item.get("one_liner", "")}')
            else:
                _para(doc, f'{i+1}. {item}')
    else:
        _para(doc, '（无速记数据）')

    # Write to buffer
    buf = BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf
