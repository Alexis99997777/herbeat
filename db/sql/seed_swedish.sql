-- Swedish (outside hospital: emergency department visit). Synthetic data.
SET search_path = ehr;

INSERT INTO patients VALUES
 ('SW-88120','S0098812','Emily','Carter','1996-04-22','F'),
 ('SW-88121','S0098813','Emilia','Carter','1996-04-22','F');   -- near-miss, must NOT be linked

INSERT INTO encounters VALUES
 ('SW-E-1','SW-88120','2026-10-03','ED','Chen, Linda MD','Emergency Medicine','Palpitations, dizziness');

INSERT INTO observations (patient_id,encounter_id,code,loinc,name,value_num,unit,ref_low,ref_high,observed_at) VALUES
 ('SW-88120','SW-E-1','HR','8867-4','Heart rate',112,'bpm',60,100,'2026-10-03 21:14-07'),
 ('SW-88120','SW-E-1','SBP','8480-6','Systolic blood pressure',128,'mmHg',NULL,119,'2026-10-03 21:14-07'),
 ('SW-88120','SW-E-1','DBP','8462-4','Diastolic blood pressure',80,'mmHg',NULL,79,'2026-10-03 21:14-07'),
 ('SW-88120','SW-E-1','HGB','718-7','Hemoglobin',10.4,'g/dL',12.0,15.5,'2026-10-03 21:40-07'),
 ('SW-88120','SW-E-1','MCV','787-2','Mean corpuscular volume',74,'fL',80,100,'2026-10-03 21:40-07'),
 ('SW-88120','SW-E-1','CREAT','2160-0','Creatinine',0.78,'mg/dL',0.51,0.95,'2026-10-03 21:40-07'),
 ('SW-88120','SW-E-1','TROP','89579-7','Troponin I, high-sensitivity',3,'ng/L',NULL,14,'2026-10-03 21:40-07');

INSERT INTO diagnoses (patient_id,encounter_id,icd10,description,status,noted_on) VALUES
 ('SW-88120','SW-E-1','R00.2','Palpitations','active','2026-10-03'),
 ('SW-88120','SW-E-1','D64.9','Anemia, unspecified','active','2026-10-03');
