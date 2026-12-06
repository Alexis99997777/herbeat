"""What the mock summary model "writes". Rule-based, but every number comes from
the Facts built out of the real query results, so changing the seed data
changes the answers."""
from .catalog import MEASURES


def ordinal(n) -> str:
    n = int(n)
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def _n(code):
    return MEASURES[code][1]


def _val(f, code, pct=False):
    r = f.latest(code)
    if not r:
        return None
    s = f"{r['value']} {r['unit']}"
    if pct and r["pct"] is not None:
        s += f" ({ordinal(r['pct'])} percentile)"
    return s


class Cites:
    def __init__(self, f):
        self.f, self.items = f, []

    def add(self, code=None, text=None):
        t = text or (self.f.cite(code) if code else None)
        if t and t not in self.items:
            self.items.append(t)

    def __iter__(self):
        return iter(self.items)


def _trend(f, code):
    rows = f.obs.get(code, [])
    if len(rows) < 2:
        return None
    old, new = rows[-1], rows[0]
    return old, new


# ------------------------------------------------------------------ findings ----
def findings(f) -> list[str]:
    out = []
    tr = _trend(f, "HGB")
    if tr and tr[0]["value"] - tr[1]["value"] >= 1:
        old, new = tr
        s = f"Hemoglobin fell {old['value']} → {new['value']} g/dL ({old['source']} {old['date']} → {new['source']} {new['date']})"
        if f.v("FERRITIN") is not None:
            s += f"; ferritin now {f.v('FERRITIN')} ng/mL"
        out.append(s + " — only visible once outside labs are merged")
    tr = _trend(f, "A1C")
    if tr and tr[1]["value"] - tr[0]["value"] >= 0.3:
        out.append(f"HbA1c rising {tr[0]['value']} → {tr[1]['value']} % across {len({r['source'] for r in f.obs['A1C']})} hospitals")
    local = f.local_dx_codes()
    seen = set()
    for e in f.outside_encounters():
        for d in e["dx"]:
            if d["status"] == "active" and d["icd10"] not in local and d["icd10"] not in seen and not d["icd10"].startswith("R"):
                seen.add(d["icd10"])
                out.append(f"{d['description']} ({e['source']} {e['date']}) is not on the local problem list")
    for e in f.outside_encounters():
        if e["type"] == "ED":
            out.append(f"{e['type']} visit {e['date']} at {e['source']} for {e['description'].lower()} — not yet reconciled")
    return out[:4]


