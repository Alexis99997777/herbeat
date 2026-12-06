"""The six-stage pipeline:

  ① patient information → ② filter schema (+ schema vector DB) → ③ SQL generation
  → ④ validation (grammar) → ⑤ PostgreSQL (answer + percentiles) → ⑥ answer summary

`run()` returns the merged Facts, the model output and a trace of every stage
(the trace is what the frontend shows under "How I got this")."""
import time

from .. import facts as facts_mod
from . import s1_patient, s2_schema, s3_sqlgen, s4_validate, s5_execute, s6_summary, s7_verify


class PipelineError(Exception):
    def __init__(self, message, trace):
        super().__init__(message)
        self.trace = trace


def _llm(call):
    return {"model": call.model, "task": call.task, "ms": call.ms, "input_tokens": call.input_tokens,
            "output_tokens": call.output_tokens, "prompt": call.prompt}


def run(question: str, mrn: str, mode: str = "answer") -> dict:
    """mode: 'answer' (chat reply), 'report' (diagnostic report), 'context' (data only)."""
    trace = []

    def step(n, key, title, t0, summary, **detail):
        trace.append({"step": n, "key": key, "title": title, "ms": int((time.perf_counter() - t0) * 1000),
                      "summary": summary, **detail})

    # ① patient information
    t = time.perf_counter()
    p = s1_patient.run(mrn)
    patient, links = p["patient"], p["links"]
    step(1, "patient", "Patient information", t,
         f"{patient['name']}, {patient['sex']}, {patient['age']} y — linked {len(links)} of "
         f"{len({c['hospital'] for c in p['candidates']})} hospitals; "
         f"{sum(not c['linked'] for c in p['candidates'])} look-alike record(s) rejected",
         candidates=p["candidates"], sql=[{"name": "identity", "sql": p["sql"]}])

    # ② filter schema model + schema vector database
    t = time.perf_counter()
    s2 = s2_schema.run("__context__" if mode == "context" else question)
    plan = s2["plan"]
    step(2, "schema", "Filter schema · schema vector database", t,
         f"Intent “{plan['intent']}” → {len(plan['tables'])} table(s), {len(plan['codes'])} measure(s) "
         f"chosen from {s2['index_size']} indexed schema items",
         llm=[_llm(s2["route"]), _llm(s2["filter"])],
         retrieval_query=s2["route"].output["retrieval_query"][:300],
         table_hits=[{"item": f"{h['ref']['hospital']}.{h['ref']['table']}", "score": h["score"]} for h in s2["table_hits"][:6]],
         measure_hits=[{"item": h["ref"]["code"], "score": h["score"]} for h in s2["measure_hits"][:6]],
         selected={"tables": plan["tables"], "codes": plan["codes"]}, reason=plan["reason"])

    # ③ SQL generation
    t = time.perf_counter()
    gen = s3_sqlgen.run(plan, links, patient)
    queries = gen["queries"]
    if mode == "context":
        from .. import sql_templates
        queries.append({"name": "source_counts", "purpose": "Records per hospital for the Sources tab",
                        "sql": sql_templates.source_counts(links)})
    step(3, "sqlgen", "SQL generation model", t,
         f"Wrote {len(queries)} cross-hospital quer{'y' if len(queries) == 1 else 'ies'} over {len(links)} linked hospitals",
         llm=[_llm(gen["call"])], sql=[{"name": q["name"], "purpose": q["purpose"], "sql": q["sql"]} for q in queries])

    # ④ validation
    t = time.perf_counter()
    checks = {q["name"]: s4_validate.validate(q["sql"]) for q in queries}
    failed = {n: c["errors"] for n, c in checks.items() if not c["ok"]}
    step(4, "validate", "Validation · grammar", t,
         "All queries passed" if not failed else f"{len(failed)} quer{'y' if len(failed) == 1 else 'ies'} rejected",
         checks={n: c["checks"] for n, c in checks.items()}, errors=failed)
    if failed:
        raise PipelineError("Generated SQL failed validation: " + "; ".join(e for v in failed.values() for e in v), trace)

    # ⑤ PostgreSQL
    t = time.perf_counter()
    ex = s5_execute.run(queries)
    f = facts_mod.build(patient, links, ex["results"], plan["codes"])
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
    step(5, "execute", "PostgreSQL (postgres_fdw → 4 hospitals)", t,
         f"{sum(rows.values())} rows from {len([h for h in links])} hospitals; "
         f"{sum(1 for c in f.obs if f.latest(c)['pct'] is not None)} percentiles computed"
         + (f"; not found anywhere: {', '.join(f.missing)}" if f.missing else ""),
         rows=rows, timings=ex["timings"], sql=[{"name": q["name"], "purpose": q["purpose"], "sql": q["sql"]} for q in derived_sql],
         source_counts=[dict(r) for r in ex["results"].get("source_counts", [])])

    out = {"patient": patient, "links": links, "facts": f, "plan": plan,
           "source_counts": ex["results"].get("source_counts", []), "trace": trace}

    # ⑥ answer summary
    t = time.perf_counter()
    if mode == "answer":
        res = s6_summary.answer(question, plan["intent"], f)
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
