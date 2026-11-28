-- Learning from history (docs/OPEN-METEO-PLAN.md, milestone 5): each location's snow
-- station's past winters and each model's past forecasts at the station's own spot and
-- elevation, from which `snowwatch/calibrate.py` works out each model's bias and skill
-- there. Kept by station, since locations can share one. The nightly pruning
-- (`store/retention.py`) leaves these alone: they are the point of keeping years.

-- The station's readings at the start of each day (its own day: local standard
-- midnight for SNOTEL, 16:00 UTC for BC's daily snow-pillow archive): snow water,
-- the season's precipitation total (SNOTEL only) and depth.
CREATE TABLE obs_history (
    station   TEXT NOT NULL,
    date      TEXT NOT NULL,
    swe_mm    REAL,
    precip_mm REAL,
    depth_cm  REAL,
    PRIMARY KEY (station, date)
);

-- Each model's precipitation and snow water over each of the station's days.
-- kind "archive": the server's history (the start of each model run, stitched);
-- kind "run": a true day-ahead forecast, from the runs the public data keeps for ~3
-- months, preferred where both exist. `model` is the name asked of the server
-- (gfs_seamless, or gfs_global for its longer range).
CREATE TABLE model_history (
    station   TEXT NOT NULL,
    model     TEXT NOT NULL,
    date      TEXT NOT NULL,
    kind      TEXT NOT NULL,
    precip_mm REAL,
    snow_mm   REAL,
    PRIMARY KEY (station, model, date, kind)
);

-- Each model's record at a location, per part of the winter (`months`: all, nov_dec,
-- jan_feb, mar_apr): days compared, wet days, multiplicative bias on wet days, mean
-- absolute error before and after the bias is taken out, the hit rate on big days,
-- and what the consensus would use: the bias factor (pulled toward 1 while the sample
-- is small) and the weight (pulled toward equal).
CREATE TABLE model_skill (
    location_id TEXT NOT NULL,
    model       TEXT NOT NULL,
    months      TEXT NOT NULL,
    station     TEXT NOT NULL,
    n_days      INTEGER NOT NULL,
    n_wet       INTEGER NOT NULL,
    n_run       INTEGER NOT NULL DEFAULT 0,
    bias        REAL,
    mae_mm      REAL,
    mae_cal_mm  REAL,
    hit_rate    REAL,
    factor      REAL NOT NULL,
    weight      REAL NOT NULL,
    first_day   TEXT,
    last_day    TEXT,
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (location_id, model, months)
);
