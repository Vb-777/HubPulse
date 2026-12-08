"""Staffing policies. Every policy pays for exactly the same Pro-hours per day (staff cost);
they differ only in which shift patterns are rostered.

Shift patterns (start hour, hours):
- full 8 h:   one block, starting 07..14 (must end by 22:00)
- half 4 h:   one block, starting 07..18
- split 4+4:  a morning block starting 07..09 and an evening block starting 16..18
              (traditional house-help hours: mornings and evenings)

Policies:
- current_rule: two fixed full shifts, 07-15 and 14-22, half the Pros each (status quo).
- demand_split: the same two shifts with headcount split by forecast demand in each window
  (what a careful analyst would do in a spreadsheet).
- cpsat: any mix of the patterns above; CP-SAT picks headcounts to maximise expected
  on-time bookings under an Erlang-B (loss) model of the forecast, at the same paid hours.
"""
import math

import numpy as np
from ortools.sat.python import cp_model

from .config import HOURS, SERVICES, HubConfig

FULL = [((s, 8),) for s in range(7, 15)]
HALF = [((s, 4),) for s in range(7, 19)]
SPLIT = [((m, 4), (e, 4)) for m in (7, 8, 9) for e in (16, 17, 18)]
PATTERNS = FULL + HALF + SPLIT


def hours_of(pat) -> int:
    return sum(n for _, n in pat)


def paid_hours(roster: dict) -> int:
    return sum(hours_of(p) * k for p, k in roster.items())


def current_rule(cfg: HubConfig) -> dict:
    n = cfg.paid_hours // 8
    return {((7, 8),): n - n // 2, ((14, 8),): n // 2}


def demand_split(forecast: np.ndarray, cfg: HubConfig) -> dict:
    """forecast[i] = expected sessions in HOURS[i]. Overlap hour 14 counts half to each shift."""
    w = dict(zip(HOURS, forecast))
    morning = sum(w[h] for h in range(7, 14)) + 0.5 * w[14]
    evening = sum(w[h] for h in range(15, 22)) + 0.5 * w[14]
    n = cfg.paid_hours // 8
    m = round(n * morning / (morning + evening))
    return {((7, 8),): m, ((14, 8),): n - m}


# ----------------------------------------------------------------- queueing model
def mean_travel_min(cfg: HubConfig) -> float:
    return cfg.handoff_min + (2 / 3) * cfg.radius_km / cfg.speed_kmph * 60  # E[r] over a disc = 2R/3


def mean_job_min(cfg: HubConfig) -> float:
    return sum(s.minutes * s.share for s in SERVICES) + 2 * mean_travel_min(cfg)


def erlang_b(n: int, a: float) -> float:
    """Erlang-B blocking probability: chance all n servers are busy, offered load a Erlangs.
    Used instead of Erlang-C because households quoted a long ETA mostly leave rather than
    queue, so the hub behaves like a loss system and peaks can exceed capacity."""
    b = 1.0
    for k in range(1, n + 1):
        b = a * b / (k + a * b)
    return b


def p_on_time(n: float, lam_per_h: float, cfg: HubConfig) -> float:
    """P(a Pro is free when the household opens the app) for fractional n (linear interpolation)."""
    if lam_per_h <= 0:
        return 1.0
    a = lam_per_h * mean_job_min(cfg) / 60.0

    def p_int(k):
        return 0.0 if k <= 0 else 1.0 - erlang_b(k, a)

    lo = math.floor(n)
    return p_int(lo) + (n - lo) * (p_int(lo + 1) - p_int(lo))


def _cover_units(pat, hour: int) -> int:
    """Coverage of an hour in half-Pro units: 2 inside a block, 1 in a block's final hour
    (only short jobs fit before the block ends), 0 outside."""
    for s, n in pat:
        if s <= hour < s + n - 1:
            return 2
        if hour == s + n - 1:
            return 1
    return 0


def coverage(roster: dict, hour: int) -> float:
    return sum(_cover_units(p, hour) * k for p, k in roster.items()) / 2


def expected_on_time(roster: dict, forecast: np.ndarray, cfg: HubConfig) -> float:
    """Model's expected on-time bookings per day for a roster."""
    tot = 0.0
    for h, f in zip(HOURS, forecast):
        lam = f * cfg.base_conversion
        tot += lam * p_on_time(coverage(roster, h), lam, cfg)
    return tot


def cpsat(forecast: np.ndarray, cfg: HubConfig, patterns=PATTERNS, max_patterns: int | None = None,
          time_limit_s: float = 20.0) -> tuple[dict, dict]:
    """max_patterns=None uses cfg.max_patterns; pass 0 to drop the shift-type limit."""
    k_max = cfg.max_patterns if max_patterns is None else max_patterns
    m = cp_model.CpModel()
    x = {p: m.NewIntVar(0, cfg.max_pros, pattern_key(p)) for p in patterns}
    m.Add(sum(hours_of(p) * x[p] for p in patterns) == cfg.paid_hours)  # same staff cost
    m.Add(sum(x.values()) <= cfg.max_pros)
    if k_max:
        used = {p: m.NewBoolVar("u" + pattern_key(p)) for p in patterns}
        for p in patterns:
            m.Add(x[p] <= cfg.max_pros * used[p])
        m.Add(sum(used.values()) <= k_max)
    SCALE = 1000
    maxu = 2 * cfg.max_pros
    obj = []
    for h, f in zip(HOURS, forecast):
        lam = f * cfg.base_conversion
        idx = m.NewIntVar(0, maxu, f"idx{h}")
        m.Add(idx == sum(_cover_units(p, h) * x[p] for p in patterns if _cover_units(p, h)))
        table = [int(round(SCALE * lam * p_on_time(i / 2, lam, cfg))) for i in range(maxu + 1)]
        val = m.NewIntVar(0, max(table), f"v{h}")
        m.AddElement(idx, table, val)
        obj.append(val)
    m.Maximize(sum(obj))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    solver.parameters.num_workers = 8
    solver.parameters.random_seed = 1
    status = solver.Solve(m)
    roster = {p: int(solver.Value(x[p])) for p in patterns if solver.Value(x[p]) > 0}
    info = dict(status=solver.StatusName(status), objective=round(solver.ObjectiveValue() / SCALE, 2),
                bound=round(solver.BestObjectiveBound() / SCALE, 2), wall_s=round(solver.WallTime(), 2))
    return roster, info


def pattern_key(pat) -> str:
    return "+".join(f"{h:02d}-{h + n:02d}" for h, n in pat)
