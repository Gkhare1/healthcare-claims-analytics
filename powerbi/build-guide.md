# Power BI build guide: Health Plan Financial Performance

Time: about 2–3 hours. Needs Power BI Desktop (free, Windows). Data is in `powerbi/data/`. To refresh it, run `python run_all.py`.

## 1. Load and type the data
**Get data → Text/CSV** for each file in `powerbi/data/`. In Power Query:
- `service_month` columns → Date. `completion_factor`, amounts, `premium` → Decimal number.
- `los_days`, `days_*` → Whole number. Keep `drg` as Text.

## 2. Relationships (one-to-many, single direction)
| From (one) | To (many) | Column |
|---|---|---|
| dim_month | fact_claims | service_month |
| dim_month | fact_member_months | service_month |
| dim_member | fact_claims | member_id |
| dim_member | fact_member_months | member_id |
| dim_provider | fact_claims | provider_id |
| dim_provider | provider_anomaly_scores | provider_id |

Mark `dim_month` as the date table (`service_month`). `dim_member[plan_type]` is the plan slicer. It filters both claims and member months, so PMPM and loss ratio stay correct.

## 3. Measures
Create a `_Measures` table and add everything in [measures.dax](measures.dax). Format ratios as %, money as currency.

## 4. Report pages
| Page | Visuals |
|---|---|
| **Executive summary** | Cards: Member Months, Paid PMPM, Loss Ratio (completed), Loss Ratio (reported), IBNR. Line: Paid PMPM by month. Clustered bar: Loss Ratio (completed) by plan, with a constant line at 85% |
| **Cost drivers** | Stacked column: Allowed PMPM by month × claim type. Matrix: plan × claim type with Allowed PMPM, Admits per 1,000, ER Visits per 1,000, Allowed per Admit. Treemap: Allowed by `drg` (inpatient) |
| **Claims operations** | Cards: Denial Rate, Avg Days to Adjudicate, % within 30 days, Pending Claims. Bar: denials by `denial_reason`. Line: Denial Rate by month. Bar: Denial Rate by `network_status` |
| **Network & payment integrity** | Card: Out-of-network share. Table: `provider_anomaly_scores` sorted by `review_rank`, with conditional formatting on `anomaly_score` |

Slicers on every page: year (`dim_month[year]`), plan (`dim_member[plan_type]`), region.

## 5. Validate
Check your cards against [expected-values.md](expected-values.md) before you share the report. With year = 2025: Paid PMPM, Loss Ratio and Admits per 1,000 must match exactly.

## 6. Security (optional)
Create a role per plan line of business (e.g. `dim_member[plan_type] = "Medicaid"`) and test with **Modeling → View as**.

## 7. Save
Save as `powerbi/Health_Plan_Financials.pbix`, add page screenshots to `reports/charts/`, and commit them.
