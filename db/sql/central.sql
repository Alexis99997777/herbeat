-- UW Medicine portal database. At init time, data is pulled from the four
-- hospital feeds via postgres_fdw and **materialised** into a single `portal`
-- schema. Patient identity is resolved once during ingestion, so the runtime
-- API never needs to join across hospitals — it just filters by patient_id.
-- psql variables: fdw_host, fdw_port, agent_password

CREATE EXTENSION IF NOT EXISTS postgres_fdw;

CREATE SCHEMA hub;

CREATE TABLE hub.hospitals (
  code         text PRIMARY KEY,      -- value stored in portal.*.source_hospital
  display_name text NOT NULL,
  dbname       text NOT NULL,
  feed_type    text NOT NULL,
  is_local     boolean NOT NULL DEFAULT false
);
INSERT INTO hub.hospitals VALUES
 ('uw',        'UW Medicine',     'uw_medicine',    'Local EHR · FHIR R4',          true),
 ('swedish',   'Swedish',         'swedish',        'Health information exchange',  false),
 ('evergreen', 'EvergreenHealth', 'evergreen',      'CCD document feed',            false),
 ('vmason',    'Virginia Mason',  'virginia_mason', 'Health information exchange',  false);

-- --- ingestion: fdw → local staging schemas ---------------------------------
-- The foreign imports exist only for the init-time data pull. Runtime queries
-- never touch srv_* or the _ingest_* schemas — the role grant at the bottom
-- of this file ensures that.

CREATE SERVER srv_uw        FOREIGN DATA WRAPPER postgres_fdw OPTIONS (host :'fdw_host', port :'fdw_port', dbname 'uw_medicine');
CREATE SERVER srv_swedish   FOREIGN DATA WRAPPER postgres_fdw OPTIONS (host :'fdw_host', port :'fdw_port', dbname 'swedish');
CREATE SERVER srv_evergreen FOREIGN DATA WRAPPER postgres_fdw OPTIONS (host :'fdw_host', port :'fdw_port', dbname 'evergreen');
CREATE SERVER srv_vmason    FOREIGN DATA WRAPPER postgres_fdw OPTIONS (host :'fdw_host', port :'fdw_port', dbname 'virginia_mason');

CREATE USER MAPPING FOR PUBLIC SERVER srv_uw        OPTIONS (user 'hospital_reader', password_required 'false');
CREATE USER MAPPING FOR PUBLIC SERVER srv_swedish   OPTIONS (user 'hospital_reader', password_required 'false');
CREATE USER MAPPING FOR PUBLIC SERVER srv_evergreen OPTIONS (user 'hospital_reader', password_required 'false');
CREATE USER MAPPING FOR PUBLIC SERVER srv_vmason    OPTIONS (user 'hospital_reader', password_required 'false');

CREATE SCHEMA _ingest_uw;        IMPORT FOREIGN SCHEMA ehr FROM SERVER srv_uw        INTO _ingest_uw;
CREATE SCHEMA _ingest_swedish;   IMPORT FOREIGN SCHEMA ehr FROM SERVER srv_swedish   INTO _ingest_swedish;
CREATE SCHEMA _ingest_evergreen; IMPORT FOREIGN SCHEMA ehr FROM SERVER srv_evergreen INTO _ingest_evergreen;
CREATE SCHEMA _ingest_vmason;    IMPORT FOREIGN SCHEMA ehr FROM SERVER srv_vmason    INTO _ingest_vmason;

-- --- portal: the single schema the runtime API reads from -------------------

CREATE SCHEMA portal;

-- Identity resolution (what used to be s1_patient at query time). UW is the
-- authoritative patient_id; matches to other hospitals are deterministic:
-- same first+last+dob+sex. Done once, here.
CREATE TABLE portal._identity_map (
  source_hospital    text NOT NULL,
  source_patient_id  text NOT NULL,
  patient_id         text NOT NULL,           -- the canonical portal patient_id
  PRIMARY KEY (source_hospital, source_patient_id)
);

INSERT INTO portal._identity_map
SELECT 'uw', p.patient_id, p.patient_id FROM _ingest_uw.patients p;

INSERT INTO portal._identity_map
SELECT 'swedish', sp.patient_id, up.patient_id
FROM _ingest_swedish.patients sp
JOIN _ingest_uw.patients up
  ON lower(sp.first_name) = lower(up.first_name)
 AND lower(sp.last_name)  = lower(up.last_name)
 AND sp.dob = up.dob
 AND sp.sex = up.sex;

INSERT INTO portal._identity_map
SELECT 'evergreen', ep.patient_id, up.patient_id
FROM _ingest_evergreen.patients ep
JOIN _ingest_uw.patients up
  ON lower(ep.first_name) = lower(up.first_name)
 AND lower(ep.last_name)  = lower(up.last_name)
 AND ep.dob = up.dob
 AND ep.sex = up.sex;

