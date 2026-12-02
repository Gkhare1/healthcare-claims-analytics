"""Financial analysis of medical claims (payer view).

1. Reserving: IBNR with completion factors (chain ladder), checked against truth
2. Medical loss ratio by plan, reported vs completed
3. PMPM trend and its split into utilization and unit cost
4. Cost concentration (high-cost claimants)
5. Payment integrity findings from the data quality checks
"""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

from .common import load, query, RAW, CHARTS, AS_OF, C, SERIES, money, pct, md_table


def month_diff(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a.dt.year - b.dt.year) * 12 + (a.dt.month - b.dt.month)


# ------------------------------------------------------------------ 1. IBNR
def ibnr(claims: pd.DataFrame):
    """Chain-ladder completion factors on paid amounts by service month x payment lag."""
    paid = claims[claims.claim_status == "Paid"].copy()
    paid["svc_m"] = paid.service_date.dt.to_period("M")
    paid["lag"] = month_diff(paid.paid_date, paid.service_date)
    tri = paid.pivot_table(index="svc_m", columns="lag", values="paid_amount", aggfunc="sum", fill_value=0)
    as_of_m = (AS_OF - pd.Timedelta(days=1)).to_period("M")          # last full month = Nov 2026
    max_lag = {m: (as_of_m - m).n for m in tri.index}
    tri = tri.reindex(columns=range(max(max_lag.values()) + 1), fill_value=0)
    cum = tri.cumsum(axis=1)
    for m, ml in max_lag.items():                                       # mask cells not yet observable
        cum.loc[m, cum.columns > ml] = np.nan

    # Age-to-age factors: volume-weighted over the most recent 12 service months that have both ages
    factors = []
    for k in range(cum.columns.max()):
        rows = [m for m in cum.index if max_lag[m] >= k + 1][-12:]
        num, den = cum.loc[rows, k + 1].sum(), cum.loc[rows, k].sum()
        factors.append(num / den if den else 1.0)
    factors = np.array(factors)
    cdf = np.append(np.cumprod(factors[::-1])[::-1], 1.0)              # lag k -> ultimate
    completion = 1 / cdf

    est = pd.DataFrame({"service_month": cum.index.astype(str),
                        "paid_to_date": [cum.loc[m, max_lag[m]] for m in cum.index],
                        "lag": [max_lag[m] for m in cum.index]})
    est["completion"] = [completion[min(l, len(completion) - 1)] for l in est.lag]
    est["estimated_ultimate"] = est.paid_to_date / est.completion
    est["ibnr"] = est.estimated_ultimate - est.paid_to_date
    truth = pd.read_csv(RAW / "_truth_incurred_by_month.csv")
    est = est.merge(truth[["service_month", "ultimate_paid"]], on="service_month", how="left")
    return est, completion


