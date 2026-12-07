"""Clinician-written Diagnostic Report content, keyed by MRN.

Kept separate from patient_stories.py so it survives when that file is replaced.
When a patient has an entry here, the Diagnostic Report tab renders these sections
and the follow-up chips use these questions. Follow-up answers quote the matching
passage of the report itself.
"""

_A_BP = ("BP: start enalapril 5 mg and check potassium and creatinine in 1–2 weeks. If home BP stays at or above "
         "130/80, increase every 2–4 weeks: first enalapril to 10–20 mg, then nifedipine to 60 mg. "
         "Both drugs are safe during breastfeeding.")
_A_UACR = ("Albuminuria: repeat the UACR at 3 months. It should fall on the ACE inhibitor; if it is still at or "
           "above 30 mg/g, refer to nephrology.")
_A_PREG = ("Before another pregnancy: a preconception visit is essential. Stop the ACE inhibitor before conception, "
           "start aspirin at 12–16 weeks, and space pregnancies at least 18 months apart. Her recurrence risk is high.")
_M_SEC = ("Secondary hypertension: a young woman with persistent hypertension and albuminuria should have an "
          "aldosterone/renin ratio. An ACE inhibitor can cause a false negative, but a positive result still counts.")

REPORTS = {
    # Emily J. Carter — 13 weeks postpartum after preeclampsia
    "U4827319": {
        "report": {
            "bottom_line": "She has a hypertensive phenotype with early target-organ involvement: BP above goal, "
                           "albuminuria, and concentric LV remodeling. Getting BP below 130/80 in the next 3–6 months "
                           "is the biggest lever on her long-term course.",
            "risk_label": "High (lifetime)",
            "risk_level": "high",
            "risk_points": [
                "Preterm severe preeclampsia with hypertension persisting beyond 12 weeks is top-tier "
                "adverse-pregnancy-outcome risk: about 2× long-term cardiovascular disease and about 4× heart failure.",
                "10-year risk calculators underestimate her risk, because she is young and the calculators ignore "
                "pregnancy history.",
            ],
            "differentials": [
                ("Chronic hypertension (persisting from pregnancy)", "now", 90, "high",
                 "BP did not settle by 12 weeks postpartum. Persistent BP ≥130/80 beyond 12 weeks defines chronic HTN."),
                ("Hypertensive target-organ damage", "now", 80, "high",
                 "Albuminuria (UACR ≥30 mg/g) and concentric LV remodeling are already present on echo."),
                ("Obstructive sleep apnea", "now", 55, "mod",
                 "Morning headaches + BMI 30 + resistant HTN raise pretest probability — screen before attributing to infant care."),
                ("Primary aldosteronism (secondary HTN)", "now", 20, "low",
                 "Young woman with persistent HTN and albuminuria. Aldosterone-to-renin ratio recommended; ACEi can cause false negatives."),
                ("Lifetime heart failure", "future", 75, "high",
                 "Severe preeclampsia confers ~4× lifetime HF risk; the concentric LV remodeling is an early marker."),
                ("Recurrent preeclampsia (next pregnancy)", "future", 25, "mod",
                 "Prior preterm severe preeclampsia → 20–30% recurrence. Preconception visit + aspirin at 12–16 wk needed."),
            ],
            "missed": [
                ["Secondary hypertension", "a young woman with persistent hypertension and albuminuria should have an "
                 "aldosterone/renin ratio. An ACE inhibitor can cause a false negative, but a positive result still counts."],
                ["Sleep apnea", "she has morning headaches, a BMI of 30 and hypertension, so screen for OSA rather "
                 "than blaming it all on infant care."],
                ["Handoff", "keep \"history of preeclampsia\" permanently on the problem list and pass it to the PCP. "
                 "This history is the most often lost in handoffs."],
            ],
            "actions": [
                ["BP", "start enalapril 5 mg and check potassium and creatinine in 1–2 weeks. If home BP stays at or "
                 "above 130/80, increase every 2–4 weeks: first enalapril to 10–20 mg, then nifedipine to 60 mg. "
                 "Both drugs are safe during breastfeeding."],
                ["Albuminuria", "repeat the UACR at 3 months. It should fall on the ACE inhibitor; if it is still at "
                 "or above 30 mg/g, refer to nephrology."],
                ["Lipids", "no statin while breastfeeding. Recheck after weaning or at 6–12 months, tracking non-HDL "
                 "cholesterol (currently 166)."],
                ["Echo", "repeat at 12 months. Remodeling should partly reverse with BP control; if it does not, "
                 "follow her more closely."],
                ["Before another pregnancy", "a preconception visit is essential. Stop the ACE inhibitor before "
                 "conception, start aspirin at 12–16 weeks, and space pregnancies at least 18 months apart. "
                 "Her recurrence risk is high."],
            ],
            "what_to_tell": "Your blood pressure didn't settle after delivery, but if we control it now, most of the "
                            "early heart and kidney changes can reverse. Keep checking at home and keep breastfeeding. "
                            "Both medicines are safe for your baby.",
            "red_flags": "BP at or above 160/110, severe headache, vision changes, chest pain, shortness of breath, "
                         "or breathlessness when lying flat.",
        },
        # (question, answer quoted from the report above, measure codes to cite)
        "followups": [
            ("Is it safe to raise her enalapril while she is breastfeeding?", _A_BP, ["SBP", "DBP"]),
            ("When should I recheck her UACR and potassium?",
             _A_UACR + "\n\nPotassium and creatinine: check 1–2 weeks after starting enalapril.", ["UACR", "CREAT"]),
            ("Should I order an aldosterone-to-renin ratio now?", _M_SEC, ["SBP", "UACR"]),
            ("What does she need before her next pregnancy?", _A_PREG, ["SBP"]),
        ],
    },
}

