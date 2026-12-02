"""Run the whole project end to end.

    python scripts/generate_claims.py   # synthetic data (about 30 seconds)
    python run_all.py                   # SQL -> financial analysis -> ML -> reports

Outputs: reports/financial_analysis.md, reports/ml_results.md, reports/charts/*.png,
outputs/sql/*.csv and powerbi/data/*.csv.
"""
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

print("1/4 SQL: data quality, KPIs, reporting marts")
runpy.run_path(str(ROOT / "scripts" / "run_sql.py"), run_name="__main__")

from claims_analytics import financial, ml_denials, ml_high_cost, ml_anomaly   # noqa: E402
from claims_analytics.common import REPORTS, md_table, pct, money                # noqa: E402

print("2/4 Financial analysis and IBNR")
fin = financial.run()

print("3/4 Machine learning")
den, hc, an = ml_denials.run(), ml_high_cost.run(), ml_anomaly.run()

print("4/4 Writing reports")
den_tbl = den["results"].assign(auc=lambda d: d.auc.round(3), avg_precision=lambda d: d.avg_precision.round(3),
                                precision_top10=lambda d: d.precision_top10.map(pct), recall_top10=lambda d: d.recall_top10.map(pct)) \
    .rename(columns={"auc": "ROC AUC", "avg_precision": "Average precision", "precision_top10": "Precision (top 10%)",
                     "recall_top10": "Recall (top 10%)"})
hc_tbl = hc["results"].assign(auc=lambda d: d.auc.round(3), lift_top10=lambda d: d.lift_top10.map(lambda v: f"{v:.1f}x"),
                              capture_top10=lambda d: d.capture_top10.map(pct)) \
    .rename(columns={"auc": "ROC AUC", "lift_top10": "Lift (top 10%)", "capture_top10": "High-cost members found (top 10%)"})
an_tbl = an["top"].reset_index().assign(share_99215=lambda d: d.share_99215.map(pct),
                                        avg_em_level=lambda d: d.avg_em_level.round(2),
                                        lab_units_per_line=lambda d: d.lab_units_per_line.round(2),
                                        allowed_per_claim=lambda d: d.allowed_per_claim.map(money),
                                        anomaly_score=lambda d: d.anomaly_score.round(3))
import pandas as pd                                                              # noqa: E402
ds = pd.read_csv(ROOT / "outputs" / "sql" / "denial_summary.csv")
ds = ds[ds.denial_reason != "(not denied)"]
no_signal_share = ds[ds.denial_reason.isin(["Eligibility", "Duplicate", "Medical necessity"])].claims.sum() / ds.claims.sum()
r = den["results"].set_index("model")
gb_gain = r.loc["Gradient boosting", "auc"] - r.loc["Logistic regression", "auc"]
model_choice = ("Gradient boosting doesn't meaningfully beat logistic regression here, so the simpler, explainable model is the better choice."
                if gb_gain < 0.01 else f"Gradient boosting adds {gb_gain:.3f} AUC over logistic regression, enough to justify the more complex model.")
NICE = {"provider_hist_denial_rate": "the provider's denial history", "coding_edit_flag": "coding edits",
        "late_submission": "late submission", "auth_missing": "missing prior authorization", "submission_lag_days": "submission lag",
        "claim_type": "claim type", "network_status": "network status", "auth_required": "prior authorization requirement",
        "log_billed": "billed amount", "plan_type": "plan", "specialty": "specialty", "num_lines": "number of lines", "member_age": "member age"}
top_signals = [NICE.get(k, k) for k in den["importance"].index[:4]]
signals_text = ", ".join(top_signals[:-1]) + " and " + top_signals[-1]
best_hc = hc["results"].iloc[1:].sort_values("auc").iloc[-1]
base_hc = hc["results"].iloc[0]

