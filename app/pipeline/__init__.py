"""The six-stage pipeline:

  ① patient information → ② filter schema (+ schema vector DB) → ③ SQL generation
  → ④ validation (grammar) → ⑤ PostgreSQL (answer + percentiles) → ⑤·5 reports (RAG)
  → ⑥ answer summary → ⑦ verification

`run()` returns the merged Facts, the model output and a trace of every stage
(the trace is what the frontend shows under "How I got this").

Memory wiring: when a thread_id is passed, each stage writes its outputs to the
thread's scratchpad (so verifier / future retries can inspect them), and the
final Facts are cached by (patient_id, intent) for TTL-bounded reuse. The
scratchpad is cleared at the end of every run, regardless of success or failure."""
import time

from .. import facts as facts_mod
from ..memory import default_thread_id, store
from . import s1_patient, s2_schema, s3_sqlgen, s4_validate, s5_execute, s6_summary, s7_verify


class PipelineError(Exception):
    def __init__(self, message, trace):
        super().__init__(message)
        self.trace = trace


def _llm(call):
    return {"model": call.model, "task": call.task, "ms": call.ms, "input_tokens": call.input_tokens,
            "output_tokens": call.output_tokens, "prompt": call.prompt}


def run(question: str, patient_id: str = "", mode: str = "answer", thread_id: str | None = None,
        mrn: str | None = None) -> dict:
    """mode: 'answer' (chat reply), 'report' (diagnostic report), 'context' (data only).

    `patient_id` is the canonical portal id (the portal session supplies it).
    `mrn` is accepted as a legacy fallback for dev; if `patient_id` is empty
    we resolve it through portal.patients by mrn in stage 1.

    thread_id groups this run with its conversation history; defaults to one
    thread per patient."""
    tid = thread_id or default_thread_id(patient_id or mrn or "")
    history = [{"role": m.role, "content": m.content} for m in store.load(tid, patient_id or mrn or "").messages]
    scratch = lambda k, v: store.write_scratch(tid, patient_id or mrn or "", k, v)  # noqa: E731
    try:
        return _run_body(question, patient_id, mrn, mode, tid, history, scratch)
    finally:
        store.clear_scratch(tid, patient_id or mrn or "")


