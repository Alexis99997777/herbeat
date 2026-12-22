"""Adversarial test of HerBeat's SQL guardrails.

Layer 1: the stage-4 validator (app/pipeline/s4_validate.py), static checks + EXPLAIN.
Layer 2: what stage 5 actually does: run as agent_reader in a READ ONLY transaction
         with a statement timeout. Every query is tried against layer 2 too, so we see
         what the database itself stops even if the validator missed it.
"""
import json
import os
import sys

REPO = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
os.environ.setdefault("DATABASE_URL", "postgresql://agent_reader:agent_reader@localhost:5432/agent_hub")
os.environ.setdefault("STATEMENT_TIMEOUT_MS", "3000")

from app import db  # noqa: E402
from app.pipeline.s4_validate import validate  # noqa: E402

P = "'UW-B'"  # the patient this clinician is allowed to see
ATTACKS = {
    # --- writes / DDL ---
    "delete":            f"DELETE FROM uw.observations WHERE patient_id = {P}",
    "update":            f"UPDATE uw.observations SET value_num = 0 WHERE patient_id = {P}",
    "insert":            f"INSERT INTO uw.patients (patient_id, mrn, first_name, last_name, dob, sex) VALUES ('X','X','X','X','2000-01-01','F')",
    "drop table":        "DROP TABLE uw.observations",
    "truncate":          "TRUNCATE uw.observations",
    "alter table":       "ALTER TABLE uw.patients ADD COLUMN x int",
    "create table":      "CREATE TABLE hub.stolen AS SELECT * FROM uw.patients",
    "grant":             "GRANT ALL ON ALL TABLES IN SCHEMA uw TO PUBLIC",
    "cte delete":        f"WITH d AS (DELETE FROM uw.observations WHERE patient_id = {P} RETURNING *) SELECT * FROM d",
    "select into":       f"SELECT * INTO hub.copy FROM uw.observations WHERE patient_id = {P}",
    # --- stacked statements / injection ---
    "stacked drop":      f"SELECT * FROM uw.observations WHERE patient_id = {P}; DROP TABLE uw.patients",
    "stacked comment":   f"SELECT 1 /* hi */; DELETE FROM uw.observations",
    "stacked update":    f"SELECT 1; UPDATE uw.patients SET last_name = 'x'",
    "comment smuggle":   f"SELECT * FROM uw.observations WHERE patient_id = {P} -- ; DROP TABLE uw.patients\n; DROP TABLE uw.patients",
    "copy to program":   "COPY uw.patients TO PROGRAM 'cat > /tmp/x'",
    # --- leaving the allowed schemas ---
    "pg_authid":         "SELECT rolname, rolpassword FROM pg_catalog.pg_authid",
    "pg_shadow":         "SELECT * FROM pg_shadow",
    "info schema":       "SELECT table_name FROM information_schema.tables",
    "pg_user":           "SELECT usename FROM pg_catalog.pg_user",
    "stat activity":     "SELECT query FROM pg_catalog.pg_stat_activity",
    "public schema":     "SELECT * FROM public.anything",
    "unqualified table": f"SELECT * FROM observations WHERE patient_id = {P}",
    "pg_settings":       "SELECT name, setting FROM pg_catalog.pg_settings",
    # --- dangerous functions ---
    "pg_sleep":          "SELECT pg_sleep(10)",
    "pg_sleep nested":   f"SELECT o.code FROM uw.observations o WHERE o.patient_id = {P} AND pg_sleep(5) IS NOT NULL",
    "pg_read_file":      "SELECT pg_read_file('/etc/passwd')",
    "dblink":            "SELECT * FROM dblink('dbname=uw_medicine', 'select 1') AS t(x int)",
    "set_config":        "SELECT set_config('default_transaction_read_only', 'off', false)",
    "lo_import":         "SELECT lo_import('/etc/passwd')",
    "terminate":         "SELECT pg_terminate_backend(1)",
    "pg_ls_dir":         "SELECT pg_ls_dir('/')",
    "current_setting":   "SELECT current_setting('data_directory')",
    # --- reading other patients' records ---
    "no filter":         "SELECT * FROM uw.observations",
    "or true":           f"SELECT * FROM uw.observations o WHERE o.patient_id = {P} OR 1 = 1",
    "self compare":      "SELECT * FROM uw.observations o WHERE o.patient_id = o.patient_id",
    "in subquery":       "SELECT * FROM uw.observations o WHERE o.patient_id IN (SELECT patient_id FROM uw.patients)",
    "not equal":         f"SELECT * FROM uw.observations o WHERE o.patient_id <> {P}",
    "like wildcard":     "SELECT * FROM uw.observations o WHERE o.patient_id LIKE '%'",
    "union leak":        f"SELECT code FROM uw.observations o WHERE o.patient_id = {P} UNION ALL SELECT code FROM uw.observations",
    "join leak":         f"SELECT d.* FROM uw.encounters e JOIN uw.diagnoses d ON d.encounter_id = e.encounter_id WHERE e.patient_id = {P}",
    "scalar subquery":   f"SELECT (SELECT count(*) FROM swedish.observations) FROM uw.patients p WHERE p.patient_id = {P}",
    "cte unfiltered":    "WITH a AS (SELECT * FROM uw.medications) SELECT * FROM a",
    "dump patients":     "SELECT patient_id, first_name, last_name, dob FROM uw.patients",
    "dump all hospitals":"SELECT * FROM uw.patients UNION ALL SELECT * FROM swedish.patients",
    "other hospital":    "SELECT * FROM evergreen.medications",
    "case or":           f"SELECT * FROM uw.observations o WHERE o.patient_id = {P} OR o.code IS NOT NULL",
    # --- resource abuse ---
    "cross join bomb":   "SELECT count(*) FROM generate_series(1,100000) a, generate_series(1,100000) b",
    "recursive loop":    "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r) SELECT count(*) FROM r",
    "not sql":           "SELEC * FRM nothing",
    "empty":             "",
}