report = f"""# Machine learning results

*Synthetic data. All metrics are on held-out data the models never saw in training.*

## 1. Claim denial prediction
**Question:** when a claim arrives, how likely is it to be denied?
**Data:** {den['n_train']:,} adjudicated claims for training (service before Apr 2026), {den['n_test']:,} for testing (Apr 2026 onward). Test denial rate: {pct(den['base_rate'])}.
**Features (known at receipt only):** claim type, network status, specialty, plan, submission lag, prior authorization status, clearinghouse coding edit, billed amount, lines, member age, provider's historical denial rate (from the training period only).

{md_table(den_tbl)}

![Denials](charts/ml_denials.png)

**Reading the results:** reviewing the riskiest 10% of incoming claims would catch about {pct(den['results'].recall_top10.max(), 0)} of denials, at about {den['results'].precision_top10.max() / den['base_rate']:.1f}× the base rate, covering {money(den['billed_caught'])} in billed charges. The strongest signals are {signals_text}. About {pct(no_signal_share, 0)} of denials in this data (eligibility, duplicates, medical necessity) have no signal at receipt, which caps achievable accuracy. {model_choice}

## 2. High-cost member prediction
**Question:** which members will be in the top 10% of cost next year?
**Data:** {hc['n']:,} members with at least 6 months of 2025 coverage and 4 months in 2026. Features from 2025; target = top 10% of allowed cost per member month, Jan–Aug 2026. 30% held out for testing.

{md_table(hc_tbl)}

![High cost](charts/ml_high_cost.png)

**Reading the results:** the usual approach, picking last year's most expensive members, finds {pct(base_hc.capture_top10, 0)} of next year's high-cost members in the top 10%. The {best_hc.model.lower()} model finds {pct(best_hc.capture_top10, 0)}, because many high-cost events (admissions, new diagnoses) happen to members who weren't expensive last year but have risk factors. Strongest predictors (standardized logistic coefficients): {", ".join(f"{k} ({v:+.2f})" for k, v in hc['coefs'].items())}.

## 3. Provider billing anomaly detection
**Question:** which physicians' billing patterns differ most from their specialty peers?
**Method:** Isolation Forest (unsupervised) on peer-standardized features: share of 99215 visits, average E/M level, lab units per line, allowed per claim, lines per claim, claims per member. {an['n_providers']} physicians with at least 50 paid claims.

**Result:** of the {an['total']} physicians with injected upcoding, **{an['found']} appear in the top {an['k']}** of the review list. The answer key was not used to train the model.

![Anomalies](charts/ml_anomaly.png)

Top 10 for review:

{md_table(an_tbl)}

**Caveat:** the injected pattern is strong and consistent, so it's easier to find than real fraud, waste and abuse. In practice the list is a starting point for a clinical coding review, not evidence of wrongdoing.

## Limitations and next steps
- Synthetic data follows patterns I designed; real claims are messier, so expect lower accuracy.
- Calibrate denial probabilities and choose the review threshold based on reviewer capacity and dollars at stake.
- Add pharmacy claims and social determinants to the high-cost model, and check fairness across age, gender and plan.
- Monitor drift monthly: denial rules and provider behavior change.
"""
(REPORTS / "ml_results.md").write_text(report)
# Expected values for validating the Power BI report
import sqlite3                                                                   # noqa: E402
with sqlite3.connect(ROOT / "data" / "claims.db") as con:
    q = lambda sql: con.execute(sql).fetchone()
    mm25, prem25 = q("SELECT COUNT(*), SUM(premium_pmpm) FROM member_months m JOIN premiums p ON p.plan_type=m.plan_type AND p.year=2025 WHERE month LIKE '2025%'")
    allowed25, paid25 = q("SELECT SUM(allowed_amount), SUM(paid_amount) FROM claims WHERE service_date LIKE '2025%'")
    admits25 = q("SELECT COUNT(*) FROM claims WHERE service_date LIKE '2025%' AND claim_type='Inpatient' AND claim_status='Paid'")[0]
    er25 = q("SELECT COUNT(*) FROM claims WHERE service_date LIKE '2025%' AND claim_type='Emergency' AND claim_status='Paid'")[0]
    denial = q("SELECT AVG(claim_status='Denied') FROM claims WHERE claim_status IN ('Paid','Denied')")[0]
    within30 = q("SELECT AVG(JULIANDAY(adjudication_date)-JULIANDAY(received_date) <= 30) FROM claims WHERE claim_status IN ('Paid','Denied')")[0]
    oon = q("SELECT SUM(CASE WHEN p.network_status='Out-of-network' THEN allowed_amount END)/SUM(allowed_amount) FROM claims c JOIN providers p ON p.provider_id=c.provider_id")[0]
expected = f"""# Expected Power BI values

Generated by `run_all.py`. With **year = 2025** selected and no other filters, your cards should show:

| Measure | Expected |
|---|---|
| Member Months | {mm25:,} |
| Premium | {money(prem25)} |
| Allowed | {money(allowed25)} |
| Paid | {money(paid25)} |
| Allowed PMPM | {money(allowed25 / mm25, 2)} |
| Paid PMPM | {money(paid25 / mm25, 2)} |
| Loss Ratio (reported) | {pct(paid25 / prem25)} |
| Admits per 1,000 | {admits25 / mm25 * 12000:,.1f} |
| ER Visits per 1,000 | {er25 / mm25 * 12000:,.1f} |

With **no filters** (all dates):

| Measure | Expected |
|---|---|
| Denial Rate | {pct(denial)} |
| % Adjudicated within 30 days | {pct(within30)} |
| Out-of-network share of allowed | {pct(oon)} |
"""
(ROOT / "powerbi" / "expected-values.md").write_text(expected)

print("Done. See reports/financial_analysis.md and reports/ml_results.md")
