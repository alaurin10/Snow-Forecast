-- The snow ratios went from 8/11/14/17 to 6/8/10/12 (config/forecast.yaml, slr_bands).
-- The saved forecasts are restated at the new ones, so the trend has no step on the day
-- they changed and the scorecard scores the totals the app shows now. From 8 up, the new
-- ratio is 2/3 of the old one plus 2/3, so a day's depth is 2/3 of the old depth plus
-- 2/3 cm per 10 mm of its snow water, whatever mix of ratios it had. That water is the
-- same run's `cons` (7:1 snowfall) / 0.7. The other sources at these ratios change by
-- the same share.
CREATE TEMP TABLE ratio_change AS
SELECT s.location_id, s.run_id, s.target_date,
       (s.snow_cm * 2 / 3 + c.snow_cm * 2 / 21) / s.snow_cm AS k
FROM forecast_daily s
JOIN forecast_daily c USING (location_id, run_id, target_date)
WHERE s.source = 'cons_slr' AND c.source = 'cons' AND s.snow_cm > 0 AND c.snow_cm > 0;
CREATE UNIQUE INDEX temp.ratio_change_day ON ratio_change (location_id, run_id, target_date);

-- (Never deeper than before: a day of traces too light to have a ratio stays.)
UPDATE forecast_daily
SET snow_cm = round(snow_cm * min(1, (
    SELECT k FROM ratio_change r
    WHERE r.location_id = forecast_daily.location_id
      AND r.run_id = forecast_daily.run_id
      AND r.target_date = forecast_daily.target_date
)), 1)
WHERE source IN ('cons_slr', 'cons_col', 'cons_wb', 'cons_model', 'cons_cal')
  AND snow_cm > 0
  AND EXISTS (
    SELECT 1 FROM ratio_change r
    WHERE r.location_id = forecast_daily.location_id
      AND r.run_id = forecast_daily.run_id
      AND r.target_date = forecast_daily.target_date
);

DROP TABLE ratio_change;
