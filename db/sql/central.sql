-- Central hub database. Reaches the four hospital databases through
-- postgres_fdw (the "cross-database link"), so one SQL statement can join them.
-- psql variables: fdw_host, fdw_port, agent_password
CREATE EXTENSION IF NOT EXISTS postgres_fdw;

CREATE SCHEMA hub;

CREATE TABLE hub.hospitals (
  code         text PRIMARY KEY,      -- also the schema name of its foreign tables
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

-- One foreign server + schema per hospital: uw.observations, swedish.observations, ...
CREATE SERVER srv_uw        FOREIGN DATA WRAPPER postgres_fdw OPTIONS (host :'fdw_host', port :'fdw_port', dbname 'uw_medicine');
CREATE SERVER srv_swedish   FOREIGN DATA WRAPPER postgres_fdw OPTIONS (host :'fdw_host', port :'fdw_port', dbname 'swedish');
CREATE SERVER srv_evergreen FOREIGN DATA WRAPPER postgres_fdw OPTIONS (host :'fdw_host', port :'fdw_port', dbname 'evergreen');
CREATE SERVER srv_vmason    FOREIGN DATA WRAPPER postgres_fdw OPTIONS (host :'fdw_host', port :'fdw_port', dbname 'virginia_mason');

CREATE USER MAPPING FOR PUBLIC SERVER srv_uw        OPTIONS (user 'hospital_reader', password_required 'false');
CREATE USER MAPPING FOR PUBLIC SERVER srv_swedish   OPTIONS (user 'hospital_reader', password_required 'false');
CREATE USER MAPPING FOR PUBLIC SERVER srv_evergreen OPTIONS (user 'hospital_reader', password_required 'false');
CREATE USER MAPPING FOR PUBLIC SERVER srv_vmason    OPTIONS (user 'hospital_reader', password_required 'false');

CREATE SCHEMA uw;        IMPORT FOREIGN SCHEMA ehr FROM SERVER srv_uw        INTO uw;
CREATE SCHEMA swedish;   IMPORT FOREIGN SCHEMA ehr FROM SERVER srv_swedish   INTO swedish;
CREATE SCHEMA evergreen; IMPORT FOREIGN SCHEMA ehr FROM SERVER srv_evergreen INTO evergreen;
CREATE SCHEMA vmason;    IMPORT FOREIGN SCHEMA ehr FROM SERVER srv_vmason    INTO vmason;

-- Reference population for percentiles. SYNTHETIC: normal / log-normal draws,
-- 2,000 women aged 30-39 per measure. Replace with NHANES-derived values.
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

-- Percent of the reference population below a value (0-100).
CREATE FUNCTION hub.percentile(p_code text, p_sex text, p_age_band text, p_value numeric)
RETURNS numeric LANGUAGE sql STABLE AS $$
  SELECT round(100.0 * avg((value < p_value)::int))
  FROM hub.ref_population
  WHERE code = p_code AND sex = p_sex AND age_band = p_age_band
$$;

-- Read-only role the API connects as.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'agent_reader') THEN
    CREATE ROLE agent_reader LOGIN;
  END IF;
END $$;
ALTER ROLE agent_reader PASSWORD :'agent_password';
GRANT USAGE ON SCHEMA hub, uw, swedish, evergreen, vmason TO agent_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA hub, uw, swedish, evergreen, vmason TO agent_reader;
GRANT EXECUTE ON FUNCTION hub.percentile(text, text, text, numeric) TO agent_reader;
