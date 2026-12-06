-- UW Medicine seed. Four postpartum follow-up patients (A, B, C, D). Synthetic.
SET search_path = ehr;

INSERT INTO patients VALUES
 ('UW-A','U4827319','Emily','Carter','1992-06-14','F'),
 ('UW-B','U3196640','Ana','Morales','1989-03-02','F'),
 ('UW-C','UW-PP3M-2026-0842','Grace','Lin','1995-04-18','F'),
 ('UW-D','UW-PP1Y-2026-0319','Olivia','Patel','1997-09-22','F');

-- ============================================================================
-- Patient A — Emily J. Carter, 13 wk postpartum after preeclampsia
-- ============================================================================
INSERT INTO encounters VALUES
 ('UW-EA-1','UW-A','2026-10-07','Office Visit','Okafor, S MD','OB/GYN','6-week postpartum visit'),
 ('UW-EA-2','UW-A','2026-11-25','Office Visit','Hale, M MD','Cardiology','13-week postpartum CV risk follow-up');

INSERT INTO observations (patient_id,encounter_id,code,loinc,name,value_num,unit,ref_low,ref_high,observed_at) VALUES
 -- 6-week visit
 ('UW-A','UW-EA-1','SBP','8480-6','Systolic blood pressure',142,'mmHg',NULL,119,'2026-10-07 09:00-07'),
 ('UW-A','UW-EA-1','DBP','8462-4','Diastolic blood pressure',90,'mmHg',NULL,79,'2026-10-07 09:00-07'),
 ('UW-A','UW-EA-1','HGB','718-7','Hemoglobin',11.2,'g/dL',12.0,15.5,'2026-10-07 09:30-07'),
 ('UW-A','UW-EA-1','FERRITIN','2276-4','Ferritin',12,'ng/mL',15,150,'2026-10-07 09:30-07'),
 -- 13-week visit (current)
 ('UW-A','UW-EA-2','HEIGHT','8302-2','Height',165,'cm',NULL,NULL,'2026-11-25 09:05-08'),
 ('UW-A','UW-EA-2','WEIGHT','29463-7','Weight',82.3,'kg',NULL,NULL,'2026-11-25 09:05-08'),
 ('UW-A','UW-EA-2','WAIST','8280-0','Waist circumference',86,'cm',NULL,88,'2026-11-25 09:05-08'),
 ('UW-A','UW-EA-2','SBP','8480-6','Systolic blood pressure',138,'mmHg',NULL,119,'2026-11-25 09:07-08'),
 ('UW-A','UW-EA-2','DBP','8462-4','Diastolic blood pressure',88,'mmHg',NULL,79,'2026-11-25 09:07-08'),
 ('UW-A','UW-EA-2','HR','8867-4','Heart rate',76,'bpm',60,100,'2026-11-25 09:07-08'),
 ('UW-A','UW-EA-2','RR','9279-1','Respiratory rate',14,'/min',12,20,'2026-11-25 09:07-08'),
 ('UW-A','UW-EA-2','TEMP','8310-5','Body temperature',36.7,'°C',36.1,37.8,'2026-11-25 09:07-08'),
 ('UW-A','UW-EA-2','SPO2','59408-5','Oxygen saturation',99,'%',95,NULL,'2026-11-25 09:07-08'),
 ('UW-A','UW-EA-2','HGB','718-7','Hemoglobin',12.1,'g/dL',12.0,15.5,'2026-11-25 10:30-08'),
 ('UW-A','UW-EA-2','MCV','787-2','MCV',83,'fL',81,98,'2026-11-25 10:30-08'),
 ('UW-A','UW-EA-2','FERRITIN','2276-4','Ferritin',18,'ng/mL',15,150,'2026-11-25 10:30-08'),
 ('UW-A','UW-EA-2','TCHOL','2093-3','Total cholesterol',212,'mg/dL',NULL,199,'2026-11-25 10:30-08'),
 ('UW-A','UW-EA-2','HDL','2085-9','HDL cholesterol',46,'mg/dL',50,NULL,'2026-11-25 10:30-08'),
 ('UW-A','UW-EA-2','LDL','13457-7','LDL cholesterol',138,'mg/dL',NULL,99,'2026-11-25 10:30-08'),
 ('UW-A','UW-EA-2','TG','2571-8','Triglycerides',142,'mg/dL',NULL,149,'2026-11-25 10:30-08'),
 ('UW-A','UW-EA-2','A1C','4548-4','Hemoglobin A1c',5.5,'%',NULL,5.6,'2026-11-25 10:30-08'),
 ('UW-A','UW-EA-2','FPG','1558-6','Fasting plasma glucose',96,'mg/dL',70,99,'2026-11-25 10:30-08'),
 ('UW-A','UW-EA-2','CREAT','2160-0','Creatinine',0.78,'mg/dL',0.38,1.02,'2026-11-25 10:30-08'),
 ('UW-A','UW-EA-2','UACR','9318-7','Urine albumin/creatinine',42,'mg/g',NULL,29,'2026-11-25 10:30-08');

