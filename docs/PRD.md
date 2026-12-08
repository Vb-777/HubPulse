# PRD: Demand-shaped Pro rosters for a 10-minute hub

**Status:** draft v1 · **Evidence:** simulation only (HubPulse), to be confirmed by a one-hub pilot

## Problem
Households expect a Pro at the door within 10 minutes, but hubs run two fixed 8-hour shifts (07-15, 14-22), so the afternoon lull is staffed like the peaks. In the simulated hub, only **51% of 08-11 bookings are on time** (69% at 18-21, 91% mid-afternoon), and **15% of app sessions are lost** because the quoted ETA is too long or no Pro is free.

## Users
**Household:** wants help now; leaves if the ETA is long. **Pro:** wants predictable hours and steady income, and can refuse patterns that don't suit them. **Hub ops lead:** publishes the roster weekly; needs it simple to run.

## Goal and metrics
- **Primary:** on-time rate (Pro at the door within 10 minutes) at the **same paid Pro-hours** (240 a day).
- **Secondary:** conversion (sessions to bookings), on-time visits per day, p90 wait, GMV per day.
- **Guardrails:** no extra paid hours; no unpaid overtime; no split shifts; at most 6 shift types a day; repeat rate does not fall.

## Proposal
Every week, build the roster from the last two weeks of **session logs**. Logs include sessions that never booked, so the forecast sees real demand, not just what got served. A CP-SAT optimiser picks headcounts across 8-hour and 4-hour shifts. Its goal is the most on-time bookings expected from an Erlang-B model of the forecast, without changing paid hours.

Example weekday roster: 07-15: 11, 08-12: 11, 14-22: 9, 17-21: 4, 18-22: 4, 07-11: 1. **Non-goals:** dynamic pricing, new hubs, moving Pros between hubs, changing pay rates.

## Evidence (simulated)
30 held-out fortnights; both options replay the same households and clicks (paired).

| Metric | Current rule | Proposed | Change (95% CI) |
|---|---|---|---|
| On-time rate | 71.0% | 80.1% | +9.1 pts (+8.4 to +9.9), better in 30/30 |
| On-time visits / day | 93.2 | 112.8 | +19.6 (+21%) |
| Conversion | 64.0% | 68.6% | +4.6 pts |
| p90 wait | 17.4 min | 12.8 min | -4.7 min |
| GMV / day | Rs 34,261 | Rs 36,688 | +Rs 2,428 (+7.1%) |
| Repeat rate | 34.6% | 34.1% | no clear change (-2.0 to +0.8 pts) |

A spreadsheet split of the two existing shifts adds only +0.9 pts. Split shifts (morning plus evening) add nothing more and leave Pros an unpaid midday gap, so they are out of scope.

## Trade-offs and risks
- **More people, not more hours.** The gain comes from 4-hour Pros: the roster needs **40 people instead of 30**. Capped at 30 people the gain is +0.7 pts; at 34 people it is +4.9 pts. That means hiring and onboarding cost, and lower earnings per person for part-time Pros, who must opt in.
- **The afternoon gets thinner.** On-time between 14:00 and 17:00 drops from 91% to 86%.
- **Forecast error.** Peaks an hour later than forecast cut the gain to +5.0 pts; 20% more demand still gives +7.5 pts. Re-plan weekly.
- **Model optimism.** The Erlang-B model over-predicts on-time visits by 24-40% and cannot separate close options; judge on the pilot.

## Launch plan
One hub, 4 weeks, alternating old and new rosters weekly. **Success:** on-time +5 pts, conversion not lower. **Stop:** gain under 2 pts or Pro attrition rises. **Open:** how many Pros want 4-hour shifts? Does punctuality lift repeat bookings in real data?
