"""Generate a SYNTHETIC health plan claims dataset (payer view).

Fictional members, providers and amounts. Fee levels and rates are illustrative,
not real reimbursement. Seeded, so every run produces the same data.

Tables written to data/raw/:
  members, member_months, premiums, providers, claims (header), claim_lines

Built-in, known patterns so the analysis and models have something real to find:
  - 2026 unit cost trend (+5%) and utilization trend (+2%)
  - Denials driven by out-of-network care, missing prior authorization,
    late submission (timely filing), coding edits and a few high-denial providers
  - 8 physician providers who upcode E/M visits and inflate lab units
  - Claims incurred near the extract date that aren't received or paid yet (IBNR)

data/raw/_truth_incurred_by_month.csv holds the "ultimate" incurred cost per
service month, including claims not yet in the extract. A real plan never has
this file; it exists here only to check how accurate the IBNR estimate is.
"""
from pathlib import Path
import numpy as np
import pandas as pd

rng = np.random.default_rng(2026)
ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

N_MEMBERS = 8000
MONTHS = pd.date_range("2025-01-01", "2026-11-01", freq="MS")
AS_OF = pd.Timestamp("2026-12-01")          # extract date

# ---------------------------------------------------------------- members
PLANS = {  # plan: (share, age range, risk lognormal mean, cost share %, premium PMPM 2025)
    "Commercial PPO": (0.40, (18, 64), 0.00, 0.15, 340),
    "Commercial HMO": (0.25, (18, 64), -0.10, 0.12, 300),
    "Medicare Advantage": (0.20, (65, 90), 0.45, 0.08, 790),
    "Medicaid": (0.15, (0, 64), 0.05, 0.02, 375),
}
plan_names = list(PLANS)
plan = rng.choice(plan_names, N_MEMBERS, p=[PLANS[p][0] for p in plan_names])
age = np.array([rng.integers(*PLANS[p][1]) for p in plan])
kids = (plan != "Medicare Advantage") & (rng.random(N_MEMBERS) < 0.15)
age = np.where(kids, rng.integers(0, 18, N_MEMBERS), age)
gender = rng.choice(["F", "M"], N_MEMBERS)
region = rng.choice(["North", "South", "East", "West"], N_MEMBERS, p=[0.3, 0.25, 0.2, 0.25])

age_factor = np.clip((age - 20) / 45, 0, 1.5)
chronic = {c: rng.random(N_MEMBERS) < p0 + p1 * age_factor for c, (p0, p1) in
           {"diabetes": (0.03, 0.14), "chf": (0.002, 0.05), "copd": (0.01, 0.06),
            "ckd": (0.005, 0.07), "depression": (0.07, 0.03)}.items()}
n_chronic = sum(chronic.values())
risk = np.exp(rng.normal([PLANS[p][2] for p in plan], 0.45)) * (1 + 0.35 * n_chronic) * (0.75 + 0.25 * age_factor)
risk = np.round(np.clip(risk, 0.2, 8), 3)

start_idx = np.where(rng.random(N_MEMBERS) < 0.8, 0, rng.integers(1, 18, N_MEMBERS))
end_idx = np.where(rng.random(N_MEMBERS) < 0.85, len(MONTHS) - 1, rng.integers(6, len(MONTHS) - 1, N_MEMBERS))
end_idx = np.maximum(end_idx, start_idx + 2).clip(max=len(MONTHS) - 1)

members = pd.DataFrame({
    "member_id": [f"M{i:06d}" for i in range(1, N_MEMBERS + 1)], "plan_type": plan, "age": age,
    "gender": gender, "region": region, "risk_score": risk,
    **{f"has_{c}": v.astype(int) for c, v in chronic.items()},
    "enroll_start": MONTHS[start_idx].date, "enroll_end": (MONTHS[end_idx] + pd.offsets.MonthEnd(0)).date,
})

mm_member = np.repeat(np.arange(N_MEMBERS), end_idx - start_idx + 1)
mm_month = np.concatenate([np.arange(s, e + 1) for s, e in zip(start_idx, end_idx)])
member_months = pd.DataFrame({"member_id": members.member_id.values[mm_member],
                              "month": MONTHS[mm_month].date, "plan_type": plan[mm_member]})

premiums = pd.DataFrame([{"plan_type": p, "year": y, "premium_pmpm": PLANS[p][4] * (1.06 if y == 2026 else 1)}
                         for p in plan_names for y in (2025, 2026)])

