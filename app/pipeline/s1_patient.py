"""Stage 1 — patient information.

Starts from the local MRN, then finds the same person in every hospital.
Candidates share the surname and either the DOB or the first name; only an
exact match on first name + last name + DOB + sex is linked (deterministic
matching, the usual first rule of a master patient index)."""
from datetime import date

from .. import clinical, config, db, sql_templates
from . import s4_validate


def hospitals() -> list[dict]:
    return db.query("SELECT code, display_name, feed_type, is_local FROM hub.hospitals ORDER BY is_local DESC, code")


def run(mrn: str, today: date | None = None) -> dict:
    hosp = [h["code"] for h in hospitals()]
    sql = sql_templates.identity(hosp, config.LOCAL_HOSPITAL, mrn)
    check = s4_validate.validate(sql, explain=False)
    if not check["ok"]:
        raise RuntimeError("identity SQL failed validation: " + "; ".join(check["errors"]))
    rows = db.query(sql)
    anchor = next((r for r in rows if r["hospital"] == config.LOCAL_HOSPITAL and r["mrn"] == mrn), None)
    if not anchor:
        raise LookupError(f"No patient with MRN {mrn} at {config.LOCAL_HOSPITAL}")

    links, candidates = {}, []
    for r in rows:
        reasons = [label for label, same in [
            ("first name", r["first_name"].lower() == anchor["first_name"].lower()),
            ("last name", r["last_name"].lower() == anchor["last_name"].lower()),
            ("date of birth", r["dob"] == anchor["dob"]),
            ("sex", r["sex"] == anchor["sex"]),
        ] if not same]
        linked = not reasons and r["hospital"] not in links
        if linked:
            links[r["hospital"]] = r["patient_id"]
        candidates.append({"hospital": r["hospital"], "patient_id": r["patient_id"], "mrn": r["mrn"],
                           "name": f"{r['first_name']} {r['last_name']}", "dob": r["dob"].isoformat(),
                           "linked": linked, "reason": "exact match" if linked else "differs: " + ", ".join(reasons)})

    today = today or date.today()
    age = clinical.age_on(anchor["dob"], today)
    patient = {"name": f"{anchor['first_name']} {anchor['last_name']}", "sex": anchor["sex"], "age": age,
               "dob": anchor["dob"].isoformat(), "mrn": mrn,
               "age_band": f"{age // 10 * 10}-{age // 10 * 10 + 9}"}
    return {"patient": patient, "links": links, "candidates": candidates, "sql": sql}
