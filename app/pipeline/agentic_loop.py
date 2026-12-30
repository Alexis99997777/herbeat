"""Agentic lane — ReAct-style tool-use loop built on LangGraph.

Shape:

        START → agent ──(finish_reason=tool_calls)──► tools ──► agent
                  │
                  └──(stop)──► verifier ──(pass)──► END
                                       │
                                       └──(fail + retries>0)──► agent

The LLM decides every move: which tool to call, when it has enough to
answer, and how to respond to a verifier failure. We only draw the
graph and dispatch the tools; the reasoning lives in the model.

Fallback: if `ANTHROPIC_API_KEY` is empty, langgraph is not installed,
or the OpenRouter client raises, `run()` returns None so the caller can
fall through to the standard pipeline. Uses OpenAI SDK against OpenRouter."""
from __future__ import annotations

import logging
from typing import Any

from .. import config
from . import s7_verify, tools as tools_mod

log = logging.getLogger("herbeat.agentic")

# Keep the system prompt short and procedural — this is a clinical setting,
# cute flourishes burn tokens and hide the instructions. "Use tools" is
# emphasised because without that cue models sometimes answer from priors.
_SYSTEM_PROMPT = """You are a clinical decision-support assistant helping a clinician reason about one patient. Your job is to answer the clinician's question using ONLY data you retrieve with the provided tools.

Context you already have (no tool call needed):
  - The portal session has set the patient_id for this conversation. The user turn tells you what it is. Every run_sql call will be validated to ensure its WHERE patient_id = ... matches this id; you cannot and must not query another patient.

How to work:
  1. If you need a measure code or table name, call search_schema.
  2. Query structured data with run_sql. Target the single `portal` schema (not uw/swedish/evergreen/... — those no longer exist at runtime). Every clinical table has `source_hospital` as a column; JOIN hub.hospitals for the display name. Filter by patient_id = '<session patient_id>'. Validation errors come back as {error: ...} — read the error and try again.
  3. For free-text clinical content (discharge summaries, consult notes), call search_reports. It is scoped to the current patient automatically.
  4. Stop calling tools once you have enough evidence, then write a concise answer (3-6 sentences) citing the source hospital and date for each value or report excerpt.

Never invent numbers. If a value cannot be retrieved, say so explicitly."""


# Kind-specific addendum appended after the base prompt. Each addendum (a)
# tells the model what shape the final answer should take and (b) nudges tool
# selection — we don't *restrict* tools (the model is smarter at composition),
# but we hint which are most useful so it stops fishing.
_KIND_ADDENDUM: dict[str, str] = {
    "reasoning": """
Task mode: REASONING / differential diagnosis.
  - Prefer run_sql over search_reports for objective signals (labs, vitals, diagnoses).
  - Use search_reports to find narrative evidence that explains or contradicts a hypothesis.
  - Present likely conditions ranked by how well the retrieved evidence supports them. Name what would rule each in / out.""",

    "report": """
Task mode: STRUCTURED DIAGNOSTIC REPORT.
  - End with a report in this exact shape:
      Likely conditions:
        - High: <condition> — <evidence with date + hospital>
        - Moderate: <condition> — <evidence>
        - Rule out: <condition> — <why unlikely>
      Next steps:
        - Order: <tests to run>
        - Treat: <interventions>
        - Follow up: <timing + what to re-check>
  - Pull broad structured data (recent labs, vitals, diagnoses, medications) before writing. Use search_reports for context that doesn't show up in codes.""",

    "drug": """
Task mode: DRUG / MEDICATION.
  - Start by run_sql on portal.medications to get current active drugs for this patient.
  - Flag interactions with any proposed or mentioned new drug; name the pair and the mechanism.
  - Consider contraindications from diagnoses (portal.diagnoses) and labs (renal/hepatic function in portal.observations).
  - If the clinician's question references a drug not in the patient's record, say so explicitly rather than assuming they're on it.""",

    "risk": """
Task mode: RISK SCORE / RISK STRATIFICATION.
  - Identify which score (ASCVD, PREVENT, CHA2DS2-VASc, etc.) the question is asking for. If ambiguous, ask or default to the most common for the signals requested.
  - Pull the exact inputs the score needs (e.g. ASCVD: age, sex, race, TCHOL, HDL, SBP, DBP, smoker, DM, HTN Rx). run_sql for each.
  - Report the score, the inputs you used (with date + hospital for each), and the risk category per guideline cutoffs. If a required input is missing, say which and refuse to invent a number.""",

    "treatment": """
Task mode: TREATMENT / PLAN.
  - Pull current medications (portal.medications), recent relevant labs, and active diagnoses before recommending anything.
  - For "should I start X?": check contraindications (lab-based, diagnosis-based, interaction-based) and whether the patient is already on a drug of that class.
  - For "should I stop/change X?": verify the drug is actually on the active list first.
  - Frame recommendations as options with evidence, not orders. Note what should be monitored after the change.""",
}