# ------------------------------------------------------------------- report -----
def report(f) -> dict:
    v, d, p = f.values(), f.derived, f.patient
    conditions, steps = [], {"Order": [], "Treat": [], "Follow up": []}
    pcos = any(dx["icd10"] == "E28.2" for e in f.encounters for dx in e["dx"])

    ida = v.get("HGB") is not None and v["HGB"] < (12 if p["sex"] == "F" else 13.5) and (
        (v.get("FERRITIN") is not None and v["FERRITIN"] < 30) or (d.get("tsat") is not None and d["tsat"] < 20))
    if ida:
        ev = [f"Hgb {v['HGB']} g/dL"] + ([f"MCV {v['MCV']} fL"] if v.get("MCV") else []) + \
             ([f"ferritin {v['FERRITIN']} ng/mL"] if v.get("FERRITIN") is not None else []) + \
             ([f"transferrin saturation {d['tsat']}%"] if "tsat" in d else [])
        conditions.append(["high", "Iron deficiency anemia", ", ".join(ev) + " — microcytic pattern with depleted iron stores"])
        steps["Order"].append("CBC with reticulocyte count, repeat iron panel")
        steps["Treat"].append("Start oral iron replacement")
        steps["Follow up"].append("Recheck hemoglobin and ferritin in 6–8 weeks")

    a1c, fpg = v.get("A1C"), v.get("FPG")
    if (a1c and a1c >= 6.5) or (fpg and fpg >= 126):
        conditions.append(["high", "Type 2 diabetes", f"HbA1c {a1c}%, fasting glucose {fpg} mg/dL"])
    elif (a1c and a1c >= 5.7) or (fpg and fpg >= 100):
        name = "Prediabetes with insulin resistance" + (" (PCOS)" if pcos else "")
        ev = f"HbA1c {a1c}%, fasting glucose {fpg} mg/dL" + ("; PCOS diagnosed at outside clinic" if pcos else "")
        conditions.append(["high", name, ev])
        steps["Treat"].append("Lifestyle plan: diet, weight, 150 min/week activity")
        if pcos:
            steps["Treat"].append("Consider metformin for PCOS with prediabetes")
        steps["Follow up"].append("Repeat HbA1c in 3–6 months")

    mets = d.get("metabolic_syndrome")
    if mets:
        met = [c for c, ok in mets if ok]
        if len(met) >= 3:
            conditions.append(["high", "Metabolic syndrome", f"{len(met)} of 5 criteria met: " + "; ".join(met)])

    if v.get("SBP"):
        cat = d.get("bp_category")
        if cat and "hypertension" in cat.lower():
            conditions.append(["mod", cat, f"Office BP {v['SBP']}/{v.get('DBP')} mmHg ({f.cite('SBP')}); confirm with home or ambulatory BP"])
            steps["Follow up"].append("Home BP log for 1–2 weeks")

    if "TSH" in f.missing and (ida or any(dx["icd10"] == "R53.83" for e in f.encounters for dx in e["dx"])):
        conditions.append(["ro", "Thyroid dysfunction", f"Fatigue; no TSH on record in any of the {len(f.links)} linked hospitals"])
        steps["Order"].append("TSH")

    tach = [r for r in f.obs.get("HR", []) if r["value"] > 100]
    if tach:
        r = tach[0]
        conditions.append(["ro", "Arrhythmia", f"HR {r['value']} at {r['source']} {r['date']}" + ("; sinus tachycardia from anemia most likely" if ida else "")])
        steps["Order"].append("12-lead ECG")

    if ida:
        conditions.append(["ro", "Source of iron loss (heavy menses, celiac disease, GI loss)", "Cause of iron deficiency not documented in any source"])
        if p["sex"] == "F":
            steps["Order"].append("Urine hCG before starting new medication")
        steps["Order"].append("tTG-IgA if no menstrual explanation")

    if d.get("egfr") is not None or mets:
        steps["Order"].append("Urine albumin-to-creatinine ratio")
    if p["sex"] == "F" and 21 <= p["age"] <= 65:
        steps["Follow up"].append("Close care gap: cervical cancer screening")

    risk = ""
    if "prevent_cvd10" in d:
        risk = (f" Short-term cardiovascular risk is {'low' if d['prevent_cvd10'] < 5 else 'elevated'} (PREVENT 10-yr {d['prevent_cvd10']}%)"
                + (f", but metabolic syndrome and a family history of early MI raise her long-term risk (30-yr {d['prevent_cvd30']}%)."
                   if mets and f.risk.get("family_history") else f"; 30-yr {d['prevent_cvd30']}%."))
    reason = next((e["description"].split(";")[0].lower() for e in f.encounters if e["is_local"]), "today's visit")
    lead = (f"Based on the merged data from {len(f.links)} health systems, these are the most likely explanations for "
            f"{p['name']}'s {reason} and what to do next.{risk}")
    return {"lead": lead, "conditions": conditions,
            "steps": [[g, items] for g, items in steps.items() if items], "findings": findings(f)}


