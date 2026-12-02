# Machine learning results

*Synthetic data. All metrics are on held-out data the models never saw in training.*

## 1. Claim denial prediction
**Question:** when a claim arrives, how likely is it to be denied?
**Data:** 83,545 adjudicated claims for training (service before Apr 2026), 37,400 for testing (Apr 2026 onward). Test denial rate: 6.6%.
**Features (known at receipt only):** claim type, network status, specialty, plan, submission lag, prior authorization status, clearinghouse coding edit, billed amount, lines, member age, provider's historical denial rate (from the training period only).

| model | ROC AUC | Average precision | Precision (top 10%) | Recall (top 10%) |
|---|---|---|---|---|
| Logistic regression | 0.721 | 0.237 | 22.8% | 34.5% |
| Gradient boosting | 0.72 | 0.246 | 22.9% | 34.8% |

![Denials](charts/ml_denials.png)

**Reading the results:** reviewing the riskiest 10% of incoming claims would catch about 35% of denials, at about 3.5× the base rate, covering $2,652,701 in billed charges. The strongest signals are the provider's denial history, coding edits, late submission and missing prior authorization. About 40% of denials in this data (eligibility, duplicates, medical necessity) have no signal at receipt, which caps achievable accuracy. Gradient boosting doesn't meaningfully beat logistic regression here, so the simpler, explainable model is the better choice.

## 2. High-cost member prediction
**Question:** which members will be in the top 10% of cost next year?
**Data:** 6,382 members with at least 6 months of 2025 coverage and 4 months in 2026. Features from 2025; target = top 10% of allowed cost per member month, Jan–Aug 2026. 30% held out for testing.

| model | ROC AUC | Lift (top 10%) | High-cost members found (top 10%) |
|---|---|---|---|
| Baseline: rank by 2025 cost | 0.701 | 2.6x | 26.0% |
| Logistic regression | 0.784 | 4.2x | 41.7% |
| Gradient boosting | 0.775 | 3.5x | 35.4% |

![High cost](charts/ml_high_cost.png)

**Reading the results:** the usual approach, picking last year's most expensive members, finds 26% of next year's high-cost members in the top 10%. The logistic regression model finds 42%, because many high-cost events (admissions, new diagnoses) happen to members who weren't expensive last year but have risk factors. Strongest predictors (standardized logistic coefficients): risk_score (+0.78), age (+0.39), plan_ma (-0.15), office_visits_2025 (+0.07), plan_medicaid (-0.06), is_female (-0.06).

## 3. Provider billing anomaly detection
**Question:** which physicians' billing patterns differ most from their specialty peers?
**Method:** Isolation Forest (unsupervised) on peer-standardized features: share of 99215 visits, average E/M level, lab units per line, allowed per claim, lines per claim, claims per member. 425 physicians with at least 50 paid claims.

**Result:** of the 8 physicians with injected upcoding, **8 appear in the top 15** of the review list. The answer key was not used to train the model.

![Anomalies](charts/ml_anomaly.png)

Top 10 for review:

| provider_id | specialty | claims | share_99215 | avg_em_level | lab_units_per_line | allowed_per_claim | top_signal | anomaly_score |
|---|---|---|---|---|---|---|---|---|
| P00409 | Pulmonology | 104 | 37.5% | 4.1 | 2.51 | $263 | lab_units_per_line | 0.742 |
| P00077 | Internal Medicine | 158 | 35.4% | 4.01 | 2.58 | $259 | lab_units_per_line | 0.741 |
| P00280 | Nephrology | 246 | 42.7% | 4.13 | 2.54 | $263 | share_99215 | 0.74 |
| P00035 | Family Medicine | 108 | 34.3% | 4.02 | 2.53 | $258 | lab_units_per_line | 0.725 |
| P00169 | Nephrology | 138 | 29.7% | 3.87 | 2.48 | $246 | lab_units_per_line | 0.69 |
| P00359 | Pediatrics | 398 | 41.0% | 4.09 | 2.45 | $264 | share_99215 | 0.688 |
| P00140 | Pediatrics | 338 | 33.1% | 3.96 | 2.47 | $250 | lab_units_per_line | 0.665 |
| P00074 | Pediatrics | 78 | 34.6% | 3.99 | 2.54 | $255 | lab_units_per_line | 0.654 |
| P00017 | Psychiatry | 74 | 13.5% | 3.5 | 1.0 | $283 | avg_em_level | 0.62 |
| P00371 | Endocrinology | 55 | 10.9% | 3.49 | 1.0 | $210 | avg_em_level | 0.602 |

**Caveat:** the injected pattern is strong and consistent, so it's easier to find than real fraud, waste and abuse. In practice the list is a starting point for a clinical coding review, not evidence of wrongdoing.

## Limitations and next steps
- Synthetic data follows patterns I designed; real claims are messier, so expect lower accuracy.
- Calibrate denial probabilities and choose the review threshold based on reviewer capacity and dollars at stake.
- Add pharmacy claims and social determinants to the high-cost model, and check fairness across age, gender and plan.
- Monitor drift monthly: denial rules and provider behavior change.
