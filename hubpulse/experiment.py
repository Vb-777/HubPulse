"""End-to-end experiment.

1. Train: replay two weeks under the current rule and log every app session (including the
   ones that never booked), so the forecast sees demand, not just what was served.
2. Forecast: mean sessions per hour, weekday vs weekend, computed in SQL from the warehouse.
3. Plan: build each policy's roster from that forecast. All rosters pay for the same Pro-hours.
4. Evaluate on held-out fortnights (new seeds), every policy replaying the same sessions,
   then compare per seed (paired) with bootstrap 95% confidence intervals.
5. Stress: the same rosters when demand is 20% higher, or peaks come an hour later,
   than the forecast said.

Run: python -m hubpulse.experiment [--seeds 30] [--stress-seeds 10]
"""
import argparse
import json
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

from . import staffing as S
from .config import HOURS, HubConfig
from .demand import households, make_stream
from .sim import simulate
from .warehouse import ROOT, connect, kpis, load_run

N_DAYS = 14
TRAIN_SEED = 1000
METRICS = ["on_time_rate", "on_time_per_day", "conversion", "lost_to_eta_rate", "p90_wait_min",
           "utilisation", "repeat_rate", "gmv_per_day", "bookings", "overtime_min_per_pro_day"]


def forecast_from_warehouse(con) -> dict[bool, np.ndarray]:
    df = con.execute("""
        WITH t AS (SELECT s.* FROM fact_session s JOIN dim_run USING (run_id) WHERE scenario = 'train'),
        days AS (SELECT is_weekend, COUNT(DISTINCT day) AS n_days FROM t GROUP BY is_weekend)
        SELECT t.is_weekend, FLOOR(t.t_min / 60)::INT AS hour, COUNT(*)::DOUBLE / ANY_VALUE(days.n_days) AS per_day
        FROM t JOIN days USING (is_weekend)
        GROUP BY t.is_weekend, hour ORDER BY t.is_weekend, hour""").df()
    out = {}
    for wk in (False, True):
        d = df[df.is_weekend == wk].set_index("hour")["per_day"]
        out[wk] = np.array([float(d.get(h, 0.0)) for h in HOURS])
    return out


