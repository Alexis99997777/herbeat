"""The patient record the report is written from. Field names follow the team's coding spec
(HerBeat_coding_spec.xlsx, "Fields"). None means "not recorded" and is never filled in."""
from pydantic import BaseModel, ConfigDict

ACE_INHIBITORS = {"enalapril", "captopril", "lisinopril", "ramipril", "benazepril"}
ARBS = {"losartan", "valsartan", "candesartan", "olmesartan", "irbesartan", "telmisartan"}


class Pregnancy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preeclampsia: bool = False
    preeclampsia_onset_weeks: int | None = None
    gestational_hypertension: bool = False
    gdm: bool = False
    preterm_delivery: bool = False
    sga_infant: bool = False


class Patient(BaseModel):
    model_config = ConfigDict(extra="forbid")
    age: int
    pregnancy_status: str = "not_pregnant"     # not_pregnant | pregnant | planning
    weeks_postpartum: int | None = None        # None = no recent delivery
    breastfeeding: bool = False
    pregnancies: list[Pregnancy] = []
    chronic_hypertension: bool = False
    diabetes: bool = False                     # type 1 or 2; gestational diabetes is not coded here
    sbp: int | None = None
    dbp: int | None = None
    bp_med_agents: list[str] = []
    on_statin: bool = False
    current_smoker: bool = False
    cigs_per_day: int | None = None
    combined_hormonal_contraception: bool = False
    migraine_with_aura: bool = False
    ldl: int | None = None
    lpa: int | None = None                     # nmol/L
    hs_crp: float | None = None
    apob: int | None = None                    # mg/dL
    hba1c: float | None = None                 # %
    egfr: int | None = None
    uacr: int | None = None
    lipid_panel_since_delivery: bool | None = None
    postpartum_glucose_result: str | None = None   # normal | prediabetes | diabetes | None = not done
    postnatal_depression_screen: str | None = None  # negative | positive | None = not done
    family_hx_premature_ascvd: bool = False
    chronic_inflammatory_disease: bool = False
    menopause_age: int | None = None
    menarche_age: int | None = None
    pcos: bool = False
    recurrent_pregnancy_loss: bool = False
    prevent_10y: float | None = None           # PREVENT-ASCVD risk in %, calculated elsewhere and entered here
    prevent_30y: float | None = None

    # ---- derived ----
    def had(self, field: str) -> bool:
        return any(getattr(p, field) for p in self.pregnancies)

    @property
    def any_hdp(self) -> bool:
        return self.had("preeclampsia") or self.had("gestational_hypertension")

    @property
    def any_apo(self) -> bool:
        return self.any_hdp or self.had("gdm") or self.had("preterm_delivery") or self.had("sga_infant")

    @property
    def pregnant(self) -> bool:
        return self.pregnancy_status == "pregnant"

    @property
    def postpartum_year(self) -> bool:
        return not self.pregnant and self.weeks_postpartum is not None and self.weeks_postpartum <= 52

    @property
    def no_score_window(self) -> bool:
        """Pregnant, or under 3 months (13 weeks) postpartum."""
        return self.pregnant or (self.weeks_postpartum is not None and self.weeks_postpartum < 13)

    def bp_at_least(self, sbp: int, dbp: int) -> bool:
        return (self.sbp or 0) >= sbp or (self.dbp or 0) >= dbp

    def takes(self, drugs: set[str]) -> bool:
        return any(d.lower() in drugs for d in self.bp_med_agents)

    def summary(self) -> str:
        """The record as a clinician would read it. States what is missing; adds no interpretation."""
        status = {"pregnant": "currently pregnant", "planning": "planning a pregnancy"}.get(self.pregnancy_status, "not pregnant")
        lines = [f"{self.age}-year-old woman, {status}."]
        if self.weeks_postpartum is not None:
            lines.append(f"{self.weeks_postpartum} weeks since delivery; {'breastfeeding' if self.breastfeeding else 'not breastfeeding'}.")
        names = {"preeclampsia": "preeclampsia", "gestational_hypertension": "gestational hypertension", "gdm": "gestational diabetes",
                 "preterm_delivery": "preterm delivery", "sga_infant": "small-for-gestational-age infant"}
        for i, p in enumerate(self.pregnancies, 1):
            had = [n + (f" (onset {p.preeclampsia_onset_weeks} weeks)" if f == "preeclampsia" and p.preeclampsia_onset_weeks else "")
                   for f, n in names.items() if getattr(p, f)]
            lines.append(f"Previous pregnancy {i}: {', '.join(had) or 'no complications recorded'}.")
        hx = [n for f, n in (("chronic_hypertension", "chronic hypertension"), ("diabetes", "type 1 or 2 diabetes"),
                             ("migraine_with_aura", "migraine with aura"), ("chronic_inflammatory_disease", "chronic inflammatory disease"),
                             ("family_hx_premature_ascvd", "family history of premature ASCVD"),
                             ("pcos", "polycystic ovary syndrome"), ("recurrent_pregnancy_loss", "recurrent pregnancy loss")) if getattr(self, f)]
        lines.append(f"History: {', '.join(hx) or 'none of note'}.")
        if self.menopause_age:
            lines.append(f"Menopause at {self.menopause_age}.")
        if self.menarche_age:
            lines.append(f"First period at {self.menarche_age}.")
        smoke = f"current, {self.cigs_per_day} cigarettes per day" if self.current_smoker and self.cigs_per_day else \
            "current" if self.current_smoker else "no"
        lines.append(f"Smoking: {smoke}.")
        meds = self.bp_med_agents + ["statin"] * self.on_statin + ["combined hormonal contraceptive"] * self.combined_hormonal_contraception
        lines.append(f"Medicines: {', '.join(meds) or 'none'}.")
        lines.append(f"Blood pressure: {self.sbp}/{self.dbp} mmHg." if self.sbp and self.dbp else "Blood pressure: not recorded.")
        labs = [(f"LDL-C {self.ldl} mg/dL", self.ldl), (f"Lp(a) {self.lpa} nmol/L", self.lpa), (f"hs-CRP {self.hs_crp} mg/L", self.hs_crp),
                (f"ApoB {self.apob} mg/dL", self.apob), (f"HbA1c {self.hba1c}%", self.hba1c),
                (f"eGFR {self.egfr} mL/min/1.73 m²", self.egfr), (f"urine albumin-to-creatinine ratio {self.uacr} mg/g", self.uacr)]
        lines.append(f"Labs: {'; '.join(t for t, v in labs if v is not None) or 'none recorded'}.")
        if self.lpa is None:
            lines.append("Lp(a): never measured.")
        for years, v in ((10, self.prevent_10y), (30, self.prevent_30y)):
            if v is not None:
                lines.append(f"PREVENT-ASCVD {years}-year risk: {v}%.")
        if self.postpartum_year:
            lines.append(f"Lipid panel since delivery: {'done' if self.lipid_panel_since_delivery else 'none on file'}.")
        if self.pregnant or self.postpartum_year:
            lines.append(f"Depression screen in this pregnancy or since delivery: {self.postnatal_depression_screen or 'none on file'}.")
        if self.had("gdm"):
            lines.append(f"Glucose test after delivery: {self.postpartum_glucose_result or 'none on file'}.")
        return "\n".join(lines)
