import numpy as np
import pytest

from hubpulse import staffing as S
from hubpulse.config import SERVICES, HubConfig, eta_conversion
from hubpulse.demand import households, make_stream
from hubpulse.sim import Pro, roster, simulate
from hubpulse.warehouse import connect, kpis, load_run

CFG = HubConfig()


def run(policy_roster, seed=3, days=3, cfg=CFG, rid="t|p|3"):
    st = make_stream(seed, days, cfg)
    d, w = households(seed, cfg)
    return simulate(st, lambda wk: policy_roster, d, w, cfg, rid), w


def test_prices_average_between_200_and_300():
    aov = sum(s.price * s.share for s in SERVICES)
    assert 200 <= aov <= 300 and abs(sum(s.share for s in SERVICES) - 1) < 1e-9


def test_conversion_falls_as_eta_grows():
    vals = [eta_conversion(e, CFG) for e in (5, 15, 25, 40, 60)]
    assert vals == sorted(vals, reverse=True) and vals[-1] == 0.0


def test_same_seed_same_result():
    a, _ = run(S.current_rule(CFG))
    b, _ = run(S.current_rule(CFG))
    assert a.bookings == b.bookings and a.sessions == b.sessions


def test_household_weights_not_mutated():
    st = make_stream(1, 2, CFG)
    d, w = households(1, CFG)
    w0 = w.copy()
    simulate(st, lambda wk: S.current_rule(CFG), d, w, CFG, "x|y|1")
    assert np.array_equal(w, w0)


def test_on_time_flag_matches_wait():
    rec, _ = run(S.current_rule(CFG))
    for b in rec.bookings:
        assert b[12] == (b[11] <= CFG.sla_min)
        assert b[8] >= b[6] and b[9] > b[8] and b[10] > b[9]  # arrive after booking, end, back


def test_jobs_fit_inside_paid_windows_and_pros_never_double_booked():
    r = S.cpsat(np.full(15, 14.0), CFG, time_limit_s=5)[0]
    rec, _ = run(r, days=4)
    wins = {}
    for (name, w) in roster(r):
        wins.setdefault(name, w)
    shifts = {(s[1], s[2]): s[3] for s in rec.shifts}
    overtime = {(s[1], s[2]): s[6] for s in rec.shifts}
    by_pro = {}
    for b in rec.bookings:
        pat = shifts[(b[2], b[3])]
        # dispatched inside a paid window; any return after the window end is logged as overtime
        win = [(s, e) for s, e in wins[pat] if s <= b[7] <= e]
        assert win
        assert max(0.0, b[10] - win[0][1]) <= overtime[(b[2], b[3])] + 1e-3
        by_pro.setdefault((b[2], b[3]), []).append((b[7], b[10]))
    for jobs in by_pro.values():
        jobs.sort()
        for (s1, e1), (s2, e2) in zip(jobs, jobs[1:]):
            assert s2 >= e1 - 1e-6


def test_dispatch_respects_window_end():
    p = Pro(0, "07-11", [(420.0, 660.0)])
    assert p.earliest_dispatch(600.0, 60.0) == 600.0
    assert p.earliest_dispatch(601.0, 60.0) is None
    split = Pro(1, "07-11+17-21", [(420.0, 660.0), (1020.0, 1260.0)])
    assert split.earliest_dispatch(650.0, 60.0) == 1020.0  # waits for the evening block


@pytest.mark.parametrize("pats,k", [(S.PATTERNS, None), (S.FULL + S.HALF, None), (S.PATTERNS, 0)])
def test_cpsat_keeps_staff_cost_and_limits(pats, k):
    fc = np.array([10, 22, 26, 22, 14, 9, 10, 8, 7, 8, 12, 18, 20, 14, 7], float)
    r, info = S.cpsat(fc, CFG, patterns=pats, max_patterns=k, time_limit_s=10)
    assert info["status"] in ("OPTIMAL", "FEASIBLE")
    assert S.paid_hours(r) == CFG.paid_hours
    assert sum(r.values()) <= CFG.max_pros
    if k is None:
        assert len(r) <= CFG.max_patterns
    assert set(r) <= set(pats)
    # optimiser never does worse than the status quo under its own model
    assert S.expected_on_time(r, fc, CFG) >= S.expected_on_time(S.current_rule(CFG), fc, CFG) - 1e-6


def test_baselines_pay_same_hours():
    fc = np.ones(15)
    assert S.paid_hours(S.current_rule(CFG)) == CFG.paid_hours == S.paid_hours(S.demand_split(fc, CFG))


def test_erlang_b_known_value():
    # textbook: 5 servers, 3 Erlangs -> blocking ~0.1101
    assert S.erlang_b(5, 3.0) == pytest.approx(0.1101, abs=1e-4)


def test_coverage_counts_final_hour_half():
    r = {((7, 8),): 2}
    assert S.coverage(r, 7) == 2 and S.coverage(r, 14) == 1 and S.coverage(r, 15) == 0


def test_sql_kpis_match_python():
    rec, _ = run(S.current_rule(CFG), days=4, rid="base|current_rule|3")
    con = connect()
    load_run(con, rec, "base|current_rule|3", "base", "current_rule", 3, 4)
    k = kpis(con).iloc[0]
    on_time = sum(b[12] for b in rec.bookings)
    assert k.bookings == len(rec.bookings)
    assert k.conversion == pytest.approx(len(rec.bookings) / len(rec.sessions))
    assert k.on_time_rate == pytest.approx(on_time / len(rec.bookings))
    assert k.utilisation == pytest.approx(sum(s[5] for s in rec.shifts) / sum(s[4] for s in rec.shifts))
    assert k.paid_hours_per_day == pytest.approx(CFG.paid_hours)
    cnt = {}
    for b in rec.bookings:
        cnt[b[13]] = cnt.get(b[13], 0) + 1
    assert k.repeat_rate == pytest.approx(np.mean([v >= 2 for v in cnt.values()]))
    assert k.gmv_per_day == pytest.approx(sum(b[5] for b in rec.bookings) / 4)
    assert k.overtime_min_per_pro_day == pytest.approx(sum(s[6] for s in rec.shifts) / len(rec.shifts))
