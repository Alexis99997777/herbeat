"""Deterministic clinical calculations used by the summary stage.
Same formulas as the frontend, so the numbers match."""
import math
from datetime import date


def bmi(wt_kg, ht_cm):
    return wt_kg / (ht_cm / 100) ** 2


def bp_category(sbp, dbp):
    """2025 AHA/ACC adult BP categories."""
    if sbp >= 140 or dbp >= 90:
        return "Stage 2 hypertension"
    if sbp >= 130 or dbp >= 80:
        return "Stage 1 hypertension"
    if sbp >= 120:
        return "Elevated"
    return "Normal"


def egfr_ckd_epi_2021(scr, age, female):
    k, a = (0.7, -0.241) if female else (0.9, -0.302)
    q = scr / k
    return 142 * min(q, 1) ** a * max(q, 1) ** -1.2 * 0.9938 ** age * (1.012 if female else 1)


def tsat(iron, tibc):
    return iron / tibc * 100


def metabolic_syndrome(v, female=True):
    """Harmonized criteria; returns list of (criterion, met)."""
    return [
        ("Waist > 88 cm" if female else "Waist > 102 cm", v.get("WAIST") is not None and v["WAIST"] > (88 if female else 102)),
        ("Triglycerides ≥ 150 mg/dL", v.get("TG") is not None and v["TG"] >= 150),
        ("HDL < 50 mg/dL" if female else "HDL < 40 mg/dL", v.get("HDL") is not None and v["HDL"] < (50 if female else 40)),
        ("BP ≥ 130/85 mmHg", v.get("SBP") is not None and (v["SBP"] >= 130 or v.get("DBP", 0) >= 85)),
        ("Fasting glucose ≥ 100 mg/dL", v.get("FPG") is not None and v["FPG"] >= 100),
    ]


# AHA PREVENT base model (Khan et al., Circulation 2024). Coefficient order:
# age, nonHDL, HDL, SBP<110, SBP>=110, DM, smoking, eGFR<60, eGFR>=60, BP meds, statin,
# BPmeds*SBP>=110, statin*nonHDL, age*nonHDL, age*HDL, age*SBP>=110, age*DM,
# age*smoking, age*eGFR<60, constant, [age² for 30-yr models]
PREVENT = {
    "F": {
        "cvd10": [0.793933, 0.030524, -0.160686, -0.2394, 0.360078, 0.86676, 0.536074, 0.604592, 0.043377, 0.315167, -0.147765, -0.066361, 0.119788, -0.081972, 0.030677, -0.094635, -0.27057, -0.078715, -0.163781, -3.307728],
        "cvd30": [0.550308, 0.040979, -0.166331, -0.162865, 0.32995, 0.679389, 0.319611, 0.18571, 0.055353, 0.2894, -0.075688, -0.056367, 0.107102, -0.075144, 0.030179, -0.099878, -0.320617, -0.160786, -0.145079, -1.318827, -0.092837],
    },
    "M": {
        "cvd10": [0.768853, 0.073617, -0.095443, -0.434735, 0.336266, 0.769286, 0.438687, 0.537898, 0.016483, 0.288879, -0.133735, -0.047592, 0.150273, -0.051787, 0.019117, -0.104948, -0.225195, -0.089507, -0.15437, -3.031168],
        "cvd30": [0.462731, 0.083609, -0.102982, -0.214035, 0.290432, 0.533128, 0.214191, 0.115556, 0.060378, 0.232714, -0.027211, -0.038449, 0.134192, -0.051176, 0.016587, -0.110144, -0.258594, -0.156641, -0.116678, -1.148204, -0.098428],
    },
}


def prevent_risk(model, sex, age, tc, hdl, sbp, dm, smoking, egfr, bp_tx=0, statin=0):
    """Returns % risk. Valid for ages 30-79 without known CVD."""
    MG = 0.02586
    a = (age - 55) / 10
    nh = (tc - hdl) * MG - 3.5
    h = (hdl * MG - 1.3) / 0.3
    s1 = (min(sbp, 110) - 110) / 20
    s2 = (max(sbp, 110) - 130) / 20
    e1 = (min(egfr, 60) - 60) / -15
    e2 = (max(egfr, 60) - 90) / -15
    x = [a, nh, h, s1, s2, dm, smoking, e1, e2, bp_tx, statin, bp_tx * s2, statin * nh,
         a * nh, a * h, a * s2, a * dm, a * smoking, a * e1, 1, a * a]
    logit = sum(b * xi for b, xi in zip(PREVENT[sex][model], x))
    return 100 / (1 + math.exp(-logit))


def age_on(dob: date, today: date) -> int:
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
