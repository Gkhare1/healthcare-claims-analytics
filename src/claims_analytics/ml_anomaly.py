"""Model 3: unsupervised detection of unusual provider billing (payment integrity).

Use case: rank physicians for billing review. No labels are used for training;
the answer key of injected upcoders is used only afterwards to measure how well
the ranking works.

Features compare each physician's billing pattern with peers in the same specialty.
"""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from .common import load, RAW, CHARTS, C, SERIES

EM_LEVEL = {"99212": 2, "99213": 3, "99214": 4, "99215": 5}


def build():
    c = load("claims"); c = c[(c.claim_type == "Professional") & (c.claim_status == "Paid")]
    lines = load("claim_lines").merge(c[["claim_id", "provider_id", "member_id"]], on="claim_id")
    em = lines[lines.procedure_code.isin(EM_LEVEL)].assign(level=lambda x: x.procedure_code.map(EM_LEVEL))
    labs = lines[lines.procedure_code.isin(["80053", "85025"])]
    f = pd.DataFrame({
        "claims": c.groupby("provider_id").size(),
        "share_99215": em.groupby("provider_id")["level"].apply(lambda s: (s == 5).mean()),
        "avg_em_level": em.groupby("provider_id")["level"].mean(),
        "lab_units_per_line": labs.groupby("provider_id").units.mean(),
        "allowed_per_claim": c.groupby("provider_id").allowed_amount.mean(),
        "lines_per_claim": lines.groupby("provider_id").size() / c.groupby("provider_id").size(),
        "claims_per_member": c.groupby("provider_id").size() / c.groupby("provider_id").member_id.nunique(),
    }).fillna({"lab_units_per_line": 1.0})
    f = f[f.claims >= 50].join(load("providers").set_index("provider_id")[["specialty", "network_status"]])
    feats = ["share_99215", "avg_em_level", "lab_units_per_line", "allowed_per_claim", "lines_per_claim", "claims_per_member"]
    # Compare with specialty peers: z-score within specialty
    z = f.groupby("specialty")[feats].transform(lambda s: (s - s.mean()) / (s.std(ddof=0) + 1e-9))
    return f, z, feats


def run():
    f, z, feats = build()
    iso = IsolationForest(n_estimators=400, contamination=0.03, random_state=0).fit(z)
    f["anomaly_score"] = -iso.score_samples(z)                       # higher = more unusual
    f["max_peer_z"] = z.abs().max(axis=1)
    f["top_signal"] = z.abs().idxmax(axis=1)
    truth = pd.read_csv(RAW / "_truth_upcoding_providers.csv").set_index("provider_id").is_injected_upcoder
    f["is_injected_upcoder"] = f.index.map(truth).fillna(False).astype(bool)
    ranked = f.sort_values("anomaly_score", ascending=False)
    k = 15
    found = int(ranked.head(k).is_injected_upcoder.sum())
    total = int(f.is_injected_upcoder.sum())

    fig, ax = plt.subplots(figsize=(7.5, 4.4))
    normal = f[~f.index.isin(ranked.head(k).index)]
    flagged = ranked.head(k)
    ax.scatter(normal.share_99215 * 100, normal.allowed_per_claim, s=18, color=C["neutral"], alpha=0.6, label="Other physicians")
    ax.scatter(flagged.share_99215 * 100, flagged.allowed_per_claim, s=46, color=SERIES[1],
               edgecolor="white", linewidth=1.5, label=f"Top {k} flagged for review")
    inj = f[f.is_injected_upcoder]
    if len(inj):
        ax.text(inj.share_99215.min() * 100, inj.allowed_per_claim.max() + 8,
                f"Injected upcoders ({int(flagged.is_injected_upcoder.sum())} of {len(inj)} flagged)", fontsize=8.5)
    oon = f[(f.network_status == "Out-of-network") & ~f.is_injected_upcoder]
    if len(oon):
        ax.text(oon.share_99215.max() * 100 + 1, oon.allowed_per_claim.median(),
                "Out-of-network physicians\n(higher fees, normal coding)", fontsize=8.5, color=C["muted"], va="center")
    ax.set_ylim(top=f.allowed_per_claim.max() + 25)
    ax.set_xlabel("Share of visits billed at highest level (99215)")
    ax.set_ylabel("Allowed per claim ($)")
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.set_title("Provider billing anomalies (Isolation Forest)")
    ax.legend(loc="lower right")
    fig.savefig(CHARTS / "ml_anomaly.png"); plt.close(fig)

    top_table = ranked.head(10)[["specialty", "claims", "share_99215", "avg_em_level", "lab_units_per_line",
                                 "allowed_per_claim", "top_signal", "anomaly_score"]]
    ranked.reset_index()[["provider_id", "specialty", "claims", "share_99215", "avg_em_level", "lab_units_per_line",
                          "allowed_per_claim", "top_signal", "anomaly_score"]] \
        .assign(review_rank=lambda d: range(1, len(d) + 1)) \
        .to_csv(CHARTS.parents[1] / "powerbi" / "data" / "provider_anomaly_scores.csv", index=False)
    return {"found": found, "total": total, "k": k, "n_providers": len(f), "top": top_table}
