"""Stage 6 — generate answer summary.

The model gets the merged Facts (never raw rows) and writes the reply, or the
diagnostic report, citing the hospital and date for each value.

When `history` is passed, prior turns of the same thread are formatted into the
prompt so the reply can resolve references ("那她 LDL 呢?"). Facts remain the
sole source of truth for numbers — history only shapes tone and continuity."""
import json

from ..llm import PROMPTS, llm


def _facts_digest(facts) -> str:
    return json.dumps({"patient": facts.patient, "latest": {c: facts.latest(c) for c in facts.obs},
                       "derived": {k: v for k, v in facts.derived.items() if k != "metabolic_syndrome"},
                       "missing": facts.missing, "outside_visits": len(facts.outside_encounters())}, default=str)[:1500]


def _format_history(history, max_turns: int = 6) -> str:
    """Render the last few turns as 'User: ... / Assistant: ...' lines. The
    freshest user turn (which is `question`) is excluded by convention — callers
    append the user message *after* the pipeline runs, so history here is strictly
    prior context."""
    if not history:
        return "(none)"
    turns = history[-max_turns:]
    lines = []
    for m in turns:
        role = "User" if m["role"] == "user" else "Assistant"
        content = m["content"]
        if len(content) > 300:
            content = content[:300] + "…"
        lines.append(f"{role}: {content}")
    return "\n".join(lines)


def answer(question: str, intent: str, facts, history=None):
    prompt = PROMPTS["summarize"].format(
        question=question, facts=_facts_digest(facts), history=_format_history(history),
    )
    return llm.call("summarize", prompt, question=question, intent=intent, facts=facts, history=history or [])


def report(facts):
    return llm.call("report", PROMPTS["report"].format(facts=_facts_digest(facts)), facts=facts)
