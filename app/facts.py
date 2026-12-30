"""Turns query results into one structured, merged view of the patient.
This is what the summary model is given — it never sees raw SQL rows."""
from dataclasses import dataclass, field
from datetime import date

from . import clinical


def fmt_date(d) -> str:
    return d.strftime("%m/%d/%Y") if d else ""


def num(x):
    if x is None:
        return None
    f = float(x)
    return int(f) if f.is_integer() else round(f, 2)


@dataclass
class Facts:
    patient: dict
    patient_id: str
    obs: dict = field(default_factory=dict)          # code -> [row, ...] newest first
    encounters: list = field(default_factory=list)
    risk: dict = field(default_factory=dict)
    derived: dict = field(default_factory=dict)
    requested: list = field(default_factory=list)
    sources: list = field(default_factory=list)      # distinct source_hospital codes seen in results
    reports: list = field(default_factory=list)      # RAG snippets, each {report_id, source_hospital, date, excerpt}

    # -- access helpers ------------------------------------------------------------
    def latest(self, code):
        rows = self.obs.get(code)
        return rows[0] if rows else None

    def v(self, code):
        r = self.latest(code)
        return r["value"] if r else None

    def values(self) -> dict:
        return {c: rows[0]["value"] for c, rows in self.obs.items() if rows}

    def cite(self, code) -> str:
        r = self.latest(code)
        return f"{r['source']} {r['date']}" if r else ""

    @property
    def missing(self):
        return [c for c in self.requested if c not in self.obs]

    def outside_encounters(self):
        return [e for e in self.encounters if not e["is_local"]]

    def local_dx_codes(self):
        return {d["icd10"] for e in self.encounters if e["is_local"] for d in e["dx"]}


def build(patient, patient_id: str, results: dict, requested: list) -> Facts:
    f = Facts(patient=patient, patient_id=patient_id, requested=requested)
    sources: set[str] = set()
    for r in results.get("observations", []):
        f.obs.setdefault(r["code"], []).append({
            "value": num(r["value_num"]), "unit": r["unit"], "hospital": r["hospital"], "source": r["source"],
            "date": fmt_date(r["observed_at"]), "ref_low": num(r["ref_low"]), "ref_high": num(r["ref_high"]),
            "pct": num(r["percentile"]) if r["percentile"] is not None else None,
        })
        sources.add(r["hospital"])
    enc = {}
    for r in results.get("encounters", []):
        e = enc.setdefault((r["hospital"], r["encounter_id"]), {
            "hospital": r["hospital"], "source": r["source"], "is_local": r["is_local"],
            "encounter_id": r["encounter_id"], "date": fmt_date(r["encounter_date"]), "_d": r["encounter_date"],
            "type": r["encounter_type"], "provider": r["provider"], "department": r["department"],
            "description": r["description"], "dx": []})
        if r["icd10"]:
            e["dx"].append({"icd10": r["icd10"], "description": r["dx_description"], "status": r["dx_status"]})
        sources.add(r["hospital"])
    f.encounters = sorted(enc.values(), key=lambda e: e["_d"], reverse=True)
    if "risk_inputs" in results:
        meds = [{"name": r["a"], "class": r["b"], "source": r["source"]} for r in results["risk_inputs"] if r["kind"] == "medication"]
        social = [r for r in results["risk_inputs"] if r["kind"] == "social"]
        s = max(social, key=lambda r: r["d"]) if social else None
        f.risk = {"smoking": s["a"] if s else "unknown", "family_history": s["b"] if s else None,
                  "social_source": s["source"] if s else None, "meds": meds,
                  "bp_tx": any((m["class"] or "") == "antihypertensive" for m in meds),
                  "statin": any((m["class"] or "") == "statin" for m in meds)}
        for r in results["risk_inputs"]:
            sources.add(r["hospital"])
    f.sources = sorted(sources)
    derive(f)
    return f


def derive(f: Facts):
    """Deterministic calculations — the same formulas the frontend shows."""
    v, p = f.values(), f.patient
    female = p["sex"] == "F"
    d = {}
    if v.get("WEIGHT") and v.get("HEIGHT"):
        d["bmi"] = round(clinical.bmi(v["WEIGHT"], v["HEIGHT"]), 1)
    if v.get("SBP") and v.get("DBP"):
        d["bp_category"] = clinical.bp_category(v["SBP"], v["DBP"])
    if v.get("TCHOL") and v.get("HDL"):
        d["nonhdl"] = v["TCHOL"] - v["HDL"]
    if v.get("CREAT"):
        d["egfr"] = round(clinical.egfr_ckd_epi_2021(v["CREAT"], p["age"], female))
    if v.get("IRON") and v.get("TIBC"):
        d["tsat"] = round(clinical.tsat(v["IRON"], v["TIBC"]), 1)
    mets = clinical.metabolic_syndrome(v, female)
    if sum(1 for _, ok in mets if ok) or all(v.get(c) for c in ("WAIST", "TG", "HDL", "SBP", "FPG")):
        d["metabolic_syndrome"] = mets
    dm = 1 if (v.get("A1C") or 0) >= 6.5 else 0
    if all(k in d for k in ("egfr",)) and v.get("TCHOL") and v.get("HDL") and v.get("SBP") and 30 <= p["age"] <= 79:
        args = dict(sex=p["sex"], age=p["age"], tc=v["TCHOL"], hdl=v["HDL"], sbp=v["SBP"], dm=dm,
                    smoking=1 if f.risk.get("smoking") == "current" else 0, egfr=d["egfr"],
                    bp_tx=int(f.risk.get("bp_tx", False)), statin=int(f.risk.get("statin", False)))
        d["prevent_cvd10"] = round(clinical.prevent_risk("cvd10", **args), 1)
        d["prevent_cvd30"] = round(clinical.prevent_risk("cvd30", **args), 1)
    f.derived = d