def bootstrap_ci(x: np.ndarray, n: int = 10_000, seed: int = 0) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    means = rng.choice(x, size=(n, len(x)), replace=True).mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def run(n_seeds: int, stress_seeds: int, out_dir: Path, db_path: Path | None):
    t0 = time.time()
    cfg = HubConfig()
    con = connect(db_path if db_path else ":memory:")

    # 1-2. train + forecast
    st = make_stream(TRAIN_SEED, N_DAYS, cfg)
    dist, w0 = households(TRAIN_SEED, cfg)
    rec = simulate(st, lambda wk: S.current_rule(cfg), dist, w0, cfg, "train|current_rule|1000")
    load_run(con, rec, "train|current_rule|1000", "train", "current_rule", TRAIN_SEED, N_DAYS)
    fc = forecast_from_warehouse(con)

    # 3. plan
    rosters, solve_info = {}, {}
    rosters["current_rule"] = {wk: S.current_rule(cfg) for wk in (False, True)}
    rosters["demand_split"] = {wk: S.demand_split(fc[wk], cfg) for wk in (False, True)}
    variants = (("cpsat", S.PATTERNS, None),            # main: all patterns, <= 6 shift types
                ("cpsat_no_split", S.FULL + S.HALF, None),  # if Pros will not take split shifts
                ("cpsat_unlimited", S.PATTERNS, 0))      # no limit on shift types
    for name, pats, k in variants:
        rosters[name], solve_info[name] = {}, {}
        for wk in (False, True):
            rosters[name][wk], solve_info[name]["weekend" if wk else "weekday"] = S.cpsat(
                fc[wk], cfg, patterns=pats, max_patterns=k)
    for name, r in rosters.items():
        for wk in (False, True):
            assert S.paid_hours(r[wk]) == cfg.paid_hours, (name, wk)
            assert sum(r[wk].values()) <= cfg.max_pros, (name, wk)

    model_pred = {name: {("weekend" if wk else "weekday"): round(S.expected_on_time(r[wk], fc[wk], cfg), 2)
                         for wk in (False, True)} for name, r in rosters.items()}

    # 4-5. evaluate
    scenarios = {"base": (cfg, range(n_seeds)),
                 "demand_plus20": (replace(cfg, demand_scale=1.2), range(500, 500 + stress_seeds)),
                 "peak_shift_1h": (replace(cfg, demand_shift_h=1), range(600, 600 + stress_seeds))}
    for scen, (c, seeds) in scenarios.items():
        for seed in seeds:
            st = make_stream(seed, N_DAYS, c)
            dist, w0 = households(seed, c)
            for name, r in rosters.items():
                rid = f"{scen}|{name}|{seed}"
                rec = simulate(st, lambda wk, r=r: r[wk], dist, w0, c, rid)
                load_run(con, rec, rid, scen, name, seed, N_DAYS)

    k = kpis(con)
    k = k[k.scenario != "train"].copy()
    assert np.allclose(k.paid_hours_per_day, cfg.paid_hours), "paid hours differ between runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    k.to_csv(out_dir / "kpi_by_run.csv", index=False)

    summary = {"config": {"paid_hours_per_day": cfg.paid_hours, "max_pros": cfg.max_pros,
                          "max_shift_types": cfg.max_patterns, "days_per_run": N_DAYS,
                          "seeds": {s: len(v[1]) for s, v in scenarios.items()}},
               "forecast_sessions_per_day": {"weekday": round(float(fc[False].sum()), 1),
                                             "weekend": round(float(fc[True].sum()), 1)},
               "solver": solve_info, "model_expected_on_time_per_day": model_pred,
               "rosters": {name: {("weekend" if wk else "weekday"): {S.pattern_key(p): n for p, n in sorted(r[wk].items())}
                                  for wk in (False, True)} for name, r in rosters.items()},
               "results": {}}
    for scen in scenarios:
        ks = k[k.scenario == scen]
        base = ks[ks.policy == "current_rule"].set_index("seed")
        res = {}
        for pol in rosters:
            kp = ks[ks.policy == pol].set_index("seed").loc[base.index]
            row = {"mean": {m: round(float(kp[m].mean()), 4) for m in METRICS}}
            if pol != "current_rule":
                row["diff_vs_current"] = {}
                for m in METRICS:
                    d = (kp[m] - base[m]).to_numpy()
                    lo, hi = bootstrap_ci(d)
                    row["diff_vs_current"][m] = {"mean": round(float(d.mean()), 4), "ci95": [round(lo, 4), round(hi, 4)],
                                                 "seeds_better": int((d > 0).sum())}
            res[pol] = row
        summary["results"][scen] = res
    # 6. trade-off: the gain needs more (part-time) people for the same paid hours.
    sweep = []
    base_seeds = list(range(min(n_seeds, 10)))
    cur_runs = {}
    for seed in base_seeds:
        st = make_stream(seed, N_DAYS, cfg)
        dist, w0 = households(seed, cfg)
        cur_runs[seed] = (st, dist, w0, simulate(st, lambda wk: S.current_rule(cfg), dist, w0, cfg, "c"))
    for cap in (30, 32, 34, 36, 38, 40):
        c = replace(cfg, max_pros=cap)
        r = {wk: S.cpsat(fc[wk], c, patterns=S.FULL + S.HALF)[0] for wk in (False, True)}
        diffs = []
        for seed, (st, dist, w0, cur) in cur_runs.items():
            rec = simulate(st, lambda wk, r=r: r[wk], dist, w0, cfg, "s")
            diffs.append(np.mean([b[12] for b in rec.bookings]) - np.mean([b[12] for b in cur.bookings]))
        lo, hi = bootstrap_ci(np.array(diffs))
        sweep.append({"max_pros": cap, "pros_rostered": max(sum(r[w].values()) for w in r),
                      "on_time_gain": round(float(np.mean(diffs)), 4), "ci95": [round(lo, 4), round(hi, 4)],
                      "seeds": len(diffs)})
    summary["headcount_sweep_no_split"] = sweep
    summary["runtime_s"] = round(time.time() - t0, 1)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2))

    fh = con.execute("SELECT policy, is_weekend, hour, sessions, bookings, on_time FROM funnel_hour "
                     "ORDER BY policy, is_weekend, hour").df()
    fh.to_csv(out_dir / "funnel_hour.csv", index=False)
    import pandas as pd
    pd.DataFrame({"hour": HOURS, "weekday": fc[False], "weekend": fc[True]}).to_csv(out_dir / "forecast.csv", index=False)
    con.close()
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=30)
    ap.add_argument("--stress-seeds", type=int, default=10)
    ap.add_argument("--out", default=str(ROOT / "results"))
    ap.add_argument("--db", default=str(ROOT / "results" / "hubpulse.duckdb"))
    a = ap.parse_args()
    db = Path(a.db)
    if db.exists():
        db.unlink()
    s = run(a.seeds, a.stress_seeds, Path(a.out), db)
    b = s["results"]["base"]
    for pol, r in b.items():
        print(f"{pol:16s} on-time {r['mean']['on_time_rate']:.3f}  on-time/day {r['mean']['on_time_per_day']:.1f}  "
              f"conv {r['mean']['conversion']:.3f}  util {r['mean']['utilisation']:.3f}  repeat {r['mean']['repeat_rate']:.3f}  "
              f"GMV/day {r['mean']['gmv_per_day']:.0f}")
    print("runtime", s["runtime_s"], "s")


if __name__ == "__main__":
    main()
