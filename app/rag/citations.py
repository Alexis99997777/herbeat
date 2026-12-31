"""Citation check, no LLM: a finding is shown only if its source really is there and says what is quoted.

It proves that the passage exists, was retrieved for this patient, contains the quote, and contains every
number in the statement that is not the patient's own. It does not prove that the passage justifies the
conclusion; the gold rules in evals/ score that."""
import re

from .patient import Patient

MIN_QUOTE_WORDS = 4
_NUM = re.compile(r"\d+(?:\.\d+)?")
_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "eight": "8", "ten": "10", "twelve": "12"}


def _norm(text: str) -> str:
    text = text.lower().translate(str.maketrans({"–": "-", "—": "-", "‑": "-", "’": "'", "‘": "'", "“": '"', "”": '"', "\u00a0": " "}))
    return re.sub(r"\s+", " ", text).strip(" .;,\"'")


def _numbers(text: str) -> set[str]:
    text = re.sub(r"\b(" + "|".join(_WORDS) + r")\b", lambda m: _WORDS[m[1]], _norm(text))
    return {n.rstrip("0").rstrip(".") if "." in n else n for n in _NUM.findall(text)}


def check(finding: dict, passages: dict[str, dict], record: str) -> str | None:
    """The reason to withhold the finding, or None if it passes."""
    cid = finding.get("chunk_id")
    if not cid:
        return "no source cited"
    if cid not in passages:
        return f"cites {cid}, which was not among the passages retrieved for this patient"
    source = passages[cid]
    quote = _norm(finding.get("quote") or "")
    if len(quote.split()) < MIN_QUOTE_WORDS:
        return "no usable quote from the source"
    if quote not in _norm(source["text"]):
        return "the quote is not in the cited passage"
    extra = _numbers(finding["statement"]) - _numbers(source["text"]) - _numbers(record)
    if extra:
        return f"numbers not found in the source or the record: {', '.join(sorted(extra))}"
    return None


def enforce(draft: dict, patient: Patient, passages: list[dict]) -> dict:
    by_id, record = {c["id"]: c for c in passages}, patient.summary()
    kept, withheld = [], []
    for f in draft["findings"]:
        why = check(f, by_id, record)
        if why:
            withheld.append({**f, "reason": why})
        else:
            c = by_id[f["chunk_id"]]
            kept.append({**f, "citation": {k: c[k] for k in ("source", "version", "section", "url")}})
    status = "ok" if kept and not withheld else "partial" if kept else "refused" if withheld or not passages else "no findings"
    return {"status": status, "findings": kept, "withheld": withheld, "missing_information": draft.get("missing_information", []),
            "note": "Decision support for a clinician to review. Not a diagnosis, and not a validated clinical tool."}