# ------------------------------------------------------------------ 2-5. analysis
def run():
    claims = load("claims")
    members = load("members")
    mm = load("member_months")
    prem = query("SELECT * FROM premiums")
    claims = claims.merge(members[["member_id", "plan_type", "risk_score"]], on="member_id")
    findings = {}

    # ---- IBNR
    est, completion = ibnr(claims)
    recent = est.tail(6)
    total_ibnr = est.ibnr.sum()
    true_ibnr = (est.ultimate_paid - est.paid_to_date).sum()
    findings["ibnr_total"] = total_ibnr
    findings["ibnr_true"] = true_ibnr
    findings["ibnr_error"] = total_ibnr / true_ibnr - 1
    pbi_month = CHARTS.parents[1] / "powerbi" / "data" / "dim_month.csv"
    if pbi_month.exists():
        dm = pd.read_csv(pbi_month).drop(columns=["completion_factor"], errors="ignore")
        dm["key"] = dm.service_month.str[:7]
        dm = dm.merge(est[["service_month", "completion"]].rename(columns={"service_month": "key", "completion": "completion_factor"}),
                      on="key", how="left").drop(columns="key")
        dm.to_csv(pbi_month, index=False)

    fig, ax = plt.subplots(figsize=(10, 4.2))
    x = range(len(est))
    ax.plot(x, est.paid_to_date / 1e6, color=C["neutral"], lw=2, label="Paid to date")
    ax.plot(x, est.estimated_ultimate / 1e6, color=SERIES[0], lw=2, marker="o", ms=3.5, label="Estimated ultimate (paid + IBNR)")
    ax.plot(x, est.ultimate_paid / 1e6, color=SERIES[1], lw=2, ls=(0, (4, 3)), label="Actual ultimate (hidden truth)")
    ax.set_xticks(list(x)[::2]); ax.set_xticklabels(est.service_month.str[2:].tolist()[::2])
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:.1f}M"))
    ax.set_title("Incurred claims by service month: reported vs IBNR-completed")
    ax.legend(loc="lower left")
    fig.savefig(CHARTS / "ibnr_completion.png"); plt.close(fig)

    # ---- Completed paid by plan and month (allocate IBNR to plans by share of paid in month)
    paid_pm = claims[claims.claim_status == "Paid"].assign(service_month=claims.service_date.dt.to_period("M").astype(str)) \
        .groupby(["service_month", "plan_type"]).paid_amount.sum().reset_index()
    paid_pm = paid_pm.merge(est[["service_month", "completion"]], on="service_month")
    paid_pm["paid_completed"] = paid_pm.paid_amount / paid_pm.completion
    mmp = mm.assign(service_month=mm.month.dt.to_period("M").astype(str), year=mm.month.dt.year) \
        .merge(prem, on=["plan_type", "year"]).groupby(["service_month", "plan_type", "year"]) \
        .agg(member_months=("member_id", "size"), premium=("premium_pmpm", "sum")).reset_index()
    fin = mmp.merge(paid_pm, on=["service_month", "plan_type"], how="left").fillna(0)

    mlr = fin.groupby(["year", "plan_type"]).agg(premium=("premium", "sum"), paid_reported=("paid_amount", "sum"),
                                                 paid_completed=("paid_completed", "sum"), mm=("member_months", "sum")).reset_index()
    mlr["mlr_reported"] = mlr.paid_reported / mlr.premium
    mlr["mlr_completed"] = mlr.paid_completed / mlr.premium
    mlr["paid_pmpm_completed"] = mlr.paid_completed / mlr.mm
    tot = mlr.groupby("year")[["premium", "paid_reported", "paid_completed", "mm"]].sum()
    findings["mlr_2025"] = tot.loc[2025, "paid_completed"] / tot.loc[2025, "premium"]
    findings["mlr_2026"] = tot.loc[2026, "paid_completed"] / tot.loc[2026, "premium"]
    findings["mlr_2026_reported"] = tot.loc[2026, "paid_reported"] / tot.loc[2026, "premium"]

    fig, ax = plt.subplots(figsize=(10, 4.2))
    plans = sorted(mlr.plan_type.unique())
    w = 0.36
    for i, yr in enumerate([2025, 2026]):
        vals = mlr[mlr.year == yr].set_index("plan_type").loc[plans, "mlr_completed"] * 100
        bars = ax.bar(np.arange(len(plans)) + (i - 0.5) * w, vals, width=w - 0.04, color=SERIES[i],
                      label=f"{yr}" + (" (Jan–Nov, IBNR-completed)" if yr == 2026 else ""))
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v - 3, f"{v:.1f}%", ha="center", va="top", fontsize=8.5, color=C["text"])
    ax.axhline(85, color=C["text"], lw=1, label="85% MLR floor (large-group commercial)")
    ax.set_xticks(range(len(plans))); ax.set_xticklabels(plans); ax.set_ylim(0, 100)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.grid(axis="x", visible=False)
    ax.set_title("Medical loss ratio by plan (medical claims only)", pad=28)
    ax.legend(loc="lower left", ncol=3, bbox_to_anchor=(0, 1.0), borderaxespad=0.2)
    fig.savefig(CHARTS / "mlr_by_plan.png"); plt.close(fig)

    # ---- PMPM trend (completed)
    monthly = fin.groupby("service_month").agg(paid=("paid_completed", "sum"), mm=("member_months", "sum")).reset_index()
    monthly["pmpm"] = monthly.paid / monthly.mm
    monthly["rolling3"] = monthly.pmpm.rolling(3).mean()
    fig, ax = plt.subplots(figsize=(10, 3.8))
    ax.plot(range(len(monthly)), monthly.pmpm, color=SERIES[0], lw=2, marker="o", ms=3.5, label="Paid PMPM (completed)")
    ax.plot(range(len(monthly)), monthly.rolling3, color=C["neutral"], lw=2, ls=(0, (4, 3)), label="3-month rolling average")
    ax.set_xticks(range(0, len(monthly), 2)); ax.set_xticklabels(monthly.service_month.str[2:].tolist()[::2])
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:.0f}"))
    ax.set_title("Paid per member per month (all plans)")
    ax.legend(loc="upper left")
    fig.savefig(CHARTS / "pmpm_trend.png"); plt.close(fig)

    # ---- Trend decomposition: Jan-Aug 2026 vs Jan-Aug 2025 (both effectively complete)
    def period(year):
        c = claims[(claims.claim_status == "Paid") & (claims.service_date.dt.year == year) & (claims.service_date.dt.month <= 8)]
        m = mm[(mm.month.dt.year == year) & (mm.month.dt.month <= 8)]
        g = c.groupby("claim_type").agg(claims=("claim_id", "size"), allowed=("allowed_amount", "sum"))
        g["util_per_1000"] = g.claims / len(m) * 12000
        g["unit_cost"] = g.allowed / g.claims
        g["pmpm"] = g.allowed / len(m)
        return g
    p25, p26 = period(2025), period(2026)
    dec = pd.DataFrame({"pmpm_2025": p25.pmpm, "pmpm_2026": p26.pmpm,
                        "utilization_change": p26.util_per_1000 / p25.util_per_1000 - 1,
                        "unit_cost_change": p26.unit_cost / p25.unit_cost - 1})
    dec["pmpm_change"] = dec.pmpm_2026 / dec.pmpm_2025 - 1
    total_change = dec.pmpm_2026.sum() / dec.pmpm_2025.sum() - 1
    findings["allowed_pmpm_trend"] = total_change

    # ---- Cost concentration (2025 allowed per member)
    c25 = claims[(claims.claim_status == "Paid") & (claims.service_date.dt.year == 2025)]
    per_member = c25.groupby("member_id").allowed_amount.sum().reindex(
        mm[mm.month.dt.year == 2025].member_id.unique(), fill_value=0).sort_values(ascending=False)
    total = per_member.sum()
    conc = {f"Top {int(p * 100)}%": per_member.head(int(len(per_member) * p)).sum() / total for p in (0.01, 0.05, 0.10, 0.20)}
    findings["top5_share"] = conc["Top 5%"]
    findings["members_over_50k"] = int((per_member > 50_000).sum())
    findings["zero_cost_members"] = (per_member == 0).mean()

    fig, ax = plt.subplots(figsize=(7, 3.4))
    bars = ax.barh(list(conc)[::-1], [v * 100 for v in list(conc.values())[::-1]], color=SERIES[0], height=0.55)
    for b, v in zip(bars, list(conc.values())[::-1]):
        ax.text(v * 100 + 1, b.get_y() + b.get_height() / 2, f"{v:.0%}", va="center", fontsize=9)
    ax.set_xlim(0, 100); ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.grid(axis="y", visible=False)
    ax.set_title("Share of 2025 allowed cost by member percentile")
    fig.savefig(CHARTS / "cost_concentration.png"); plt.close(fig)

    # ---- Payment integrity
    dup_keys = ["member_id", "provider_id", "service_date", "claim_type", "billed_amount"]
    paid_c = claims[claims.claim_status == "Paid"]
    dups = paid_c[paid_c.duplicated(dup_keys, keep="first")]
    m_idx = members.set_index("member_id")
    after = paid_c[paid_c.service_date > paid_c.member_id.map(m_idx.enroll_end)]
    findings["dup_paid"] = dups.paid_amount.sum(); findings["dup_n"] = len(dups)
    findings["inelig_paid"] = after.paid_amount.sum(); findings["inelig_n"] = len(after)

    # ---- Report
    mlr_tbl = mlr.assign(**{"Premium": mlr.premium.map(money), "Paid (reported)": mlr.paid_reported.map(money),
                            "Paid (completed)": mlr.paid_completed.map(money), "Paid PMPM": mlr.paid_pmpm_completed.map(lambda v: money(v, 2)),
                            "MLR reported": mlr.mlr_reported.map(pct), "MLR completed": mlr.mlr_completed.map(pct)}) \
        [["year", "plan_type", "Premium", "Paid (reported)", "Paid (completed)", "Paid PMPM", "MLR reported", "MLR completed"]]
    dec_tbl = dec.reset_index().assign(**{
        "Allowed PMPM 2025": dec.pmpm_2025.map(lambda v: money(v, 2)).values,
        "Allowed PMPM 2026": dec.pmpm_2026.map(lambda v: money(v, 2)).values,
        "Utilization": dec.utilization_change.map(lambda v: f"{v:+.1%}").values,
        "Unit cost": dec.unit_cost_change.map(lambda v: f"{v:+.1%}").values,
        "PMPM": dec.pmpm_change.map(lambda v: f"{v:+.1%}").values})[["claim_type", "Allowed PMPM 2025", "Allowed PMPM 2026", "Utilization", "Unit cost", "PMPM"]]
    ibnr_tbl = recent.assign(**{"Paid to date": recent.paid_to_date.map(money), "Completion": recent.completion.map(pct),
                                "Estimated ultimate": recent.estimated_ultimate.map(money), "IBNR": recent.ibnr.map(money),
                                "Actual ultimate": recent.ultimate_paid.map(money),
                                "Estimate error": (recent.estimated_ultimate / recent.ultimate_paid - 1).map(lambda v: f"{v:+.1%}")}) \
        [["service_month", "Paid to date", "Completion", "Estimated ultimate", "IBNR", "Actual ultimate", "Estimate error"]]
    util = pd.read_csv(RAW.parent.parent / "outputs" / "sql" / "utilization_2025.csv")
    util_tbl = util[["plan_type", "admits_per_1000", "avg_length_of_stay", "er_visits_per_1000", "allowed_per_admit", "allowed_per_er_visit"]]

    # Contribution of utilization vs unit cost to the PMPM change (weighted by 2025 PMPM)
    base = dec.pmpm_2025.sum()
    util_effect = (dec.pmpm_2025 * dec.utilization_change).sum() / base
    cost_effect = total_change - util_effect
    driver = "unit cost" if abs(cost_effect) > abs(util_effect) else "utilization"
    top_line = dec.pmpm_change.idxmax()
    mlr_dir = "rose" if findings["mlr_2026"] > findings["mlr_2025"] else "fell"
    prem_trend = prem.query("year == 2026").premium_pmpm.sum() / prem.query("year == 2025").premium_pmpm.sum() - 1
    trend_vs_prem = ("above" if total_change > prem_trend else "below") + f" the {prem_trend:.0%} premium increase"
    latest = est.iloc[-1]
    latest_err = latest.estimated_ultimate / latest.ultimate_paid - 1
    older = est[est.lag >= 1]
    older_err = (older.estimated_ultimate / older.ultimate_paid - 1).abs().max()
    findings.update(util_effect=util_effect, cost_effect=cost_effect)

    report = f"""# Financial analysis: medical claims

*Synthetic data. Extract date {AS_OF.date()}. Service months Jan 2025 – Nov 2026. Medical claims only (no pharmacy).*

## Key findings
- **Loss ratio {mlr_dir}.** Completed MLR {mlr_dir} from **{pct(findings['mlr_2025'])}** in 2025 to **{pct(findings['mlr_2026'])}** in 2026 (Jan–Nov). Reported claims alone show {pct(findings['mlr_2026_reported'])} for 2026 because recent months are incomplete, so without an IBNR adjustment 2026 would look {(findings['mlr_2026'] - findings['mlr_2026_reported']) * 100:.1f} percentage points better than it is.
- **Cost trend.** Allowed PMPM changed **{findings['allowed_pmpm_trend']:+.1%}** (Jan–Aug 2026 vs 2025), {trend_vs_prem}. Unit cost contributed {cost_effect:+.1%} and utilization {util_effect:+.1%}, so the main driver is **{driver}**. {top_line} had the fastest growth ({dec.loc[top_line, 'pmpm_change']:+.1%}).
- **IBNR.** Completion factors estimated **{money(findings['ibnr_total'])}** of claims incurred but not yet paid. The true figure was {money(findings['ibnr_true'])} ({findings['ibnr_error']:+.1%}). Months with at least one month of run-out were within ±{older_err:.1%}; the latest month, only {latest.completion:.0%} complete, was off by {latest_err:+.1%}, the usual weak spot of completion factors.
- **Cost is concentrated.** The top 5% of members drove **{pct(findings['top5_share'], 0)}** of 2025 allowed cost. {findings['members_over_50k']} members exceeded $50,000, and {pct(findings['zero_cost_members'], 0)} had no paid claims.
- **Payment integrity.** {findings['dup_n']} duplicate claims were paid twice (**{money(findings['dup_paid'])}**), and {findings['inelig_n']} claims were paid for dates after coverage ended (**{money(findings['inelig_paid'])}**). Both are recoverable.

## 1. Medical loss ratio by plan
![MLR](charts/mlr_by_plan.png)

{md_table(mlr_tbl)}

*Completed = reported paid ÷ completion factor for the service month. 2026 covers Jan–Nov.*

## 2. Reserving: IBNR (incurred but not reported)
Chain-ladder completion factors on paid claims, by service month and months since service, using volume-weighted development over the latest 12 months.

![IBNR](charts/ibnr_completion.png)

{md_table(ibnr_tbl)}

Completion by lag (months after service): {", ".join(f"{k}: {v:.1%}" for k, v in enumerate(completion[:6]))}.

## 3. PMPM trend and drivers
![PMPM](charts/pmpm_trend.png)

Trend split into utilization and unit cost, Jan–Aug 2026 vs Jan–Aug 2025 (both effectively complete):

{md_table(dec_tbl)}

Total allowed PMPM change: **{total_change:+.1%}**.

## 4. Utilization (2025, per 1,000 members per year)
{md_table(util_tbl)}

## 5. Cost concentration
![Concentration](charts/cost_concentration.png)

## 6. Payment integrity
| Finding | Claims | Paid amount | Action |
|---|---|---|---|
| Duplicate claims paid twice | {findings['dup_n']} | {money(findings['dup_paid'])} | Recover; add a pre-payment duplicate edit |
| Services after coverage ended | {findings['inelig_n']} | {money(findings['inelig_paid'])} | Recover; fix eligibility file timing |

## Recommendations
1. Book IBNR monthly from completion factors, and never report MLR on raw paid claims. For the most recent month, blend completion factors with a PMPM-based estimate (Bornhuetter-Ferguson), because completion is too low for factors alone.
2. Set the 2027 premium trend from the observed {findings['allowed_pmpm_trend']:+.1%} cost trend plus margin, and review it by claim type, starting with {top_line}.
3. Address {driver}: {"renegotiate the highest-cost contracts and steer imaging and outpatient surgery to lower-cost sites" if driver == "unit cost" else "expand care management and site-of-care programs to reduce avoidable visits"}.
4. Launch care management for the top 5% of members (see the high-cost prediction model in the ML report).
5. Add pre-payment edits for duplicates and eligibility, and recover the overpayments above.
"""
    (CHARTS.parent / "financial_analysis.md").write_text(report)
    return findings
