"""Load raw CSVs into SQLite, run every SQL script in sql/, export results.

    python scripts/run_sql.py

Creates data/claims.db, outputs/sql/*.csv and powerbi/data/*.csv (marts).
"""
import sqlite3
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW, SQL = ROOT / "data" / "raw", ROOT / "sql"
OUT, PBI = ROOT / "outputs" / "sql", ROOT / "powerbi" / "data"
OUT.mkdir(parents=True, exist_ok=True); PBI.mkdir(parents=True, exist_ok=True)

db = ROOT / "data" / "claims.db"
db.unlink(missing_ok=True)
con = sqlite3.connect(db)
for name in ["members", "member_months", "premiums", "providers", "claims", "claim_lines"]:
    pd.read_csv(RAW / f"{name}.csv", dtype={"procedure_code": str, "drg": str}).to_sql(name, con, index=False)
con.execute("CREATE INDEX ix_claims_member ON claims(member_id)")
con.execute("CREATE INDEX ix_lines_claim ON claim_lines(claim_id)")

for f in sorted(SQL.glob("*.sql")):
    con.executescript(f.read_text())
    print(f"ran {f.name}")

for table in ["dq_results", "kpi_monthly", "kpi_annual", "utilization_2025", "top_drgs_2025",
              "denial_summary", "denial_rates", "operations_kpis", "network_leakage"]:
    pd.read_sql(f"SELECT * FROM {table}", con).to_csv(OUT / f"{table}.csv", index=False)
for table in ["fact_claims", "fact_member_months", "dim_member", "dim_provider", "dim_month"]:
    pd.read_sql(f"SELECT * FROM {table}", con).to_csv(PBI / f"{table}.csv", index=False)

print(pd.read_sql("SELECT * FROM dq_results", con).to_string(index=False))
con.close()
