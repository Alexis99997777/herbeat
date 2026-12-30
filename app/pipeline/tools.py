"""Tools exposed to the agentic-loop LLM, plus high-level entry points the
standard lane calls directly.

Each tool wraps one or more existing pipeline stages. The schemas follow
OpenAI's function-calling convention (type=function + name + description +
parameters JSON schema). The Python side returns compact JSON-serialisable
dicts; errors are returned as {"error": "..."} so the model can self-correct
in the next turn rather than crashing the graph.

The patient_id is always passed through the shared `ctx` dict by the caller
(never chosen by the LLM) — this is the hard boundary that prevents a model
from retrieving another patient's data than the portal session owns.

Every call appends a trace record to `trace`, which the chat endpoint
surfaces under the "How I got this" panel — the clinician can see every
tool the agent used and what came back."""
from __future__ import annotations

from typing import Any

from . import s2_schema, s4_validate, s5_execute


# --- High-level tools (standard lane entrypoint) ----------------------------
# These are NOT in TOOL_SCHEMAS — they're intentionally invisible to the
# agentic LLM, which should compose the low-level primitives below itself.
# The standard lane calls these directly from Python when the Router has
# already decided the question is simple enough to need no reasoning.

def answer_data_lookup(question: str, patient_id: str, thread_id: str | None = None,
                       mrn: str | None = None) -> dict:
    """Run the full SQL pipeline for a single data question. Returns the same
    shape as `pipeline.run(mode='answer')`. B (standard lane) owns this."""
    from . import run  # local import — avoid tools.py ← pipeline circular
    return run(question, patient_id, "answer", thread_id=thread_id, mrn=mrn)


# --- Agentic tool schemas (what the LLM sees) --------------------------------

TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "search_schema",
            "description": (
                "Search the portal schema vector index for tables and measure codes that "
                "might be relevant to a free-text query. Use when you don't know which "
                "column holds the data you want, or which measure code (e.g. HBA1C, LDL, "
                "SBP) you need. Returns top table and measure candidates with scores."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string",
                              "description": "What you're looking for, in English (e.g. 'latest lipid panel' or 'smoking history')."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_sql",
            "description": (
                "Validate and execute a SELECT query against the portal database. "
                "Allowed schemas: portal, hub. Every query against portal clinical "
                "tables must filter by patient_id — and the pinned patient_id MUST "
                "equal the session patient_id (the system validates this). Validation "
                "errors come back as {error: ...}; fix the SQL and call again. "
                "Returns up to 50 rows."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {"type": "string", "description": "The SELECT statement to run."},
                    "purpose": {"type": "string",
                                "description": "One line: why you're running this query. Shown in the trace."},
                },
                "required": ["sql"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_reports",
            "description": (
                "Search the free-text clinical reports in the portal (discharge "
                "summaries, consult notes, imaging reports, ...) for the current "
                "patient. Use when the question concerns narrative content a "
                "structured measure cannot answer. Returns up to k snippets with "
                "report_id, source_hospital, date and an excerpt."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string",
                              "description": "Natural-language description of what to find in the reports."},
                    "k":     {"type": "integer",
                              "description": "Max number of snippets to return (default 5).", "default": 5},
                },
                "required": ["query"],
            },
        },
    },
]


# Compact row trimming so tool_result messages don't blow the context window.
_MAX_ROWS_RETURNED = 50
_MAX_COLS_IN_SUMMARY = 12


def _trim_rows(rows: list[dict]) -> tuple[list[dict], dict]:
    trimmed = []
    for r in rows[:_MAX_ROWS_RETURNED]:
        if isinstance(r, dict):
            trimmed.append({k: r[k] for k in list(r.keys())[:_MAX_COLS_IN_SUMMARY]})
        else:
            trimmed.append(r)
    stats = {"total_rows": len(rows), "returned_rows": len(trimmed), "truncated": len(rows) > _MAX_ROWS_RETURNED}
    return trimmed, stats


