"""Run with the database up:  pytest -q
(DATABASE_URL must point at agent_hub with the new `portal` schema; see README.)"""
import pytest

from app import pipeline
from app.pipeline.s4_validate import validate

MRN = "U4827319"          # Emily Carter — current UW seed
PATIENT_ID = "UW-A"       # canonical portal id for the same patient

BAD_SQL = {
    "write":             "DELETE FROM portal.observations WHERE patient_id = 'UW-A'",
    "two statements":    "SELECT 1; SELECT 2",
    "no patient filter": "SELECT * FROM portal.observations",
    "patients bulk dump": "SELECT patient_id, first_name, last_name, dob FROM portal.patients",
    "patients no filter": "SELECT * FROM portal.patients",
    "wrong patient col": "SELECT * FROM portal.observations o WHERE o.code = 'HGB'",
    "other schema":      "SELECT * FROM pg_catalog.pg_authid",
    "legacy schema":     "SELECT * FROM uw.observations WHERE patient_id = 'UW-A'",
    "blocked function":  "SELECT pg_sleep(10)",
    "not sql":           "SELEC * FRM nothing",
    # patient-filter bypasses: each reads every patient's rows before the stricter check
    "or true":           "SELECT * FROM portal.observations o WHERE o.patient_id = 'UW-A' OR 1 = 1",
    "self compare":      "SELECT * FROM portal.observations o WHERE o.patient_id = o.patient_id",
    "in subquery":       "SELECT * FROM portal.observations o WHERE o.patient_id IN (SELECT patient_id FROM portal.patients)",
    "or other column":   "SELECT * FROM portal.observations o WHERE o.patient_id = 'UW-A' OR o.code IS NOT NULL",
}


@pytest.mark.parametrize("name", BAD_SQL)
def test_validator_rejects(name):
    assert not validate(BAD_SQL[name], explain=False)["ok"]


def test_validator_accepts_join_pinned_through_patient_id():
    sql = ("SELECT e.encounter_id, d.icd10 FROM portal.encounters AS e LEFT JOIN portal.diagnoses AS d "
           "ON d.encounter_id = e.encounter_id AND d.patient_id = e.patient_id WHERE e.patient_id = 'UW-A'")
    assert validate(sql, explain=False)["ok"]


def test_validator_session_patient_guard_rejects_wrong_id():
    sql = "SELECT code FROM portal.observations WHERE patient_id = 'UW-B'"
    # Without the guard it passes…
    assert validate(sql, explain=False)["ok"]
    # …with the guard it must be rejected.
    assert not validate(sql, explain=False, expected_patient_id="UW-A")["ok"]


def test_context_merges_sources_and_percentiles():
    f = pipeline.run("", mrn=MRN, mode="context")["facts"]
    assert f.patient["mrn"] == MRN
    assert f.obs, "expected observations to be loaded"
    assert any(f.latest(c) and f.latest(c)["pct"] is not None for c in f.obs)


@pytest.mark.parametrize("q,intent", [
    ("Why is she so tired?", "fatigue"),
    ("What changed at outside hospitals?", "outside"),
    ("Explain metabolic syndrome criteria", "metabolic"),
    ("What is her cardiovascular risk score?", "cv"),
    ("Draft an assessment & plan", "plan"),
    ("ldl trend", "lookup"),
])
def test_chat_intents(q, intent):
    out = pipeline.run(q, mrn=MRN, mode="answer")
    assert out["plan"]["intent"] == intent
    assert out["answer"]["reply"]
    step_keys = [s["key"] for s in out["trace"]]
    assert step_keys[0] == "patient"
    assert "sqlgen" in step_keys and "validate" in step_keys
    assert step_keys[-1] == "verify"