INSERT INTO portal._identity_map
SELECT 'vmason', vp.patient_id, up.patient_id
FROM _ingest_vmason.patients vp
JOIN _ingest_uw.patients up
  ON lower(vp.first_name) = lower(up.first_name)
 AND lower(vp.last_name)  = lower(up.last_name)
 AND vp.dob = up.dob
 AND vp.sex = up.sex;

-- Canonical patient record (UW Medicine owns identity).
CREATE TABLE portal.patients (
  patient_id text PRIMARY KEY,
  mrn        text NOT NULL,
  first_name text NOT NULL,
  last_name  text NOT NULL,
  dob        date NOT NULL,
  sex        char(1) NOT NULL CHECK (sex IN ('F','M'))
);
INSERT INTO portal.patients
SELECT patient_id, mrn, first_name, last_name, dob, sex FROM _ingest_uw.patients;

-- Unified clinical tables. Each row carries source_hospital for display /
-- audit; encounter_id is prefixed with source_hospital to avoid collisions.
CREATE TABLE portal.encounters (
  encounter_id    text PRIMARY KEY,
  patient_id      text NOT NULL REFERENCES portal.patients,
  source_hospital text NOT NULL,
  encounter_date  date NOT NULL,
  encounter_type  text NOT NULL,
  provider        text,
  department      text,
  description     text
);
INSERT INTO portal.encounters
SELECT src || '-' || e.encounter_id, im.patient_id, src,
       e.encounter_date, e.encounter_type, e.provider, e.department, e.description
FROM (
  SELECT 'uw'::text AS src, * FROM _ingest_uw.encounters UNION ALL
  SELECT 'swedish',          * FROM _ingest_swedish.encounters UNION ALL
  SELECT 'evergreen',        * FROM _ingest_evergreen.encounters UNION ALL
  SELECT 'vmason',           * FROM _ingest_vmason.encounters
) e
JOIN portal._identity_map im ON im.source_hospital = e.src AND im.source_patient_id = e.patient_id;
CREATE INDEX ON portal.encounters (patient_id, encounter_date DESC);

CREATE TABLE portal.observations (
  obs_id          bigserial PRIMARY KEY,
  patient_id      text NOT NULL REFERENCES portal.patients,
  encounter_id    text REFERENCES portal.encounters,
  source_hospital text NOT NULL,
  code            text NOT NULL,
  loinc           text,
  name            text NOT NULL,
  value_num       numeric NOT NULL,
  unit            text NOT NULL,
  ref_low         numeric,
  ref_high        numeric,
  observed_at     timestamptz NOT NULL
);
INSERT INTO portal.observations (patient_id, encounter_id, source_hospital, code, loinc, name, value_num, unit, ref_low, ref_high, observed_at)
SELECT im.patient_id, o.src || '-' || o.encounter_id, o.src,
       o.code, o.loinc, o.name, o.value_num, o.unit, o.ref_low, o.ref_high, o.observed_at
FROM (
  SELECT 'uw'::text AS src, * FROM _ingest_uw.observations UNION ALL
  SELECT 'swedish',          * FROM _ingest_swedish.observations UNION ALL
  SELECT 'evergreen',        * FROM _ingest_evergreen.observations UNION ALL
  SELECT 'vmason',           * FROM _ingest_vmason.observations
) o
JOIN portal._identity_map im ON im.source_hospital = o.src AND im.source_patient_id = o.patient_id;
CREATE INDEX ON portal.observations (patient_id, code, observed_at DESC);

CREATE TABLE portal.diagnoses (
  dx_id           bigserial PRIMARY KEY,
  patient_id      text NOT NULL REFERENCES portal.patients,
  encounter_id    text REFERENCES portal.encounters,
  source_hospital text NOT NULL,
  icd10           text NOT NULL,
  description     text NOT NULL,
  status          text NOT NULL DEFAULT 'active',
  noted_on        date NOT NULL
);
INSERT INTO portal.diagnoses (patient_id, encounter_id, source_hospital, icd10, description, status, noted_on)
SELECT im.patient_id, d.src || '-' || d.encounter_id, d.src,
       d.icd10, d.description, d.status, d.noted_on
FROM (
  SELECT 'uw'::text AS src, * FROM _ingest_uw.diagnoses UNION ALL
  SELECT 'swedish',          * FROM _ingest_swedish.diagnoses UNION ALL
  SELECT 'evergreen',        * FROM _ingest_evergreen.diagnoses UNION ALL
  SELECT 'vmason',           * FROM _ingest_vmason.diagnoses
) d
JOIN portal._identity_map im ON im.source_hospital = d.src AND im.source_patient_id = d.patient_id;
CREATE INDEX ON portal.diagnoses (patient_id, noted_on DESC);