# ---------------------------------------------------------------- providers
SPECIALTIES = ["Family Medicine", "Internal Medicine", "Pediatrics", "Cardiology", "Orthopedics",
               "Endocrinology", "Psychiatry", "Pulmonology", "Nephrology", "Dermatology"]
prov_rows = []
for i in range(1, 541):
    ptype = "Physician" if i <= 460 else "Hospital" if i <= 500 else "ASC"
    prov_rows.append({"provider_id": f"P{i:05d}", "provider_type": ptype,
                      "specialty": rng.choice(SPECIALTIES) if ptype == "Physician" else ptype,
                      "network_status": "In-network" if rng.random() < 0.86 else "Out-of-network",
                      "region": rng.choice(["North", "South", "East", "West"])})
providers = pd.DataFrame(prov_rows)
phys = providers.index[providers.provider_type == "Physician"].to_numpy()
hosp = providers.index[providers.provider_type == "Hospital"].to_numpy()
asc = providers.index[providers.provider_type == "ASC"].to_numpy()
upcoders = rng.choice(phys, 8, replace=False)                       # payment integrity targets
high_denial = rng.choice(np.setdiff1d(phys, upcoders), 15, replace=False)
providers["_upcoder"] = providers.index.isin(upcoders)
providers["_high_denial"] = providers.index.isin(high_denial)
oon = (providers.network_status == "Out-of-network").to_numpy()

# Each physician gets a stable patient-volume weight
phys_w = rng.gamma(2, 1, len(phys)); phys_w /= phys_w.sum()
hosp_w = rng.gamma(2, 1, len(hosp)); hosp_w /= hosp_w.sum()

# ---------------------------------------------------------------- claim counts per member-month
mm_risk = risk[mm_member]
year26 = MONTHS[mm_month].year == 2026
season = np.array([1.12, 1.08, 1.02, 0.98, 0.95, 0.92, 0.9, 0.93, 0.98, 1.02, 1.05, 1.08])[MONTHS[mm_month].month - 1]
util = np.where(year26, 1.02, 1.0) * season
RATES = {"Professional": 0.55, "Outpatient": 0.06, "Emergency": 0.022, "Inpatient": 0.0055}

headers, lines = [], []
claim_seq = 0
EM = {"99212": 105, "99213": 155, "99214": 225, "99215": 310}
ADDONS = {"80053": 15, "85025": 9, "93000": 25, "71046": 40}
OP = {"45378": (1450, False), "70553": (1050, True), "29881": (4500, True), "66984": (2900, False), "J1100": (55, False)}
ER = {"99283": 1150, "99284": 1900, "99285": 3000}
DRG = {"470": (24500, 2.4, True), "871": (27500, 5.5, False), "291": (16500, 4.2, False),
       "392": (10800, 3.1, False), "193": (13800, 4.0, False), "885": (12600, 7.5, False), "775": (9300, 2.1, False)}
DX = {"Professional": ["Z00.00", "E11.9", "I10", "J06.9", "M54.5", "F32.9", "E78.5"],
      "Outpatient": ["K63.5", "M23.2", "H25.9", "G43.9", "Z12.11"],
      "Emergency": ["R07.9", "S93.4", "R10.9", "J45.9", "N39.0"]}

