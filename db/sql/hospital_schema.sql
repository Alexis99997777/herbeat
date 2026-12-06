-- Identical EHR schema used by every hospital database (the "happy path":
-- all hospitals run the same engine and the same table layout).
CREATE SCHEMA IF NOT EXISTS ehr;
SET search_path = ehr;

CREATE TABLE patients (
  patient_id   text PRIMARY KEY,
  mrn          text NOT NULL UNIQUE,
  first_name   text NOT NULL,
  last_name    text NOT NULL,
  dob          date NOT NULL,
  sex          char(1) NOT NULL CHECK (sex IN ('F','M'))
);

CREATE TABLE encounters (
  encounter_id   text PRIMARY KEY,
  patient_id     text NOT NULL REFERENCES patients,
  encounter_date date NOT NULL,
  encounter_type text NOT NULL,          -- Office Visit, ED, Lab Visit, ...
  provider       text,
  department     text,
  description    text
);

-- Vitals and lab results. code is the shared internal code (HGB, LDL, SBP, ...).
CREATE TABLE observations (
  obs_id       bigserial PRIMARY KEY,
  patient_id   text NOT NULL REFERENCES patients,
  encounter_id text REFERENCES encounters,
  code         text NOT NULL,
  loinc        text,
  name         text NOT NULL,
  value_num    numeric NOT NULL,
  unit         text NOT NULL,
  ref_low      numeric,
  ref_high     numeric,
  observed_at  timestamptz NOT NULL
);
CREATE INDEX ON observations (patient_id, code, observed_at DESC);

CREATE TABLE diagnoses (
  dx_id        bigserial PRIMARY KEY,
  patient_id   text NOT NULL REFERENCES patients,
  encounter_id text REFERENCES encounters,
  icd10        text NOT NULL,
  description  text NOT NULL,
  status       text NOT NULL DEFAULT 'active',
  noted_on     date NOT NULL
);

CREATE TABLE medications (
  med_id      bigserial PRIMARY KEY,
  patient_id  text NOT NULL REFERENCES patients,
  name        text NOT NULL,
  drug_class  text,                       -- antihypertensive, statin, ...
  status      text NOT NULL DEFAULT 'active',
  start_date  date
);

CREATE TABLE social_history (
  patient_id     text PRIMARY KEY REFERENCES patients,
  smoking_status text NOT NULL,           -- never, former, current
  family_history text,
  recorded_on    date NOT NULL
);

-- Read-only role the central hub uses through postgres_fdw.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'hospital_reader') THEN
    CREATE ROLE hospital_reader LOGIN;
  END IF;
END $$;
GRANT USAGE ON SCHEMA ehr TO hospital_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA ehr TO hospital_reader;