def _search_schema(query: str) -> dict:
    idx = s2_schema.index()
    tables = idx.search(query, kind="table", k=8)
    measures = idx.search(query, kind="measure", k=8)
    return {
        "tables":   [{"table": h["ref"]["table"], "score": round(h["score"], 3)} for h in tables],
        "measures": [{"code":  h["ref"]["code"],  "score": round(h["score"], 3)} for h in measures],
    }


def _run_sql(sql: str, purpose: str, patient_id: str | None) -> dict:
    v = s4_validate.validate(sql, expected_patient_id=patient_id)
    if not v["ok"]:
        return {"error": "SQL rejected by validator: " + "; ".join(v["errors"])}
    try:
        ex = s5_execute.run([{"name": "agentic", "purpose": purpose, "sql": sql}])
    except Exception as e:  # noqa: BLE001  — SQL executed but DB raised
        return {"error": f"execution failed: {type(e).__name__}: {str(e)[:200]}"}
    rows, stats = _trim_rows(ex["results"].get("agentic", []))
    return {"rows": rows, **stats, "ms": ex["timings"].get("agentic")}


def search_reports(query: str, patient_id: str, k: int = 5) -> list[dict]:
    """Retrieve relevant report snippets for this patient. Hybrid search over
    portal.report_chunks: BM25 (tsvector) + dense cosine (pgvector, BGE-small)
    fused with RRF. Returns at most k ranked snippets. If the chunks table is
    empty or the retrieval layer fails to import, returns an empty list so the
    agent can note the absence rather than crashing."""
    if not patient_id or not query:
        return []
    try:
        from ..retrieval import search as hybrid_search
    except ImportError:
        return []
    try:
        return hybrid_search(query, patient_id, k=int(k))
    except Exception:  # noqa: BLE001  — DB / model errors must not kill the tool loop
        return []


def _search_reports(query: str, k: int, ctx: dict) -> dict:
    snippets = search_reports(query, (ctx or {}).get("patient_id") or "", k=k or 5)
    if not snippets:
        return {"notice": "No report snippets found (or report corpus empty for this patient).",
                "snippets": []}
    return {"snippets": snippets}


def handle(name: str, args: dict, ctx: dict) -> tuple[dict, dict]:
    """Dispatch a tool call. Returns (result_dict, trace_entry).

    `ctx` is the agent state's shared scratch — tools read patient_id out of it
    (never from the LLM) so the session identity is unspoofable."""
    try:
        if name == "search_schema":
            out = _search_schema(args.get("query", ""))
        elif name == "run_sql":
            out = _run_sql(args.get("sql", ""), args.get("purpose", ""),
                           patient_id=(ctx or {}).get("patient_id"))
        elif name == "search_reports":
            out = _search_reports(args.get("query", ""), int(args.get("k") or 5), ctx)
        else:
            out = {"error": f"unknown tool: {name}"}
    except Exception as e:  # noqa: BLE001  — defence in depth; one bad tool must not kill the loop
        out = {"error": f"{type(e).__name__}: {str(e)[:200]}"}

    trace = {"tool": name, "args": _preview_args(args), "result_preview": _preview_result(out)}
    return out, trace


def _preview_args(args: dict) -> dict:
    """Trim long string args for the trace display."""
    short = {}
    for k, v in (args or {}).items():
        if isinstance(v, str) and len(v) > 200:
            short[k] = v[:200] + "…"
        else:
            short[k] = v
    return short


def _preview_result(out: Any) -> dict:
    """Return a shape hint plus a tiny excerpt, not the full payload — the
    trace is for humans, the raw result goes back into the model."""
    if isinstance(out, dict):
        if "error" in out:
            return {"error": str(out["error"])[:200]}
        keys = list(out.keys())[:8]
        return {k: _short(out[k]) for k in keys}
    return {"type": type(out).__name__, "value": _short(out)}


def _short(v: Any) -> Any:
    if isinstance(v, list):
        return f"list[{len(v)}]"
    if isinstance(v, dict):
        return f"dict[{len(v)}]"
    if isinstance(v, str) and len(v) > 120:
        return v[:120] + "…"
    return v