# ------------------------------------------------------------------- answers ----
def answer(question: str, intent: str, f) -> dict:
    c = Cites(f)
    v, d, p = f.values(), f.derived, f.patient
    first = p["name"].split()[0]

    if intent == "fatigue":
        parts = []
        if v.get("HGB") is not None:
            tr = _trend(f, "HGB")
            s = f"Most likely contributor: iron deficiency. Hemoglobin is {_val(f, 'HGB', True)}"
            if tr:
                s += f", down from {tr[0]['value']} at {tr[0]['source']} ({tr[0]['date']})"
            parts.append(s + ".")
            c.add("HGB")
            if tr:
                c.add(text=f"{tr[0]['source']} {tr[0]['date']}")
        iron = [x for x in (("MCV", "MCV"), ("FERRITIN", "ferritin"), ("IRON", "serum iron")) if v.get(x[0]) is not None]
        if iron:
            parts.append("Supporting: " + ", ".join(f"{lbl} {_val(f, code, code == 'FERRITIN')}" for code, lbl in iron)
                         + (f", transferrin saturation {d['tsat']}%" if "tsat" in d else "") + ".")
            for code, _ in iron:
                c.add(code)
        tach = [r for r in f.obs.get("HR", []) if r["value"] > 100]
        if tach:
            parts.append(f"The {tach[0]['source']} visit on {tach[0]['date']} recorded HR {tach[0]['value']}, which fits symptomatic anemia.")
            c.add(text=f"{tach[0]['source']} {tach[0]['date']}")
        if "TSH" in f.missing:
            parts.append(f"No TSH was found in any of the {len(f.links)} hospitals — worth ordering.")
        parts.append("Suggest: CBC with indices, iron panel, TSH; ask about menstrual blood loss.")
        return {"reply": "\n\n".join(parts), "citations": list(c)}

    if intent == "outside":
        outs = f.outside_encounters()
        if not outs:
            return {"reply": "No visits at outside hospitals were found for this patient.", "citations": []}
        local = f.local_dx_codes()
        lines = []
        for e in outs:
            dx = ", ".join(x["description"] for x in e["dx"]) or "no diagnosis recorded"
            new = [x["description"] for x in e["dx"] if x["icd10"] not in local and x["status"] == "active"]
            lines.append(f"• {e['date']} {e['source']} — {e['type']}, {e['description']}: {dx}"
                         + (f" (not on local list: {', '.join(new)})" if new else ""))
            c.add(text=f"{e['source']} {e['type']} {e['date']}")
        return {"reply": f"{len(outs)} outside encounter{'s' if len(outs) > 1 else ''} across "
                         f"{len({e['source'] for e in outs})} hospitals:\n" + "\n".join(lines), "citations": list(c)}

    if intent == "metabolic":
        mets = d.get("metabolic_syndrome") or []
        rows = []
        for (label, ok), code in zip(mets, ["WAIST", "TG", "HDL", "SBP", "FPG"]):
            val = f"{v.get('SBP')}/{v.get('DBP')}" if code == "SBP" else v.get(code)
            rows.append(f"{'✓' if ok else '✗'} {label}: {val if val is not None else 'not on record'}"
                        + (f" ({f.cite(code)})" if f.latest(code) else ""))
            c.add(code)
        met = sum(ok for _, ok in mets)
        return {"reply": f"Metabolic syndrome needs any 3 of 5 criteria. {first} meets {met}:\n" + "\n".join(rows)
                         + ("\n\nCriteria met — treat as high cardiometabolic risk." if met >= 3 else ""),
                "citations": list(c)}

    if intent == "cv":
        if "prevent_cvd10" not in d:
            return {"reply": "PREVENT needs total cholesterol, HDL, systolic BP and creatinine; one of these is missing in all sources.",
                    "citations": []}
        for code in ("TCHOL", "HDL", "SBP", "CREAT"):
            c.add(code)
        fh = f.risk.get("family_history")
        return {"reply": f"AHA PREVENT (base model) for a {p['age']}-year-old {'woman' if p['sex'] == 'F' else 'man'}: "
                         f"10-year total CVD risk {d['prevent_cvd10']}%, 30-year {d['prevent_cvd30']}%.\n\n"
                         f"Inputs: total cholesterol {v['TCHOL']}, HDL {v['HDL']}, SBP {v['SBP']}, eGFR {d['egfr']}, "
                         f"smoking {f.risk.get('smoking', 'unknown')}, no diabetes, no BP or statin therapy."
                         + ((f"\n\nNot captured by PREVENT: family history ({fh.lower()})"
                             + (" and metabolic syndrome — both are risk enhancers."
                                if sum(ok for _, ok in d.get('metabolic_syndrome', [])) >= 3 else " — a risk enhancer."))
                            if fh else ""),
                "citations": list(c)}

    if intent == "plan":
        r = report(f)
        lines = [f"{i}. {name} — {ev}" for i, (_, name, ev) in enumerate(r["conditions"], 1)]
        steps = [f"{g}: " + "; ".join(items) for g, items in r["steps"]]
        for code in f.obs:
            c.add(code)
        return {"reply": "Assessment & Plan (draft)\n" + "\n".join(lines) + "\n\nPlan\n" + "\n".join(steps),
                "citations": list(c)[:6]}

    if intent == "lookup" and f.obs:
        out = []
        for code, rows in f.obs.items():
            r = rows[0]
            s = f"{_n(code)}: {r['value']} {r['unit']} ({r['source']} {r['date']}"
            s += f", {ordinal(r['pct'])} percentile)" if r["pct"] is not None else ")"
            if len(rows) > 1:
                s += " · history: " + " → ".join(f"{x['value']} ({x['source']} {x['date'][:5]})" for x in reversed(rows))
            out.append(s)
            c.add(code)
        for code in f.missing:
            out.append(f"{_n(code)}: not found in any of the {len(f.links)} hospitals")
        return {"reply": "\n".join(out), "citations": list(c)}

    # summary / fallback
    r = report(f)
    top = [name for lk, name, _ in r["conditions"] if lk == "high"]
    for code in ("HGB", "A1C", "SBP"):
        c.add(code)
    return {"reply": f"{p['age']}-year-old {'woman' if p['sex'] == 'F' else 'man'} with records at {len(f.links)} hospitals. "
                     + (f"Merged data points to: {', '.join(top).lower()}. " if top else "")
                     + (" ".join(x.rstrip(".") + "." for x in r["findings"][:2]) if r["findings"] else ""),
            "citations": list(c)}
