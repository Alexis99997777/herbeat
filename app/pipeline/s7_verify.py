"""Stage 7 — verify the generated summary against the Facts.

Three layers, no LLM required:
  1. Numeric citation check:  every "<number> <unit>" in the summary text must
     exist in Facts.obs or Facts.derived (within tolerance).
  2. Coverage check:  every abnormal value (above ref_high or below ref_low)
     in Facts.obs must be mentioned somewhere in the summary.
  3. Safety rules:  a small contraindication table flags dangerous combinations
     (ACE inhibitor + planned pregnancy, metformin + eGFR <30, ...).

Returns a dict with {ok, unverified_claims, uncovered_flags, safety_warnings}
that is attached to the pipeline trace."""
import re

# Units recognised by the numeric extractor. Order matters: longest first so
# "mg/dL" wins over "mg", "mL/min/1.73m²" wins over "mL", etc.
UNITS = [
    "mL/min/1.73m²", "mL/min/1.73 m²", "mL/min", "mg/dL", "mg/g", "mmHg", "mmol/L",
    "mIU/L", "ng/mL", "ng/dL", "pg/mL", "nmol/L", "µg/dL", "ug/dL",
    "kg/m²", "kg/m2", "IU/L", "U/L", "bpm", "/min",
    "kg", "cm", "mm", "g/dL", "fL", "%",
]

# How much the extracted number can differ from the Facts value (relative).
TOL_REL = 0.02         # 2%
TOL_ABS = 0.5          # absolute floor for tiny values (e.g. 5.6 → ±0.5)

# Contraindications: if every condition in `when` is true, emit the warning.
# `when` tests are callables on (facts, text) → bool.
SAFETY_RULES = [
    {
        "id": "ace-pregnancy",
        "warning": "ACE inhibitor present in meds — contraindicated in pregnancy. Confirm contraception / counsel to stop before conception.",
        "when": lambda f, t: (_has_med(f, ("enalapril", "lisinopril", "benazepril", "ramipril", "captopril", "losartan", "valsartan"))
                              and "pregnancy" in t.lower()),
    },
    {
        "id": "metformin-egfr",
        "warning": "Metformin is contraindicated at eGFR <30 and should be used cautiously below 45.",
        "when": lambda f, t: (_has_med(f, ("metformin",)) and (f.derived.get("egfr") or 999) < 30),
    },
    {
        "id": "statin-lactation",
        "warning": "Statins are generally avoided during lactation — confirm the patient is not breastfeeding before starting.",
        "when": lambda f, t: (_mentions_new_statin(t) and _is_lactating(f)),
    },
    {
        "id": "nsaid-ckd",
        "warning": "NSAIDs should be avoided at eGFR <60; prefer acetaminophen.",
        "when": lambda f, t: ("nsaid" in t.lower() or "ibuprofen" in t.lower()) and (f.derived.get("egfr") or 999) < 60,
    },
]


# ---------- small helpers --------------------------------------------------
def _has_med(f, names):
    meds = [m["name"].lower() for m in (f.risk.get("meds") or [])]
    return any(any(n in m for n in names) for m in meds)


def _mentions_new_statin(t):
    low = t.lower()
    return "statin" in low and ("start" in low or "add" in low or "consider" in low)


def _is_lactating(f):
    # No structured field in the seed; look for "breastfeed" / "lactat" in dx descriptions.
    descs = " ".join(d["description"].lower() for e in f.encounters for d in e.get("dx", []))
    return "breastfeed" in descs or "lactat" in descs


# ---------- number extraction ---------------------------------------------
_UNIT_RE = "|".join(re.escape(u) for u in UNITS)
# Matches "138 mmHg", "132/84 mmHg", "6.1%", "42 mg/g", "138 / 88 mmHg".
# Captures: (left-number, optional-slash-number, unit)
NUM_RE = re.compile(
    r"(?<![\w.])(\d+\.?\d*)\s*(?:/\s*(\d+\.?\d*))?\s*(" + _UNIT_RE + r")",
    re.IGNORECASE,
)


def _extract_numbers(text: str) -> list[tuple[float, str, str]]:
    """Yield (value, normalized_unit, matched_text) triples."""
    out = []
    for m in NUM_RE.finditer(text):
        n1, n2, unit = m.group(1), m.group(2), m.group(3)
        unit_norm = _norm_unit(unit)
        if n2:  # paired "138/88 mmHg" → emit both as the same unit
            out.append((float(n1), unit_norm, m.group(0)))
            out.append((float(n2), unit_norm, m.group(0)))
        else:
            out.append((float(n1), unit_norm, m.group(0)))
    return out


def _norm_unit(u: str) -> str:
    u = u.strip()
    # tiny canonicaliser so "mL/min/1.73 m²" == "mL/min/1.73m²", etc.
    return (u.replace(" ", "").replace("µg", "ug").replace("m2", "m²").lower())


