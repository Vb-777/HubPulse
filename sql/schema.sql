-- HubPulse warehouse (DuckDB). Simulated data: one hub, many replayed fortnights.
CREATE TABLE IF NOT EXISTS dim_run (
    run_id     VARCHAR PRIMARY KEY,   -- scenario|policy|seed
    scenario   VARCHAR NOT NULL,      -- base, demand_plus20, peak_shift_1h
    policy     VARCHAR NOT NULL,      -- current_rule, demand_split, cpsat, cpsat_unlimited
    seed       INTEGER NOT NULL,
    n_days     INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_session (
    session_id  VARCHAR PRIMARY KEY,
    run_id      VARCHAR NOT NULL REFERENCES dim_run(run_id),
    day         INTEGER NOT NULL,
    is_weekend  BOOLEAN NOT NULL,
    t_min       DOUBLE  NOT NULL,     -- minute of day the app was opened
    customer_id INTEGER NOT NULL,
    quoted_eta  DOUBLE,               -- NULL when no Pro could take the job today
    booked      BOOLEAN NOT NULL,
    outcome     VARCHAR NOT NULL      -- booked | eta (left: ETA too long) | no_pro | browse
);
CREATE TABLE IF NOT EXISTS fact_booking (
    session_id  VARCHAR PRIMARY KEY REFERENCES fact_session(session_id),
    run_id      VARCHAR NOT NULL,
    day         INTEGER NOT NULL,
    pro_id      INTEGER NOT NULL,
    minutes     INTEGER NOT NULL,     -- 30 / 60 / 90
    price_rs    INTEGER NOT NULL,
    booked_min  DOUBLE  NOT NULL,
    dispatch_min DOUBLE NOT NULL,
    arrive_min  DOUBLE  NOT NULL,
    end_min     DOUBLE  NOT NULL,
    back_min    DOUBLE  NOT NULL,
    wait_min    DOUBLE  NOT NULL,     -- booking -> Pro at the door
    on_time     BOOLEAN NOT NULL,     -- wait_min <= 10
    customer_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_shift (
    run_id   VARCHAR NOT NULL,
    day      INTEGER NOT NULL,
    pro_id   INTEGER NOT NULL,
    pattern  VARCHAR NOT NULL,        -- e.g. 07-15 or 08-12+18-22
    paid_min DOUBLE  NOT NULL,
    busy_min DOUBLE  NOT NULL,        -- riding + working
    overtime_min DOUBLE NOT NULL      -- back at hub after a paid window ended (slow traffic)
);
