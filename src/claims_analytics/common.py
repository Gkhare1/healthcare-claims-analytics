"""Shared paths, data loading and chart style."""
from pathlib import Path
import sqlite3
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "claims.db"
REPORTS = ROOT / "reports"
CHARTS = REPORTS / "charts"
CHARTS.mkdir(parents=True, exist_ok=True)
AS_OF = pd.Timestamp("2026-12-01")

# Validated categorical palette (slots 1-4) and neutral tones
C = {"blue": "#257de0", "orange": "#f47230", "aqua": "#00b894", "yellow": "#f2a600",
     "text": "#191919", "muted": "#666666", "grid": "#e6e6e6", "neutral": "#9c9c9c"}
SERIES = [C["blue"], C["orange"], C["aqua"], C["yellow"]]

plt.rcParams.update({
    "font.family": "Inter", "font.size": 10, "text.color": C["text"],
    "axes.edgecolor": C["grid"], "axes.labelcolor": C["muted"], "axes.titleweight": "bold",
    "axes.titlesize": 12, "axes.titlelocation": "left", "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": True, "grid.color": C["grid"], "grid.linewidth": 0.8,
    "xtick.color": C["muted"], "ytick.color": C["muted"], "legend.frameon": False,
    "figure.dpi": 130, "savefig.bbox": "tight",
})


def query(sql: str) -> pd.DataFrame:
    with sqlite3.connect(DB) as con:
        return pd.read_sql(sql, con)


def load(name: str) -> pd.DataFrame:
    df = query(f"SELECT * FROM {name}")
    for col in ["service_date", "received_date", "adjudication_date", "paid_date", "month",
                "enroll_start", "enroll_end"]:
        if col in df:
            df[col] = pd.to_datetime(df[col])
    return df


def money(v: float, decimals: int = 0) -> str:
    return f"${v:,.{decimals}f}"


def pct(v: float, decimals: int = 1) -> str:
    return f"{v:.{decimals}%}"


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    out = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(str(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(out)
