"""Fast-lane handlers. These never touch the SQL pipeline, DB, or schema
vector index. They return an answer payload shaped the same as the standard
pipeline so the chat endpoint can respond uniformly:

  {"reply": str, "citations": [...], "action": {...} | None}

Chitchat uses the current LLM (mock or real) with a tiny system prompt and
the conversation history — no facts needed. UI action matches a regex and
returns a structured command for the frontend. Echo pulls the last
assistant turn out of memory verbatim — zero LLM calls."""
from __future__ import annotations

import re

from .. import config


def handle_ui_action(question: str) -> dict:
    """Return a structured frontend command. Patterns here mirror those in
    s0_router._UI_ACTIONS; kept parsed cheaply so we don't need the Route arg."""
    q = question.lower()
    # tab targets, English + Chinese
    tab_map = [
        (r"indicator", "indicators"), (r"diagnostic\s+report|诊断报告", "report"),
        (r"source", "sources"), (r"reporting|report\s+library|报告库", "library"),
        (r"指标", "indicators"), (r"来源", "sources"),
    ]
    for pat, tab in tab_map:
        if re.search(pat, q):
            return {"reply": f"Opening the {tab} tab.", "citations": [],
                    "action": {"action": "open_tab", "args": {"tab": tab}}}
    if re.search(r"(export|download|save|导出|下载|保存)", q):
        return {"reply": "Preparing the diagnostic report for download.", "citations": [],
                "action": {"action": "export", "args": {"target": "report"}}}
    if re.search(r"(close|dismiss|关闭)", q):
        return {"reply": "Closing the panel.", "citations": [],
                "action": {"action": "close_panel", "args": {}}}
    # Fell through — treat as a generic UI acknowledgement so the frontend
    # at least shows *something* and we don't silently drop the turn.
    return {"reply": "I didn't recognize that UI command.", "citations": [], "action": None}


def handle_echo(history: list[dict] | None) -> dict:
    """Return the last assistant turn verbatim, or a sensible fallback if the
    thread has no prior turn."""
    if not history:
        return {"reply": "Nothing to repeat yet — this is the first turn.",
                "citations": [], "action": None}
    for m in reversed(history):
        if m.get("role") == "assistant" and m.get("content"):
            return {"reply": m["content"], "citations": [], "action": None, "echoed": True}
    return {"reply": "I haven't said anything in this thread yet.",
            "citations": [], "action": None}


def handle_chitchat(question: str, history: list[dict] | None, patient: dict | None = None) -> dict:
    """Chitchat / clarify. Uses the current LLM via a small conversational
    prompt. Facts are NOT included — if the clinician actually needs data,
    the Router should have routed them to standard/agentic lane instead."""
    from ..llm import llm

    # When no real LLM is available the Mock has no chitchat task; return a
    # friendly template so the UX still works. Keep it short and deflective
    # so we don't pretend to know things we haven't retrieved.
    if type(llm).__name__ == "MockLLM" or not config.ANTHROPIC_API_KEY:
        return {"reply": _template_reply(question, history, patient),
                "citations": [], "action": None}

    # Real LLM path — go through a one-shot chat call. We piggyback on the
    # existing OpenRouter client but talk directly to chat.completions so we
    # don't have to add a new task method just for this.
    try:
        system = (
            "You are a clinical decision-support assistant. This turn is a "
            "chitchat / clarification question with no new data retrieval. "
            "Reply in one or two sentences. If the clinician is asking for "
            "medical information you don't have in the current conversation, "
            "say you'd need to look it up rather than guessing."
        )
        messages = [{"role": "system", "content": system}]
        for m in (history or [])[-6:]:
            if m.get("role") in ("user", "assistant") and m.get("content"):
                messages.append({"role": m["role"], "content": m["content"]})
        messages.append({"role": "user", "content": question})
        resp = llm._client.chat.completions.create(   # type: ignore[attr-defined]
            model=config.ANTHROPIC_ROUTER_MODEL if hasattr(config, "ANTHROPIC_ROUTER_MODEL") else llm.model,
            max_tokens=256,
            messages=messages,
        )
        text = (resp.choices[0].message.content or "").strip()
        return {"reply": text or _template_reply(question, history, patient),
                "citations": [], "action": None}
    except Exception as e:  # noqa: BLE001  — never break the demo
        return {"reply": _template_reply(question, history, patient) + f" [fallback: {type(e).__name__}]",
                "citations": [], "action": None}


def _template_reply(question: str, history: list | None, patient: dict | None) -> str:
    q = (question or "").strip().lower()
    name = (patient or {}).get("name", "the patient") if patient else "the patient"
    if re.match(r"^(hi|hello|hey|你好|您好)\b", q):
        return f"Hi — ready when you have a question about {name}."
    if re.search(r"(thanks?|thank you|谢谢|多谢)", q):
        return "You're welcome."
    if re.search(r"(bye|再见)", q):
        return "Bye — the chart stays open for your next visit."
    if re.search(r"(what do you mean|clarify|什么意思|再解释)", q):
        return "Happy to clarify — could you point to the specific value or section you'd like me to re-explain?"
    return "Noted."
