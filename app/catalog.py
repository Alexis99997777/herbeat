"""Shared vocabulary: measure codes, display names, and the text the schema
vector index embeds. key = the short key the frontend uses (A.raw[...].k)."""

MEASURES = {
    # code:      (key,     display name,            group,    synonyms for retrieval)
    "HEIGHT":   ("ht",    "Height",                 "Vitals", "height stature tall cm body size"),
    "WEIGHT":   ("wt",    "Weight",                 "Vitals", "weight body mass kg obesity overweight"),
    "WAIST":    ("waist", "Waist circumference",    "Vitals", "waist abdominal obesity central adiposity metabolic syndrome"),
    "SBP":      ("sbp",   "Systolic BP",            "Vitals", "systolic blood pressure hypertension bp"),
    "DBP":      ("dbp",   "Diastolic BP",           "Vitals", "diastolic blood pressure hypertension bp"),
    "HR":       ("hr",    "Heart rate",             "Vitals", "heart rate pulse tachycardia palpitations"),
    "RR":       ("rr",    "Respiratory rate",       "Vitals", "respiratory rate breathing"),
    "TEMP":     ("temp",  "Temperature",            "Vitals", "temperature fever"),
    "SPO2":     ("spo2",  "SpO₂",                   "Vitals", "oxygen saturation spo2 pulse oximetry"),
    "TCHOL":    ("tc",    "Total cholesterol",      "Labs",   "total cholesterol lipid panel lipids"),
    "HDL":      ("hdl",   "HDL cholesterol",        "Labs",   "hdl good cholesterol lipid panel lipids"),
    "LDL":      ("ldl",   "LDL cholesterol",        "Labs",   "ldl bad cholesterol lipid panel lipids statin"),
    "TG":       ("tg",    "Triglycerides",          "Labs",   "triglycerides tg lipid panel lipids"),
    "FPG":      ("fpg",   "Fasting glucose",        "Labs",   "fasting glucose blood sugar diabetes"),
    "A1C":      ("a1c",   "HbA1c",                  "Labs",   "hba1c a1c glycated hemoglobin diabetes prediabetes sugar"),
    "CREAT":    ("scr",   "Creatinine",             "Labs",   "creatinine kidney renal egfr"),
    "HGB":      ("hgb",   "Hemoglobin",             "Labs",   "hemoglobin hgb anemia blood count fatigue"),
    "MCV":      ("mcv",   "MCV",                    "Labs",   "mcv mean corpuscular volume microcytic anemia"),
    "FERRITIN": ("fer",   "Ferritin",               "Labs",   "ferritin iron stores iron deficiency anemia"),
    "IRON":     ("fe",    "Serum iron",             "Labs",   "serum iron iron deficiency"),
    "TIBC":     ("tibc",  "TIBC",                   "Labs",   "tibc total iron binding capacity transferrin iron deficiency"),
    "UACR":     ("uacr",  "Urine albumin/creatinine", "Labs", "uacr urine albumin creatinine ratio albuminuria kidney"),
    "VITD":     ("vitd",  "25-OH vitamin D",        "Labs",   "vitamin d 25 hydroxyvitamin d insufficiency deficiency"),
    "TSH":      ("tsh",   "TSH",                    "Labs",   "tsh thyroid stimulating hormone hypothyroidism fatigue"),
    # requested by some intents but not shown as a tile; may be absent everywhere
    "TROP":     (None,    "Troponin",               None,     "troponin chest pain myocardial injury"),
}

DISPLAY_ORDER = [c for c, m in MEASURES.items() if m[2]]

TABLE_DOCS = {
    "patients":       "patient demographics name date of birth sex mrn identity",
    "encounters":     "encounters visits office visit emergency department ed admission provider department reason",
    "observations":   "observations vitals lab results measurements values units reference range",
    "diagnoses":      "diagnoses problems icd10 conditions problem list",
    "medications":    "medications drugs prescriptions antihypertensive statin metformin iron",
    "social_history": "social history smoking tobacco family history",
}
