"""Stage 6 — generate answer summary.

The model gets the merged Facts (never raw rows) and writes the reply, or the
diagnostic report, citing the hospital and date for each value."""
import json

from ..llm import PROMPTS, llm


def _facts_digest(facts) -> str:
    return json.dumps({"patient": facts.patient, "latest": {c: facts.latest(c) for c in facts.obs},
                       "derived": {k: v for k, v in facts.derived.items() if k != "metabolic_syndrome"},
                       "missing": facts.missing, "outside_visits": len(facts.outside_encounters())}, default=str)[:1500]


def answer(question: str, intent: str, facts):
    return llm.call("summarize", PROMPTS["summarize"].format(question=question, facts=_facts_digest(facts)),
                    question=question, intent=intent, facts=facts)


def report(facts):
    return llm.call("report", PROMPTS["report"].format(facts=_facts_digest(facts)), facts=facts)
