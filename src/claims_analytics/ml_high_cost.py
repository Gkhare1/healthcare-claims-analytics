"""Model 2: predict which members will be high-cost next year.

Use case: choose members for care management before their costs rise.

Features come from 2025 only. Target: top 10% of allowed cost per member month
in Jan-Aug 2026 (a period that is effectively complete). Compared against the
simple baseline a plan would use without a model: rank members by 2025 cost.
"""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .common import load, CHARTS, C, SERIES

FEATURES = ["age", "is_female", "risk_score", "has_diabetes", "has_chf", "has_copd", "has_ckd", "has_depression",
            "chronic_count", "plan_ma", "plan_medicaid", "allowed_pmpm_2025", "admits_2025", "er_visits_2025",
            "office_visits_2025", "months_2025"]


def build():
    c = load("claims"); c = c[c.claim_status == "Paid"]
    m = load("members"); mm = load("member_months")
    months25 = mm[mm.month.dt.year == 2025].groupby("member_id").size().rename("months_2025")
    months26 = mm[(mm.month.dt.year == 2026) & (mm.month.dt.month <= 8)].groupby("member_id").size().rename("months_2026")
    c25 = c[c.service_date.dt.year == 2025]
    agg = c25.groupby("member_id").agg(
        allowed_2025=("allowed_amount", "sum"),
        admits_2025=("claim_type", lambda s: (s == "Inpatient").sum()),
        er_visits_2025=("claim_type", lambda s: (s == "Emergency").sum()),
        office_visits_2025=("claim_type", lambda s: (s == "Professional").sum()))
    c26 = c[(c.service_date.dt.year == 2026) & (c.service_date.dt.month <= 8)].groupby("member_id").allowed_amount.sum().rename("allowed_2026")

    d = m.set_index("member_id").join([months25, months26, agg, c26]).fillna(0)
    d = d[(d.months_2025 >= 6) & (d.months_2026 >= 4)].copy()           # enough exposure in both periods
    d["allowed_pmpm_2025"] = d.allowed_2025 / d.months_2025
    d["allowed_pmpm_2026"] = d.allowed_2026 / d.months_2026
    d["is_female"] = (d.gender == "F").astype(int)
    d["chronic_count"] = d[["has_diabetes", "has_chf", "has_copd", "has_ckd", "has_depression"]].sum(axis=1)
    d["plan_ma"] = (d.plan_type == "Medicare Advantage").astype(int)
    d["plan_medicaid"] = (d.plan_type == "Medicaid").astype(int)
    d["y"] = (d.allowed_pmpm_2026 >= d.allowed_pmpm_2026.quantile(0.9)).astype(int)
    return d


def lift_top_decile(y, score):
    top = score >= np.quantile(score, 0.9)
    return y[top].mean() / y.mean(), y[top].sum() / y.sum()


def run():
    d = build()
    tr, te = train_test_split(d, test_size=0.3, random_state=0, stratify=d.y)
    models = {
        "Logistic regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
        "Gradient boosting": HistGradientBoostingClassifier(max_iter=250, learning_rate=0.05, max_leaf_nodes=15, random_state=0),
    }
    rows, curves = [], {}
    base_score = te.allowed_pmpm_2025.values
    lift, capture = lift_top_decile(te.y.values, base_score)
    rows.append({"model": "Baseline: rank by 2025 cost", "auc": roc_auc_score(te.y, base_score), "lift_top10": lift, "capture_top10": capture})
    curves["Baseline: rank by 2025 cost"] = base_score
    for name, model in models.items():
        model.fit(tr[FEATURES], tr.y)
        p = model.predict_proba(te[FEATURES])[:, 1]
        lift, capture = lift_top_decile(te.y.values, p)
        rows.append({"model": name, "auc": roc_auc_score(te.y, p), "lift_top10": lift, "capture_top10": capture})
        curves[name] = p
    res = pd.DataFrame(rows)
    coefs = pd.Series(models["Logistic regression"][-1].coef_[0], index=FEATURES).sort_values(key=abs, ascending=False).head(6)

    # Cumulative gains chart
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    for (name, s), col in zip(curves.items(), [C["neutral"], SERIES[0], SERIES[1]]):
        order = np.argsort(-s)
        gains = np.cumsum(te.y.values[order]) / te.y.sum()
        ax.plot(np.linspace(0, 100, len(gains)), gains * 100, color=col, lw=2, label=name)
    ax.plot([0, 100], [0, 100], color=C["grid"], lw=1)
    ax.axvline(10, color=C["text"], lw=1, ls=(0, (2, 2)))
    ax.text(11, 5, "Top 10% of members\noutreached", fontsize=8.5)
    ax.set_xlabel("% of members contacted (highest predicted risk first)")
    ax.set_ylabel("% of future high-cost members found")
    ax.set_title("High-cost member model: cumulative gains"); ax.legend(loc="lower right")
    fig.savefig(CHARTS / "ml_high_cost.png"); plt.close(fig)
    return {"results": res, "n": len(d), "n_test": len(te), "coefs": coefs}