CREATE TABLE portal.medications (
  med_id          bigserial PRIMARY KEY,
  patient_id      text NOT NULL REFERENCES portal.patients,
  source_hospital text NOT NULL,
  name            text NOT NULL,
  drug_class      text,
  status          text NOT NULL DEFAULT 'active',
  start_date      date
);
INSERT INTO portal.medications (patient_id, source_hospital, name, drug_class, status, start_date)
SELECT im.patient_id, m.src, m.name, m.drug_class, m.status, m.start_date
FROM (
  SELECT 'uw'::text AS src, * FROM _ingest_uw.medications UNION ALL
  SELECT 'swedish',          * FROM _ingest_swedish.medications UNION ALL
  SELECT 'evergreen',        * FROM _ingest_evergreen.medications UNION ALL
  SELECT 'vmason',           * FROM _ingest_vmason.medications
) m
JOIN portal._identity_map im ON im.source_hospital = m.src AND im.source_patient_id = m.patient_id;
CREATE INDEX ON portal.medications (patient_id);

CREATE TABLE portal.social_history (
  social_id       bigserial PRIMARY KEY,
  patient_id      text NOT NULL REFERENCES portal.patients,
  source_hospital text NOT NULL,
  smoking_status  text NOT NULL,
  family_history  text,
  recorded_on     date NOT NULL
);
INSERT INTO portal.social_history (patient_id, source_hospital, smoking_status, family_history, recorded_on)
SELECT im.patient_id, s.src, s.smoking_status, s.family_history, s.recorded_on
FROM (
  SELECT 'uw'::text AS src, * FROM _ingest_uw.social_history UNION ALL
  SELECT 'swedish',          * FROM _ingest_swedish.social_history UNION ALL
  SELECT 'evergreen',        * FROM _ingest_evergreen.social_history UNION ALL
  SELECT 'vmason',           * FROM _ingest_vmason.social_history
) s
JOIN portal._identity_map im ON im.source_hospital = s.src AND im.source_patient_id = s.patient_id;
CREATE INDEX ON portal.social_history (patient_id, recorded_on DESC);

-- Report corpus for RAG: the free-text clinical content ingested alongside
-- structured data. For the local demo this stays empty; a real deployment
-- populates it from the HIE document feeds. search_reports() in the API
-- reads this table (and a chunk/embedding sibling that an ingestion job owns).
CREATE TABLE portal.reports (
  report_id       text PRIMARY KEY,
  patient_id      text NOT NULL REFERENCES portal.patients,
  source_hospital text NOT NULL,
  report_type     text NOT NULL,
  report_date     date NOT NULL,
  title           text,
  body            text NOT NULL
);
CREATE INDEX ON portal.reports (patient_id, report_date DESC);

-- --- reference percentile population ---------------------------------------

CREATE TABLE hub.ref_population (
  code     text NOT NULL,
  sex      char(1) NOT NULL,
  age_band text NOT NULL,
  value    numeric NOT NULL
);
SELECT setseed(0.42) \gset
INSERT INTO hub.ref_population (code, sex, age_band, value)
SELECT d.code, 'F', '30-39',
       round((CASE WHEN d.lognormal THEN exp(ln(d.mu) + d.sigma * g.z) ELSE d.mu + d.sigma * g.z END)::numeric, 2)
FROM (VALUES
  ('BMI', 29.0, 7.2, false), ('WEIGHT', 77, 19, false), ('WAIST', 92, 15, false),
  ('SBP', 114, 12, false),   ('DBP', 74, 9, false),     ('HR', 76, 11, false),
  ('TCHOL', 190, 36, false), ('HDL', 58, 15, false),    ('LDL', 112, 32, false),
  ('TG', 100, 0.5, true),    ('FPG', 94, 11, false),    ('A1C', 5.35, 0.42, false),
  ('HGB', 13.2, 1.2, false), ('MCV', 89, 5, false),     ('FERRITIN', 45, 0.8, true),
  ('IRON', 85, 30, false),   ('TIBC', 330, 50, false),  ('CREAT', 0.72, 0.13, false),
  ('NONHDL', 132, 36, false)
) AS d(code, mu, sigma, lognormal)
CROSS JOIN LATERAL (
  SELECT sqrt(-2 * ln(1 - random())) * cos(2 * pi() * random()) AS z
  FROM generate_series(1, 2000) WHERE d.code IS NOT NULL
) AS g;
CREATE INDEX ON hub.ref_population (code, sex, age_band, value);

CREATE FUNCTION hub.percentile(p_code text, p_sex text, p_age_band text, p_value numeric)
RETURNS numeric LANGUAGE sql STABLE AS $$
  SELECT round(100.0 * avg((value < p_value)::int))
  FROM hub.ref_population
  WHERE code = p_code AND sex = p_sex AND age_band = p_age_band
$$;

-- --- runtime role: portal + hub only ---------------------------------------
-- agent_reader is the API's connection role. It cannot see the _ingest_*
-- staging schemas or any fdw servers — the runtime path is portal + hub.

DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'agent_reader') THEN
    CREATE ROLE agent_reader LOGIN;
  END IF;
END $$;
ALTER ROLE agent_reader PASSWORD :'agent_password';
GRANT USAGE ON SCHEMA portal, hub TO agent_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA portal, hub TO agent_reader;
GRANT EXECUTE ON FUNCTION hub.percentile(text, text, text, numeric) TO agent_reader;
