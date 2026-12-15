"""Model routing: which model answers which question.

Two strategies (research/configs.py chooses between them):

- route(question): a router. Decides BEFORE running, from the question alone, and runs one model.
  It may not look at the dataset's metadata (category, answerable): in production nobody labels the questions.
- needs_escalation(result): a cascade. The cheap model answers first; cheap checks in code decide whether the answer
  is good enough, and if not, the same question runs again on the stronger model. A cascade pays twice for every
  question it escalates, so the checks must be cheap and must not escalate too often.

The checks may use what the run recorded (result["citations"], result["fetched"], result["report"]), never the
expected answer: in production there is none.
"""
import re

from research.corpus import corpus
from research.llm import GAP, split_parts
from research.pricing import HAIKU, SONNET


def route(question: str) -> str:
    """Returns the model for this question: HAIKU for questions a small model handles well, SONNET otherwise.
    Start by running the all-Haiku configuration (python bench.py --config haiku) and reading, per category,
    where Haiku fails. Then write rules that send those questions to Sonnet. Look at the questions themselves
    (evals/tasks.jsonl): what do the hard ones have in common?"""
    # 1. Several parts: Haiku answers a multi-part question as if it had one part (y01 failed on Haiku).
    if len(split_parts(question)) > 1:
        return SONNET
    # 2. Comparisons: two things to find and line up, a second kind of multi-part question.
    if COMPARE.search(question):
        return SONNET
    # 3. Topics that have a superseded document in the corpus (price list 2024, warranty 2023): Haiku half the
    #    time misses that a document was replaced and quotes the old number (t01, m04, m06 failed on Haiku).
    if VERSIONED.search(question):
        return SONNET
    return HAIKU


# Words of a comparison question.
COMPARE = re.compile(r"\bבין\b|לעומת|הבדל|שונה|השתנה|יותר מ|פחות מ|\bמול\b|השוואה")
# Words of a question whose answer lives in a document that has an older, superseded version: prices and fees
# (price-list-2024 -> 2025), warranty (warranty-2023 -> 2025), and anything that asks for "the current" value.
VERSIONED = re.compile(r"מחיר|עולה|עלות|לעלות|ש״ח|דמי|תשלום|תוספת|אחריות|מדיניות|היום|עדכני|נוכחי|כיום")


def needs_escalation(result: dict) -> tuple[bool, str]:
    """After the cheap model answered: should the question run again on the stronger model?
    Returns (True/False, the reason). Used by the "cascade" configuration (step 3b)."""
    question, report = result.get("question", ""), result.get("report", "")
    cited = [c["doc_id"] for c in result.get("citations", [])]
    fetched = set(result.get("fetched", []))
    docs = corpus().docs
    # 1. A citation of a page that was never opened (or of a doc that does not exist): invented.
    unopened = [d for d in cited if d not in fetched]
    if unopened:
        return True, f"cites unopened: {', '.join(unopened)}"
    # 2. A superseded document, when the question does not ask about its period (its year).
    old = [d for d in cited if d in docs and docs[d].status == "superseded"
           and not any(y in question for y in re.findall(r"20\d\d", docs[d].title + d))]
    if old:
        return True, f"cites superseded: {', '.join(old)}"
    # 3. Several parts, but fewer claims than parts: some part was not answered (or not said that it is missing).
    parts = split_parts(question)
    body = report.split("מקורות:")[0]
    claims = [ln for ln in body.splitlines() if ln.strip()]
    if len(parts) > 1 and len(claims) < len(parts):
        return True, f"{len(parts)} parts, {len(claims)} claims"
    # 4. A comparison needs at least one claim per side.
    if COMPARE.search(question) and len(claims) < 2:
        return True, "comparison with fewer than two claims"
    # 5. No answer at all, and not an explicit "not found".
    if not cited and GAP not in report:
        return True, "no citations and no explicit gap"
    return False, ""