INSERT INTO diagnoses (patient_id,encounter_id,icd10,description,status,noted_on) VALUES
 ('UW-A','UW-EA-2','I10','Chronic hypertension, postpartum','active','2026-11-25'),
 ('UW-A','UW-EA-2','Z87.59','Personal history of preeclampsia with severe features','active','2026-11-25'),
 ('UW-A','UW-EA-2','R80.9','Moderately increased albuminuria','active','2026-11-25'),
 ('UW-A','UW-EA-2','E78.5','Hyperlipidemia','active','2026-11-25'),
 ('UW-A','UW-EA-2','E66.811','Obesity, class 1','active','2026-11-25'),
 ('UW-A','UW-EA-2','E61.1','Iron deficiency','active','2026-11-25');

INSERT INTO medications (patient_id,name,drug_class,status,start_date) VALUES
 ('UW-A','Nifedipine ER 30 mg','antihypertensive','active','2026-08-27'),
 ('UW-A','Enalapril 5 mg','antihypertensive','active','2026-11-25'),
 ('UW-A','Ferrous sulfate 325 mg','iron','active','2026-08-30');

INSERT INTO social_history VALUES
 ('UW-A','never','Mother: hypertension and preeclampsia. Father: hyperlipidemia.','2026-11-25');

-- ============================================================================
-- Patient B — Ana L. Morales, 1 yr postpartum, GDM + gestational HTN
-- ============================================================================
INSERT INTO encounters VALUES
 ('UW-EB-1','UW-B','2026-01-09','Lab Visit','Brennan, L MD','Family Medicine','6-week postpartum OGTT'),
 ('UW-EB-2','UW-B','2026-12-01','Office Visit','Hale, M MD','Cardiology','1-year postpartum cardiometabolic follow-up');

