// Stations on the mountain for tests: Whistler's, as Environment Canada recorded them.
import type { MountainDay, MountainStation } from '../types.gen';

export const day = (date: string, d: Partial<MountainDay>): MountainDay => ({
	date,
	new_snow_cm: null,
	rain_mm: null,
	precip_mm: null,
	depth_cm: null,
	tmin_c: null,
	tmax_c: null,
	...d
});

/** Whistler Roundhouse (1,835 m) as Environment Canada recorded 24 Nov – 1 Dec 2026. */
export const roundhouse = (): MountainStation => ({
	band: 'mid',
	id: '1108906',
	name: 'Whistler Roundhouse',
	network: 'Environment Canada',
	elev_m: 1835,
	distance_km: 0.9,
	url: 'https://climate.weather.gc.ca/climate_data/daily_data_e.html?StationID=924',
	daily: (
		[
			['2026-11-24', 41, 0, 41, 52, -2.5, -0.5],
			['2026-11-25', 31, 0, 31, 90, -1, 1.5],
			['2026-11-26', 8, 0, 8, 104, -1, 1.5],
			['2026-11-27', 2, 0, 2, 98, -3.5, -1.5],
			['2026-11-28', 0, 0, 0, 97, -5, 0.5],
			['2026-11-29', 4, 0, 4, 91, -3.5, 1],
			['2026-11-30', 9, 0, 9, 95, -5, 0],
			['2026-12-01', 2, 0, 2, 101, -2, -1]
		] as const
	).map(([date, s, r, p, g, lo, hi]) =>
		day(date, {
			new_snow_cm: s,
			rain_mm: r,
			precip_mm: p,
			depth_cm: g,
			tmin_c: lo,
			tmax_c: hi
		})
	)
});
