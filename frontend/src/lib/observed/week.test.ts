import { describe, expect, it } from 'vitest';
import type { BandOut } from '../types.gen';
import { DAYS, days, groundOf, weekOf } from './week';

const hours = (from: string, n: number) =>
	Array.from({ length: n }, (_, h) => {
		const t = new Date(Date.parse(`${from}T00:00:00Z`) + h * 3600_000).toISOString();
		return `${t.slice(0, 13)}:00-08:00`;
	});

const series = (t: string[], snow: (t: string) => number) => ({
	t,
	snow_cm: t.map(snow),
	rain_mm: t.map(() => 0),
	water_mm: t.map(snow),
	temp_c: t.map(() => -3),
	wind_kmh: t.map(() => 10),
	gust_kmh: t.map(() => 20),
	wdir: t.map(() => 200),
	cloud: t.map(() => 50),
	is_day: t.map(() => 1),
	snow_level_m: t.map(() => null)
});

describe('the Observed days', () => {
	it('puts the past and today up to now on five dates, today last', () => {
		const past = hours('2026-11-30', 72);
		const band = {
			past: series(past, (t) => (t.startsWith('2026-12-01') ? 1 : 0)),
			hourly: series(hours('2026-12-03', 48), () => 2),
			past_depth: [
				{ date: '2026-11-29', depth_cm: 40, src: 'snodas' },
				{ date: '2026-12-03', depth_cm: 64, src: 'snodas' }
			]
		} as unknown as BandOut;
		const w = weekOf(band, '2026-12-03T05:30-08:00');
		expect(DAYS).toBe(5);
		expect(w.dates).toEqual(['2026-11-29', '2026-11-30', '2026-12-01', '2026-12-02', '2026-12-03']);
		const d = days(w);
		expect(d.map((x) => x.snow)).toEqual([0, 0, 24, 0, 12]);
		// Today counts only up to now: midnight to 5 AM.
		expect(d[0].hours).toBe(0);
		expect(d[4].hours).toBe(6);
		expect(groundOf(band, w.dates[0])).toEqual({ depth: 64, change: 24, date: '2026-12-03' });
	});
});
