-- 03_utilization.sql
-- Utilization per 1,000 members per year, length of stay and unit cost.
-- Uses 2025, the most recent complete year (2026 is still running out).

DROP TABLE IF EXISTS utilization_2025;
CREATE TABLE utilization_2025 AS
WITH mm AS (
    SELECT plan_type, COUNT(*) AS member_months
    FROM member_months WHERE month LIKE '2025-%' GROUP BY plan_type
),
c AS (
    SELECT m.plan_type, c.*
    FROM claims c JOIN members m ON m.member_id = c.member_id
    WHERE c.service_date LIKE '2025-%' AND c.claim_status = 'Paid'
)
SELECT mm.plan_type, mm.member_months,
       ROUND(SUM(CASE WHEN claim_type = 'Inpatient' THEN 1 ELSE 0 END) * 12000.0 / mm.member_months, 1)    AS admits_per_1000,
       ROUND(AVG(CASE WHEN claim_type = 'Inpatient' THEN los_days END), 2)                                AS avg_length_of_stay,
       ROUND(SUM(CASE WHEN claim_type = 'Inpatient' THEN los_days ELSE 0 END) * 12000.0 / mm.member_months, 1) AS days_per_1000,
       ROUND(SUM(CASE WHEN claim_type = 'Emergency' THEN 1 ELSE 0 END) * 12000.0 / mm.member_months, 1)    AS er_visits_per_1000,
       ROUND(SUM(CASE WHEN claim_type = 'Outpatient' THEN 1 ELSE 0 END) * 12000.0 / mm.member_months, 1)   AS op_procedures_per_1000,
       ROUND(SUM(CASE WHEN claim_type = 'Professional' THEN 1 ELSE 0 END) * 12000.0 / mm.member_months, 1) AS office_visits_per_1000,
       ROUND(SUM(CASE WHEN claim_type = 'Inpatient' THEN allowed_amount END)
             / SUM(CASE WHEN claim_type = 'Inpatient' THEN 1 END), 0)                                     AS allowed_per_admit,
       ROUND(SUM(CASE WHEN claim_type = 'Emergency' THEN allowed_amount END)
             / SUM(CASE WHEN claim_type = 'Emergency' THEN 1 END), 0)                                     AS allowed_per_er_visit
FROM c JOIN mm ON mm.plan_type = c.plan_type
GROUP BY mm.plan_type, mm.member_months
ORDER BY mm.plan_type;

-- Top inpatient DRGs by total allowed (2025)
DROP TABLE IF EXISTS top_drgs_2025;
CREATE TABLE top_drgs_2025 AS
SELECT drg, COUNT(*) AS admits, ROUND(SUM(allowed_amount), 0) AS allowed,
       ROUND(AVG(allowed_amount), 0) AS allowed_per_admit, ROUND(AVG(los_days), 2) AS avg_los
FROM claims
WHERE claim_type = 'Inpatient' AND claim_status = 'Paid' AND service_date LIKE '2025-%'
GROUP BY drg ORDER BY allowed DESC;
