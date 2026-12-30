"""FastAPI entry point.

  GET  /                              the EHR page + agent widget, booted with live data
  GET  /api/health                    database + schema index status
  GET  /api/patients/{mrn}/context    merged raw data, sources, findings (Indicators / Sources tabs)
  GET  /api/patients/{mrn}/report     diagnostic report (Diagnostic Report tab)
  POST /api/agent/chat                follow-up question → answer + pipeline trace

The URL path params still read `mrn` for stability with the existing frontend
and the Reporting Library folder layout, but inside the pipeline every call
operates on `patient_id` — the canonical portal id. `mrn` is resolved to a
`patient_id` by the pipeline's stage 1 lookup.
"""
import json
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

from . import config, db, patient_stories, pipeline
from .frontend_adapter import boot, jsonable
from .memory import default_thread_id, store
from .pipeline import agentic_loop, fast_lane, s0_router, s2_schema, tools

log = logging.getLogger("herbeat")
app = FastAPI(title="Herbeat API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

STATIC = Path(__file__).parent / "static" / "index.html"
REPORTS = Path(__file__).parent / "static" / "reports"   # Reporting library: one folder per patient MRN
REPORT_TYPES = {".pdf": "application/pdf",
                ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def _run(question, mode, patient_id="", mrn=None, thread_id=None):
    try:
        return pipeline.run(question, patient_id=patient_id, mode=mode,
                            thread_id=thread_id, mrn=mrn)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except pipeline.PipelineError as e:
        raise HTTPException(422, {"error": str(e), "pipeline": jsonable(e.trace)})


@app.get("/api/health")
def health():
    try:
        n = db.query("SELECT count(*) AS n FROM hub.hospitals")[0]["n"]
        return {"ok": True, "source_hospitals": n,
                "schema_index_items": len(s2_schema.index()), "llm": "claude"}
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": str(e)}, status_code=503)


@app.get("/api/patients")
def list_patients():
    rows = db.query(
        "SELECT patient_id, mrn, first_name, last_name, dob, sex "
        "FROM portal.patients WHERE mrn = ANY(%s) ORDER BY mrn",
        [patient_stories.all_mrns()],
    )
    out = []
    for r in rows:
        s = patient_stories.get(r["mrn"]) or {}
        out.append({
            "mrn": r["mrn"],
            "patient_id": r["patient_id"],
            "name": f"{r['first_name']} {r['last_name']}",
            "dob": r["dob"].isoformat() if hasattr(r["dob"], "isoformat") else r["dob"],
            "sex": r["sex"],
            "chief_complaint": s.get("chief_complaint"),
            "risk_label": s.get("risk_label"),
        })
    return out


@app.get("/api/patients/{mrn}/context")
def context(mrn: str):
    out = _run("", "context", mrn=mrn)
    return {"agent": jsonable(boot(out)), "pipeline": jsonable(out["trace"])}


@app.get("/api/patients/{mrn}/report")
def report(mrn: str):
    out = _run("Write the diagnostic report", "report", mrn=mrn)
    return {"report": out["report"], "pipeline": jsonable(out["trace"])}


@app.get("/api/reports")
def list_reports():
    """Documents in the Reporting library, grouped by patient. Titles come from manifest.json;
    files dropped into a patient folder without a manifest entry are listed under their file name."""
    try:
        man = json.loads((REPORTS / "manifest.json").read_text(encoding="utf-8")).get("patients", {})
    except (OSError, ValueError):
        man = {}
    out = []
    folders = sorted(d.name for d in REPORTS.iterdir() if d.is_dir()) if REPORTS.is_dir() else []
    for mrn in list(man) + [m for m in folders if m not in man]:
        entry = man.get(mrn, {})
        docs = [d for d in entry.get("documents", []) if (REPORTS / mrn / d.get("docx", d.get("pdf", ""))).is_file()]
        listed = {d.get("docx") for d in docs} | {d.get("pdf") for d in docs}
        folder = REPORTS / mrn
        extra = sorted(f.name for f in folder.iterdir() if f.suffix.lower() in REPORT_TYPES and f.name not in listed) \
            if folder.is_dir() else []
        for name in extra:
            key = "pdf" if name.lower().endswith(".pdf") else "docx"
            docs.append({"title": Path(name).stem.replace("_", " "), "kind": "Document", key: name})
        out.append({"mrn": mrn, "name": entry.get("name", mrn), "summary": entry.get("summary"), "documents": docs})
    return out


@app.get("/reports/{mrn}/{filename}")
def report_file(mrn: str, filename: str, download: bool = False):
    f = (REPORTS / mrn / filename).resolve()
    if REPORTS.resolve() not in f.parents or not f.is_file() or f.suffix.lower() not in REPORT_TYPES:
        raise HTTPException(404, "No such document")
    inline = f.suffix.lower() == ".pdf" and not download
    return FileResponse(f, media_type=REPORT_TYPES[f.suffix.lower()], filename=f.name,
                        content_disposition_type="inline" if inline else "attachment")


class Msg(BaseModel):
    role: str
    content: str


class ChatIn(BaseModel):
    messages: list[Msg]
    context: dict | None = None
    patient_id: str | None = None   # preferred: canonical portal id from the session
    mrn: str | None = None          # legacy: dev / URL-driven caller
    thread_id: str | None = None


@app.post("/api/agent/chat")
def chat(body: ChatIn):
    question = next((m.content for m in reversed(body.messages) if m.role == "user"), "").strip()
    if not question:
        raise HTTPException(400, "No user message")

    patient_id = body.patient_id or ((body.context or {}).get("patient") or {}).get("patient_id") or ""
    mrn = body.mrn or ((body.context or {}).get("patient") or {}).get("mrn") or (config.DEFAULT_MRN if not patient_id else None)

    # Resolve patient_id up-front so the memory layer, router, and all downstream
    # lanes share one stable key. This also validates the patient exists before
    # we spin up any lane.
    if not patient_id:
        try:
            from .pipeline import s1_patient
            patient_id = s1_patient.run(mrn=mrn)["patient_id"]
        except LookupError as e:
            raise HTTPException(404, str(e))

    thread_id = body.thread_id or default_thread_id(patient_id)

    # 0) Router — decides which lane handles this turn.
    history = [{"role": m.role, "content": m.content} for m in store.load(thread_id, patient_id).messages]
    route = s0_router.route(question, history=history)

    route_trace = {"step": 0, "key": "router", "title": "Router · lane selection",
                   "ms": 0, "summary": f"{route.lane} · {route.kind}", "route": route.as_trace()}

    # 1) Fast lane — no pipeline, no DB.
    if route.lane == "fast":
        patient_hint = (body.context or {}).get("patient")
        if route.kind == "ui_action":
            answer = fast_lane.handle_ui_action(question)
        elif route.kind == "echo":
            answer = fast_lane.handle_echo(history)
        else:
            answer = fast_lane.handle_chitchat(question, history, patient=patient_hint)
        store.append_message(thread_id, patient_id, "user", question)
        if answer.get("reply"):
            store.append_message(thread_id, patient_id, "assistant", answer["reply"])
        return {**answer, "intent": route.kind, "thread_id": thread_id,
                "pipeline": [route_trace]}

    # 2) Agentic lane — LangGraph ReAct loop with verifier retry. Falls back
    # to the standard pipeline if the loop can't run (no API key, missing
    # langgraph/anthropic package, or the Anthropic call raised).
    if route.lane == "agentic":
        agentic_out = agentic_loop.run(question, patient_id,
                                       history=history, route_hint=route.as_trace())
        if agentic_out is not None:
            store.append_message(thread_id, patient_id, "user", question)
            reply = (agentic_out["answer"] or {}).get("reply") or ""
            if reply:
                store.append_message(thread_id, patient_id, "assistant", reply)
            agentic_trace = {"step": 1, "key": "agentic", "title": "Agentic loop (ReAct + verifier)",
                             "ms": 0,
                             "summary": f"{agentic_out.get('iterations', 0)} agent turn(s); "
                                        f"verifier: {(agentic_out.get('verification') or {}).get('summary', 'n/a')}",
                             "iterations": agentic_out.get("iterations"),
                             "verification": agentic_out.get("verification"),
                             "tool_trace": agentic_out.get("trace", [])}
            return {**agentic_out["answer"], "intent": route.kind,
                    "thread_id": thread_id, "pipeline": [route_trace, agentic_trace]}
        route_trace["summary"] += " (agentic loop unavailable — falling through to standard)"

    # 3) Standard lane — one high-level tool call. Router already decided the
    # question is a simple data lookup, so we don't let an LLM pick tools here.
    try:
        out = tools.answer_data_lookup(question, patient_id, thread_id=thread_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except pipeline.PipelineError as e:
        raise HTTPException(422, {"error": str(e), "pipeline": jsonable(e.trace)})
    store.append_message(thread_id, patient_id, "user", question)
    reply_text = (out["answer"] or {}).get("reply") or ""
    if reply_text:
        store.append_message(thread_id, patient_id, "assistant", reply_text)
    return {**out["answer"], "intent": out["plan"]["intent"], "thread_id": thread_id,
            "pipeline": [route_trace] + jsonable(out["trace"])}


@app.get("/", response_class=HTMLResponse)
def page(mrn: str = config.DEFAULT_MRN):
    html = STATIC.read_text(encoding="utf-8")
    try:
        out = pipeline.run("", mrn=mrn, mode="context")
        data = {"agent": jsonable(boot(out)), "pipeline": jsonable(out["trace"]),
                "patients": list_patients()}
        tag = "<script>window.__AGENT_BOOT__=" + json.dumps(data).replace("</", "<\\/") + "</script>"
    except Exception as e:  # noqa: BLE001  — page still works with its built-in sample data
        log.warning("boot failed, serving static sample data: %s", e)
        tag = "<script>window.__AGENT_BOOT__=null</script>"
    return html.replace("<!-- AGENT_BOOT -->", tag, 1)
