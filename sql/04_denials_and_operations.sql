-- 04_denials_and_operations.sql
-- Denials, turnaround time and out-of-network leakage, on adjudicated claims.

DROP TABLE IF EXISTS denial_summary;
CREATE TABLE denial_summary AS
SELECT COALESCE(denial_reason, '(not denied)') AS denial_reason,
       COUNT(*) AS claims,
       ROUND(SUM(billed_amount), 0) AS billed,
       ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (), 4) AS share_of_adjudicated
FROM claims WHERE claim_status IN ('Paid', 'Denied')
GROUP BY 1 ORDER BY claims DESC;

DROP TABLE IF EXISTS denial_rates;
CREATE TABLE denial_rates AS
SELECT c.claim_type, p.network_status,
       COUNT(*) AS adjudicated_claims,
       ROUND(AVG(CASE WHEN c.claim_status = 'Denied' THEN 1.0 ELSE 0 END), 4) AS denial_rate,
       ROUND(SUM(CASE WHEN c.claim_status = 'Denied' THEN c.billed_amount ELSE 0 END) / SUM(c.billed_amount), 4) AS denied_billed_share
FROM claims c JOIN providers p ON p.provider_id = c.provider_id
WHERE c.claim_status IN ('Paid', 'Denied')
GROUP BY 1, 2 ORDER BY 1, 2;

DROP TABLE IF EXISTS operations_kpis;
CREATE TABLE operations_kpis AS
SELECT SUBSTR(adjudication_date, 1, 7) AS adjudication_month,
       COUNT(*) AS adjudicated_claims,
       ROUND(AVG(CASE WHEN claim_status = 'Denied' THEN 1.0 ELSE 0 END), 4)                         AS denial_rate,
       ROUND(AVG(JULIANDAY(adjudication_date) - JULIANDAY(received_date)), 1)                       AS avg_days_to_adjudicate,
       ROUND(AVG(CASE WHEN JULIANDAY(adjudication_date) - JULIANDAY(received_date) <= 30 THEN 1.0 ELSE 0 END), 4) AS pct_within_30_days,
       ROUND(AVG(JULIANDAY(received_date) - JULIANDAY(service_date)), 1)                            AS avg_days_service_to_receipt
FROM claims WHERE claim_status IN ('Paid', 'Denied')
GROUP BY 1 ORDER BY 1;

-- Out-of-network share of allowed dollars, by provider type (leakage)
DROP TABLE IF EXISTS network_leakage;
CREATE TABLE network_leakage AS
SELECT p.provider_type,
       ROUND(SUM(c.allowed_amount), 0) AS allowed,
       ROUND(SUM(CASE WHEN p.network_status = 'Out-of-network' THEN c.allowed_amount ELSE 0 END) / SUM(c.allowed_amount), 4) AS oon_share
FROM claims c JOIN providers p ON p.provider_id = c.provider_id
WHERE c.claim_status = 'Paid'
GROUP BY 1 ORDER BY allowed DESC;