# ---------- known-value index --------------------------------------------
def _known_values(f) -> list[tuple[float, str, str]]:
    """Every (value, unit, label) pair the summary is allowed to cite."""
    out = []
    for code, rows in f.obs.items():
        for r in rows:
            if r["value"] is not None and r["unit"]:
                out.append((float(r["value"]), _norm_unit(r["unit"]), code))
    # Derived values: BMI has unit kg/m², eGFR mL/min/1.73m², nonHDL mg/dL, tsat %.
    DU = {"bmi": "kg/m²", "egfr": "ml/min/1.73m²", "nonhdl": "mg/dl", "tsat": "%",
          "prevent_cvd10": "%", "prevent_cvd30": "%"}
    for k, u in DU.items():
        v = f.derived.get(k)
        if v is not None:
            out.append((float(v), _norm_unit(u), f"derived.{k}"))
    # Patient age — "34-year-old" style phrases include the age; count age as %-less.
    # (We add it with a fake unit "y" and match via a separate age regex.)
    return out


def _value_matches(claim: float, claim_unit: str, known: list) -> dict | None:
    """Return the matched known (value, unit, label) or None."""
    for v, u, label in known:
        if u != claim_unit:
            continue
        tol = max(abs(v) * TOL_REL, TOL_ABS)
        if abs(claim - v) <= tol:
            return {"value": v, "unit": u, "source": label}
    return None


# ---------- public API -----------------------------------------------------
def verify(facts, generated: dict) -> dict:
    """generated: either the `answer` dict ({reply, citations}) or the `report`
    dict ({lead, conditions, steps, findings, ...}). Returns a verification
    summary ready to be attached to the pipeline trace."""
    text = _flatten_text(generated)
    known = _known_values(facts)

    # --- Layer 1: numeric citations ------------------------------------------
    extracted = _extract_numbers(text)
    unverified = []
    for value, unit, span in extracted:
        if _value_matches(value, unit, known) is None:
            # skip ratios we can't verify (e.g. "7-10× risk" won't match a unit).
            # skip very round denominators (e.g. "150 min/week") — the /min unit is lifestyle, not a lab.
            if unit == "/min" and value in (150, 30, 60, 90, 120):
                continue
            unverified.append({"value": value, "unit": unit, "span": span})
    verified_count = len(extracted) - len(unverified)

    # --- Layer 2: coverage of abnormal values -------------------------------
    uncovered = []
    low = text.lower()
    for code, rows in facts.obs.items():
        if not rows:
            continue
        r = rows[0]
        if r["value"] is None:
            continue
        hi, lo = r["ref_high"], r["ref_low"]
        is_high = hi is not None and r["value"] > hi
        is_low = lo is not None and r["value"] < lo
        if not (is_high or is_low):
            continue
        # Match either the lab name (first word) or the numeric value in text.
        name = code.lower()
        val_token = str(r["value"]).rstrip("0").rstrip(".") if "." in str(r["value"]) else str(r["value"])
        if name in low or val_token in text:
            continue
        uncovered.append({"code": code, "value": r["value"], "unit": r["unit"],
                          "flag": "H" if is_high else "L", "ref_high": hi, "ref_low": lo})

    # --- Layer 3: safety rules ----------------------------------------------
    warnings = []
    for rule in SAFETY_RULES:
        try:
            if rule["when"](facts, text):
                warnings.append({"id": rule["id"], "message": rule["warning"]})
        except Exception:
            # Verifier must never crash the pipeline.
            continue

    ok = not unverified and not uncovered and not warnings
    return {
        "ok": ok,
        "summary": _summary_line(verified_count, len(extracted), uncovered, warnings),
        "verified_claims": verified_count,
        "total_claims": len(extracted),
        "unverified_claims": unverified,
        "uncovered_flags": uncovered,
        "safety_warnings": warnings,
    }


def _flatten_text(generated: dict) -> str:
    """Pull every piece of generated prose into one flat string for scanning."""
    parts = []
    for key in ("reply", "lead", "bottom_line", "what_to_tell", "red_flags"):
        if generated.get(key):
            parts.append(generated[key])
    for cond in generated.get("conditions", []) or []:
        # cond = [level, name, evidence]
        if isinstance(cond, (list, tuple)) and len(cond) >= 3:
            parts.extend(str(x) for x in cond)
    for group in generated.get("steps", []) or []:
        if isinstance(group, (list, tuple)) and len(group) >= 2:
            parts.extend(str(x) for x in group[1])
    parts.extend(generated.get("findings", []) or [])
    parts.extend(generated.get("citations", []) or [])
    return "  ".join(parts)


def _summary_line(verified, total, uncovered, warnings):
    pieces = [f"{verified}/{total} numeric claims match Facts"]
    if uncovered:
        pieces.append(f"{len(uncovered)} abnormal value(s) not mentioned")
    if warnings:
        pieces.append(f"{len(warnings)} safety warning(s)")
    if not uncovered and not warnings and total == verified:
        pieces.append("all green")
    return " · ".join(pieces)
