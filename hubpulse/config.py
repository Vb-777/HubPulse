"""Every assumption of the simulated hub, in one place.

The data is simulated. These numbers are illustrative, chosen to look like a hub of a
10-minute house-help service (one dark-store-style hub, Pros on scooters, time-based pricing);
none of them come from any company's real data.
"""
from dataclasses import dataclass

OPEN_MIN = 7 * 60    # hub opens 07:00
CLOSE_MIN = 22 * 60  # hub closes 22:00 (no new sessions after 21:30)
LAST_SESSION_MIN = 21 * 60 + 30
HOURS = list(range(7, 22))  # operating hours 07..21

# Weekday sessions per hour (app opens with intent to book instant help), 07..21.
WEEKDAY_SESSIONS = [10, 22, 26, 22, 14, 9, 10, 8, 7, 8, 12, 18, 20, 14, 7]
# Weekend: later, flatter morning peak and a bigger midday.
WEEKEND_SESSIONS = [5, 12, 22, 27, 24, 16, 13, 10, 8, 9, 13, 18, 18, 12, 6]


@dataclass(frozen=True)
class Service:
    minutes: int
    price: int    # Rs
    share: float  # share of bookings choosing this length


SERVICES = (Service(30, 179, 0.35), Service(60, 279, 0.45), Service(90, 379, 0.20))


@dataclass(frozen=True)
class HubConfig:
    radius_km: float = 2.3          # service polygon approximated as a disc around the hub
    speed_kmph: float = 18.0        # scooter speed in city traffic
    handoff_min: float = 2.0        # pick-up at hub before leaving
    travel_noise_sd: float = 0.15   # log-normal noise on travel time
    plan_buffer: float = 1.3        # dispatch plans rides 30% longer than average, to end shifts on time
    sla_min: float = 10.0           # "on time" = Pro at the door within 10 min of booking
    max_quote_min: float = 45.0     # beyond this the app shows "no Pro available"
    base_conversion: float = 0.78   # chance a session books when the quoted ETA is <= 10 min
    n_customers: int = 3000         # households in the hub's polygon
    paid_hours: int = 240           # paid Pro-hours per day = staff cost, equal for every policy
    max_pros: int = 40              # most people the hub can roster in a day (hiring limit)
    max_patterns: int = 6           # most distinct shift types ops will run (roster simplicity)
    # Behaviour model for repeat use (assumed, not measured):
    w_on_time: float = 1.25         # weight multiplier after an on-time visit
    w_late: float = 0.90            # after a late visit
    w_bounced: float = 0.80         # after leaving because the ETA was too long
    demand_scale: float = 1.0       # multiplies session rates (robustness checks)
    demand_shift_h: int = 0         # shifts the demand curve by whole hours (robustness checks)


def eta_conversion(eta_min: float, cfg: HubConfig) -> float:
    """Probability that a session books, given the ETA the app quotes."""
    if eta_min > cfg.max_quote_min:
        return 0.0
    if eta_min <= 10:
        f = 1.0
    elif eta_min <= 20:
        f = 0.70
    elif eta_min <= 30:
        f = 0.40
    else:
        f = 0.15
    return cfg.base_conversion * f
