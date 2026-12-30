"""SQL shapes the mock SQL model writes. A real model would write these from the
filtered schema; the mock fills templates so the output is predictable.

All queries run against a single `portal` schema. `source_hospital` is a column
on every clinical table — joined with `hub.hospitals` for the display name — so
runtime code never needs to know that the data originally came from four
different hospital feeds. Each query filters by patient_id."""


def lit(v) -> str:
    """SQL string literal (values come from our own DB, but quote them properly anyway)."""
    return "'" + str(v).replace("'", "''") + "'"


def observations(patient_id: str, codes: list[str], sex: str, age_band: str) -> str:
    code_list = ", ".join(lit(c) for c in codes)
    pid = lit(patient_id)
    return f"""WITH ranked AS (
  SELECT o.source_hospital, o.code, o.value_num, o.unit, o.ref_low, o.ref_high, o.observed_at,
         row_number() OVER (PARTITION BY o.code ORDER BY o.observed_at DESC) AS rn
  FROM portal.observations AS o
  WHERE o.patient_id = {pid} AND o.code IN ({code_list})
)
SELECT r.source_hospital AS hospital, h.display_name AS source,
       r.code, r.value_num, r.unit, r.ref_low, r.ref_high, r.observed_at,
       r.rn = 1 AS is_latest,
       CASE WHEN r.rn = 1 THEN hub.percentile(r.code, {lit(sex)}, {lit(age_band)}, r.value_num) END AS percentile
FROM ranked AS r
JOIN hub.hospitals AS h ON h.code = r.source_hospital
ORDER BY r.code, r.observed_at DESC"""


def encounters(patient_id: str) -> str:
    pid = lit(patient_id)
    return f"""SELECT e.source_hospital AS hospital, h.display_name AS source, h.is_local,
       e.encounter_id, e.encounter_date, e.encounter_type, e.provider,
       e.department, e.description,
       d.icd10, d.description AS dx_description, d.status AS dx_status
FROM portal.encounters AS e
JOIN hub.hospitals AS h ON h.code = e.source_hospital
LEFT JOIN portal.diagnoses AS d
       ON d.encounter_id = e.encounter_id AND d.patient_id = e.patient_id
WHERE e.patient_id = {pid}
ORDER BY e.encounter_date DESC"""


def risk_inputs(patient_id: str) -> str:
    pid = lit(patient_id)
    return f"""WITH combined AS (
  SELECT s.source_hospital AS hospital, 'social'::text AS kind,
         s.smoking_status AS a, s.family_history AS b, s.recorded_on AS d
  FROM portal.social_history AS s
  WHERE s.patient_id = {pid}
  UNION ALL
  SELECT m.source_hospital, 'medication'::text,
         m.name, m.drug_class, m.start_date
  FROM portal.medications AS m
  WHERE m.patient_id = {pid} AND m.status = 'active'
)
SELECT c.*, h.display_name AS source
FROM combined AS c
JOIN hub.hospitals AS h ON h.code = c.hospital"""


def source_counts(patient_id: str) -> str:
    pid = lit(patient_id)
    return f"""WITH per_hospital AS (
  SELECT source_hospital AS code, count(*) AS n FROM portal.observations
   WHERE patient_id = {pid} GROUP BY source_hospital
  UNION ALL
  SELECT source_hospital, count(*) FROM portal.encounters
   WHERE patient_id = {pid} GROUP BY source_hospital
  UNION ALL
  SELECT source_hospital, count(*) FROM portal.diagnoses
   WHERE patient_id = {pid} GROUP BY source_hospital
)
SELECT h.code, h.display_name, h.feed_type, h.is_local,
       coalesce(sum(p.n), 0)::bigint AS records
FROM hub.hospitals AS h
LEFT JOIN per_hospital AS p ON p.code = h.code
GROUP BY h.code, h.display_name, h.feed_type, h.is_local
ORDER BY h.is_local DESC, h.display_name"""


def derived_percentiles(values: dict, sex: str, age_band: str) -> str:
    cols = ",\n       ".join(
        f"hub.percentile({lit(code)}, {lit(sex)}, {lit(age_band)}, {round(v, 2)}) AS {code.lower()}"
        for code, v in values.items()
    )
    return f"SELECT {cols}"
