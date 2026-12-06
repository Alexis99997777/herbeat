-- UW Medicine (the local EHR the clinician is working in). Synthetic data.
SET search_path = ehr;

INSERT INTO patients VALUES
 ('UW-1001','004417285','Emily','Carter','1996-04-22','F'),
 ('UW-1002','004417311','Emily','Carter','1988-02-11','F'),   -- same name, different person
 ('UW-1003','004402190','Daniel','Reyes','1974-03-14','M');

INSERT INTO encounters VALUES
 ('UW-E-1','UW-1001','2025-11-20','Office Visit','Natarajan, Priya MD','Internal Medicine','Annual exam'),
 ('UW-E-2','UW-1001','2026-05-02','Office Visit','Natarajan, Priya MD','Internal Medicine','Elevated blood pressure'),
 ('UW-E-3','UW-1001','2026-12-05','Office Visit','Natarajan, Priya MD','Internal Medicine','Fatigue; annual exam'),
 ('UW-E-9','UW-1002','2026-09-01','Office Visit','Lee, Grace MD','Family Medicine','Sinusitis');

INSERT INTO observations (patient_id,encounter_id,code,loinc,name,value_num,unit,ref_low,ref_high,observed_at) VALUES
 -- 2025-11-20 annual exam
 ('UW-1001','UW-E-1','HEIGHT','8302-2','Height',165.3,'cm',NULL,NULL,'2025-11-20 09:10-08'),
 ('UW-1001','UW-E-1','WEIGHT','29463-7','Weight',73.5,'kg',NULL,NULL,'2025-11-20 09:10-08'),
 ('UW-1001','UW-E-1','SBP','8480-6','Systolic blood pressure',124,'mmHg',NULL,119,'2025-11-20 09:12-08'),
 ('UW-1001','UW-E-1','DBP','8462-4','Diastolic blood pressure',78,'mmHg',NULL,79,'2025-11-20 09:12-08'),
 ('UW-1001','UW-E-1','A1C','4548-4','Hemoglobin A1c',5.7,'%',NULL,5.6,'2025-11-20 10:30-08'),
 ('UW-1001','UW-E-1','HGB','718-7','Hemoglobin',12.6,'g/dL',12.0,15.5,'2025-11-20 10:30-08'),
 ('UW-1001','UW-E-1','FERRITIN','2276-4','Ferritin',31,'ng/mL',15,150,'2025-11-20 10:30-08'),
 ('UW-1001','UW-E-1','TCHOL','2093-3','Total cholesterol',198,'mg/dL',NULL,199,'2025-11-20 10:30-08'),
 ('UW-1001','UW-E-1','HDL','2085-9','HDL cholesterol',48,'mg/dL',50,NULL,'2025-11-20 10:30-08'),
 ('UW-1001','UW-E-1','LDL','13457-7','LDL cholesterol',121,'mg/dL',NULL,99,'2025-11-20 10:30-08'),
 ('UW-1001','UW-E-1','TG','2571-8','Triglycerides',145,'mg/dL',NULL,149,'2025-11-20 10:30-08'),
 -- 2026-05-02 BP follow-up
 ('UW-1001','UW-E-2','WEIGHT','29463-7','Weight',74.9,'kg',NULL,NULL,'2026-05-02 08:40-07'),
 ('UW-1001','UW-E-2','SBP','8480-6','Systolic blood pressure',130,'mmHg',NULL,119,'2026-05-02 08:42-07'),
 ('UW-1001','UW-E-2','DBP','8462-4','Diastolic blood pressure',82,'mmHg',NULL,79,'2026-05-02 08:42-07'),
 -- 2026-12-05 today
 ('UW-1001','UW-E-3','HEIGHT','8302-2','Height',165.3,'cm',NULL,NULL,'2026-12-05 09:05-08'),
 ('UW-1001','UW-E-3','WEIGHT','29463-7','Weight',76.2,'kg',NULL,NULL,'2026-12-05 09:05-08'),
 ('UW-1001','UW-E-3','WAIST','8280-0','Waist circumference',89,'cm',NULL,88,'2026-12-05 09:05-08'),
 ('UW-1001','UW-E-3','SBP','8480-6','Systolic blood pressure',132,'mmHg',NULL,119,'2026-12-05 09:07-08'),
 ('UW-1001','UW-E-3','DBP','8462-4','Diastolic blood pressure',84,'mmHg',NULL,79,'2026-12-05 09:07-08'),
 ('UW-1001','UW-E-3','HR','8867-4','Heart rate',92,'bpm',60,100,'2026-12-05 09:07-08'),
 ('UW-1001','UW-E-3','RR','9279-1','Respiratory rate',16,'/min',12,20,'2026-12-05 09:07-08'),
 ('UW-1001','UW-E-3','TEMP','8310-5','Body temperature',36.7,'°C',36.1,37.8,'2026-12-05 09:07-08'),
 ('UW-1001','UW-E-3','SPO2','59408-5','Oxygen saturation',98,'%',95,NULL,'2026-12-05 09:07-08'),
 -- decoy patient
 ('UW-1002','UW-E-9','HGB','718-7','Hemoglobin',13.4,'g/dL',12.0,15.5,'2026-09-01 11:00-07');

INSERT INTO diagnoses (patient_id,encounter_id,icd10,description,status,noted_on) VALUES
 ('UW-1001','UW-E-1','R73.03','Prediabetes','active','2025-11-20'),
 ('UW-1001','UW-E-1','E66.3','Overweight','active','2025-11-20'),
 ('UW-1001','UW-E-2','R03.0','Elevated blood pressure reading','active','2026-05-02'),
 ('UW-1001','UW-E-3','R53.83','Fatigue','active','2026-12-05');

INSERT INTO social_history VALUES
 ('UW-1001','never','Father: myocardial infarction at age 52','2025-11-20');
