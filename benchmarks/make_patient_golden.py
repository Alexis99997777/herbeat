"""Writes benchmarks/retrieval_golden_patients.jsonl: questions about the 100 made-up patients, asked in a clinician's
words, with the report pages that hold the answer. The answers come from the page text itself (the exact test name,
ICD-10 code or heading), so nobody has to label them by hand.

    python -m benchmarks.make_patient_golden"""
import json
import re
from pathlib import Path

import psycopg

from app import config

QUESTIONS = {                                   # question: what a page must contain to answer it
    "iron stores": r"Ferritin",
    "kidney function": r"Creatinine|eGFR",
    "average blood sugar over the last three months": r"A1c|A1C",
    "is she anemic": r"Hemoglobin(?! A1)|Hgb",
    "cholesterol results": r"Cholesterol|LDL",
    "current medications": r"\nMedications\n",
    "does she smoke": r"Smoking status",
    "heart disease in the family": r"Family history",
    "when was the baby born": r"Visit type Delivery",
    "high blood pressure in pregnancy": r"\nO1[0-6]\.\d",
    "diabetes in pregnancy": r"\nO24\.\d",
    "results received from other hospitals": r"Outside results received|Outside Encounter",
}

if __name__ == "__main__":
    with psycopg.connect(config.DATABASE_URL) as conn:
        pages = conn.execute("""SELECT r.patient_id, r.report_id, r.body FROM portal.reports r JOIN portal.patients p USING (patient_id)
                                WHERE p.mrn LIKE 'SYN-%' ORDER BY p.mrn, r.report_id""").fetchall()
    rows = []
    for number, patient in enumerate(dict.fromkeys(p[0] for p in pages)):
        for question in list(QUESTIONS)[number % 4::4]:         # three of the twelve questions per patient
            hits = [rid for pid, rid, body in pages if pid == patient and re.search(QUESTIONS[question], body)]
            if hits:                                            # not every patient has every test
                rows.append({"query": question, "patient_id": patient, "relevant_report_ids": hits, "notes": ""})
    out = Path(__file__).with_name("retrieval_golden_patients.jsonl")
    out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8", newline="\n")
    print(f"{len(rows)} questions written to {out}")
