# Financial analysis: medical claims

*Synthetic data. Extract date 2026-12-01. Service months Jan 2025 – Nov 2026. Medical claims only (no pharmacy).*

## Key findings
- **Loss ratio fell.** Completed MLR fell from **83.6%** in 2025 to **81.7%** in 2026 (Jan–Nov). Reported claims alone show 73.3% for 2026 because recent months are incomplete, so without an IBNR adjustment 2026 would look 8.4 percentage points better than it is.
- **Cost trend.** Allowed PMPM changed **+3.6%** (Jan–Aug 2026 vs 2025), below the 6% premium increase. Unit cost contributed +3.4% and utilization +0.2%, so the main driver is **unit cost**. Emergency had the fastest growth (+14.9%).
- **IBNR.** Completion factors estimated **$2,947,607** of claims incurred but not yet paid. The true figure was $3,201,459 (-7.9%). Months with at least one month of run-out were within ±1.4%; the latest month, only 12% complete, was off by -8.2%, the usual weak spot of completion factors.
- **Cost is concentrated.** The top 5% of members drove **32%** of 2025 allowed cost. 16 members exceeded $50,000, and 2% had no paid claims.
- **Payment integrity.** 45 duplicate claims were paid twice (**$14,180**), and 30 claims were paid for dates after coverage ended (**$5,983**). Both are recoverable.

## 1. Medical loss ratio by plan
![MLR](charts/mlr_by_plan.png)

| year | plan_type | Premium | Paid (reported) | Paid (completed) | Paid PMPM | MLR reported | MLR completed |
|---|---|---|---|---|---|---|---|
| 2025 | Commercial HMO | $6,205,500 | $5,293,742 | $5,293,742 | $255.92 | 85.3% | 85.3% |
| 2025 | Commercial PPO | $11,028,240 | $9,031,746 | $9,031,746 | $278.45 | 81.9% | 81.9% |
| 2025 | Medicaid | $4,680,375 | $3,871,481 | $3,871,481 | $310.19 | 82.7% | 82.7% |
| 2025 | Medicare Advantage | $13,073,710 | $11,053,104 | $11,053,104 | $667.90 | 84.5% | 84.5% |
| 2026 | Commercial HMO | $6,260,148 | $4,637,759 | $5,183,274 | $263.30 | 74.1% | 82.8% |
| 2026 | Commercial PPO | $11,150,055 | $7,975,186 | $8,973,115 | $290.04 | 71.5% | 80.5% |
| 2026 | Medicaid | $4,717,928 | $3,446,111 | $3,756,242 | $316.48 | 73.0% | 79.6% |
| 2026 | Medicare Advantage | $12,959,602 | $9,654,752 | $10,748,786 | $694.55 | 74.5% | 82.9% |

*Completed = reported paid ÷ completion factor for the service month. 2026 covers Jan–Nov.*

## 2. Reserving: IBNR (incurred but not reported)
Chain-ladder completion factors on paid claims, by service month and months since service, using volume-weighted development over the latest 12 months.

![IBNR](charts/ibnr_completion.png)

| service_month | Paid to date | Completion | Estimated ultimate | IBNR | Actual ultimate | Estimate error |
|---|---|---|---|---|---|---|
| 2026-06 | $2,416,115 | 99.3% | $2,434,162 | $18,047 | $2,454,665 | -0.8% |
| 2026-07 | $2,311,939 | 99.0% | $2,335,732 | $23,793 | $2,324,009 | +0.5% |
| 2026-08 | $2,520,642 | 98.9% | $2,548,420 | $27,778 | $2,534,130 | +0.6% |
| 2026-09 | $2,461,138 | 98.2% | $2,506,754 | $45,616 | $2,504,780 | +0.1% |
| 2026-10 | $1,857,483 | 77.0% | $2,412,703 | $555,219 | $2,445,903 | -1.4% |
| 2026-11 | $305,369 | 11.9% | $2,558,268 | $2,252,898 | $2,787,201 | -8.2% |

Completion by lag (months after service): 0: 11.9%, 1: 77.0%, 2: 98.2%, 3: 98.9%, 4: 99.0%, 5: 99.3%.

## 3. PMPM trend and drivers
![PMPM](charts/pmpm_trend.png)

Trend split into utilization and unit cost, Jan–Aug 2026 vs Jan–Aug 2025 (both effectively complete):

| claim_type | Allowed PMPM 2025 | Allowed PMPM 2026 | Utilization | Unit cost | PMPM |
|---|---|---|---|---|---|
| Emergency | $47.01 | $53.99 | +6.6% | +7.7% | +14.9% |
| Inpatient | $123.78 | $116.07 | -4.8% | -1.5% | -6.2% |
| Outpatient | $112.31 | $118.56 | +1.1% | +4.4% | +5.6% |
| Professional | $123.22 | $132.21 | +1.8% | +5.4% | +7.3% |

Total allowed PMPM change: **+3.6%**.

## 4. Utilization (2025, per 1,000 members per year)
| plan_type | admits_per_1000 | avg_length_of_stay | er_visits_per_1000 | allowed_per_admit | allowed_per_er_visit |
|---|---|---|---|---|---|
| Commercial HMO | 48.7 | 3.71 | 233.2 | 20050.0 | 2004.0 |
| Commercial PPO | 67.0 | 3.83 | 236.0 | 18131.0 | 1976.0 |
| Medicaid | 55.8 | 3.41 | 234.6 | 19512.0 | 1945.0 |
| Medicare Advantage | 145.7 | 3.49 | 495.3 | 18098.0 | 2060.0 |

## 5. Cost concentration
![Concentration](charts/cost_concentration.png)

## 6. Payment integrity
| Finding | Claims | Paid amount | Action |
|---|---|---|---|
| Duplicate claims paid twice | 45 | $14,180 | Recover; add a pre-payment duplicate edit |
| Services after coverage ended | 30 | $5,983 | Recover; fix eligibility file timing |

## Recommendations
1. Book IBNR monthly from completion factors, and never report MLR on raw paid claims. For the most recent month, blend completion factors with a PMPM-based estimate (Bornhuetter-Ferguson), because completion is too low for factors alone.
2. Set the 2027 premium trend from the observed +3.6% cost trend plus margin, and review it by claim type, starting with Emergency.
3. Address unit cost: renegotiate the highest-cost contracts and steer imaging and outpatient surgery to lower-cost sites.
4. Launch care management for the top 5% of members (see the high-cost prediction model in the ML report).
5. Add pre-payment edits for duplicates and eligibility, and recover the overpayments above.
