"""Per-patient narrative content: diagnostic report lead, conditions, plan steps,
follow-up suggestion chips, and canned answers. Keyed by MRN."""

STORIES = {
    # ----------------------------------------------------------------------
    "U4827319": {
        "chief_complaint": "13-week postpartum CV risk follow-up after preeclampsia with severe features",
        "risk_label": "High (lifetime)",
        "bottom_line": (
            "Hypertensive phenotype with early target-organ involvement: BP above goal, "
            "albuminuria, and concentric LV remodeling. Getting BP below 130/80 in the "
            "next 3–6 months is the biggest lever on her long-term course."
        ),
        "lead": (
            "Preterm severe preeclampsia with hypertension persisting beyond 12 weeks is "
            "top-tier adverse-pregnancy-outcome risk: about 2× long-term cardiovascular "
            "disease and about 4× heart failure. 10-year calculators underestimate her "
            "risk because she is young and they ignore pregnancy history."
        ),
        "conditions": [
            ["high", "Chronic hypertension (postpartum)",
             "Office 138/88 on nifedipine; home avg 138/87 — persists >12 weeks postpartum"],
            ["high", "Moderately increased albuminuria",
             "UACR 42 mg/g — new; suggests early vascular target-organ effect"],
            ["mod", "Concentric LV remodeling, borderline GLS",
             "RWT 0.43, GLS −17.5% on TTE — should partly reverse with BP control"],
            ["mod", "Mixed hyperlipidemia",
             "TC 212, LDL 138, HDL 46, non-HDL 166 mg/dL — no statin while breastfeeding"],
            ["ro", "Secondary hypertension",
             "Young woman with persistent HTN + albuminuria — consider aldosterone/renin ratio"],
            ["ro", "Obstructive sleep apnea",
             "Morning headaches, BMI 30, HTN — screen with home sleep apnea test"],
        ],
        "steps": [
            ["Order", [
                "BMP (K, Cr) in 1–2 weeks after starting ACE inhibitor",
                "Repeat UACR in 3 months",
                "Aldosterone/renin ratio (secondary HTN work-up)",
                "Home sleep apnea test",
            ]],
            ["Treat", [
                "Enalapril 5 mg daily (lactation-compatible); titrate to 10–20 mg if home BP ≥130/80",
                "Continue nifedipine ER 30 mg",
                "Continue ferrous sulfate every other day",
                "DASH-style diet, sodium <2.3 g/day, build to 150 min/week activity",
            ]],
            ["Follow up", [
                "Upload home BP weekly; goal <130/80",
                "Repeat lipids at 6–12 months or after lactation",
                "Repeat TTE at 12 months",
                "Preconception cardio-obstetric visit before next pregnancy",
            ]],
        ],
        "findings": [
            "BP persists above goal >12 weeks postpartum — now chronic hypertension",
            "UACR 42 mg/g (A2) — new moderately increased albuminuria",
            "Concentric LV remodeling (RWT 0.43) with borderline GLS on echo",
            "Lifetime CV risk underestimated by 10-year calculators — pregnancy history is a risk enhancer",
        ],
        "red_flags": (
            "BP ≥160/110, severe headache, vision changes, chest pain, shortness of "
            "breath, or breathlessness when lying flat — go to the ER."
        ),
        "what_to_tell": (
            "Your blood pressure didn't settle after delivery, but if we control it now, "
            "most of the early heart and kidney changes can reverse. Keep checking at "
            "home and keep breastfeeding — both medicines are safe for your baby."
        ),
        "followups": [
            ("Is it safe to raise her enalapril while she is breastfeeding?",
             "Yes. Enalapril is the preferred ACE inhibitor during lactation — transfer into "
             "milk is minimal (relative infant dose <0.2%) and the AAP lists it as compatible. "
             "You can titrate every 2–4 weeks up to 10–20 mg if home BP stays ≥130/80. Check "
             "potassium and creatinine 1–2 weeks after each dose change, and ask the infant's "
             "pediatrician to track growth if she is still exclusively nursing."),
            ("When should I recheck her UACR and potassium?",
             "Potassium and creatinine: 1–2 weeks after starting enalapril (target 2026-12-09), "
             "and 1–2 weeks after each uptitration. UACR: repeat in 3 months (target 2027-02-23). "
             "On the ACE inhibitor it should fall below 30 mg/g; if it remains ≥30, refer to "
             "nephrology."),
            ("Should I order an aldosterone-to-renin ratio now?",
             "Yes — reasonable to screen. A young woman with persistent hypertension plus "
             "albuminuria meets criteria for a secondary work-up. The ACE inhibitor can "
             "lower the ratio and cause a false negative, but a positive result still counts. "
             "If strongly suspicious and the ratio is normal, you can recheck off the ACE "
             "inhibitor before a planned pregnancy."),
            ("What does she need before her next pregnancy?",
             "A preconception visit is essential given her recurrence risk is high. "
             "Stop the ACE inhibitor before conception (teratogenic in 2nd/3rd trimester; "
             "switch back to nifedipine or labetalol). Restart low-dose aspirin 81 mg from "
             "12–16 weeks. Space pregnancies at least 18 months apart. Document baseline "
             "BP, UACR and echo, and discuss aggressive BP control (<130/80) throughout."),
        ],
        "default_summary": (
            "34-year-old woman 13 weeks postpartum after preeclampsia with severe features. "
            "Hypertension persists above goal (office 138/88, home 138/87) on nifedipine. "
            "New moderately increased albuminuria (UACR 42) and concentric LV remodeling on "
            "echo. Enalapril started today. Lifetime CV risk is high."
        ),
    },
    # ----------------------------------------------------------------------
    "U3196640": {
        "chief_complaint": "1-year postpartum cardiometabolic follow-up after insulin-treated GDM + gestational HTN",
        "risk_label": "High",
        "bottom_line": (
            "Metabolic phenotype progressing from GDM toward type 2 diabetes, meeting all "
            "5 metabolic-syndrome criteria. Her abnormal 6-week OGTT was never acted on — "
            "this is still the best window to reverse course."
        ),
        "lead": (
            "Insulin-treated GDM followed by impaired fasting glucose and impaired glucose "
            "tolerance means about 7–10× the usual type 2 diabetes risk. Fasting glucose "
            "has already risen from 104 to 112. Family history of premature CAD (father MI "
            "at 52), hypertension, mixed dyslipidemia and fatty liver stack on top."
        ),
        "conditions": [
            ["high", "Prediabetes after gestational diabetes",
             "HbA1c 6.1%, FPG 112 (up from 104 at 6-week OGTT); HOMA-IR ~5.0"],
            ["high", "Metabolic syndrome (5 of 5 criteria)",
             "Waist 98 cm, TG 205, HDL 41, BP 134/86, FPG 112"],
            ["high", "Mixed hyperlipidemia",
             "TC 224, LDL 142, HDL 41, TG 205, non-HDL 183 mg/dL"],
            ["mod", "Stage 1 hypertension",
             "Office 134/86; home avg 131/83 — off medication"],
            ["mod", "Hepatic steatosis (MASLD)",
             "ALT 46, GGT 38, mild–moderate steatosis on ultrasound; FIB-4 low (0.73)"],
            ["ro", "Obstructive sleep apnea",
             "STOP-BANG 3 (intermediate) — snoring, fatigue, HTN"],
        ],
        "steps": [
            ["Order", [
                "ApoB (triglycerides high — LDL underestimates particle burden)",
                "Home sleep apnea test",
                "HbA1c, lipids, CMP + liver tests in 6 months",
            ]],
            ["Treat", [
                "Metformin ER 500 mg with dinner → 1,000 mg after 2 weeks",
                "Virtual Diabetes Prevention Program; goal 7–10% weight loss",
                "Discuss GLP-1 RA / tirzepatide now (BMI 32.6 + comorbidities)",
                "Lifestyle-first for stage 1 HTN; add ACE inhibitor if ≥130/80 persists at 3 months",
                "Vitamin D3 2,000 IU daily",
            ]],
            ["Follow up", [
                "Upload home BP every 2 weeks",
                "Clinic in 3 months; HbA1c + lipids at 6 months",
                "Flag infant's pediatrician — LGA baby exposed to hyperglycemia",
            ]],
        ],
        "findings": [
            "All 5 metabolic-syndrome criteria met — high cardiometabolic risk",
            "FPG rose 104 → 112 mg/dL since 6-week OGTT; HbA1c now 6.1%",
            "Mild–moderate hepatic steatosis on ultrasound; FIB-4 low",
            "Father's MI at 52 is a risk enhancer not captured by 10-year calculators",
        ],
        "red_flags": (
            "Chest pain or chest pressure on exertion (given family history of premature CAD), "
            "marked thirst and frequent urination with weight loss, BP ≥180/120, or high BP "
            "with headache or vision changes — go to the ER."
        ),
        "what_to_tell": (
            "You're standing at the door of diabetes, but it can still be closed. Losing "
            "7–10% of your weight plus metformin can cut your diabetes risk by about half, "
            "and improve your blood pressure, cholesterol and liver at the same time."
        ),
        "followups": [
            ("Should I start a GLP-1 medicine now or wait?",
             "Reasonable to start now rather than wait for lifestyle to fail. BMI 32.6 with "
             "prediabetes, hypertension, dyslipidemia and MASLD already qualifies her for a "
             "GLP-1 RA or tirzepatide. She is not breastfeeding and has a copper IUD, so "
             "pregnancy risk is low. Expected 10–20% weight loss would improve all five of "
             "her metabolic-syndrome components. Pair it with metformin for synergy and the "
             "DPP for behavioral support."),
            ("When should I start a statin for her?",
             "Recheck lipids at 3–6 months with ApoB. Her 10-year PREVENT risk is low on age "
             "alone, but premature family CAD, metabolic syndrome, prior GDM and gestational "
             "HTN are all risk enhancers. If LDL stays ≥130 or ApoB ≥90 mg/dL despite "
             "lifestyle and weight loss, start a moderate-intensity statin (e.g. rosuvastatin "
             "10 mg). No barrier from lactation — she weaned at 7 months. Add ezetimibe if "
             "LDL remains above goal after 3 months."),
            ("Which BP medicine fits her best if lifestyle changes don't work?",
             "First choice: an ACE inhibitor or ARB (e.g. lisinopril 10 mg, or losartan 50 mg). "
             "Both suit her metabolic profile — mild albuminuria benefit, insulin-sensitizing, "
             "and no plans for further pregnancy. Avoid thiazides first-line because they can "
             "worsen glucose. If a second agent is needed, amlodipine is a clean add-on. "
             "Check K and Cr 1–2 weeks after starting."),
            ("What should the pediatrician know about her son?",
             "Flag three things: (1) LGA at birth (4,150 g) with neonatal hypoglycemia after "
             "maternal insulin-treated GDM — higher lifetime risk of obesity and dysglycemia; "
             "(2) she met all 5 metabolic-syndrome criteria postpartum, so family-level "
             "lifestyle change (diet, activity, sleep) should be framed for the whole "
             "household; (3) track the child's BMI percentile at every well visit and screen "
             "for acanthosis nigricans and glucose early if trending up."),
        ],
        "default_summary": (
            "37-year-old woman 1 year postpartum after insulin-treated GDM and gestational "
            "hypertension. HbA1c 6.1% with FPG 112 (up from 104 at 6-week OGTT). Meets all 5 "
            "metabolic-syndrome criteria. Mild hepatic steatosis on ultrasound. Metformin "
            "ER started today. Father's MI at 52 is a non-captured risk enhancer."
        ),
    },
    # ----------------------------------------------------------------------
    "UW-PP3M-2026-0842": {
        "chief_complaint": "3-month postpartum follow-up after diet-controlled GDM",
        "risk_label": "Moderate–high (metabolic)",
        "bottom_line": (
            "Postpartum OGTT confirms prediabetes (IFG + IGT). This is the start of the GDM → "
            "type 2 diabetes → cardiovascular disease chain. She also has iron-deficiency "
            "anemia and a raised TSH — together these likely explain her fatigue and mood, so "
            "manage them together."
        ),
        "lead": (
            "Prior GDM with both IFG and IGT postpartum means about 7–10× the usual type 2 "
            "diabetes risk and about 2× long-term cardiovascular risk. At 3 months she is "
            "still 8.8 kg above her pre-pregnancy weight."
        ),
        "conditions": [
            ["high", "Prediabetes after gestational diabetes",
             "FPG 104, 2-h OGTT 148, HbA1c 5.8% — IFG + IGT spectrum"],
            ["mod", "Iron deficiency anemia (postpartum)",
             "Hgb 11.4, MCV 78.5, ferritin 18.5 — microcytic with depleted stores"],
            ["mod", "Subclinical hypothyroidism",
             "TSH 4.65 with normal Free T4 1.05 — consider postpartum thyroiditis"],
            ["mod", "HDL below target for women",
             "HDL 48 mg/dL — consistent with mild insulin resistance"],
            ["ro", "Elevated BP by ACC/AHA",
             "124/78 rose from 118/74 at 6-week visit — begin home BP monitoring"],
        ],
        "steps": [
            ["Order", [
                "TPO antibodies",
                "Repeat TSH + Free T4 in 4–6 weeks",
                "Recheck CBC and ferritin in 6–8 weeks",
                "Start home BP log",
            ]],
            ["Treat", [
                "Diabetes Prevention Program (virtual); goal: return to pre-pregnancy weight",
                "Consider metformin (safe during breastfeeding)",
                "Elemental iron 40–65 mg every other day, away from calcium / tea / coffee",
                "Continue breastfeeding — longer lactation lowers diabetes risk",
            ]],
            ["Follow up", [
                "Rescreen EPDS in 6–8 weeks",
                "Repeat HbA1c after iron repletion (currently unreliable)",
                "Annual HbA1c/FPG, BP and lipids; keep 'history of GDM' on problem list",
                "First-trimester glucose screen in any future pregnancy",
            ]],
        ],
        "findings": [
            "Postpartum OGTT confirms prediabetes (IFG + IGT)",
            "HbA1c 5.8% unreliable: iron deficiency and postpartum RBC turnover both distort it",
            "No lipid baseline before this visit — women with prior GDM need one",
            "EPDS 9, one point below cutoff — rescreen given anemia, rising TSH and sleep loss",
        ],
        "red_flags": (
            "Palpitations, tremor, heat intolerance or rapid weight loss (possible hyperthyroid "
            "phase of thyroiditis); marked thirst and frequent urination; persistent low mood "
            "or any thoughts of self-harm — seek care promptly."
        ),
        "what_to_tell": (
            "You're at the prediabetes stage, and it can be reversed. Gradually getting back "
            "to your pre-pregnancy weight and continuing to breastfeed will both lower your "
            "risk a lot. Some of your recent tiredness may come from anemia and your thyroid, "
            "and we'll treat those too."
        ),
        "followups": [
            ("Can I trust her HbA1c while she is iron deficient?",
             "No — treat it as a soft number. Iron deficiency falsely raises HbA1c by roughly "
             "0.3–0.5%, and early postpartum RBC turnover shifts it further. Base the "
             "diagnosis on the OGTT (she meets both IFG and IGT, which is unambiguous). "
             "Recheck HbA1c 2–3 months after ferritin is replenished, then use it to track "
             "response."),
            ("Is metformin safe while she is breastfeeding?",
             "Yes. Metformin transfers into breast milk at a relative infant dose of 0.3–0.7%, "
             "well below the 10% safety threshold. The AAP lists it as compatible, and "
             "pediatric growth studies show no adverse effects. Start 500 mg with dinner and "
             "titrate to 1,000–2,000 mg daily over 2–4 weeks. Monitor B12 yearly on long-term "
             "use."),
            ("When should I recheck her TSH and order TPO antibodies?",
             "Order TPO antibodies now with her next draw, and repeat TSH + Free T4 in 4–6 "
             "weeks. Postpartum thyroiditis classically shows a hypothyroid phase 3–12 months "
             "postpartum (most often around 6 months). If she has symptoms, TSH ≥10, or is "
             "planning another pregnancy, start levothyroxine (safe in breastfeeding). "
             "Positive TPO antibodies predict persistent hypothyroidism — if positive, check "
             "TSH once a year."),
            ("How often should she be screened for diabetes from now on?",
             "ADA: annual HbA1c or FPG for life, because prior GDM confers about 7–10× lifetime "
             "T2DM risk. Keep 'history of GDM' permanently on the problem list so the "
             "screening doesn't get dropped in handoffs. In any future pregnancy, screen "
             "glucose in the first trimester, not just at 24–28 weeks."),
        ],
        "default_summary": (
            "31-year-old woman 3 months postpartum after diet-controlled GDM, exclusively "
            "breastfeeding. OGTT confirms prediabetes (FPG 104, 2-h 148, HbA1c 5.8%). Mild "
            "iron-deficiency anemia (Hgb 11.4, ferritin 18.5) and subclinical hypothyroidism "
            "(TSH 4.65) likely contribute to fatigue."
        ),
    },
    # ----------------------------------------------------------------------
    "UW-PP1Y-2026-0319": {
        "chief_complaint": "1-year postpartum wellness visit, uncomplicated pregnancy",
        "risk_label": "Low 10-year; lifetime depends on next 5–10 years",
        "bottom_line": (
            "Overall low risk. A pregnancy without hypertension, diabetes or other adverse "
            "outcomes is itself a reassuring cardiovascular 'stress test,' and 10 months of "
            "breastfeeding is protective. Only issues are mildly high lipids and weight "
            "regain after weaning — reversible with lifestyle."
        ),
        "lead": (
            "Blood pressure, glycemic indices, hematology and thyroid function have all "
            "normalized at 1 year postpartum. Borderline total cholesterol 208 and LDL 134 "
            "warrant dietary modification and 150 min/week aerobic exercise, with repeat "
            "lipids in 6 months. Vitamin D insufficiency fits Seattle winter latitude."
        ),
        "conditions": [
            ["mod", "Borderline hypercholesterolemia",
             "TC 208, LDL 134, non-HDL 150 — recheck in 6 months after lifestyle"],
            ["mod", "Vitamin D insufficiency",
             "25(OH)D 22.4 ng/mL — common in Seattle winter"],
            ["ro", "Data discrepancy — LDL method",
             "Friedewald gives ~122, reported 134 — confirm measured vs calculated"],
            ["ro", "Missing risk information",
             "No smoking status, family history of premature CVD, or Lp(a) on chart"],
            ["ro", "Postpartum mood",
             "No EPDS since weaning 2 months ago — do one now"],
        ],
        "steps": [
            ["Order", [
                "One-time Lp(a) with next lipid panel",
                "Recheck 25(OH)D in 3 months",
                "Repeat lipids in 6 months — specify LDL method",
                "EPDS or PHQ-9 at this visit",
            ]],
            ["Treat", [
                "Mediterranean-style diet with more soluble fiber",
                "150 min/week moderate aerobic exercise + strength training 2×/week",
                "Cholecalciferol 1,000–2,000 IU daily",
            ]],
            ["Follow up", [
                "Goal: return to pre-pregnancy weight (~3.7 kg)",
                "Movement break every 30–60 min with desk work",
                "Annual BP, glucose, lipids",
                "Fold-in preconception counseling if planning another pregnancy",
            ]],
        ],
        "findings": [
            "All major metabolic indices normalized at 1 year postpartum",
            "Borderline TC 208 and LDL 134 — lifestyle first, no medication indicated",
            "Vitamin D 22.4 ng/mL — seasonal insufficiency",
            "No EPDS screen since weaning 2 months ago — do one now",
        ],
        "red_flags": (
            "Nothing specific to watch for — seek care promptly for chest pain, persistent "
            "low mood, or thoughts of self-harm."
        ),
        "what_to_tell": (
            "You've recovered very well. Having no complications during pregnancy is a good "
            "sign for your future heart health. Your cholesterol is only mildly high and can "
            "improve with diet and exercise, without medication."
        ),
        "followups": [
            ("Why is there no 10-year risk score for her?",
             "PREVENT and the older pooled cohort equations are validated from age 30 and 40 "
             "upward, respectively. At 29 the 10-year number is almost entirely driven by age "
             "and would be <1% regardless of her lipids — not clinically useful. A 30-year or "
             "lifetime risk estimate is more informative; her lifetime risk depends on habits "
             "she builds in the next 5–10 years."),
            ("Was her LDL measured or calculated, and does it matter?",
             "Check the lab report — most panels report calculated LDL (Friedewald). Her "
             "Friedewald estimate from TC 208, HDL 58, TG 142 is ~122, not 134, so either the "
             "lab used a direct LDL assay or applied the Martin-Hopkins adjustment. It matters "
             "mildly: 122 vs 134 straddles the 'borderline' cutoff. Non-HDL (150) is a more "
             "stable target — flag whichever method is used so future panels are comparable."),
            ("Does she need an Lp(a) test now?",
             "Yes — once-in-a-lifetime test. It's inexpensive, inherited, and doesn't change "
             "with lifestyle, so earlier is better. A result ≥125 nmol/L would reclassify her "
             "as a risk-enhancer candidate and push toward tighter LDL control over the "
             "decades. Add it to her next lipid draw."),
            ("What should she do before another pregnancy?",
             "After a cesarean, space pregnancies at least 18 months apart to lower uterine "
             "rupture and preterm risk. Start folic acid 400–800 µg daily before conception "
             "and continue through the first trimester. Baseline BP, fasting glucose, lipids "
             "and TSH should all be current. If she's planning within the next year, address "
             "the vitamin D insufficiency and bring LDL closer to 100 with lifestyle first."),
        ],
        "default_summary": (
            "29-year-old woman 1 year postpartum after uncomplicated pregnancy (elective C-section "
            "for breech). BP, glucose, HbA1c, Hgb and TSH all normal. Borderline TC 208 and "
            "LDL 134; vitamin D 22.4. Low 10-year risk; lifestyle-only plan."
        ),
    },
}


def get(mrn: str) -> dict | None:
    return STORIES.get(mrn)


def all_mrns() -> list[str]:
    return list(STORIES.keys())
