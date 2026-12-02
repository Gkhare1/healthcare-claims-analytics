-- 02_financial_kpis.sql
-- Monthly financials by plan, on an INCURRED basis (by service month).
-- Recent months are incomplete until claims run out; python/financial_analysis.py
-- adds an IBNR estimate before loss ratios are interpreted.

DROP TABLE IF EXISTS kpi_monthly;
CREATE TABLE kpi_monthly AS
WITH mm AS (
    SELECT mm.month AS service_month, mm.plan_type,
           COUNT(*)              AS member_months,
           SUM(p.premium_pmpm)   AS premium
    FROM member_months mm
    JOIN premiums p ON p.plan_type = mm.plan_type AND p.year = CAST(SUBSTR(mm.month, 1, 4) AS INTEGER)
    GROUP BY mm.month, mm.plan_type
),
clm AS (
    SELECT DATE(c.service_date, 'start of month') AS service_month, m.plan_type,
           SUM(c.billed_amount)                      AS billed,
           SUM(c.allowed_amount)                     AS allowed,
           SUM(c.paid_amount)                        AS paid,
           SUM(c.member_cost_share)                  AS member_cost_share,
           SUM(CASE WHEN c.claim_type = 'Inpatient' THEN c.paid_amount ELSE 0 END)    AS paid_inpatient,
           SUM(CASE WHEN c.claim_type = 'Outpatient' THEN c.paid_amount ELSE 0 END)   AS paid_outpatient,
           SUM(CASE WHEN c.claim_type = 'Emergency' THEN c.paid_amount ELSE 0 END)    AS paid_emergency,
           SUM(CASE WHEN c.claim_type = 'Professional' THEN c.paid_amount ELSE 0 END) AS paid_professional
    FROM claims c JOIN members m ON m.member_id = c.member_id
    GROUP BY 1, 2
)
SELECT mm.service_month, mm.plan_type, mm.member_months, mm.premium,
       COALESCE(clm.billed, 0) AS billed, COALESCE(clm.allowed, 0) AS allowed, COALESCE(clm.paid, 0) AS paid,
       COALESCE(clm.member_cost_share, 0) AS member_cost_share,
       clm.paid_inpatient, clm.paid_outpatient, clm.paid_emergency, clm.paid_professional,
       ROUND(COALESCE(clm.allowed, 0) / mm.member_months, 2) AS allowed_pmpm,
       ROUND(COALESCE(clm.paid, 0) / mm.member_months, 2)    AS paid_pmpm,
       ROUND(COALESCE(clm.paid, 0) / mm.premium, 4)          AS loss_ratio_reported
FROM mm LEFT JOIN clm ON clm.service_month = mm.service_month AND clm.plan_type = mm.plan_type
ORDER BY 1, 2;

-- Annual summary by plan (reported, before IBNR)
DROP TABLE IF EXISTS kpi_annual;
CREATE TABLE kpi_annual AS
SELECT SUBSTR(service_month, 1, 4) AS year, plan_type,
       SUM(member_months) AS member_months, SUM(premium) AS premium,
       SUM(allowed) AS allowed, SUM(paid) AS paid,
       ROUND(SUM(allowed) / SUM(member_months), 2) AS allowed_pmpm,
       ROUND(SUM(paid) / SUM(member_months), 2)    AS paid_pmpm,
       ROUND(SUM(paid) / SUM(premium), 4)          AS loss_ratio_reported
FROM kpi_monthly
GROUP BY 1, 2
ORDER BY 1, 2;