# ---- Ana L. Morales — 1 yr postpartum after insulin-treated GDM + gestational hypertension ----
_B_GLP1 = ("Weight-loss medication: a BMI of 32.6 with several comorbidities already qualifies her for a GLP-1 receptor "
           "agonist or tirzepatide. She isn't breastfeeding and has reliable contraception, so discuss it now rather "
           "than waiting for lifestyle changes to fail.")
_B_APOB = "ApoB: when triglycerides are high, LDL underestimates the atherogenic particle burden, so add an ApoB test."
_B_CHILD = ("Her child: the baby was large for gestational age and exposed to high blood sugar in the womb. Flag this "
            "to the pediatrician and approach lifestyle changes as a family.")
_B_LOSS = ("Loss to follow-up: she skipped the Diabetes Prevention Program last time after returning to work, so offer "
           "a virtual program this time.")
_B_GLU = ("Glucose: metformin ER titrated from 500 to 1,000 mg plus a virtual DPP, aiming for 7–10% weight loss. In "
          "women with prior GDM, each one roughly halves diabetes risk. Recheck HbA1c at 6 months.")
_B_BP = ("BP: try lifestyle changes for 3 months first. If home BP is still at or above 130/80, start an ACE inhibitor "
         "or ARB, which suits her metabolic profile, and she has no plans for another pregnancy.")
_B_LIP = ("Lipids: recheck at 3–6 months together with ApoB. Premature family coronary disease, metabolic syndrome and "
          "pregnancy complications are all risk enhancers; if LDL or ApoB stays high, lean toward starting a statin.")
_B_SLEEP = ("Sleep: order a home sleep apnea test (her STOP-BANG score is 3). Sleep apnea worsens both blood pressure "
            "and blood sugar.")
_B_LIVER = "Fatty liver: FIB-4 shows low risk; reassess every 1–2 years. Weight loss also improves the liver."

# ---- Grace Y. Lin — 12 wk postpartum, prior diet-controlled GDM, exclusively breastfeeding ----
_C_A1C = ("HbA1c 5.8% is unreliable here. Iron deficiency falsely raises HbA1c, and early postpartum red-cell turnover "
          "also distorts it. Base the diagnosis on the OGTT and recheck HbA1c after iron repletion.")
_C_BPM = ("BP 124/78 is labeled \"normal,\" but by ACC/AHA it counts as \"elevated.\" It has also risen since the "
          "6-week visit, and with her GDM history she should start home BP monitoring.")
_C_LIPM = ("There is no lipid panel. Women with prior GDM need a lipid baseline; check it at 6–12 months postpartum or "
           "after weaning.")
