-- Virginia Mason (outside lab visit). Synthetic data.
SET search_path = ehr;

INSERT INTO patients VALUES
 ('VM-30007','VM0030007','Emily','Carter','1996-04-22','F');

INSERT INTO encounters VALUES
 ('VM-E-1','VM-30007','2026-06-18','Lab Visit','Lab','Laboratory','Lipid panel');

INSERT INTO observations (patient_id,encounter_id,code,loinc,name,value_num,unit,ref_low,ref_high,observed_at) VALUES
 ('VM-30007','VM-E-1','TCHOL','2093-3','Total cholesterol',214,'mg/dL',NULL,199,'2026-06-18 07:45-07'),
 ('VM-30007','VM-E-1','HDL','2085-9','HDL cholesterol',46,'mg/dL',50,NULL,'2026-06-18 07:45-07'),
 ('VM-30007','VM-E-1','LDL','13457-7','LDL cholesterol',138,'mg/dL',NULL,99,'2026-06-18 07:45-07'),
 ('VM-30007','VM-E-1','TG','2571-8','Triglycerides',150,'mg/dL',NULL,149,'2026-06-18 07:45-07');

INSERT INTO diagnoses (patient_id,encounter_id,icd10,description,status,noted_on) VALUES
 ('VM-30007','VM-E-1','Z13.220','Screening for lipid disorders','resolved','2026-06-18');