INSERT INTO observations (patient_id,encounter_id,code,loinc,name,value_num,unit,ref_low,ref_high,observed_at) VALUES
 -- 6-week OGTT
 ('UW-B','UW-EB-1','FPG','1558-6','Fasting plasma glucose',104,'mg/dL',70,99,'2026-01-09 08:00-08'),
 -- 1-year visit (current)
 ('UW-B','UW-EB-2','HEIGHT','8302-2','Height',160,'cm',NULL,NULL,'2026-12-01 09:30-08'),
 ('UW-B','UW-EB-2','WEIGHT','29463-7','Weight',83.5,'kg',NULL,NULL,'2026-12-01 09:30-08'),
 ('UW-B','UW-EB-2','WAIST','8280-0','Waist circumference',98,'cm',NULL,88,'2026-12-01 09:30-08'),
 ('UW-B','UW-EB-2','SBP','8480-6','Systolic blood pressure',134,'mmHg',NULL,119,'2026-12-01 09:32-08'),
 ('UW-B','UW-EB-2','DBP','8462-4','Diastolic blood pressure',86,'mmHg',NULL,79,'2026-12-01 09:32-08'),
 ('UW-B','UW-EB-2','HR','8867-4','Heart rate',82,'bpm',60,100,'2026-12-01 09:32-08'),
 ('UW-B','UW-EB-2','RR','9279-1','Respiratory rate',14,'/min',12,20,'2026-12-01 09:32-08'),
 ('UW-B','UW-EB-2','TEMP','8310-5','Body temperature',36.8,'°C',36.1,37.8,'2026-12-01 09:32-08'),
 ('UW-B','UW-EB-2','SPO2','59408-5','Oxygen saturation',98,'%',95,NULL,'2026-12-01 09:32-08'),
 ('UW-B','UW-EB-2','HGB','718-7','Hemoglobin',13.2,'g/dL',12.0,15.5,'2026-11-24 08:00-08'),
 ('UW-B','UW-EB-2','MCV','787-2','MCV',86,'fL',81,98,'2026-11-24 08:00-08'),
 ('UW-B','UW-EB-2','FPG','1558-6','Fasting plasma glucose',112,'mg/dL',70,99,'2026-11-24 08:00-08'),
 ('UW-B','UW-EB-2','A1C','4548-4','Hemoglobin A1c',6.1,'%',NULL,5.6,'2026-11-24 08:00-08'),
 ('UW-B','UW-EB-2','TCHOL','2093-3','Total cholesterol',224,'mg/dL',NULL,199,'2026-11-24 08:00-08'),
 ('UW-B','UW-EB-2','HDL','2085-9','HDL cholesterol',41,'mg/dL',50,NULL,'2026-11-24 08:00-08'),
 ('UW-B','UW-EB-2','LDL','13457-7','LDL cholesterol',142,'mg/dL',NULL,99,'2026-11-24 08:00-08'),
 ('UW-B','UW-EB-2','TG','2571-8','Triglycerides',205,'mg/dL',NULL,149,'2026-11-24 08:00-08'),
 ('UW-B','UW-EB-2','CREAT','2160-0','Creatinine',0.72,'mg/dL',0.38,1.02,'2026-11-24 08:00-08'),
 ('UW-B','UW-EB-2','UACR','9318-7','Urine albumin/creatinine',18,'mg/g',NULL,29,'2026-11-24 08:00-08'),
 ('UW-B','UW-EB-2','FERRITIN','2276-4','Ferritin',46,'ng/mL',15,150,'2026-11-24 08:00-08'),
 ('UW-B','UW-EB-2','TSH','3016-3','Thyroid stimulating hormone',3.80,'mIU/L',0.4,4.5,'2026-11-24 08:00-08');

INSERT INTO diagnoses (patient_id,encounter_id,icd10,description,status,noted_on) VALUES
 ('UW-B','UW-EB-2','R73.03','Prediabetes after gestational diabetes','active','2026-12-01'),
 ('UW-B','UW-EB-2','I10','Stage 1 hypertension','active','2026-12-01'),
 ('UW-B','UW-EB-2','E78.2','Mixed hyperlipidemia','active','2026-12-01'),
 ('UW-B','UW-EB-2','E88.810','Metabolic syndrome','active','2026-12-01'),
 ('UW-B','UW-EB-2','E66.811','Obesity, class 1','active','2026-12-01'),
 ('UW-B','UW-EB-2','K76.0','Hepatic steatosis (MASLD)','active','2026-12-01'),
 ('UW-B','UW-EB-2','R06.83','Snoring, possible OSA','active','2026-12-01'),
 ('UW-B','UW-EB-2','E55.9','Vitamin D insufficiency','active','2026-12-01');

INSERT INTO medications (patient_id,name,drug_class,status,start_date) VALUES
 ('UW-B','Metformin ER 500 mg','antidiabetic','active','2026-12-01'),
 ('UW-B','Cholecalciferol 2000 IU','supplement','active','2026-12-01');

INSERT INTO social_history VALUES
 ('UW-B','never','Father: MI at age 52. Mother: type 2 diabetes. Sister: GDM.','2026-12-01');

-- ============================================================================
-- Patient C — Grace Y. Lin, 3 mo postpartum, prior diet-controlled GDM
-- ============================================================================
INSERT INTO encounters VALUES
 ('UW-EC-1','UW-C','2026-11-17','Office Visit','Nguyen, J MD','Family Medicine','6-week postpartum visit'),
 ('UW-EC-2','UW-C','2026-12-04','Office Visit','Nguyen, J MD','Family Medicine','3-month postpartum follow-up');