for ctype, base in RATES.items():
    lam = base * mm_risk * util * (1.6 if ctype == "Inpatient" else 1.0) ** (n_chronic[mm_member] > 1)
    counts = rng.poisson(lam)
    idx = np.repeat(np.arange(len(mm_member)), counts)
    n = len(idx)
    mem = mm_member[idx]
    month_start = MONTHS[mm_month[idx]]
    svc = month_start + pd.to_timedelta(rng.integers(0, 28, n), unit="D")
    cost_trend = np.where(month_start.year == 2026, 1.05, 1.0)

    if ctype == "Professional":
        prov = rng.choice(phys, n, p=phys_w)
    elif ctype == "Outpatient":
        prov = np.where(rng.random(n) < 0.45, rng.choice(asc, n), rng.choice(hosp, n, p=hosp_w))
    else:
        prov = rng.choice(hosp, n, p=hosp_w)
    is_oon = oon[prov]

    for j in range(n):
        claim_seq += 1
        cid = f"C{claim_seq:08d}"
        pv = prov[j]
        drg, los, auth_req, dx = None, None, False, None
        clines = []
        if ctype == "Professional":
            probs = [0.05, 0.2, 0.35, 0.40] if providers.at[pv, "_upcoder"] else [0.16, 0.46, 0.31, 0.07]
            code = rng.choice(list(EM), p=probs)
            clines.append((code, 1, EM[code]))
            for add, fee in ADDONS.items():
                if rng.random() < {"80053": 0.25, "85025": 0.2, "93000": 0.06, "71046": 0.05}[add]:
                    units = rng.integers(2, 4) if providers.at[pv, "_upcoder"] and add in ("80053", "85025") else 1
                    clines.append((add, int(units), fee))
            dx = rng.choice(DX["Professional"])
        elif ctype == "Outpatient":
            code = rng.choice(list(OP), p=[0.3, 0.25, 0.1, 0.15, 0.2])
            fee, auth_req = OP[code]
            clines.append((code, 1 if code != "J1100" else int(rng.integers(1, 5)), fee))
            dx = rng.choice(DX["Outpatient"])
        elif ctype == "Emergency":
            code = rng.choice(list(ER), p=[0.35, 0.4, 0.25])
            clines.append((code, 1, ER[code]))
            if rng.random() < 0.6:
                clines.append(("80053", 1, 15))
            dx = rng.choice(DX["Emergency"])
        else:
            female_childbearing = gender[mem[j]] == "F" and 18 <= age[mem[j]] <= 44
            p = np.array([0.14, 0.16, 0.18, 0.16, 0.16, 0.1, 0.1 if female_childbearing else 0.0]); p /= p.sum()
            drg = rng.choice(list(DRG), p=p)
            base_cost, mean_los, auth_req = DRG[drg]
            los = max(1, int(rng.gamma(2.0, mean_los / 2)))
            clines.append((f"DRG{drg}", 1, base_cost * (0.7 + 0.3 * los / mean_los)))

        allowed_lines = []
        for code, units, fee in clines:
            amt = fee * units * cost_trend[j] * rng.lognormal(0, 0.08) * (1.35 if is_oon[j] else 1.0)
            allowed_lines.append((code, units, round(amt, 2)))
        allowed = sum(a for _, _, a in allowed_lines)
        charge_mult = 1.9 if ctype == "Professional" else 3.2
        billed = round(allowed * charge_mult * rng.lognormal(0, 0.1), 2)

        # Timing
        sub_lag = int(rng.gamma(2, 6)) + (int(rng.integers(95, 220)) if rng.random() < 0.025 else 0)
        received = svc[j] + pd.Timedelta(days=sub_lag)
        proc_lag = int(rng.integers(5, 35)) + (15 if ctype == "Inpatient" else 0)
        adjudicated = received + pd.Timedelta(days=proc_lag)

        # Denial model (the "true" process the ML model will try to learn)
        auth_obtained = (rng.random() < 0.78) if auth_req else None
        coding_edit = rng.random() < 0.05
        z = (-3.4 + 1.5 * is_oon[j] + 2.4 * (auth_req and not auth_obtained) + 3.2 * (sub_lag > 90)
             + 1.1 * providers.at[pv, "_high_denial"] + 1.8 * coding_edit + 0.35 * (ctype == "Emergency")
             + rng.normal(0, 0.3))
        denied = rng.random() < 1 / (1 + np.exp(-z))
        reason = None
        if denied:
            causes = [("Timely filing", sub_lag > 90), ("No prior authorization", auth_req and not auth_obtained),
                      ("Coding error", coding_edit), ("Out-of-network", is_oon[j])]
            reason = next((c for c, hit in causes if hit), rng.choice(["Eligibility", "Medical necessity", "Duplicate"]))

        cost_share_pct = PLANS[plan[mem[j]]][3] * (2.0 if is_oon[j] else 1.0)
        status = "Denied" if denied else "Paid"
        headers.append({
            "claim_id": cid, "member_id": members.member_id.values[mem[j]], "provider_id": providers.at[pv, "provider_id"],
            "claim_type": ctype, "service_date": svc[j].date(), "received_date": received.date(),
            "adjudication_date": adjudicated.date(), "primary_dx": dx, "drg": drg, "los_days": los,
            "prior_auth_required": int(auth_req), "prior_auth_obtained": None if auth_obtained is None else int(auth_obtained),
            "coding_edit_flag": int(coding_edit), "billed_amount": billed,
            "allowed_amount": 0.0 if denied else round(allowed, 2),
            "member_cost_share": 0.0 if denied else round(allowed * cost_share_pct, 2),
            "paid_amount": 0.0 if denied else round(allowed * (1 - cost_share_pct), 2),
            "claim_status": status, "denial_reason": reason,
            "_allowed_if_paid": round(allowed, 2),
        })
        for k, (code, units, amt) in enumerate(allowed_lines, start=1):
            lines.append({"claim_id": cid, "line_no": k, "procedure_code": code, "units": units,
                          "billed_amount": round(amt * charge_mult, 2), "allowed_amount": 0.0 if denied else amt})