def _system_prompt_for(kind: str | None) -> str:
    """Base prompt + optional kind-specific addendum. Unknown kind → base only."""
    base = _SYSTEM_PROMPT
    addendum = _KIND_ADDENDUM.get((kind or "").lower())
    return base + addendum if addendum else base


def _check_available() -> bool:
    if not config.ANTHROPIC_API_KEY:
        return False
    try:
        import openai  # noqa: F401
        import langgraph  # noqa: F401
    except ImportError as e:
        log.info("agentic loop unavailable: %s", e)
        return False
    return True


def run(question: str, patient_id: str, history: list[dict] | None = None,
        route_hint: dict | None = None) -> dict | None:
    """Entry point. Returns {answer, verification, trace} or None if the
    loop can't run (caller should fall back to the standard pipeline)."""
    if not _check_available():
        return None
    try:
        return _build_and_run(question, patient_id, history or [], route_hint or {})
    except Exception as e:  # noqa: BLE001
        log.warning("agentic loop raised, falling back: %s", e)
        return None


def _build_and_run(question: str, patient_id: str, history: list[dict], route_hint: dict) -> dict:
    import json
    from openai import OpenAI
    from langgraph.graph import END, StateGraph
    from typing_extensions import TypedDict

    client = OpenAI(api_key=config.ANTHROPIC_API_KEY, base_url=config.OPENROUTER_BASE_URL)

    class AgentState(TypedDict, total=False):
        # Conversation with the model (OpenAI message list, assistant turns included)
        messages: list[dict]
        # Shared scratch for tool handlers (memoised patient context, etc.)
        ctx: dict
        # Trace entries the chat endpoint will surface
        trace: list[dict]
        # Loop budget
        iterations: int
        retries_left: int
        # Terminal state
        answer: dict | None
        verification: dict | None
        done: bool

    # -------- Nodes ---------------------------------------------------------

    # Merge internal + external MCP tool schemas once per run. External tools
    # are namespaced (server__tool) so there's no collision risk.
    try:
        from ..mcp import client as mcp_client
        external_tools = mcp_client.external_tool_schemas()
    except Exception as e:  # noqa: BLE001  — MCP optional at runtime
        log.debug("mcp client unavailable: %s", e)
        external_tools = []
    merged_tool_schemas = list(tools_mod.TOOL_SCHEMAS) + external_tools

    def agent_node(state) -> dict:
        resp = client.chat.completions.create(
            model=config.ANTHROPIC_MODEL,
            max_tokens=config.ANTHROPIC_MAX_TOKENS,
            tools=merged_tool_schemas,
            messages=state["messages"],
        )
        msg = resp.choices[0].message
        text = (msg.content or "").strip()
        tool_calls = list(msg.tool_calls or [])

        # Record the assistant turn verbatim so tool_call ids line up with
        # subsequent `role: tool` messages (OpenAI enforces this pairing).
        assistant_msg: dict = {"role": "assistant", "content": msg.content or ""}
        if tool_calls:
            assistant_msg["tool_calls"] = [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in tool_calls
            ]
        updates: dict = {"messages": state["messages"] + [assistant_msg],
                         "iterations": state.get("iterations", 0) + 1}

        finish_reason = resp.choices[0].finish_reason
        if finish_reason == "tool_calls" and tool_calls:
            previews = []
            for tc in tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {"_raw": (tc.function.arguments or "")[:200]}
                previews.append({"name": tc.function.name, "args": tools_mod._preview_args(args)})
            updates["trace"] = state.get("trace", []) + [
                {"kind": "agent_turn", "iteration": updates["iterations"],
                 "text": text[:400], "tool_calls": previews}
            ]
        else:
            # End-of-turn: treat the text as the final answer; verifier decides fate.
            updates["answer"] = {"reply": text, "citations": []}
            updates["trace"] = state.get("trace", []) + [
                {"kind": "agent_turn", "iteration": updates["iterations"],
                 "text": text[:400], "final": True}
            ]
        return updates

    def tools_node(state) -> dict:
        last_assistant = state["messages"][-1]
        tool_result_msgs: list[dict] = []
        trace_entries: list[dict] = []
        for tc in last_assistant.get("tool_calls") or []:
            name = tc["function"]["name"]
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            # Namespaced names (server__tool) belong to external MCP servers;
            # everything else is an internal Python handler.
            if external_tools and mcp_client.is_external(name):
                result = mcp_client.call_external(name, args)
                trace = {"tool": name, "args": tools_mod._preview_args(args),
                         "result_preview": {"external": True, "size": len(str(result))}}
            else:
                result, trace = tools_mod.handle(name, args, state.get("ctx") or {})
            tool_result_msgs.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": json.dumps(result, default=str)[:8000],
            })
            trace_entries.append(trace)
        return {"messages": state["messages"] + tool_result_msgs,
                "trace": state.get("trace", []) + trace_entries}

    def verifier_node(state) -> dict:
        """Run s7 against the agent's final answer. Build a minimal Facts
        object seeded with the patient row so s7 can at least do safety
        checks; the agent's tool traces are the source of truth for numbers,
        and s7's layer-1 "value must be in Facts" check is best-effort here."""
        pid = (state.get("ctx") or {}).get("patient_id") or ""
        answer = state.get("answer") or {}
        verification: dict
        try:
            from . import s1_patient
            from .. import facts as facts_mod
            p = s1_patient.run(patient_id=pid) if pid else None
            if p is None:
                verification = {"ok": True, "summary": "no patient_id in ctx; verification skipped",
                                "unverified_claims": [], "uncovered_flags": [], "safety_warnings": []}
                return {"verification": verification, "done": True,
                        "trace": state.get("trace", []) + [{"kind": "verifier", "result": verification}]}
            f = facts_mod.build(p["patient"], p["patient_id"], {}, [])
            verification = s7_verify.verify(f, answer)
        except Exception as e:  # noqa: BLE001  — verifier must not kill the loop
            verification = {"ok": True, "summary": f"verifier error: {type(e).__name__}",
                            "unverified_claims": [], "uncovered_flags": [], "safety_warnings": []}
        updates = {"verification": verification,
                   "trace": state.get("trace", []) + [{"kind": "verifier", "result": verification}]}
        if verification.get("ok") or state.get("retries_left", 0) <= 0:
            updates["done"] = True
            return updates

        # Retry path: push a user message that quotes the verifier's complaints
        # so the model sees exactly what to fix in its next tool-use round.
        issues = []
        for c in verification.get("unverified_claims") or []:
            issues.append(f"- unverified: {c}")
        for c in verification.get("uncovered_flags") or []:
            issues.append(f"- uncovered abnormal value: {c}")
        for w in verification.get("safety_warnings") or []:
            issues.append(f"- safety: {w}")
        retry_msg = {"role": "user", "content": (
            "The previous answer failed verification. Please retrieve the missing "
            "evidence and revise. Issues:\n" + "\n".join(issues) +
            "\n\nAfter fixing, write the final answer again."
        )}
        return {**updates, "messages": state["messages"] + [retry_msg],
                "retries_left": state["retries_left"] - 1, "answer": None, "done": False}

    # -------- Edges ---------------------------------------------------------

    def after_agent(state) -> str:
        if state.get("iterations", 0) >= config.AGENTIC_MAX_ITERATIONS:
            return "verifier"  # budget exhausted; let verifier wrap up with whatever text we have
        if state.get("answer") is not None:
            return "verifier"
        return "tools"

    def after_verifier(state) -> str:
        return "end" if state.get("done") else "agent"

    g = StateGraph(AgentState)
    g.add_node("agent", agent_node)
    g.add_node("tools", tools_node)
    g.add_node("verifier", verifier_node)
    g.set_entry_point("agent")
    g.add_conditional_edges("agent", after_agent, {"tools": "tools", "verifier": "verifier"})
    g.add_edge("tools", "agent")
    g.add_conditional_edges("verifier", after_verifier, {"end": END, "agent": "agent"})
    app = g.compile()

    initial_messages = _build_initial_messages(question, patient_id, history, route_hint)
    final = app.invoke({"messages": initial_messages, "ctx": {"patient_id": patient_id},
                        "iterations": 0, "retries_left": config.AGENTIC_VERIFIER_RETRIES,
                        "trace": [], "done": False})
    return {
        "answer": final.get("answer") or {"reply": "", "citations": []},
        "verification": final.get("verification"),
        "trace": final.get("trace", []),
        "iterations": final.get("iterations", 0),
    }


def _build_initial_messages(question: str, patient_id: str, history: list[dict], route_hint: dict) -> list[dict]:
    """System prompt + prior conversation + the new user turn. route_hint lets
    the agent see why the router sent this question into the agentic lane,
    and picks the kind-specific prompt addendum."""
    kind = (route_hint or {}).get("kind")
    messages: list[dict] = [{"role": "system", "content": _system_prompt_for(kind)}]
    for m in (history or [])[-6:]:
        if m.get("role") in ("user", "assistant") and m.get("content"):
            messages.append({"role": m["role"], "content": m["content"]})
    hint = f"\n\n(Router: {route_hint.get('kind')} — {route_hint.get('reason', '')})" if route_hint else ""
    messages.append({"role": "user",
                     "content": f"Session patient_id: {patient_id}\nQuestion: {question}{hint}"})
    return messages