INSERT INTO observations (patient_id,encounter_id,code,loinc,name,value_num,unit,ref_low,ref_high,observed_at) VALUES
 -- 6-week visit
 ('UW-C','UW-EC-1','SBP','8480-6','Systolic blood pressure',118,'mmHg',NULL,119,'2026-11-17 09:00-08'),
 ('UW-C','UW-EC-1','DBP','8462-4','Diastolic blood pressure',74,'mmHg',NULL,79,'2026-11-17 09:00-08'),
 -- 3-month visit (current)
 ('UW-C','UW-EC-2','HEIGHT','8302-2','Height',162,'cm',NULL,NULL,'2026-12-04 09:00-08'),
 ('UW-C','UW-EC-2','WEIGHT','29463-7','Weight',63.8,'kg',NULL,NULL,'2026-12-04 09:00-08'),
 ('UW-C','UW-EC-2','SBP','8480-6','Systolic blood pressure',124,'mmHg',NULL,119,'2026-12-04 09:02-08'),
 ('UW-C','UW-EC-2','DBP','8462-4','Diastolic blood pressure',78,'mmHg',NULL,79,'2026-12-04 09:02-08'),
 ('UW-C','UW-EC-2','HR','8867-4','Heart rate',82,'bpm',60,100,'2026-12-04 09:02-08'),
 ('UW-C','UW-EC-2','RR','9279-1','Respiratory rate',14,'/min',12,20,'2026-12-04 09:02-08'),
 ('UW-C','UW-EC-2','TEMP','8310-5','Body temperature',36.6,'°C',36.1,37.8,'2026-12-04 09:02-08'),
 ('UW-C','UW-EC-2','SPO2','59408-5','Oxygen saturation',99,'%',95,NULL,'2026-12-04 09:02-08'),
 ('UW-C','UW-EC-2','FPG','1558-6','Fasting plasma glucose',104,'mg/dL',70,99,'2026-12-04 08:00-08'),
 ('UW-C','UW-EC-2','A1C','4548-4','Hemoglobin A1c',5.8,'%',NULL,5.6,'2026-12-04 08:00-08'),
 ('UW-C','UW-EC-2','HGB','718-7','Hemoglobin',11.4,'g/dL',12.0,15.5,'2026-12-04 08:00-08'),
 ('UW-C','UW-EC-2','MCV','787-2','MCV',78.5,'fL',81,98,'2026-12-04 08:00-08'),
 ('UW-C','UW-EC-2','FERRITIN','2276-4','Ferritin',18.5,'ng/mL',15,150,'2026-12-04 08:00-08'),
 ('UW-C','UW-EC-2','TSH','3016-3','Thyroid stimulating hormone',4.65,'mIU/L',0.4,4.0,'2026-12-04 08:00-08'),
 ('UW-C','UW-EC-2','TCHOL','2093-3','Total cholesterol',198,'mg/dL',NULL,199,'2026-12-04 08:00-08'),
 ('UW-C','UW-EC-2','HDL','2085-9','HDL cholesterol',48,'mg/dL',50,NULL,'2026-12-04 08:00-08'),
 ('UW-C','UW-EC-2','LDL','13457-7','LDL cholesterol',123,'mg/dL',NULL,129,'2026-12-04 08:00-08'),
 ('UW-C','UW-EC-2','TG','2571-8','Triglycerides',136,'mg/dL',NULL,149,'2026-12-04 08:00-08'),
 ('UW-C','UW-EC-2','CREAT','2160-0','Creatinine',0.72,'mg/dL',0.38,1.02,'2026-12-04 08:00-08');

INSERT INTO diagnoses (patient_id,encounter_id,icd10,description,status,noted_on) VALUES
 ('UW-C','UW-EC-2','R73.03','Prediabetes after gestational diabetes','active','2026-12-04'),
 ('UW-C','UW-EC-2','D50.9','Iron deficiency anemia, postpartum','active','2026-12-04'),
 ('UW-C','UW-EC-2','E02','Subclinical hypothyroidism','active','2026-12-04'),
 ('UW-C','UW-EC-2','Z87.59','Personal history of gestational diabetes','active','2026-12-04');

INSERT INTO medications (patient_id,name,drug_class,status,start_date) VALUES
 ('UW-C','Ferrous sulfate 325 mg (every other day)','iron','active','2026-12-04'),
 ('UW-C','Prenatal multivitamin','supplement','active','2025-05-01');