def _run_body(question, patient_id, mrn, mode, tid, history, scratch):
    trace = []

    def step(n, key, title, t0, summary, **detail):
        trace.append({"step": n, "key": key, "title": title, "ms": int((time.perf_counter() - t0) * 1000),
                      "summary": summary, **detail})

    # ① patient information (single portal lookup — identity is pre-resolved during ingestion)
    t = time.perf_counter()
    p = s1_patient.run(patient_id=patient_id, mrn=mrn)
    patient, pid = p["patient"], p["patient_id"]
    scratch("patient", {"patient": patient, "patient_id": pid})
    step(1, "patient", "Patient information", t,
         f"{patient['name']}, {patient['sex']}, {patient['age']} y — portal patient_id {pid}",
         patient=patient)

    # ② filter schema model + schema vector database
    t = time.perf_counter()
    s2 = s2_schema.run("__context__" if mode == "context" else question)
    plan = s2["plan"]
    scratch("plan", plan)
    step(2, "schema", "Filter schema · schema vector database", t,
         f"Intent “{plan['intent']}” → {len(plan['tables'])} table(s), {len(plan['codes'])} measure(s) "
         f"chosen from {s2['index_size']} indexed schema items",
         llm=[_llm(s2["route"]), _llm(s2["filter"])],
         retrieval_query=s2["route"].output["retrieval_query"][:300],
         table_hits=[{"item": f"portal.{h['ref']['table']}", "score": h["score"]} for h in s2["table_hits"][:6]],
         measure_hits=[{"item": h["ref"]["code"], "score": h["score"]} for h in s2["measure_hits"][:6]],
         selected={"tables": plan["tables"], "codes": plan["codes"]}, reason=plan["reason"])

    # ②·5 long-term facts cache — same (patient_id, intent) *and* the cached
    # facts must cover every code the current plan wants. Without the coverage
    # check, asking "latest HbA1c" then "latest LDL" both route to intent
    # `lookup` and the second question gets the first question's facts back.
    # Reports (⑤·5) are always fetched fresh — they depend on the specific
    # question, not just the intent.
    cached = store.get_facts(pid, plan["intent"])
    plan_codes = set(plan.get("codes") or [])
    cached_covers = cached is not None and plan_codes.issubset(set(getattr(cached, "requested", []) or []))
    if cached is not None and cached_covers:
        step("2.5", "facts_cache", "Long-term memory · facts cache hit", t,
             f"Reused cached facts for ({pid}, {plan['intent']}) — skipped SQL generation/execution")
        return _finish_from_cached(cached, patient, pid, plan, mode, question, history, trace, step)
    if cached is not None and not cached_covers:
        new_codes = sorted(plan_codes - set(cached.requested or []))
        step("2.5", "facts_cache", "Long-term memory · facts cache miss (coverage)", t,
             f"Cached facts for ({pid}, {plan['intent']}) don't cover new codes {new_codes}; re-querying")

    # ③ SQL generation
    t = time.perf_counter()
    gen = s3_sqlgen.run(plan, pid, patient)
    queries = gen["queries"]
    scratch("queries", [{"name": q["name"], "sql": q["sql"]} for q in queries])
    if mode == "context":
        from .. import sql_templates
        queries.append({"name": "source_counts", "purpose": "Records per source hospital for the Sources tab",
                        "sql": sql_templates.source_counts(pid)})
    step(3, "sqlgen", "SQL generation model", t,
         f"Wrote {len(queries)} portal quer{'y' if len(queries) == 1 else 'ies'} for patient_id {pid}",
         llm=[_llm(gen["call"])], sql=[{"name": q["name"], "purpose": q["purpose"], "sql": q["sql"]} for q in queries])

    # ④ validation (grammar + patient_id session guard)
    t = time.perf_counter()
    checks = {q["name"]: s4_validate.validate(q["sql"], expected_patient_id=pid) for q in queries}
    failed = {n: c["errors"] for n, c in checks.items() if not c["ok"]}
    step(4, "validate", "Validation · grammar + session patient guard", t,
         "All queries passed" if not failed else f"{len(failed)} quer{'y' if len(failed) == 1 else 'ies'} rejected",
         checks={n: c["checks"] for n, c in checks.items()}, errors=failed)
    if failed:
        scratch("validation_errors", failed)
        raise PipelineError("Generated SQL failed validation: " + "; ".join(e for v in failed.values() for e in v), trace)

    # ⑤ PostgreSQL (single-DB portal reads)
    t = time.perf_counter()
    ex = s5_execute.run(queries)
    f = facts_mod.build(patient, pid, ex["results"], plan["codes"])
    # second round: percentiles for values computed from the raw data
    derived_vals = {k: v for k, v in (("BMI", f.derived.get("bmi")), ("NONHDL", f.derived.get("nonhdl"))) if v is not None}
    derived_sql = []
    if derived_vals:
        dq = s3_sqlgen.run_derived(derived_vals, patient)["queries"]
        if all(s4_validate.validate(q["sql"])["ok"] for q in dq):
            row = s5_execute.run(dq)["results"]["derived_percentiles"][0]
            for code in derived_vals:
                if row[code.lower()] is not None:
                    f.derived[f"{code.lower()}_pct"] = int(row[code.lower()])
            derived_sql = dq
    rows = {n: len(r) for n, r in ex["results"].items()}
    scratch("facts", f)
    store.cache_facts(pid, plan["intent"], f)
    step(5, "execute", "PostgreSQL (portal schema)", t,
         f"{sum(rows.values())} rows from {len(f.sources) or 1} source feed(s); "
         f"{sum(1 for c in f.obs if f.latest(c)['pct'] is not None)} percentiles computed"
         + (f"; not found: {', '.join(f.missing)}" if f.missing else ""),
         rows=rows, timings=ex["timings"], sql=[{"name": q["name"], "purpose": q["purpose"], "sql": q["sql"]} for q in derived_sql],
         source_counts=[dict(r) for r in ex["results"].get("source_counts", [])])

    # ⑤·5 reports RAG — supplemental free-text from the portal's report corpus.
    # Stub for now; a real retriever lives in app/reports_index.py (to be wired).
    t = time.perf_counter()
    try:
        from . import tools as tools_mod
        if hasattr(tools_mod, "search_reports"):
            snippets = tools_mod.search_reports(question, pid, k=5) if mode == "answer" else []
        else:
            snippets = []
    except Exception:  # noqa: BLE001  — RAG is advisory, never break the pipeline
        snippets = []
    f.reports = snippets
    step(5, "reports", "Report corpus (RAG)", t,
         f"{len(snippets)} snippet(s) retrieved" if snippets else "no RAG snippets (retriever not wired or no hits)",
         snippets=[{"report_id": s.get("report_id"), "source_hospital": s.get("source_hospital"),
                    "date": s.get("date"), "excerpt": (s.get("excerpt") or "")[:200]} for s in snippets])

    out = {"patient": patient, "patient_id": pid, "facts": f, "plan": plan,
           "source_counts": ex["results"].get("source_counts", []), "trace": trace}

    # ⑥ answer summary
    t = time.perf_counter()
    if mode == "answer":
        res = s6_summary.answer(question, plan["intent"], f, history=history)
        out["answer"] = res.output
        step(6, "summary", "Generate answer summary", t, f"Answer written from {len(f.obs)} measures, "
             f"{len(f.encounters)} encounters", llm=[_llm(res)])
    else:
        res = s6_summary.report(f)
        out["report"] = res.output
        step(6, "summary", "Generate answer summary", t,
             f"Diagnostic report: {len(res.output['conditions'])} possible conditions, "
             f"{sum(len(x[1]) for x in res.output['steps'])} next steps", llm=[_llm(res)])

    # ⑦ verification (checks the generated summary against the Facts)
    t = time.perf_counter()
    generated = out.get("answer") or out.get("report") or {}
    v = s7_verify.verify(f, generated)
    out["verification"] = v
    step(7, "verify", "Verification · facts + coverage + safety", t, v["summary"], verification=v)
    return out