_C_EPDS = ("Her EPDS is 9, one point below the positive cutoff. Anemia, a rising TSH and fragmented sleep all worsen "
           "fatigue and low mood; rescreen in 6–8 weeks.")
_C_GLU = ("Glucose: refer her to a Diabetes Prevention Program (virtual is fine), with a first goal of returning to "
          "pre-pregnancy weight. Consider metformin, which is safe during breastfeeding. In women with prior GDM, "
          "lifestyle change and metformin each cut diabetes risk by about half. Encourage her to keep breastfeeding, "
          "since longer lactation lowers diabetes risk.")
_C_THY = ("Thyroid: order TPO antibodies and repeat TSH and FT4 in 4–6 weeks. The hypothyroid phase of postpartum "
          "thyroiditis usually appears 3–12 months after delivery, most often around 6 months. If she has symptoms, "
          "TSH ≥10, or is planning pregnancy, start levothyroxine, which is safe during breastfeeding. If TPO "
          "antibodies are positive, check TSH once a year.")
_C_IRON = ("Iron: elemental iron 40–65 mg every other day, which is absorbed better than daily dosing; take it apart "
           "from calcium, tea and coffee. Hemoglobin should rise by at least 1 g/dL in 4–8 weeks; if it doesn't, "
           "consider IV iron.")
_C_LONG = ("Long term: check glucose (HbA1c or fasting), BP and lipids every year, and keep \"history of GDM\" on her "
           "permanent problem list. In any future pregnancy, screen glucose in the first trimester.")

# ---- Olivia M. Patel — 1 yr postpartum, C-section for breech, no pregnancy complications ----
_D_LDL = ("The data don't match. By the Friedewald formula (TC 208, HDL 58, TG 142), LDL should be about 122, not the "
          "reported 134; confirm whether it was measured directly or calculated. Her non-HDL cholesterol is 150, "
          "slightly above the optimal 130.")
_D_MISSING = ("Key risk information is missing: smoking status, family history of premature cardiovascular disease, "
              "and Lp(a), which only needs testing once in a lifetime. A positive family history or high Lp(a) would "
              "change the plan.")
_D_MOOD = ("She weaned 2 months ago with no mood screen. Postpartum depression can appear anytime in the first year, "
           "and weaning can trigger mood changes; do one EPDS or PHQ-9.")
_D_LIP = ("Lipids: Mediterranean-style diet with more soluble fiber; 150 minutes a week of moderate aerobic exercise "
          "plus strength training twice a week. Recheck in 6 months, specifying the LDL method, and add a one-time "
          "Lp(a). At her age and risk level, a statin is not needed.")
_D_WT = ("Weight: aim to return to pre-pregnancy weight, about 3.7 kg away. With a desk job, she should get up and "
         "move every 30–60 minutes.")
_D_VITD = "Vitamin D: D3 1,000–2,000 IU daily, recheck in 3 months."
_D_PREG = ("If she plans another pregnancy: after a cesarean, space pregnancies at least 18 months apart, and start "
           "folic acid before conception.")
_D_YEAR = "Every year: check BP, glucose and lipids."


def _split(x):
    """'Title: text' -> [title, text] (title = short label before the first colon)."""
    t, _, rest = x.partition(": ")
    return [t, rest] if rest and len(t) <= 40 else x


