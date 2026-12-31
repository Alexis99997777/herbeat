"""Fills the portal database after db/setup.sh has run:

1. portal.observations: one unit per test, and results that several hospitals passed on to each other kept once.
   What needs a person (hospitals that contradict each other, results without a usable unit) goes to portal.needs_review.
2. portal.reports: the text of every report PDF, one row per page, so an answer can name the file and the page.

    python -m app.load_data data/report_sheets app/static/reports
    python -m app.retrieval.ingest          # then cut the reports into chunks and compute the vectors

Each folder holds one folder per patient, named after the UW MRN. LOAD_DATABASE_URL must be the database owner."""
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from pypdf import PdfReader

from . import merge

OWNER = os.getenv("LOAD_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/agent_hub")
HOSPITALS = {"UW_Medicine": "uw", "Swedish": "swedish", "EvergreenHealth": "evergreen", "Virginia_Mason": "vmason"}
PAGE_TYPES = {"Visit Summary": "visit summary", "Outside Encounter": "outside visit", "Outside Results": "outside results",
              "Chart Summary": "chart summary"}
REPORT_DATE = re.compile(r"(?:Date of service|Collected on|Collected|Visit date|log, \S+ to)\s+"
                         r"(\d\d/\d\d/\d{4}|\d{4}-\d\d-\d\d|[A-Z][a-z]+ \d{1,2}, \d{4})")


# ------------------------------------------------------------ measurements ----
def clean_observations(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS portal.needs_review (
                      review_id bigserial PRIMARY KEY, patient_id text NOT NULL REFERENCES portal.patients,
                      kind text NOT NULL, code text NOT NULL, noted_on date, detail jsonb NOT NULL)""")
    conn.execute("GRANT SELECT ON portal.needs_review TO agent_reader")
    if conn.execute("SELECT 1 FROM portal.needs_review LIMIT 1").fetchone():
        print("measurements were cleaned before, left as they are")
        return
    names = {r["code"]: r["display_name"] for r in conn.execute("SELECT code, display_name FROM hub.hospitals")}
    removed = 0
    for patient in conn.execute("SELECT patient_id FROM portal.patients").fetchall():
        pid = patient["patient_id"]

        def rows(table):
            found = conn.execute(f"SELECT * FROM portal.{table} WHERE patient_id = %s", [pid]).fetchall()
            return [{**r, "hospital": r["source_hospital"], "source": names[r["source_hospital"]]} for r in found]

        raw = [{**r, "own": r["encounter_id"] is not None} for r in rows("observations")]
        readings, conflicts, unreadable, _ = merge.observations(raw)
        kept = {i for rs in readings.values() for r in rs for i in r["obs_ids"]}
        for r in raw:
            if r["obs_id"] not in kept:
                conn.execute("DELETE FROM portal.observations WHERE obs_id = %s", [r["obs_id"]])
                removed += 1
            elif r["code"] in merge.UNITS:
                unit = merge.UNITS[r["code"]][0]
                value, low, high = (None if v is None else merge._show(r["code"], merge.convert_free(r["code"], float(v), r["unit"]), r["unit"])
                                    for v in (r["value_num"], r["ref_low"], r["ref_high"]))
                conn.execute("UPDATE portal.observations SET value_num = %s, unit = %s, ref_low = %s, ref_high = %s WHERE obs_id = %s",
                             [value, unit, low, high, r["obs_id"]])

        diagnoses = rows("diagnoses")
        visits, _ = merge.encounters([{**e, "_d": e["encounter_date"], "type": e["encounter_type"],
                                       "dx": [d for d in diagnoses if d["encounter_id"] == e["encounter_id"]]} for e in rows("encounters")])
        conflicts += merge.problems(visits)[1]
        conflicts += merge.medications([{**m, "cls": m["drug_class"], "start": m["start_date"]} for m in rows("medications")])[1]
        conflicts += merge.smoking([{**s, "status": s["smoking_status"], "on": s["recorded_on"]} for s in rows("social_history")])[1]
        review = [(c["kind"], c["code"], c["date"], c["values"]) for c in conflicts]
        review += [("unreadable", u["code"], u["date"], [{"value": u["value"], "source": u["source"], "why": u["why"]}]) for u in unreadable]
        for kind, code, day, detail in review:
            conn.execute("INSERT INTO portal.needs_review (patient_id, kind, code, noted_on, detail) VALUES (%s, %s, %s, %s, %s)",
                         [pid, kind, code, day, json.dumps(detail)])
    print(f"measurements: {removed} copies or unusable rows removed")


# ----------------------------------------------------------------- reports ----
def find_date(text):
    m = REPORT_DATE.search(text)
    if not m:
        return None
    fmt = "%Y-%m-%d" if m[1][4] == "-" else "%m/%d/%Y" if m[1][2] == "/" else "%B %d, %Y"
    return datetime.strptime(m[1], fmt).date()


def read_pages(pdf: Path) -> list[str]:
    """The PDF's own text order keeps every table row together; a layout-preserving reader shifts values to the wrong test."""
    skip = ("SYNTHETIC TEST DATA for the HerBeat demo.",)       # the same warning on every page would only blur the search
    pages = []
    for page in PdfReader(pdf).pages:
        lines = [x.strip() for x in page.extract_text().splitlines()]
        pages.append("\n".join(x for x in lines if x and x != "SYNTHETIC" and not x.startswith(skip)))
    return pages


def load_reports(conn, folder: Path):
    patients = {r["mrn"]: r for r in conn.execute("""SELECT p.mrn, p.patient_id, max(e.encounter_date) AS last_visit
                                                      FROM portal.patients p LEFT JOIN portal.encounters e USING (patient_id) GROUP BY p.patient_id""")}
    count = 0
    for pdf in sorted(folder.glob("*/*.pdf")):
        patient = patients[pdf.parent.name]
        pages = read_pages(pdf)
        file_date = next((d for d in map(find_date, pages) if d), patient["last_visit"])
        hospital = HOSPITALS.get(pdf.stem.removeprefix(pdf.parent.name + "_"))
        for n, body in enumerate(pages, 1):
            if hospital:
                source = hospital
                kind = next((t for words, t in PAGE_TYPES.items() if words in body[:200]), "lab report")
            else:                                               # the four original patients: a visit record and copies of source reports
                source = "external" if re.search(r"(Hospital|Medical Center) \(fictional\)", body[:300]) else "uw"
                kind = "source report" if pdf.stem.endswith("Source_Reports") else "visit record"
            conn.execute("""INSERT INTO portal.reports (report_id, patient_id, source_hospital, report_type, report_date, title, body)
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (report_id) DO UPDATE SET body = excluded.body, report_date = excluded.report_date""",
                         [f"{pdf.stem}_p{n:02d}", patient["patient_id"], source, kind, find_date(body) or file_date,
                          f"{kind.capitalize()}, page {n} of {len(pages)}", body])
            count += 1
    print(f"reports: {count} pages from {folder}")


if __name__ == "__main__":
    with psycopg.connect(OWNER, row_factory=dict_row) as connection:
        clean_observations(connection)
        for name in sys.argv[1:]:
            load_reports(connection, Path(name))
