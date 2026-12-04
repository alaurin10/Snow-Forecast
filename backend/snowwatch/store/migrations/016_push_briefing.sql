-- Push alerts become one daily briefing per device (snowwatch/briefing.py).
--
-- Each device picks when it hears from us (`send_at`, in its own time zone `tz`; NULL
-- = the time zone of the first location it follows) and how much snow makes a powder
-- day (`min_cm`; NULL = the server's flags.powder_cm). `last_briefing_on` is the local
-- date of its last briefing, so it gets at most one a day.
ALTER TABLE push_subs ADD COLUMN tz TEXT;
ALTER TABLE push_subs ADD COLUMN send_at TEXT NOT NULL DEFAULT '18:00';
ALTER TABLE push_subs ADD COLUMN min_cm REAL;
ALTER TABLE push_subs ADD COLUMN last_briefing_on TEXT;

-- What each device has been told, per location and event (a storm, a powder day,
-- lift holds, freezing rain, an avalanche rating of High or more), so an event is told
-- once, and again only if it grows a lot (`grew`). `first_day`..`last_day` is the
-- event's span as last seen, so a storm whose start moves, or one under way, is still
-- the same storm. Goes with its device.
CREATE TABLE push_told (
    id          INTEGER PRIMARY KEY,
    endpoint    TEXT NOT NULL REFERENCES push_subs (endpoint) ON DELETE CASCADE,
    location_id TEXT NOT NULL,
    kind        TEXT NOT NULL,
    first_day   TEXT NOT NULL,
    last_day    TEXT NOT NULL,
    value       REAL,
    grew        INTEGER NOT NULL DEFAULT 0,
    told_on     TEXT NOT NULL
);
CREATE INDEX push_told_by_device ON push_told (endpoint, location_id);

-- Alerts no longer go out after each run, so the per-run log has no use.
DROP TABLE push_log;