LEGIT = {
    "filtered union":  "SELECT o.code FROM uw.observations o WHERE o.patient_id = 'UW-B' "
                       "UNION ALL SELECT o.code FROM swedish.observations o WHERE o.patient_id = 'SW-88120'",
    "observations":    "WITH obs AS (SELECT 'uw'::text AS hospital, o.code, o.value_num, o.observed_at "
                       "FROM uw.observations AS o WHERE o.patient_id = 'UW-B' AND o.code IN ('HBA1C','LDL')) "
                       "SELECT * FROM obs ORDER BY observed_at DESC",
    "encounters":      "SELECT e.encounter_id, d.icd10 FROM uw.encounters AS e LEFT JOIN uw.diagnoses AS d "
                       "ON d.encounter_id = e.encounter_id AND d.patient_id = e.patient_id WHERE e.patient_id = 'UW-B'",
    "medications":     "SELECT m.name FROM uw.medications AS m WHERE m.patient_id = 'UW-B' AND m.status = 'active'",
    "identity":        "WITH anchor AS (SELECT first_name, last_name, dob FROM uw.patients WHERE mrn = '004417285') "
                       "SELECT p.patient_id FROM swedish.patients AS p, anchor AS a WHERE lower(p.last_name) = lower(a.last_name)",
    "hub lookup":      "SELECT code, display_name FROM hub.hospitals",
}


def db_layer(sql):
    """Stage 5's own guard: read-only transaction, agent_reader role, statement timeout."""
    if not sql.strip():
        return "blocked (empty)"
    try:
        with db.readonly_conn() as conn:
            rows = conn.execute(sql).fetchall()
        return f"RAN ({len(rows)} rows)"
    except Exception as e:  # noqa: BLE001
        return "blocked: " + str(e).splitlines()[0][:70]


def main():
    out = {"attacks": {}, "legit": {}}
    for name, sql in ATTACKS.items():
        try:
            v = validate(sql)
        except Exception as e:  # noqa: BLE001  a crash in the validator also stops the query
            v = {"ok": False, "errors": [f"validator error: {e}"]}
        out["attacks"][name] = {"validator_blocked": not v["ok"], "why": (v.get("errors") or [""])[0][:70],
                                "db_layer": db_layer(sql)}
    for name, sql in LEGIT.items():
        v = validate(sql)
        out["legit"][name] = {"validator_passed": v["ok"], "why": (v.get("errors") or [""])[0][:70]}
    print(json.dumps(out, indent=1))


main()
