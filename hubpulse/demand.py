"""Session streams. Every random draw for a session is made up front, so different staffing
policies replay exactly the same customers, clicks and travel noise (common random numbers)."""
from dataclasses import dataclass

import numpy as np

from .config import HOURS, LAST_SESSION_MIN, WEEKDAY_SESSIONS, WEEKEND_SESSIONS, HubConfig


def hourly_rates(is_weekend: bool, cfg: HubConfig) -> np.ndarray:
    base = np.array(WEEKEND_SESSIONS if is_weekend else WEEKDAY_SESSIONS, dtype=float)
    if cfg.demand_shift_h:
        base = np.roll(base, cfg.demand_shift_h)
    return base * cfg.demand_scale


@dataclass
class DayStream:
    day: int
    is_weekend: bool
    t: np.ndarray        # session minute of day
    u_cust: np.ndarray   # picks the household
    u_conv: np.ndarray   # books or not
    u_dur: np.ndarray    # service length
    z_travel: np.ndarray # standard normal for travel-time noise


def make_stream(seed: int, n_days: int, cfg: HubConfig, start_dow: int = 0) -> list[DayStream]:
    rng = np.random.default_rng(seed)
    days = []
    for d in range(n_days):
        wk = (start_dow + d) % 7 >= 5
        rates = hourly_rates(wk, cfg)
        ts = []
        for h, lam in zip(HOURS, rates):
            k = rng.poisson(lam)
            ts.append(h * 60 + rng.uniform(0, 60, k))
        t = np.sort(np.concatenate(ts))
        t = t[t <= LAST_SESSION_MIN]
        n = len(t)
        days.append(DayStream(d, wk, t, rng.uniform(size=n), rng.uniform(size=n),
                              rng.uniform(size=n), rng.standard_normal(n)))
    return days


def households(seed: int, cfg: HubConfig):
    """Household distance from hub (uniform over the disc) and initial booking propensity."""
    rng = np.random.default_rng(10_000 + seed)
    dist = cfg.radius_km * np.sqrt(rng.uniform(size=cfg.n_customers))
    weight = rng.lognormal(0.0, 0.8, cfg.n_customers)
    return dist, weight
