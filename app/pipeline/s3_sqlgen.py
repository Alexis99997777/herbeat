"""Stage 3 — SQL generation model.

The model receives the filtered schema plan and the linked patient ids and
writes one cross-hospital query per data need (UNION ALL over identical
hospital schemas, joined through the hub's postgres_fdw foreign tables)."""
import json

from ..llm import PROMPTS, llm


def run(plan: dict, links: dict, patient: dict) -> dict:
    prompt = PROMPTS["write_sql"].format(plan=json.dumps(plan), links=json.dumps(links))
    res = llm.call("write_sql", prompt, plan=plan, links=links, sex=patient["sex"], age_band=patient["age_band"])
    return {"call": res, "queries": res.output["queries"]}


def run_derived(values: dict, patient: dict) -> dict:
    prompt = PROMPTS["write_sql"].format(plan=json.dumps({"derived": values}), links="{}")
    res = llm.call("write_derived_sql", prompt, values=values, sex=patient["sex"], age_band=patient["age_band"])
    return {"call": res, "queries": res.output["queries"]}
