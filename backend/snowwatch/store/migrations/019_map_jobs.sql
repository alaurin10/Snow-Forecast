-- How long each of the map's heavy jobs waited for one of the two threads they share, and
-- how long it ran: a row per run, kept a week (store/retention.py), for the Status page.
CREATE TABLE map_jobs (
  job TEXT NOT NULL,          -- the scheduler's id, e.g. radar
  finished_at TEXT NOT NULL,  -- UTC
  waited_s REAL NOT NULL,
  ran_s REAL NOT NULL
);
CREATE INDEX map_jobs_finished ON map_jobs (finished_at);
