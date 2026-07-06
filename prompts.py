"""LLM prompt templates for exam analysis. Adapted from cramkit/prompts/."""

# ── Phase 1: Exam analysis ───────────────────────────────────

EXAM_ANALYSIS_PROMPT = """You are analyzing past exam papers for a university course. You have the complete text of multiple exam papers.

## Step 1: Identify Question Types
Scan all papers and list every question type found (e.g., 单选题, 多选题, 判断题, 简答题, 论述题, 名词解释, 材料分析题). Count how many questions of each type appear per paper.

## Step 2: Extract All Questions
For each paper, extract every individual question. For each question, record:
- Question type
- Full question text (keep it concise but complete)
- Score/points (if shown)
- The knowledge point(s) this question tests — be specific (not just "辩证法" but "矛盾的普遍性与特殊性的辩证关系")

## Step 3: Aggregate Knowledge Points
Merge identical knowledge points across papers. When two questions test the same concept phrased differently, unify them under one name.

For each knowledge point, compute:
- Total appearances across all papers
- Breakdown by question type
- Which years it appeared
- Whether consecutive

## Output Format
Return ONLY a JSON object — no markdown, no explanation:

{
  "exam_analysis": {
    "question_types": {
      "单选题": {"count": 120, "per_paper": 30}
    },
    "knowledge_points": [
      {
        "name": "知识点名称",
        "total_appearances": 8,
        "by_type": {"单选题": 4, "简答题": 3, "论述题": 1},
        "years": ["2020", "2021", "2022"],
        "consecutive_years": 3
      }
    ],
    "glossary_terms": [
      {"term": "物质", "appeared_in": ["2020", "2022"]}
    ],
    "high_frequency_patterns": "简要总结高频考点规律（1-2句话）"
  }
}"""


# ── Phase 2: Knowledge matching ──────────────────────────────

MATCH_PROMPT = """You are matching exam knowledge points against reference materials.

## Input
You have:
1. A list of knowledge points (extracted from past exams, with frequency data)
2. Reference text from textbooks, summaries, and notes

## Task
For each knowledge point, find the best matching content in the references.

## Rules
- Keyword first, then semantic: the reference might use different wording
- Prefer completeness: if same point appears in multiple references, pick the most detailed
- Return full paragraph(s), not single sentences — context matters for memorization
- Mark match quality: full_match | partial_match | no_match

## Output — JSON only:

{
  "matched_content": [
    {
      "knowledge_point": "知识点名称",
      "total_appearances": 8,
      "by_type": {"单选题": 4, "简答题": 3},
      "match_status": "full_match",
      "reference_text": "从参考资料中找到的完整背诵内容",
      "reference_source": "文件名",
      "exam_types": ["单选题", "简答题"],
      "memorization_tip": "背诵建议（如：注意区分XX和YY）"
    }
  ],
  "summary": {
    "total_points": 45,
    "full_match": 35,
    "partial_match": 7,
    "no_match": 3
  }
}"""


# ── Phase 3: Prioritization & final JSON ────────────────────

FINAL_JSON_PROMPT = """You are generating the final structured study data.

## Input
You have matched knowledge points with frequency data and reference content.

## Scoring Formula
For each knowledge point:

score = frequency_score × type_weight + recency_bonus - coverage_penalty

- frequency_score = (appearances / max_appearances) × 100
- type_weight: 论述题=1.5, 简答题=1.2, 名词解释=0.8, 选择题=1.0 (use highest type)
- recency_bonus: most recent year=+10, 3+ consecutive years=+15, not in 3+ years=+8, never tested=+0
- coverage_penalty: no_match=-20, partial_match=-5

## Tier Assignment
Sort by score descending:
- Tier 1: top ~30% (score >= 65)
- Tier 2: middle ~45% (score 35-64)
- Tier 3: bottom ~25% (score < 35)

## Predictions
Based on patterns, predict 5-8 topics most likely to appear next:
- High frequency in most years
- Appeared 2 years ago but NOT last year (alternation pattern)
- Recently "upgraded" from MCQ to essay

## Output — JSON ONLY, no markdown wrapping:

{
  "tiers": {
    "tier1": [
      {
        "name": "知识点名",
        "frequency": 8,
        "exam_types": ["简答", "论述"],
        "source": "文件名",
        "content": "完整背诵内容（来自参考资料，2-5句话，可直接背诵）",
        "note": ""
      }
    ],
    "tier2": [...],
    "tier3": [...]
  },
  "glossary": [
    {"term": "名词", "definition": "一句话定义"}
  ],
  "essay_templates": [
    {
      "name": "关系类论述题",
      "scenario": "题目要求阐述A与B的辩证关系",
      "framework": "总起→A与B的区别→A与B的联系→相互转化→方法论意义"
    }
  ],
  "predictions": [
    {"topic": "预测考点", "reason": "连续3年出现，且题型升级"}
  ],
  "quick_review": [
    {"name": "核心知识点", "one_liner": "一句话速记"}
  ]
}

IMPORTANT: Return ONLY valid JSON. No backticks, no "```json", no surrounding text. The response must start with { and end with }."""


# ── System prompt for Claude API ─────────────────────────────

SYSTEM_PROMPT = """You are CramKit, an AI exam prep assistant for Chinese university students. You analyze past exam papers and reference materials to generate prioritized study guides.

Core principles:
1. Be thorough — extract every question, every knowledge point
2. Be specific — name knowledge points precisely, not vaguely
3. Be practical — output is meant for memorization, not academic discussion
4. Be JSON-only in your output — no explanations, no markdown"""