REPORTS.update({
    "U3196640": {
        "report": {
            "bottom_line": "She has a metabolic phenotype that is progressing from GDM toward type 2 diabetes, meeting "
                           "all 5 metabolic-syndrome criteria. Her abnormal 6-week OGTT was never acted on, which cost "
                           "a year. Now is still the best window to reverse course.",
            "risk_label": "High",
            "risk_level": "high",
            "risk_points": [
                "Insulin-treated GDM followed by impaired fasting glucose and impaired glucose tolerance means about "
                "7–10× the usual type 2 diabetes risk. Her fasting glucose has already risen from 104 to 112.",
                "On top of that she has a family history of premature coronary disease (father's MI at 52), "
                "hypertension, mixed dyslipidemia and fatty liver.",
            ],
            "differentials": [
                ("Metabolic syndrome (all 5 criteria)", "now", 95, "high",
                 "Waist, TG, HDL, BP and FPG criteria all met — treat as high cardiometabolic risk now."),
                ("Stage 1 hypertension", "now", 75, "high",
                 "Office BP already ≥130/80. Home BP log for 1–2 weeks, then ACEi/ARB if confirmed."),
                ("Type 2 diabetes within 5 years", "future", 65, "high",
                 "Insulin-GDM + IFG + IGT; FPG has already crept from 104 → 112 at 1 yr postpartum."),
                ("Obstructive sleep apnea", "now", 55, "mod",
                 "STOP-BANG 3 with obesity and HTN — home sleep apnea test indicated; OSA worsens BP and glucose."),
                ("Premature coronary disease (lifetime)", "future", 40, "mod",
                 "Father's MI at 52 + metabolic syndrome + prior gestational HTN. ApoB recommended because TG is high."),
                ("MASLD progression to fibrosis", "future", 25, "mod",
                 "Fatty liver with BMI 32.6; FIB-4 low now but reassess every 1–2 years."),
                ("Recurrent GDM in next pregnancy", "future", 50, "high",
                 "Prior insulin-treated GDM → ~50% recurrence. Preconception metabolic optimization."),
            ],
            "missed": [_split(x) for x in (_B_GLP1, _B_APOB, _B_CHILD, _B_LOSS)],
            "actions": [_split(x) for x in (_B_GLU, _B_BP, _B_LIP, _B_SLEEP, _B_LIVER)],
            "what_to_tell": "You're standing at the door of diabetes, but it can still be closed. Losing 7–10% of your "
                            "weight plus metformin can cut your diabetes risk by about half, and improve your blood "
                            "pressure, cholesterol and liver at the same time.",
            "red_flags": "Chest pain or chest pressure on exertion (given her family history of premature heart "
                         "disease), marked thirst and urination with weight loss, BP at or above 180/120, or high BP "
                         "with headache or vision changes.",
        },
        "followups": [
            ("Should I start a GLP-1 medicine now or wait?", _B_GLP1, ["WEIGHT"]),
            ("When should I start a statin for her?", _B_LIP, ["LDL", "TG"]),
            ("Which BP medicine fits her best if lifestyle changes don't work?", _B_BP, ["SBP", "DBP"]),
            ("What should the pediatrician know about her son?", _B_CHILD, []),
        ],
    },
    "UW-PP3M-2026-0842": {
        "report": {
            "bottom_line": "Her postpartum OGTT confirms prediabetes: impaired fasting glucose plus impaired glucose "
                           "tolerance. This is the start of the GDM → type 2 diabetes → cardiovascular disease chain. "
                           "She also has iron-deficiency anemia and a raised TSH; together these likely explain her "
                           "fatigue and mood, so manage them together.",
            "risk_label": "Moderate–high (metabolic)",
            "risk_level": "mod",
            "risk_points": [
                "Prior GDM with both IFG and IGT postpartum means about 7–10× the usual type 2 diabetes risk and "
                "about 2× long-term cardiovascular risk.",
                "At 3 months she is still 8.8 kg above her pre-pregnancy weight.",
            ],
            "differentials": [
                ("Prediabetes (OGTT-confirmed IFG + IGT)", "now", 95, "high",
                 "Postpartum OGTT confirms both criteria. HbA1c 5.8% is unreliable while iron deficient."),
                ("Iron-deficiency anemia", "now", 90, "high",
                 "Low ferritin + low Hgb; the leading driver of her fatigue. Start every-other-day oral iron."),
                ("Postpartum thyroiditis (hypothyroid phase)", "now", 50, "mod",
                 "Rising TSH at 12 wk fits the pattern (typically 3–12 mo postpartum). Order TPO Ab + repeat TSH/FT4 in 4–6 wk."),
                ("Type 2 diabetes within 5–10 years", "future", 45, "mod",
                 "Prior GDM + current prediabetes. Lifestyle change and metformin each roughly halve this risk."),
                ("Masked / early-stage hypertension", "now", 25, "mod",
                 "BP 124/78 is 'elevated' by ACC/AHA and has risen since the 6-week visit. Start home BP log."),
                ("Postpartum depression", "now", 20, "low",
                 "EPDS 9 is one below the positive cutoff; anemia + rising TSH + fragmented sleep all worsen mood — rescreen in 6–8 wk."),
            ],
            "missed": [_C_A1C, _C_BPM, _C_LIPM, _C_EPDS],
            "actions": [_split(x) for x in (_C_GLU, _C_THY, _C_IRON, _C_LONG)],
            "what_to_tell": "You're at the prediabetes stage, and it can be reversed. Gradually getting back to your "
                            "pre-pregnancy weight and continuing to breastfeed will both lower your risk a lot. Some "
                            "of your recent tiredness may come from anemia and your thyroid, and we'll treat those too.",
            "red_flags_title": "Red flags (seek care promptly)",
            "red_flags": "Palpitations, tremor, heat intolerance or rapid weight loss (possible hyperthyroid phase of "
                         "thyroiditis); marked thirst and frequent urination; persistent low mood or any thoughts of "
                         "self-harm.",
        },
        "followups": [
            ("Can I trust her HbA1c while she is iron deficient?", _C_A1C, ["A1C", "FERRITIN"]),
            ("Is metformin safe while she is breastfeeding?", _C_GLU, ["FPG", "A1C"]),
            ("When should I recheck her TSH and order TPO antibodies?", _C_THY, ["TSH"]),
            ("How often should she be screened for diabetes from now on?", _C_LONG, ["A1C", "FPG"]),
        ],
    },
    "UW-PP1Y-2026-0319": {
        "report": {
            "bottom_line": "Overall low risk. A pregnancy without hypertension, diabetes or other adverse outcomes is "
                           "itself a reassuring cardiovascular \"stress test,\" and 10 months of breastfeeding is "
                           "protective. The only issues are mildly high lipids and weight regain after weaning, which "
                           "lifestyle changes can reverse now without medication.",
            "risk_label": "Low 10-year risk; lifetime risk depends on her habits over the next 5–10 years",
            "risk_level": "low",
            "risk_points": [],
            "differentials": [
                ("Mild mixed dyslipidemia", "now", 55, "mod",
                 "Non-HDL 150 is slightly above the 130 optimal. Diet + exercise first; no statin at her age/risk."),
                ("Lab error in reported LDL", "now", 50, "mod",
                 "Friedewald on her panel gives ~122; reported 134. Confirm direct vs. calculated on next draw."),
                ("Weaning-related mood changes", "now", 20, "low",
                 "Weaned 2 months ago with no mood screen; postpartum depression can appear anytime in year 1 — do one EPDS/PHQ-9."),
                ("Vitamin D deficiency", "now", 40, "mod",
                 "Common postpartum; empirically supplementing D3 1,000–2,000 IU and rechecking in 3 mo."),
                ("Elevated Lp(a) carrier status", "future", 20, "low",
                 "Unknown — population prevalence ~20%. A one-time test now would reclassify her lifetime risk."),
                ("10-year CVD event", "future", 5, "low",
                 "Uncomplicated pregnancy is itself a reassuring cardiovascular 'stress test'; 10 mo breastfeeding adds protection."),
            ],
            "missed": [_D_LDL, _D_MISSING, _D_MOOD],
            "actions_title": "Actions",
            "actions": [_split(x) for x in (_D_LIP, _D_WT, _D_VITD, _D_PREG, _D_YEAR)],
            "what_to_tell": "You've recovered very well. Having no complications during pregnancy is a good sign for "
                            "your future heart health. Your cholesterol is only mildly high and can improve with diet "
                            "and exercise, without medication.",
            "red_flags_title": "Red flags",
            "red_flags": "Nothing specific to watch for; seek care promptly for chest pain, persistent low mood, or "
                         "thoughts of self-harm.",
        },
        "followups": [
            # Answer 1 quotes this patient's Indicators panel (rule C05).
            ("Why is there no 10-year risk score for her?",
             "Age 29: PREVENT is validated for ages 30–79 only, so no 10-year or 30-year score is calculated (rule C05).",
             ["TCHOL", "HDL"]),
            ("Was her LDL measured or calculated, and does it matter?", _D_LDL, ["LDL", "TCHOL"]),
            ("Does she need an Lp(a) test now?", _D_MISSING + "\n\n" + _D_LIP, ["LDL"]),
            ("What should she do before another pregnancy?", _D_PREG, []),
        ],
    },
})


def get(mrn: str):
    return REPORTS.get(mrn)
