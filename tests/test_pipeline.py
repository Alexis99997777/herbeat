"""Run with the database up:  pytest -q
(DATABASE_URL must point at agent_hub; see README)."""
import pytest

from app import pipeline
from app.pipeline.s4_validate import validate

MRN = "004417285"

BAD_SQL = {
    "write":             "DELETE FROM uw.observations WHERE patient_id = 'UW-1001'",
    "two statements":    "SELECT 1; SELECT 2",
    "no patient filter": "SELECT * FROM uw.observations",
    "wrong patient col": "SELECT * FROM swedish.observations o WHERE o.code = 'HGB'",
    "other schema":      "SELECT * FROM pg_catalog.pg_authid",
    "blocked function":  "SELECT pg_sleep(10)",
    "not sql":           "SELEC * FRM nothing",
    # patient-filter bypasses: each read every patient's rows before the stricter check
    "or true":           "SELECT * FROM uw.observations o WHERE o.patient_id = 'UW-B' OR 1 = 1",
    "self compare":      "SELECT * FROM uw.observations o WHERE o.patient_id = o.patient_id",
    "in subquery":       "SELECT * FROM uw.observations o WHERE o.patient_id IN (SELECT patient_id FROM uw.patients)",
    "or other column":   "SELECT * FROM uw.observations o WHERE o.patient_id = 'UW-B' OR o.code IS NOT NULL",
}


@pytest.mark.parametrize("name", BAD_SQL)
def test_validator_rejects(name):
    assert not validate(BAD_SQL[name], explain=False)["ok"]


def test_validator_accepts_join_pinned_through_patient_id():
    sql = ("SELECT e.encounter_id, d.icd10 FROM uw.encounters AS e LEFT JOIN uw.diagnoses AS d "
           "ON d.encounter_id = e.encounter_id AND d.patient_id = e.patient_id WHERE e.patient_id = 'UW-B'")
    assert validate(sql, explain=False)["ok"]


def test_validator_accepts_filtered_union():
    sql = ("SELECT o.code FROM uw.observations o WHERE o.patient_id = 'UW-1001' "
           "UNION ALL SELECT o.code FROM swedish.observations o WHERE o.patient_id = 'SW-88120'")
    assert validate(sql)["ok"]


def test_identity_links_four_and_rejects_lookalikes():
    out = pipeline.run("", MRN, "context")
    assert out["links"] == {"uw": "UW-1001", "swedish": "SW-88120", "evergreen": "EV-5521", "vmason": "VM-30007"}
    rejected = {c["patient_id"] for c in out["trace"][0]["candidates"] if not c["linked"]}
    assert rejected == {"UW-1002", "SW-88121"}


def test_context_merges_sources_and_percentiles():
    f = pipeline.run("", MRN, "context")["facts"]
    assert f.latest("HGB")["source"] == "Swedish" and f.latest("HGB")["value"] == 10.4
    assert f.latest("LDL")["source"] == "Virginia Mason"
    assert f.latest("A1C")["pct"] is not None
    assert "TSH" in f.missing
    assert f.derived["prevent_cvd10"] == 0.7 and f.derived["prevent_cvd30"] == 4.8


@pytest.mark.parametrize("q,intent", [
    ("Why is she so tired?", "fatigue"),
    ("What changed at outside hospitals?", "outside"),
    ("Explain metabolic syndrome criteria", "metabolic"),
    ("What is her cardiovascular risk score?", "cv"),
    ("Draft an assessment & plan", "plan"),
    ("ldl trend", "lookup"),
])
def test_chat_intents(q, intent):
    out = pipeline.run(q, MRN, "answer")
    assert out["plan"]["intent"] == intent
    assert out["answer"]["reply"]
    assert [s["step"] for s in out["trace"]] == [1, 2, 3, 4, 5, 6]
