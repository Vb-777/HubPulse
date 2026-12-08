"""Discrete-event simulation of one hub, day by day.

Flow of a session: the app quotes an ETA (earliest time any on-shift Pro can be at the door),
the household books or leaves (conversion falls as the quote grows), a booked job goes to the
Pro who can reach it first, the Pro rides from the hub, works the booked minutes and rides back.
A Pro only takes a job they can finish, including the ride back, inside a paid window,
so no one works unpaid overtime and paid hours stay exactly equal across policies.
"""
from dataclasses import dataclass, field

import numpy as np

from .config import CLOSE_MIN, OPEN_MIN, SERVICES, HubConfig, eta_conversion
from .demand import DayStream

_CUM_SHARE = np.cumsum([s.share for s in SERVICES])


@dataclass
class Pro:
    pro_id: int
    pattern: str
    windows: list  # [(start_min, end_min), ...] paid working windows
    free_at: float = 0.0
    busy: float = 0.0      # minutes riding or working
    overtime: float = 0.0  # minutes back at the hub after a window ended (traffic ran long)

    def earliest_dispatch(self, t: float, need: float):
        """Earliest time >= t this Pro can leave the hub for a job planned to need `need`
        minutes (ride there + work + ride back), finishing inside one paid window."""
        for s, e in self.windows:
            d = max(t, self.free_at, s)
            if d + need <= e:
                return d
        return None

    def window_end(self, dispatch: float) -> float:
        for s, e in self.windows:
            if s <= dispatch <= e:
                return e
        raise ValueError("dispatch outside paid windows")

    @property
    def paid(self) -> float:
        return sum(e - s for s, e in self.windows)


def roster(r: dict) -> list[tuple[str, list]]:
    """{pattern: headcount} -> one (pattern, windows) per Pro. A pattern is a tuple of
    (start_hour, hours) segments, e.g. ((7, 8),) or ((7, 4), (17, 4)) for a split shift."""
    out = []
    for pat, k in sorted(r.items()):
        wins = [(float(max(h * 60, OPEN_MIN)), float(min((h + n) * 60, CLOSE_MIN))) for h, n in pat]
        out += [(pattern_name(pat), wins)] * int(k)
    return out


def pattern_name(pat) -> str:
    return "+".join(f"{h:02d}-{h + n:02d}" for h, n in pat)


@dataclass
class Records:
    sessions: list = field(default_factory=list)
    bookings: list = field(default_factory=list)
    shifts: list = field(default_factory=list)


def travel_min(dist_km: float, cfg: HubConfig) -> float:
    return cfg.handoff_min + dist_km / cfg.speed_kmph * 60.0


def simulate_day(stream: DayStream, shifts, dist, weight, cfg: HubConfig, rec: Records,
                 run: str, day_offset: int = 0):
    """Simulate one day. Mutates `weight` (households' booking propensity) at the end of the day."""
    pros = [Pro(i, name, wins) for i, (name, wins) in enumerate(shifts)]
    cum = np.cumsum(weight)
    cum /= cum[-1]
    updates = {}
    day = stream.day + day_offset
    for i in range(len(stream.t)):
        t = float(stream.t[i])
        c = int(np.searchsorted(cum, stream.u_cust[i], side="right"))
        c = min(c, len(weight) - 1)
        svc = SERVICES[int(np.searchsorted(_CUM_SHARE, stream.u_dur[i], side="right"))]
        tr_est = travel_min(dist[c], cfg)
        tr_act = tr_est * float(np.exp(cfg.travel_noise_sd * stream.z_travel[i]))
        # earliest feasible dispatch over Pros on shift today
        best, best_dispatch = None, None
        need = 2 * tr_est * cfg.plan_buffer + svc.minutes  # plan rides with a traffic buffer
        for p in pros:
            dispatch = p.earliest_dispatch(t, need)
            if dispatch is None:
                continue  # cannot finish (incl. ride back) inside a paid window today
            if best is None or dispatch < best_dispatch:
                best, best_dispatch = p, dispatch
        quote = (best_dispatch - t + tr_est) if best is not None else float("inf")
        booked = best is not None and stream.u_conv[i] < eta_conversion(quote, cfg)
        reason = "booked" if booked else ("no_pro" if best is None or quote > cfg.max_quote_min
                                          else ("eta" if stream.u_conv[i] < cfg.base_conversion else "browse"))
        sid = f"{run}-{day}-{i}"
        rec.sessions.append((sid, run, day, stream.is_weekend, t, c, None if quote == float("inf") else round(quote, 2),
                             booked, reason))
        if booked:
            arrive = best_dispatch + tr_act
            end = arrive + svc.minutes
            back = end + tr_act
            best.free_at = back
            best.busy += back - best_dispatch
            best.overtime += max(0.0, back - best.window_end(best_dispatch))
            wait = arrive - t
            on_time = wait <= cfg.sla_min
            rec.bookings.append((sid, run, day, best.pro_id, svc.minutes, svc.price, t,
                                 round(best_dispatch, 3), round(arrive, 3), round(end, 3), round(back, 3),
                                 round(wait, 3), on_time, c))
            updates[c] = updates.get(c, 1.0) * (cfg.w_on_time if on_time else cfg.w_late)
        elif reason in ("eta", "no_pro"):
            updates[c] = updates.get(c, 1.0) * cfg.w_bounced
    for p in pros:
        rec.shifts.append((run, day, p.pro_id, p.pattern, p.paid, round(p.busy, 3), round(p.overtime, 3)))
    for c, m in updates.items():
        weight[c] *= m


def simulate(streams: list[DayStream], roster_for, dist, weight0, cfg: HubConfig, run: str) -> Records:
    """roster_for(is_weekend) -> {pattern: headcount}. weight0 is copied, never mutated."""
    rec = Records()
    weight = weight0.copy()
    for st in streams:
        simulate_day(st, roster(roster_for(st.is_weekend)), dist, weight, cfg, rec, run)
    return rec