INSERT INTO social_history VALUES
 ('UW-C','never','No family history of premature CAD. Mother: hypothyroidism.','2026-12-04');

-- ============================================================================
-- Patient D — Olivia M. Patel, 1 yr postpartum, uncomplicated pregnancy
-- ============================================================================
INSERT INTO encounters VALUES
 ('UW-ED-1','UW-D','2026-12-04','Office Visit','Nguyen, J MD','Family Medicine','1-year postpartum wellness visit');

INSERT INTO observations (patient_id,encounter_id,code,loinc,name,value_num,unit,ref_low,ref_high,observed_at) VALUES
 ('UW-D','UW-ED-1','HEIGHT','8302-2','Height',164,'cm',NULL,NULL,'2026-12-04 09:00-08'),
 ('UW-D','UW-ED-1','WEIGHT','29463-7','Weight',61.2,'kg',NULL,NULL,'2026-12-04 09:00-08'),
 ('UW-D','UW-ED-1','SBP','8480-6','Systolic blood pressure',116,'mmHg',NULL,119,'2026-12-04 09:02-08'),
 ('UW-D','UW-ED-1','DBP','8462-4','Diastolic blood pressure',74,'mmHg',NULL,79,'2026-12-04 09:02-08'),
 ('UW-D','UW-ED-1','HR','8867-4','Heart rate',71,'bpm',60,100,'2026-12-04 09:02-08'),
 ('UW-D','UW-ED-1','RR','9279-1','Respiratory rate',14,'/min',12,20,'2026-12-04 09:02-08'),
 ('UW-D','UW-ED-1','TEMP','8310-5','Body temperature',36.8,'°C',36.1,37.8,'2026-12-04 09:02-08'),
 ('UW-D','UW-ED-1','SPO2','59408-5','Oxygen saturation',99,'%',95,NULL,'2026-12-04 09:02-08'),
 ('UW-D','UW-ED-1','HGB','718-7','Hemoglobin',13.2,'g/dL',12.0,15.5,'2026-12-04 08:00-08'),
 ('UW-D','UW-ED-1','FPG','1558-6','Fasting plasma glucose',88,'mg/dL',70,99,'2026-12-04 08:00-08'),
 ('UW-D','UW-ED-1','A1C','4548-4','Hemoglobin A1c',5.2,'%',NULL,5.6,'2026-12-04 08:00-08'),
 ('UW-D','UW-ED-1','TCHOL','2093-3','Total cholesterol',208,'mg/dL',NULL,199,'2026-12-04 08:00-08'),
 ('UW-D','UW-ED-1','HDL','2085-9','HDL cholesterol',58,'mg/dL',50,NULL,'2026-12-04 08:00-08'),
 ('UW-D','UW-ED-1','LDL','13457-7','LDL cholesterol',134,'mg/dL',NULL,129,'2026-12-04 08:00-08'),
 ('UW-D','UW-ED-1','TG','2571-8','Triglycerides',142,'mg/dL',NULL,149,'2026-12-04 08:00-08'),
 ('UW-D','UW-ED-1','TSH','3016-3','Thyroid stimulating hormone',2.15,'mIU/L',0.4,4.0,'2026-12-04 08:00-08'),
 ('UW-D','UW-ED-1','CREAT','2160-0','Creatinine',0.68,'mg/dL',0.38,1.02,'2026-12-04 08:00-08'),
 ('UW-D','UW-ED-1','VITD','1989-3','25-hydroxyvitamin D',22.4,'ng/mL',30,100,'2026-12-04 08:00-08');

INSERT INTO diagnoses (patient_id,encounter_id,icd10,description,status,noted_on) VALUES
 ('UW-D','UW-ED-1','E78.0','Borderline hypercholesterolemia','active','2026-12-04'),
 ('UW-D','UW-ED-1','E55.9','Vitamin D insufficiency','active','2026-12-04'),
 ('UW-D','UW-ED-1','Z39.2','Routine postpartum follow-up','active','2026-12-04');

INSERT INTO medications (patient_id,name,drug_class,status,start_date) VALUES
 ('UW-D','Cholecalciferol 1000 IU','supplement','active','2026-12-04');

INSERT INTO social_history VALUES
 ('UW-D','never','No known family history of premature cardiovascular disease.','2026-12-04');
