# HubPulse

**When should the Pros work?** A simulator, SQL warehouse and staffing experiment for one hub of a
10-minute house-help service: households book cleaning in 30, 60 or 90-minute slots and expect a
Pro at the door within 10 minutes.

> **All data here is simulated.** Demand curves, distances, prices (Rs 179 / 279 / 379, so an
> average order of about Rs 265) and customer behaviour are assumptions written down in
> [`hubpulse/config.py`](hubpulse/config.py). They are not any company's real numbers.

![dashboard](docs/dashboard.png)

## The question

Today the hub runs two fixed 8-hour shifts (07-15 and 14-22) with half the Pros each, so the
afternoon lull is staffed like the morning and evening peaks. Can a smarter roster lift the share of
visits that arrive on time, **without paying for a single extra Pro-hour**?

## What it does

1. **Simulates the hub** minute by minute. Sessions arrive by hour of day, weekday or weekend. The
   app quotes an ETA. Households book less often as the ETA grows. The Pro who can arrive first takes
   the job, rides out, works and rides back. Pros only take jobs they can finish inside a paid window.
2. **Stores every event in a DuckDB warehouse** (`sql/schema.sql`): sessions, including the ones that
   never booked, plus bookings and shifts. **KPIs are computed in SQL** (`sql/metrics.sql`):
   - conversion
   - on-time rate (at the door in 10 minutes or less)
   - p90 wait
   - Pro utilisation
   - repeat rate (households with 2+ bookings)
   - GMV per day
   - paid hours and overtime
3. **Forecasts demand** from two training weeks of session logs, by weekday or weekend and hour.
4. **Plans rosters** at the same 240 paid Pro-hours a day:
   - **Current rule:** two fixed shifts.
   - **Spreadsheet split:** the same two shifts, with headcount split by forecast demand.
   - **CP-SAT:** OR-Tools chooses how many Pros to put on each 8-hour, 4-hour or split shift. It
     maximises on-time bookings expected under an Erlang-B model, with at most 40 people and at most
     6 shift types a day. Variants: without split shifts, and with no limit on shift types.
5. **Evaluates on held-out data:** 30 new fortnights. Every policy replays exactly the same
   households, clicks and traffic (common random numbers). Policies are compared seed by seed, with
   bootstrap 95% confidence intervals.
6. **Stress-tests** the plans when demand is 20% higher, or peaks come an hour later, than forecast.
   It also sweeps the headcount limit.
7. **Builds a dashboard** (`results/dashboard.html`, self-contained) and a
   **[1-page PRD](docs/PRD.md)** ([PDF](docs/PRD.pdf)).

## Results (30 held-out fortnights, recommended roster vs current rule)

The recommended roster is CP-SAT **without split shifts**: 8-hour and 4-hour shifts, at most 6 types a day.

| Metric | Current rule | Recommended | Change (95% CI) |
|---|---|---|---|
| On-time rate | 71.0% | 80.1% | **+9.1 pts** (+8.4 to +9.9), better in 30/30 |
| On-time visits / day | 93.2 | 112.8 | +19.6 (+21%) |
| Conversion | 64.0% | 68.6% | +4.6 pts |
| p90 wait | 17.4 min | 12.8 min | -4.7 min |
| Pro utilisation | 62.5% | 66.8% | +4.2 pts |
| GMV / day | Rs 34,261 | Rs 36,688 | +Rs 2,428 (+7.1%) |
| Repeat rate | 34.6% | 34.1% | no clear change (-2.0 to +0.8 pts) |
| Paid Pro-hours / day | 240 | 240 | equal (checked in SQL) |

What else the experiment showed:

- **Two shifts can't be fixed by re-weighting them.** The spreadsheet split gains only +0.9 pts.
  A morning peak and an evening peak need shorter shifts.
- **Split shifts are not needed.** All shift types (+9.6) and no type limit (+10.0) are within
  about a point of the no-split roster. Split shifts would leave Pros an unpaid gap in the middle of
  the day, so the recommendation drops them.
- **The catch is people.** The same paid hours spread over **40 people instead of 30**, many of
  them on 4-hour shifts. With the cap at 30 people the gain is only +0.7 pts; at 34 people it is
  +4.9; at 36 it is +7.0. This is the real decision for ops: hiring and onboarding cost, and
  earnings per part-time Pro.
- **Forecasts matter.** With 20% more demand the gain is still +7.5 pts. If peaks come an hour
  later than planned it falls to +5.0 pts. So re-plan every week from fresh logs.
- **The planning model is optimistic.** Erlang-B predicts 24-40% more on-time visits than the
  simulation delivers, because it ignores rides near shift ends and traffic noise. It picks the
  right direction but cannot separate close options. That is why every option is judged in the
  simulation, not in the model.
- **On-time is not enough to move repeat rate within two weeks** here, even though the behaviour
  model rewards on-time visits.
- **The afternoon gets thinner.** On-time between 14:00 and 17:00 drops from 91% to 86%; the
  morning peak (08-11) rises from 51% to 80%.

## Run it

```bash
pip install -e ".[dev]"
python -m hubpulse.experiment     # ~1 min: train, plan, 30+20 replayed fortnights, sweep -> results/
python -m hubpulse.dashboard      # results/dashboard.html
python scripts/render_prd.py      # docs/PRD.html (print to PDF for docs/PRD.pdf)
pytest -q                         # 14 tests
```

`results/` holds `summary.json` (all numbers and CIs), `kpi_by_run.csv` (one row per replayed
fortnight), `funnel_hour.csv` and `forecast.csv`. The DuckDB file itself (`results/hubpulse.duckdb`,
~130 MB) is rebuilt by the experiment and not committed. Query it directly:

```sql
SELECT policy, AVG(on_time_rate), AVG(conversion) FROM kpi_run WHERE scenario = 'base' GROUP BY policy;
```

## Tests

The 14 tests check:

- the simulator is deterministic, and never double-books a Pro;
- jobs start inside paid windows, and any overrun from slow traffic is logged as overtime (it
  averages about 0.001 min per Pro-day);
- every roster pays exactly 240 hours and respects the people and shift-type limits;
- CP-SAT never does worse than the current rule under its own model;
- Erlang-B matches a textbook value;
- the SQL KPIs equal the same numbers computed in Python.

## Layout

```
hubpulse/config.py      every assumption (demand, prices, speeds, behaviour)
hubpulse/demand.py      session streams with common random numbers
hubpulse/sim.py         the hub: quotes, bookings, dispatch, shifts
hubpulse/staffing.py    shift patterns, current rule, spreadsheet split, Erlang-B, CP-SAT
hubpulse/warehouse.py   DuckDB load; sql/schema.sql, sql/metrics.sql
hubpulse/experiment.py  train -> forecast -> plan -> evaluate -> stress -> sweep
hubpulse/dashboard.py   self-contained HTML dashboard
docs/PRD.md             1-page product requirements doc
```

## Limits

- **Simulated, single hub.** No real data. Pros return to the hub between jobs. Demand doesn't
  depend on price or weather.
- **Assumed behaviour.** Conversion by ETA, and the repeat-use model, are assumptions. They should
  be fitted from real session logs before trusting absolute numbers.
- **Not optimised:** Pros' own shift preferences and pay. The PRD lists these as the questions a
  real pilot has to answer.

MIT licence.
