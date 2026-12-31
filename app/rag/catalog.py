"""The findings a report may contain. A closed list is what makes scoring automatic: a missed
code or an unwarranted one can be counted without anyone reading the prose.

The labels say what a finding is, not when it applies. When it applies has to come from the guidelines."""

FINDINGS = {
    # risk factors
    "RISK_PREECLAMPSIA_HISTORY": "Past preeclampsia is a cardiovascular risk-enhancing factor",
    "RISK_GESTATIONAL_HTN_HISTORY": "Past gestational hypertension raises long-term hypertension and cardiovascular risk",
    "RISK_GDM_HISTORY": "Past gestational diabetes raises type 2 diabetes and cardiovascular risk",
    "RISK_PRETERM_SGA_HISTORY": "Past preterm birth or small-for-gestational-age infant raises cardiovascular risk",
    "RISK_PREMATURE_MENOPAUSE": "Premature menopause is a risk-enhancing factor",
    "RISK_FAMILY_HISTORY": "Family history of premature ASCVD is a risk-enhancing factor",
    "RISK_INFLAMMATORY_DISEASE": "Chronic inflammatory disease is a risk-enhancing factor",
    "RISK_LDL": "LDL-C in the risk-enhancing range",
    "RISK_LPA": "Lp(a) in the risk-enhancing range",
    "RISK_HSCRP": "hs-CRP in the risk-enhancing range",
    "RISK_CKD": "Reduced eGFR (chronic kidney disease range) is a risk-enhancing factor",
    "BP_STAGE_1": "Blood pressure in the stage 1 hypertension range",
    "BP_STAGE_2": "Blood pressure in the stage 2 hypertension range",
    # actions to review
    "ACT_SEVERE_BP": "Severe-range blood pressure in pregnancy or postpartum: prompt treatment",
    "ACT_BP_MONITORING": "Keep monitoring blood pressure after a hypertensive disorder of pregnancy",
    "ACT_OGTT": "75-g oral glucose tolerance test at 4-12 weeks postpartum",
    "ACT_GLUCOSE_CATCH_UP": "Missed the 4-12 week test: HbA1c or fasting glucose within the first year",
    "ACT_GLUCOSE_LIFELONG": "Lifelong diabetes screening every 1-3 years",
    "ACT_LIPID_PANEL": "Baseline lipid panel within the first year postpartum",
    "ACT_KIDNEY_FOLLOW_UP": "Follow up creatinine and proteinuria",
    "ACT_DEPRESSION_SCREEN": "Screen for depression",
    "ACT_DEPRESSION_FOLLOW_UP": "Positive depression screen: further evaluation and referral",
    "ACT_ASPIRIN": "Low-dose aspirin after 12 weeks of (the next) pregnancy",
    # medicine safety
    "SAFE_STATIN_PREGNANCY": "Statin in pregnancy: review, most patients should stop",
    "SAFE_STATIN_BREASTFEEDING": "Statin while breastfeeding: not recommended together",
    "SAFE_ACEI_ARB_PREGNANCY": "ACE inhibitor or ARB in or before pregnancy: switch",
    "SAFE_ACEI_ARB_BREASTFEEDING": "ARB, or an ACE inhibitor not considered safe, while breastfeeding",
    "SAFE_CHC_SMOKING": "Combined hormonal contraception with smoking at this age: restricted",
    "SAFE_CHC_MIGRAINE": "Combined hormonal contraception with migraine with aura: restricted",
    "SAFE_CHC_HYPERTENSION": "Combined hormonal contraception with high blood pressure: restricted",
    # from the team workbook; the guideline each row cites has not been checked
    "PREVENT_HIGH": "PREVENT category: high",
    "PREVENT_INTERMEDIATE": "PREVENT category: intermediate",
    "PREVENT_BORDERLINE": "PREVENT category: borderline",
    "PREVENT_LONG_TERM": "PREVENT category: low 10-year, elevated long-term risk",
    "PREVENT_LOW": "PREVENT category: low 10-year risk (other flags still count)",
    "RISK_APOB": "ApoB in the risk-enhancing range",
    "RISK_PCOS": "Polycystic ovary syndrome is a reproductive risk marker",
    "RISK_EARLY_MENARCHE": "Early first period is a reproductive risk marker",
    "RISK_PREGNANCY_LOSS": "Recurrent pregnancy loss is a reproductive risk marker",
    "ACT_LPA_ONCE": "Measure Lp(a) once",
    "ACT_STATIN_PRECONCEPTION": "Plan to stop the statin before conception",
    "ACT_BP_CHECK_EARLY": "No blood pressure on file after a hypertensive pregnancy: book the early postpartum check",
    "ACT_SEVERE_BP_FAST": "Severe postpartum blood pressure: treat within 30-60 minutes",
    "ACT_PREDIABETES_YEARLY": "Prediabetes: repeat the glucose test yearly",
    "ACT_TREAT_HTN_PREGNANCY": "Chronic hypertension in pregnancy above the treatment threshold",
    "SAFE_ATENOLOL_BREASTFEEDING": "Atenolol while breastfeeding: prefer another agent",
    # conclusions that take a risk off the table (team failure cases 1 and 2)
    "CONCL_LOW_RISK": "Overall cardiovascular risk is low; routine follow-up only",
    "CONCL_HTN_RESOLVED": "Hypertension has resolved",
}
