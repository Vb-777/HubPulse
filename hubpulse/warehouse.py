"""Load simulation records into a DuckDB warehouse and compute KPIs in SQL."""
from pathlib import Path

import duckdb
import pandas as pd

from .sim import Records

ROOT = Path(__file__).resolve().parent.parent
SESSION_COLS = ["session_id", "run_id", "day", "is_weekend", "t_min", "customer_id", "quoted_eta", "booked", "outcome"]
BOOKING_COLS = ["session_id", "run_id", "day", "pro_id", "minutes", "price_rs", "booked_min", "dispatch_min",
                "arrive_min", "end_min", "back_min", "wait_min", "on_time", "customer_id"]
SHIFT_COLS = ["run_id", "day", "pro_id", "pattern", "paid_min", "busy_min", "overtime_min"]


def connect(path: str | Path = ":memory:") -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(path))
    con.execute((ROOT / "sql" / "schema.sql").read_text())
    return con


def load_run(con, rec: Records, run_id: str, scenario: str, policy: str, seed: int, n_days: int):
    con.execute("INSERT INTO dim_run VALUES (?, ?, ?, ?, ?)", [run_id, scenario, policy, seed, n_days])
    sess = pd.DataFrame(rec.sessions, columns=SESSION_COLS).assign(run_id=run_id)
    book = pd.DataFrame(rec.bookings, columns=BOOKING_COLS).assign(run_id=run_id)
    shf = pd.DataFrame(rec.shifts, columns=SHIFT_COLS).assign(run_id=run_id)
    for name, df in (("fact_session", sess), ("fact_booking", book), ("fact_shift", shf)):
        con.register("_df", df)
        con.execute(f"INSERT INTO {name} SELECT * FROM _df")
        con.unregister("_df")


def kpis(con) -> pd.DataFrame:
    con.execute((ROOT / "sql" / "metrics.sql").read_text())
    return con.execute("SELECT * FROM kpi_run ORDER BY scenario, policy, seed").df()
