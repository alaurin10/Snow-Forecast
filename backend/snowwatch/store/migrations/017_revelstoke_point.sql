-- Revelstoke's seed point was a valley slope 5 km from the resort. Each height moves to
-- where it is on the resort (config/seed-locations.yaml, which only a new database reads).
-- Only while all three are still at the old point: one edited on the Manage page stays.
UPDATE locations
SET bands_json = json_set(
        bands_json,
        '$[0].lat', 50.9583, '$[0].lon', -118.1632,
        '$[1].lat', 50.9647, '$[1].lon', -118.1317,
        '$[2].lat', 50.96, '$[2].lon', -118.085
    ),
    updated_at = strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now'),
    updated_by = 'migration 017'
WHERE id = 'revelstoke'
  AND json_array_length(bands_json) = 3
  AND (
      SELECT count(*) FROM json_each(bands_json)
      WHERE json_extract(value, '$.lat') = 51.0 AND json_extract(value, '$.lon') = -118.16
  ) = 3
  AND json_extract(bands_json, '$[0].band') = 'base'
  AND json_extract(bands_json, '$[1].band') = 'mid'
  AND json_extract(bands_json, '$[2].band') = 'summit';

-- Its ensembles were asked for at the old point: ask again.
DELETE FROM ensemble_cache
WHERE location_id = (
    SELECT id FROM locations WHERE id = 'revelstoke' AND updated_by = 'migration 017'
);
