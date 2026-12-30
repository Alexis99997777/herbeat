"""Stage 3 — SQL generation model.

The model receives the filtered schema plan and the portal patient_id, and
writes one query per data need against the single `portal` schema. Each query
must filter by patient_id; `source_hospital` is a column on every clinical
table, not a schema qualifier."""
import json

from ..llm import PROMPTS, llm


def run(plan: dict, patient_id: str, patient: dict) -> dict:
    prompt = PROMPTS["write_sql"].format(plan=json.dumps(plan), patient_id=patient_id)
    res = llm.call("write_sql", prompt, plan=plan, patient_id=patient_id,
                   sex=patient["sex"], age_band=patient["age_band"])
    return {"call": res, "queries": res.output["queries"]}


def run_derived(values: dict, patient: dict) -> dict:
    prompt = PROMPTS["write_sql"].format(plan=json.dumps({"derived": values}), patient_id="")
    res = llm.call("write_derived_sql", prompt, values=values,
                   sex=patient["sex"], age_band=patient["age_band"])
    return {"call": res, "queries": res.output["queries"]}
