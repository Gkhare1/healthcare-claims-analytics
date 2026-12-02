-- 05_reporting_marts.sql
-- Star-schema marts for Power BI. Exported to powerbi/data/ by run_pipeline.py.

DROP TABLE IF EXISTS fact_claims;
CREATE TABLE fact_claims AS
SELECT c.claim_id, c.member_id, c.provider_id,
       DATE(c.service_date, 'start of month') AS service_month,
       c.claim_type, c.claim_status, COALESCE(c.denial_reason, '') AS denial_reason,
       c.drg, c.los_days,
       c.billed_amount, c.allowed_amount, c.paid_amount, c.member_cost_share,
       CAST(JULIANDAY(c.received_date) - JULIANDAY(c.service_date) AS INTEGER) AS days_service_to_receipt,
       CAST(JULIANDAY(c.adjudication_date) - JULIANDAY(c.received_date) AS INTEGER) AS days_to_adjudicate
FROM claims c;

DROP TABLE IF EXISTS fact_member_months;
CREATE TABLE fact_member_months AS
SELECT mm.member_id, mm.month AS service_month, mm.plan_type, p.premium_pmpm AS premium
FROM member_months mm
JOIN premiums p ON p.plan_type = mm.plan_type AND p.year = CAST(SUBSTR(mm.month, 1, 4) AS INTEGER);

DROP TABLE IF EXISTS dim_member;
CREATE TABLE dim_member AS
SELECT member_id, plan_type, gender, region, risk_score,
       CASE WHEN age < 18 THEN '0-17' WHEN age < 35 THEN '18-34' WHEN age < 50 THEN '35-49'
            WHEN age < 65 THEN '50-64' ELSE '65+' END AS age_band,
       has_diabetes + has_chf + has_copd + has_ckd + has_depression AS chronic_condition_count
FROM members;

DROP TABLE IF EXISTS dim_provider;
CREATE TABLE dim_provider AS SELECT * FROM providers;

DROP TABLE IF EXISTS dim_month;
CREATE TABLE dim_month AS
SELECT DISTINCT month AS service_month, CAST(SUBSTR(month, 1, 4) AS INTEGER) AS year,
       CAST(SUBSTR(month, 6, 2) AS INTEGER) AS month_num
FROM member_months ORDER BY 1;
