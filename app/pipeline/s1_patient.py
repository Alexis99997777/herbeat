"""Stage 1 — patient information.

The portal session hands in a `patient_id` already resolved against the
canonical UW Medicine patient index (identity linking across the four
hospital feeds happens once at ingestion, not at query time — see
`db/sql/central.sql`). All this stage does is load the demographic row the
rest of the pipeline needs (age / sex / age-band for percentile math).

The chat endpoint still accepts the legacy `mrn` for dev convenience, so
`run()` can be called with either `patient_id=` (preferred) or `mrn=`
(fallback)."""
from datetime import date

from .. import clinical, db


def _row(where: str, value: str) -> dict:
    rows = db.query(
        f"SELECT patient_id, mrn, first_name, last_name, dob, sex FROM portal.patients WHERE {where} = %s",
        (value,),
    )
    if not rows:
        raise LookupError(f"No patient with {where}={value!r} in portal")
    return rows[0]


def run(patient_id: str | None = None, mrn: str | None = None, today: date | None = None) -> dict:
    """Load the patient row. Supply `patient_id` (portal session) or `mrn`
    (dev fallback); at least one is required."""
    if patient_id:
        r = _row("patient_id", patient_id)
    elif mrn:
        r = _row("mrn", mrn)
    else:
        raise ValueError("s1_patient.run requires patient_id or mrn")

    today = today or date.today()
    age = clinical.age_on(r["dob"], today)
    patient = {
        "name": f"{r['first_name']} {r['last_name']}",
        "sex": r["sex"],
        "age": age,
        "dob": r["dob"].isoformat(),
        "mrn": r["mrn"],
        "patient_id": r["patient_id"],
        "age_band": f"{age // 10 * 10}-{age // 10 * 10 + 9}",
    }
    return {"patient": patient, "patient_id": r["patient_id"]}
