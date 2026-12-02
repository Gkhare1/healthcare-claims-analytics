"""Cross-checks: SQL and pandas agree, data quality catches injected issues,
models avoid leakage and meet minimum quality. Run after `python run_all.py`."""
import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
DB = ROOT / "data" / "claims.db"
pytestmark = pytest.mark.skipif(not DB.exists(), reason="run scripts/generate_claims.py and run_all.py first")


def q(sql):
    with sqlite3.connect(DB) as con:
        return pd.read_sql(sql, con)


def test_sql_pmpm_matches_pandas():
    sql = q("SELECT SUM(allowed) AS allowed, SUM(member_months) AS mm FROM kpi_annual WHERE year = '2025'").iloc[0]
    claims = pd.read_csv(ROOT / "data" / "raw" / "claims.csv")
    mm = pd.read_csv(ROOT / "data" / "raw" / "member_months.csv")
    allowed = claims[claims.service_date.str.startswith("2025")].allowed_amount.sum()
    months = mm.month.str.startswith("2025").sum()
    assert sql.mm == months
    assert abs(sql.allowed / sql.mm - allowed / months) < 0.01


def test_data_quality_catches_injected_problems():
    dq = q("SELECT rule_id, failed FROM dq_results").set_index("rule_id").failed
    assert dq["DQ-08"] == 45          # duplicate claims injected by the generator
    assert dq["DQ-02"] == 30          # claims after coverage ended
    assert dq["DQ-01"] == 0 and dq["DQ-06"] == 0


def test_ibnr_estimate_is_within_ten_percent():
    from claims_analytics.financial import ibnr
    from claims_analytics.common import load
    est, _ = ibnr(load("claims"))
    error = est.ibnr.sum() / (est.ultimate_paid - est.paid_to_date).sum() - 1
    assert abs(error) < 0.10


def test_denial_model_uses_only_fields_known_at_receipt():
    from claims_analytics import ml_denials
    leaky = {"allowed_amount", "paid_amount", "member_cost_share", "adjudication_date", "paid_date", "claim_status", "denial_reason"}
    assert leaky.isdisjoint(ml_denials.CAT + ml_denials.NUM)


def test_anomaly_model_finds_most_injected_upcoders():
    from claims_analytics import ml_anomaly
    r = ml_anomaly.run()
    assert r["found"] >= 0.75 * r["total"]
