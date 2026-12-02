# Health Plan Claims: Financial Analysis, KPIs, Power BI and Machine Learning

An end-to-end analytics project on **synthetic medical claims** from a health plan's point of view: data quality checks, financial KPIs in SQL, a detailed financial analysis in Python with IBNR reserving, three machine learning models, and a Power BI reporting layer.

> ⚠️ **All data is synthetic:** 8,000 fictional members, 540 providers, about 125,000 claims (Jan 2025 – Nov 2026). Fee levels and premiums are illustrative. No real or employer data is included.

![Loss ratio by plan](reports/charts/mlr_by_plan.png)

## Headline results

**Financial** ([full report](reports/financial_analysis.md))
- Completed **medical loss ratio 83.6% (2025) → 81.7% (2026 Jan–Nov)**. Raw paid claims show 73.3% for 2026; the gap is unpaid claims, which the IBNR model fills in.
- **IBNR within 7.9%** of the true value overall, and within 1.4% for every month with at least one month of run-out.
- **Allowed PMPM +3.6%**, driven by unit cost (+3.4 pts) rather than utilization (+0.2 pts). Emergency grew fastest (+14.9%).
- **Top 5% of members = 32% of cost.**
- **Payment integrity:** found duplicate payments and claims paid after coverage ended, both recoverable.

**Machine learning** ([full report](reports/ml_results.md))
| Model | Use case | Result on held-out data |
|---|---|---|
| Denial prediction (logistic regression, gradient boosting) | Flag claims likely to be denied, at receipt | AUC 0.72; reviewing the top 10% catches 35% of denials (3.5× base rate) |
| High-cost member prediction | Pick members for care management | Finds **42%** of next year's top-10% members vs 26% for the "last year's cost" baseline |
| Provider anomaly detection (Isolation Forest, unsupervised) | Rank physicians for billing review | **8 of 8** injected upcoders in the top 15 |

## How it fits together

```
scripts/generate_claims.py     synthetic members, eligibility, premiums, providers, claims, claim lines
        │
sql/01_data_quality.sql        8 data quality rules (orphans, eligibility, duplicates, header/line balance…)
sql/02_financial_kpis.sql      PMPM, premium, loss ratio by month and plan
sql/03_utilization.sql         admits / ER / visits per 1,000, length of stay, top DRGs
sql/04_denials_and_operations  denial rates, turnaround time, out-of-network leakage
sql/05_reporting_marts.sql     star schema for Power BI
        │
src/claims_analytics/
   financial.py                IBNR (chain ladder), completed MLR, trend decomposition, concentration, payment integrity
   ml_denials.py               denial classifier, time-based split, no leakage
   ml_high_cost.py             high-cost member classifier vs baseline
   ml_anomaly.py               Isolation Forest on peer-standardized billing features
        │
reports/   financial_analysis.md, ml_results.md, charts/
powerbi/   data/ (marts), measures.dax, build-guide.md, expected-values.md
tests/     SQL vs pandas, data quality, IBNR accuracy, leakage guard, anomaly recall
```

## Run it

```bash
pip install -r requirements.txt
python scripts/generate_claims.py    # about 30 seconds
python run_all.py                    # SQL, analysis, ML, reports (about 15 seconds)
pytest
```

Then build the dashboard with the [Power BI guide](powerbi/build-guide.md) and check it against [expected-values.md](powerbi/expected-values.md).

## Methods worth noting

- **Incurred basis with IBNR.** Loss ratios use service-month (incurred) claims grossed up by completion factors. Reporting raw paid claims would understate 2026 by 8+ points.
- **Validated reserving.** The generator keeps the true ultimate cost of each month, which a real plan never has, so the IBNR method's accuracy can be measured instead of assumed.
- **Trend decomposition.** PMPM change split into utilization (per 1,000) and unit cost (per service), by claim type, on periods that are effectively complete.
- **No leakage in the denial model.** Only fields known when a claim arrives; provider history computed from the training period only; split by time, not at random.
- **Honest baselines.** The high-cost model is compared with what a plan would do without ML. The denial model shows that about 40% of denials have no signal at receipt.
- **Injected ground truth.** Duplicates, eligibility errors and upcoders are planted on purpose, so every check can be measured.

## Limitations
Synthetic data follows patterns designed into the generator, so real-world accuracy will be lower. Medical claims only: no pharmacy, capitation or risk-adjustment revenue.

---
Built by **Gauri Khare**, Data Product Manager