claims = pd.DataFrame(headers)
claim_lines = pd.DataFrame(lines)

# Ultimate incurred cost by service month (truth for IBNR checking)
truth = claims[claims.claim_status == "Paid"].assign(service_month=pd.to_datetime(claims.service_date).dt.to_period("M").astype(str))
truth.groupby("service_month").agg(ultimate_allowed=("allowed_amount", "sum"), ultimate_paid=("paid_amount", "sum")) \
     .reset_index().to_csv(RAW / "_truth_incurred_by_month.csv", index=False)

# Apply the extract cutoff: unreceived claims are invisible; received-but-unprocessed are Pending
claims["received_date"] = pd.to_datetime(claims.received_date)
claims["adjudication_date"] = pd.to_datetime(claims.adjudication_date)
visible = claims.received_date < AS_OF
pending = visible & (claims.adjudication_date >= AS_OF)
claims.loc[pending, ["claim_status", "denial_reason"]] = ["Pending", None]
claims.loc[pending, ["allowed_amount", "paid_amount", "member_cost_share"]] = 0.0
claims.loc[pending, "adjudication_date"] = pd.NaT
claims["paid_date"] = np.where(claims.claim_status == "Paid", claims.adjudication_date.dt.date, None)
claims = claims[visible].drop(columns=["_allowed_if_paid"])
claims["received_date"] = claims.received_date.dt.date
claims["adjudication_date"] = claims.adjudication_date.dt.date
claim_lines = claim_lines[claim_lines.claim_id.isin(claims.claim_id)]
claim_lines.loc[claim_lines.claim_id.isin(claims.claim_id[claims.claim_status == "Pending"]), "allowed_amount"] = 0.0

# Inject realistic data problems for the data quality checks and payment integrity review:
# 1) duplicate submissions that were paid twice, 2) claims after the member's coverage ended
paid_idx = claims.index[claims.claim_status == "Paid"]
dup_src = claims.loc[rng.choice(paid_idx, 45, replace=False)].copy()
dup_src["_orig"] = dup_src.claim_id
dup_src["claim_id"] = [f"C9{i:07d}" for i in range(1, len(dup_src) + 1)]
dup_lines = claim_lines.merge(dup_src[["_orig", "claim_id"]], left_on="claim_id", right_on="_orig", suffixes=("_x", ""))
dup_lines = dup_lines.drop(columns=["claim_id_x", "_orig"])
claims = pd.concat([claims, dup_src.drop(columns="_orig")], ignore_index=True)
claim_lines = pd.concat([claim_lines, dup_lines[claim_lines.columns]], ignore_index=True)

termed = members[pd.to_datetime(members.enroll_end) < pd.Timestamp("2026-09-30")].set_index("member_id").enroll_end
cand = claims.index[claims.member_id.isin(termed.index) & (claims.claim_status == "Paid") & (claims.claim_type == "Professional")]
for i in rng.choice(cand, 30, replace=False):
    new_svc = pd.Timestamp(termed[claims.at[i, "member_id"]]) + pd.Timedelta(days=int(rng.integers(3, 25)))
    shift = new_svc - pd.Timestamp(claims.at[i, "service_date"])
    claims.at[i, "service_date"] = new_svc.date()
    claims.at[i, "received_date"] = (pd.Timestamp(claims.at[i, "received_date"]) + shift).date()
    claims.at[i, "adjudication_date"] = (pd.Timestamp(claims.at[i, "adjudication_date"]) + shift).date()
    if claims.at[i, "paid_date"] is not None:
        claims.at[i, "paid_date"] = claims.at[i, "adjudication_date"]
claims = claims[pd.to_datetime(claims.received_date) < AS_OF]

# Answer key for the anomaly model (kept separate from the provider table)
providers[["provider_id", "_upcoder"]].rename(columns={"_upcoder": "is_injected_upcoder"}) \
    .to_csv(RAW / "_truth_upcoding_providers.csv", index=False)
providers = providers.drop(columns=["_upcoder", "_high_denial"])

for name, df in [("members", members), ("member_months", member_months), ("premiums", premiums),
                 ("providers", providers), ("claims", claims), ("claim_lines", claim_lines)]:
    df.to_csv(RAW / f"{name}.csv", index=False)
    print(f"{name:14s} {len(df):>8,} rows")
print(f"Extract date {AS_OF.date()} | pending claims {int(pending.sum()):,} | not yet received {int((~visible).sum()):,}")
