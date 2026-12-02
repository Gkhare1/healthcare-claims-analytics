-- 01_data_quality.sql
-- Run before any financial reporting. Each check returns failed / total.

DROP TABLE IF EXISTS dq_results;
CREATE TABLE dq_results AS
SELECT 'DQ-01' AS rule_id, 'Claim member exists in membership' AS rule,
       SUM(CASE WHEN m.member_id IS NULL THEN 1 ELSE 0 END) AS failed, COUNT(*) AS total
FROM claims c LEFT JOIN members m ON m.member_id = c.member_id
UNION ALL
SELECT 'DQ-02', 'Service date falls within member eligibility',
       SUM(CASE WHEN c.service_date < m.enroll_start OR c.service_date > m.enroll_end THEN 1 ELSE 0 END), COUNT(*)
FROM claims c JOIN members m ON m.member_id = c.member_id
UNION ALL
SELECT 'DQ-03', 'Received date is on or after service date',
       SUM(CASE WHEN received_date < service_date THEN 1 ELSE 0 END), COUNT(*) FROM claims
UNION ALL
SELECT 'DQ-04', 'Paid amount does not exceed allowed amount',
       SUM(CASE WHEN paid_amount > allowed_amount + 0.01 THEN 1 ELSE 0 END), COUNT(*) FROM claims
UNION ALL
SELECT 'DQ-05', 'Denied claims have zero paid and a denial reason',
       SUM(CASE WHEN paid_amount <> 0 OR denial_reason IS NULL THEN 1 ELSE 0 END), COUNT(*)
FROM claims WHERE claim_status = 'Denied'
UNION ALL
SELECT 'DQ-06', 'Header allowed equals sum of line allowed',
       SUM(CASE WHEN ABS(c.allowed_amount - l.line_allowed) > 0.05 THEN 1 ELSE 0 END), COUNT(*)
FROM claims c JOIN (SELECT claim_id, SUM(allowed_amount) AS line_allowed FROM claim_lines GROUP BY claim_id) l
     ON l.claim_id = c.claim_id
UNION ALL
SELECT 'DQ-07', 'Inpatient claims have a DRG and length of stay',
       SUM(CASE WHEN drg IS NULL OR los_days IS NULL THEN 1 ELSE 0 END), COUNT(*)
FROM claims WHERE claim_type = 'Inpatient'
UNION ALL
SELECT 'DQ-08', 'No exact duplicate claims (member, provider, date, type, billed)',
       COUNT(*) - COUNT(DISTINCT member_id || provider_id || service_date || claim_type || billed_amount), COUNT(*)
FROM claims;
