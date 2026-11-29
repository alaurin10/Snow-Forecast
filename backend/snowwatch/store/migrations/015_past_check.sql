-- The daily check of the past days behind the chart (docs/PAST-DAY-PLAN.md, milestone 6):
-- each finished day or night half the app served, per band, with what the model alone
-- said, checked a day later against a nearby snow station that didn't make it.
CREATE TABLE past_check (
    location_id TEXT NOT NULL,
    band TEXT NOT NULL,
    half_end INTEGER NOT NULL,      -- Unix time the half ended
    hours INTEGER NOT NULL,
    served_mm REAL,                 -- the water the chart showed
    model_mm REAL,                  -- the model's alone
    source TEXT,                    -- the half's least certain water source (stn, obs, mdl)
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    elev_m REAL NOT NULL,
    station TEXT,                   -- the station it was checked against ('' for none)
    measured_mm REAL,
    checked_at TEXT,
    PRIMARY KEY (location_id, band, half_end)
);
CREATE INDEX past_check_pending ON past_check (checked_at, half_end);
