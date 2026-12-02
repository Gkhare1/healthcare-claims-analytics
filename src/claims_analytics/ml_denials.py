"""Model 1: predict claim denial at the time a claim is received.

Use case: route high-risk claims to pre-adjudication review, and give providers
feedback before denials happen.

No leakage: only fields known at receipt are used (no amounts allowed or paid,
no adjudication dates). Provider denial history is computed from the training
period only. Train/test split is by time, as the model would be used.
"""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, average_precision_score, roc_curve
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .common import load, CHARTS, C, SERIES

CUTOFF = pd.Timestamp("2026-04-01")   # train on earlier service dates, test on later
CAT = ["claim_type", "network_status", "specialty", "plan_type"]
NUM = ["submission_lag_days", "late_submission", "auth_required", "auth_missing", "coding_edit_flag",
       "log_billed", "num_lines", "member_age", "provider_hist_denial_rate"]


def build_features():
    c = load("claims")
    c = c[c.claim_status.isin(["Paid", "Denied"])].copy()
    lines = load("claim_lines").groupby("claim_id").size().rename("num_lines")
    c = c.merge(lines, on="claim_id", how="left") \
         .merge(load("providers")[["provider_id", "network_status", "specialty"]], on="provider_id") \
         .merge(load("members")[["member_id", "plan_type", "age"]], on="member_id")
    c["y"] = (c.claim_status == "Denied").astype(int)
    c["submission_lag_days"] = (c.received_date - c.service_date).dt.days
    c["late_submission"] = (c.submission_lag_days > 90).astype(int)
    c["auth_required"] = c.prior_auth_required
    c["auth_missing"] = ((c.prior_auth_required == 1) & (c.prior_auth_obtained.fillna(1) == 0)).astype(int)
    c["log_billed"] = np.log1p(c.billed_amount)
    c["member_age"] = c.age

    train = c[c.service_date < CUTOFF].copy()
    test = c[c.service_date >= CUTOFF].copy()
    # Provider history from the training period only, smoothed toward the overall rate
    prior, k = train.y.mean(), 20
    hist = train.groupby("provider_id").y.agg(["sum", "count"])
    rate = (hist["sum"] + prior * k) / (hist["count"] + k)
    for df in (train, test):
        df["provider_hist_denial_rate"] = df.provider_id.map(rate).fillna(prior)
    return train, test


def run():
    train, test = build_features()
    pre = ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore"), CAT), ("num", StandardScaler(), NUM)])
    models = {
        "Logistic regression": Pipeline([("pre", pre), ("m", LogisticRegression(max_iter=2000, class_weight="balanced"))]),
        "Gradient boosting": Pipeline([("pre", ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore"), CAT)],
                                                                remainder="passthrough")),
                                       ("m", HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06,
                                                                            max_leaf_nodes=31, random_state=0))]),
    }
    X_tr, X_te = train[CAT + NUM], test[CAT + NUM]
    results, scores = [], {}
    for name, model in models.items():
        model.fit(X_tr, train.y)
        p = model.predict_proba(X_te)[:, 1]
        scores[name] = p
        top = p >= np.quantile(p, 0.9)                                     # review the riskiest 10%
        results.append({"model": name, "auc": roc_auc_score(test.y, p), "avg_precision": average_precision_score(test.y, p),
                        "precision_top10": test.y[top].mean(), "recall_top10": test.y[top].sum() / test.y.sum()})
    res = pd.DataFrame(results)
    best = res.sort_values("auc").iloc[-1].model

    # Permutation importance on a sample of the test set (model-agnostic)
    sample = X_te.sample(min(8000, len(X_te)), random_state=0)
    imp = permutation_importance(models[best], sample, test.y.loc[sample.index], scoring="roc_auc",
                                 n_repeats=3, random_state=0)
    importance = pd.Series(imp.importances_mean, index=CAT + NUM).sort_values(ascending=False).head(8)

    # Charts
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    ax = axes[0]
    for (name, p), col in zip(scores.items(), SERIES):
        fpr, tpr, _ = roc_curve(test.y, p)
        ax.plot(fpr, tpr, color=col, lw=2, label=f"{name} (AUC {roc_auc_score(test.y, p):.2f})")
    ax.plot([0, 1], [0, 1], color=C["neutral"], lw=1, ls=(0, (4, 3)))
    ax.set_xlabel("False positive rate"); ax.set_ylabel("True positive rate")
    ax.set_title("Denial model: ROC on held-out months"); ax.legend(loc="lower right")
    ax = axes[1]
    ax.barh(importance.index[::-1], importance.values[::-1], color=SERIES[0], height=0.55)
    ax.set_title(f"Top drivers ({best}, permutation importance)"); ax.grid(axis="y", visible=False)
    ax.set_xlabel("Drop in AUC when shuffled")
    fig.tight_layout(); fig.savefig(CHARTS / "ml_denials.png"); plt.close(fig)

    billed_flagged = test.billed_amount[scores[best] >= np.quantile(scores[best], 0.9)][test.y == 1].sum()
    return {"results": res, "best": best, "importance": importance, "base_rate": test.y.mean(),
            "n_train": len(train), "n_test": len(test), "billed_caught": billed_flagged}
