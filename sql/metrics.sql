-- KPIs per run (one replayed fortnight under one staffing policy).
CREATE OR REPLACE VIEW kpi_run AS
WITH s AS (
    SELECT run_id, COUNT(*) AS sessions, SUM(booked::INT) AS bookings,
           SUM((outcome IN ('eta', 'no_pro'))::INT) AS lost_to_eta
    FROM fact_session GROUP BY run_id
), b AS (
    SELECT run_id, SUM(on_time::INT) AS on_time, SUM(price_rs) AS gmv_rs,
           quantile_cont(wait_min, 0.9) AS p90_wait_min
    FROM fact_booking GROUP BY run_id
), u AS (
    SELECT run_id, SUM(busy_min) AS busy_min, SUM(paid_min) AS paid_min, SUM(overtime_min) AS overtime_min,
           SUM(n_pros) AS pro_days, MAX(n_pros) AS max_pros_day, MAX(n_types) AS shift_types   -- worst day
    FROM (SELECT run_id, day, SUM(busy_min) AS busy_min, SUM(paid_min) AS paid_min, SUM(overtime_min) AS overtime_min,
                 COUNT(*) AS n_pros, COUNT(DISTINCT pattern) AS n_types
          FROM fact_shift GROUP BY run_id, day)
    GROUP BY run_id
), c AS (  -- repeat rate: households with 2+ bookings among households with 1+
    SELECT run_id, AVG((n >= 2)::INT) AS repeat_rate
    FROM (SELECT run_id, customer_id, COUNT(*) AS n FROM fact_booking GROUP BY run_id, customer_id)
    GROUP BY run_id
)
SELECT r.run_id, r.scenario, r.policy, r.seed, r.n_days,
       s.sessions, s.bookings,
       s.bookings::DOUBLE / s.sessions          AS conversion,
       b.on_time::DOUBLE / s.bookings           AS on_time_rate,
       b.on_time::DOUBLE / r.n_days             AS on_time_per_day,
       s.lost_to_eta::DOUBLE / s.sessions       AS lost_to_eta_rate,
       b.p90_wait_min,
       u.busy_min / u.paid_min                  AS utilisation,
       u.paid_min / 60.0 / r.n_days             AS paid_hours_per_day,
       u.overtime_min / u.pro_days              AS overtime_min_per_pro_day,
       u.max_pros_day, u.shift_types,
       c.repeat_rate,
       b.gmv_rs::DOUBLE / r.n_days              AS gmv_per_day
FROM dim_run r JOIN s USING (run_id) JOIN b USING (run_id) JOIN u USING (run_id) JOIN c USING (run_id);

-- Hourly funnel per policy (base scenario), summed over seeds and days.
CREATE OR REPLACE VIEW funnel_hour AS
SELECT r.policy, s.is_weekend, FLOOR(s.t_min / 60)::INT AS hour,
       COUNT(*) AS sessions, SUM(s.booked::INT) AS bookings,
       SUM(CASE WHEN bk.on_time THEN 1 ELSE 0 END) AS on_time
FROM fact_session s JOIN dim_run r USING (run_id)
LEFT JOIN fact_booking bk USING (session_id)
WHERE r.scenario = 'base'
GROUP BY r.policy, s.is_weekend, hour;
