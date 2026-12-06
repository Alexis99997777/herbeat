-- EvergreenHealth (outside women's clinic). Synthetic data.
SET search_path = ehr;

INSERT INTO patients VALUES
 ('EV-5521','E-55210','Emily','Carter','1996-04-22','F');

INSERT INTO encounters VALUES
 ('EV-E-1','EV-5521','2026-03-10','Office Visit','Ortiz, Maria MD','Women''s Care','Irregular menses'),
 ('EV-E-2','EV-5521','2026-08-14','Office Visit','Ortiz, Maria MD','Women''s Care','PCOS follow-up');

INSERT INTO observations (patient_id,encounter_id,code,loinc,name,value_num,unit,ref_low,ref_high,observed_at) VALUES
 ('EV-5521','EV-E-1','A1C','4548-4','Hemoglobin A1c',5.9,'%',NULL,5.6,'2026-03-10 10:00-07'),
 ('EV-5521','EV-E-1','FERRITIN','2276-4','Ferritin',18,'ng/mL',15,150,'2026-03-10 10:00-07'),
 ('EV-5521','EV-E-1','HGB','718-7','Hemoglobin',11.5,'g/dL',12.0,15.5,'2026-03-10 10:00-07'),
 ('EV-5521','EV-E-2','A1C','4548-4','Hemoglobin A1c',6.1,'%',NULL,5.6,'2026-08-14 10:20-07'),
 ('EV-5521','EV-E-2','FPG','1558-6','Fasting glucose',108,'mg/dL',70,99,'2026-08-14 10:20-07'),
 ('EV-5521','EV-E-2','FERRITIN','2276-4','Ferritin',9,'ng/mL',15,150,'2026-08-14 10:20-07'),
 ('EV-5521','EV-E-2','IRON','2498-4','Serum iron',38,'µg/dL',50,170,'2026-08-14 10:20-07'),
 ('EV-5521','EV-E-2','TIBC','2500-7','Total iron binding capacity',450,'µg/dL',250,425,'2026-08-14 10:20-07');

INSERT INTO diagnoses (patient_id,encounter_id,icd10,description,status,noted_on) VALUES
 ('EV-5521','EV-E-1','N92.6','Irregular menstruation','active','2026-03-10'),
 ('EV-5521','EV-E-2','E28.2','Polycystic ovary syndrome','active','2026-08-14');
