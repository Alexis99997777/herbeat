"""FastAPI entry point.

  GET  /                              the EHR page + agent widget, booted with live data
  GET  /api/health                    database + schema index status
  GET  /api/patients/{mrn}/context    merged raw data, sources, findings (Indicators / Sources tabs)
  GET  /api/patients/{mrn}/report     diagnostic report (Diagnostic Report tab)
  POST /api/agent/chat                follow-up question → answer + pipeline trace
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
from .pipeline import s2_schema

log = logging.getLogger("herbeat")
app = FastAPI(title="Herbeat API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

STATIC = Path(__file__).parent / "static" / "index.html"
REPORTS = Path(__file__).parent / "static" / "reports"   # Reporting library: one folder per patient MRN
REPORT_TYPES = {".pdf": "application/pdf",
                ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def _run(question, mrn, mode):
    try:
        return pipeline.run(question, mrn, mode)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except pipeline.PipelineError as e:
        raise HTTPException(422, {"error": str(e), "pipeline": jsonable(e.trace)})


@app.get("/api/health")
def health():
    try:
        n = db.query("SELECT count(*) AS n FROM hub.hospitals")[0]["n"]
        return {"ok": True, "hospitals": n, "schema_index_items": len(s2_schema.index()), "llm": "claude"}
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": str(e)}, status_code=503)


@app.get("/api/patients")
def list_patients():
    rows = db.query(
        "SELECT mrn, first_name, last_name, dob, sex "
        "FROM uw.patients WHERE mrn = ANY(%s) ORDER BY mrn",
        [patient_stories.all_mrns()],
    )
    out = []
    for r in rows:
        s = patient_stories.get(r["mrn"]) or {}
        out.append({
            "mrn": r["mrn"],
            "name": f"{r['first_name']} {r['last_name']}",
            "dob": r["dob"].isoformat() if hasattr(r["dob"], "isoformat") else r["dob"],
            "sex": r["sex"],
            "chief_complaint": s.get("chief_complaint"),
            "risk_label": s.get("risk_label"),
        })
    return out


@app.get("/api/patients/{mrn}/context")
def context(mrn: str):
    out = _run("", mrn, "context")
    return {"agent": jsonable(boot(out)), "pipeline": jsonable(out["trace"])}


@app.get("/api/patients/{mrn}/report")
def report(mrn: str):
    out = _run("Write the diagnostic report", mrn, "report")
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
    mrn: str | None = None


@app.post("/api/agent/chat")
def chat(body: ChatIn):
    question = next((m.content for m in reversed(body.messages) if m.role == "user"), "").strip()
    if not question:
        raise HTTPException(400, "No user message")
    mrn = body.mrn or ((body.context or {}).get("patient") or {}).get("mrn") or config.DEFAULT_MRN
    out = _run(question, mrn, "answer")
    return {**out["answer"], "intent": out["plan"]["intent"], "pipeline": jsonable(out["trace"])}


@app.get("/", response_class=HTMLResponse)
def page(mrn: str = config.DEFAULT_MRN):
    html = STATIC.read_text(encoding="utf-8")
    try:
        out = pipeline.run("", mrn, "context")
        data = {"agent": jsonable(boot(out)), "pipeline": jsonable(out["trace"]),
                "patients": list_patients()}
        tag = "<script>window.__AGENT_BOOT__=" + json.dumps(data).replace("</", "<\\/") + "</script>"
    except Exception as e:  # noqa: BLE001  — page still works with its built-in sample data
        log.warning("boot failed, serving static sample data: %s", e)
        tag = "<script>window.__AGENT_BOOT__=null</script>"
    return html.replace("<!-- AGENT_BOOT -->", tag, 1)
