"""SQL shapes the mock SQL model writes. A real model would write these from the
filtered schema; the mock fills templates so the output is predictable.
Every hospital schema has the same tables (happy path), so a cross-hospital
query is a UNION ALL of the same SELECT against uw.*, swedish.*, ..."""


def lit(v) -> str:
    """SQL string literal (values come from our own DB, but quote them properly anyway)."""
    return "'" + str(v).replace("'", "''") + "'"


def identity(hospitals: list[str], local: str, mrn: str) -> str:
    parts = [
        f"""  SELECT {lit(h)}::text AS hospital, p.patient_id, p.mrn, p.first_name, p.last_name, p.dob, p.sex
  FROM {h}.patients AS p, anchor AS a
  WHERE lower(p.last_name) = lower(a.last_name)
    AND (p.dob = a.dob OR lower(p.first_name) = lower(a.first_name))"""
        for h in hospitals
    ]
    return (
        f"WITH anchor AS (\n  SELECT first_name, last_name, dob, sex FROM {local}.patients WHERE mrn = {lit(mrn)}\n)\n"
        + "\n  UNION ALL\n".join(parts)
    )


def observations(links: dict, codes: list[str], sex: str, age_band: str) -> str:
    code_list = ", ".join(lit(c) for c in codes)
    parts = [
        f"""  SELECT {lit(h)}::text AS hospital, o.code, o.value_num, o.unit, o.ref_low, o.ref_high, o.observed_at
  FROM {h}.observations AS o
  WHERE o.patient_id = {lit(pid)} AND o.code IN ({code_list})"""
        for h, pid in links.items()
    ]
    body = "\n  UNION ALL\n".join(parts)
    return f"""WITH obs AS (
{body}
), ranked AS (
  SELECT obs.*, row_number() OVER (PARTITION BY obs.code ORDER BY obs.observed_at DESC) AS rn
  FROM obs
)
SELECT r.hospital, h.display_name AS source, r.code, r.value_num, r.unit,
       r.ref_low, r.ref_high, r.observed_at, r.rn = 1 AS is_latest,
       CASE WHEN r.rn = 1 THEN hub.percentile(r.code, {lit(sex)}, {lit(age_band)}, r.value_num) END AS percentile
FROM ranked AS r
JOIN hub.hospitals AS h ON h.code = r.hospital
ORDER BY r.code, r.observed_at DESC"""


def encounters(links: dict) -> str:
    parts = [
        f"""  SELECT {lit(h)}::text AS hospital, e.encounter_id, e.encounter_date, e.encounter_type, e.provider,
         e.department, e.description, d.icd10, d.description AS dx_description, d.status AS dx_status
  FROM {h}.encounters AS e
  LEFT JOIN {h}.diagnoses AS d ON d.encounter_id = e.encounter_id AND d.patient_id = e.patient_id
  WHERE e.patient_id = {lit(pid)}"""
        for h, pid in links.items()
    ]
    body = "\n  UNION ALL\n".join(parts)
    return f"""SELECT x.*, h.display_name AS source, h.is_local
FROM (
{body}
) AS x
JOIN hub.hospitals AS h ON h.code = x.hospital
ORDER BY x.encounter_date DESC"""


def risk_inputs(links: dict) -> str:
    parts = []
    for h, pid in links.items():
        parts.append(f"""  SELECT {lit(h)}::text AS hospital, 'social'::text AS kind, s.smoking_status AS a, s.family_history AS b, s.recorded_on AS d
  FROM {h}.social_history AS s WHERE s.patient_id = {lit(pid)}""")
        parts.append(f"""  SELECT {lit(h)}::text, 'medication'::text, m.name, m.drug_class, m.start_date
  FROM {h}.medications AS m WHERE m.patient_id = {lit(pid)} AND m.status = 'active'""")
    body = "\n  UNION ALL\n".join(parts)
    return f"""SELECT x.*, h.display_name AS source
FROM (
{body}
) AS x
JOIN hub.hospitals AS h ON h.code = x.hospital"""


def source_counts(links: dict) -> str:
    parts = [
        f"""  SELECT {lit(h)}::text AS hospital,
         (SELECT count(*) FROM {h}.observations AS o WHERE o.patient_id = {lit(pid)})
       + (SELECT count(*) FROM {h}.encounters AS e WHERE e.patient_id = {lit(pid)})
       + (SELECT count(*) FROM {h}.diagnoses AS d WHERE d.patient_id = {lit(pid)}) AS records"""
        for h, pid in links.items()
    ]
    body = "\n  UNION ALL\n".join(parts)
    return f"""SELECT h.code, h.display_name, h.feed_type, h.is_local, coalesce(x.records, 0) AS records
FROM hub.hospitals AS h
LEFT JOIN (
{body}
) AS x ON x.hospital = h.code
ORDER BY h.is_local DESC, h.display_name"""


def derived_percentiles(values: dict, sex: str, age_band: str) -> str:
    cols = ",\n       ".join(
        f"hub.percentile({lit(code)}, {lit(sex)}, {lit(age_band)}, {round(v, 2)}) AS {code.lower()}"
        for code, v in values.items()
    )
    return f"SELECT {cols}"