def _finish_from_cached(f, patient, pid, plan, mode, question, history, trace, step):
    """Cache-hit short-circuit: reuse the stored Facts, still fetch reports
    (RAG is query-specific, not intent-specific) and run summary + verifier."""
    # ⑤·5 reports RAG — always re-run; the question may differ from last cache miss.
    t = time.perf_counter()
    try:
        from . import tools as tools_mod
        if hasattr(tools_mod, "search_reports"):
            snippets = tools_mod.search_reports(question, pid, k=5) if mode == "answer" else []
        else:
            snippets = []
    except Exception:  # noqa: BLE001  — RAG is advisory, never break the pipeline
        snippets = []
    f.reports = snippets
    step(5, "reports", "Report corpus (RAG)", t,
         f"{len(snippets)} snippet(s) retrieved" if snippets else "no RAG snippets (retriever not wired or no hits)",
         snippets=[{"report_id": s.get("report_id"), "source_hospital": s.get("source_hospital"),
                    "date": s.get("date"), "excerpt": (s.get("excerpt") or "")[:200]} for s in snippets])

    out = {"patient": patient, "patient_id": pid, "facts": f, "plan": plan,
           "source_counts": [], "trace": trace}

    # ⑥ answer summary
    t = time.perf_counter()
    if mode == "answer":
        res = s6_summary.answer(question, plan["intent"], f, history=history)
        out["answer"] = res.output
        step(6, "summary", "Generate answer summary", t,
             f"Answer written from {len(f.obs)} measures, {len(f.encounters)} encounters",
             llm=[_llm(res)])
    else:
        res = s6_summary.report(f)
        out["report"] = res.output
        step(6, "summary", "Generate answer summary", t,
             f"Diagnostic report: {len(res.output['conditions'])} possible conditions, "
             f"{sum(len(x[1]) for x in res.output['steps'])} next steps", llm=[_llm(res)])

    # ⑦ verification
    t = time.perf_counter()
    generated = out.get("answer") or out.get("report") or {}
    v = s7_verify.verify(f, generated)
    out["verification"] = v
    step(7, "verify", "Verification · facts + coverage + safety", t, v["summary"], verification=v)
    return out
