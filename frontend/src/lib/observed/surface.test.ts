// The snow now, estimated from the past hours at one elevation: each rule, and the
// heaviest part of the storm in a few words.
import { describe, expect, it } from 'vitest';
import crystal from '../fixtures/crystal.json';
import type { BandOut, Snapshot } from '../types.gen';
import { heaviest, surfaceOf, surfaces } from './surface';

const mid = (crystal as unknown as Snapshot).bands[1];

/** 48 past hours from Thu 26 Nov: [snow cm, rain mm, °C, gust km/h, snow ratio] each. */
const band = (rows: [number, number, number, number, number][], over: Partial<BandOut> = {}) => ({
	...mid,
	...over,
	past: {
		...mid.hourly,
		t: rows.map(
			(_, i) => `2026-11-${26 + Math.floor(i / 24)}T${String(i % 24).padStart(2, '0')}:00-08:00`
		),
		snow_cm: rows.map((r) => r[0]),
		rain_mm: rows.map((r) => r[1]),
		temp_c: rows.map((r) => r[2]),
		gust_kmh: rows.map((r) => r[3]),
		slr: rows.map((r) => r[4])
	}
});
const run = (n: number, r: [number, number, number, number, number]) =>
	Array.from({ length: n }, () => r);
const read = (rows: [number, number, number, number, number][]) => {
	const s = surfaceOf(band(rows), 'imperial')!;
	return [s.title, s.chips];
};

describe('the snow now', () => {
	it('calls new snow by its wind, warmth and density', () => {
		expect(read([...run(12, [1, 0, -6, 70, 15]), ...run(36, [0, 0, -7, 30, 15])])).toEqual([
			'Wind-affected',
			['5 in new', 'Gusts 43 mph', 'Below freezing']
		]);
		expect(read([...run(12, [1, 0, -6, 20, 16]), ...run(36, [0, 0, -7, 20, 16])])).toEqual([
			'Fresh powder',
			['5 in new', 'Below freezing']
		]);
		expect(read([...run(12, [1, 0, -1, 20, 8]), ...run(36, [0, 0, -2, 20, 8])])).toEqual([
			'Dense new snow',
			['5 in new', 'Below freezing']
		]);
		expect(read([...run(12, [1, 0, -1, 20, 11]), ...run(36, [0, 0, 3, 20, 11])])).toEqual([
			'Heavy new snow',
			['5 in new', 'Warmed after']
		]);
	});
	it('sees a crust after rain and a freeze, and wet snow while it stays warm', () => {
		expect(read([...run(12, [0, 1, 3, 20, 8]), ...run(36, [0, 0, -3, 20, 8])])).toEqual([
			'Crust likely',
			['Rain Thu', 'Then a freeze']
		]);
		expect(read([...run(24, [0, 0, 2, 20, 8]), ...run(24, [0, 1, 3, 20, 8])])).toEqual([
			'Wet snow',
			['Rain today', 'Above freezing']
		]);
		// Fresh snow on top of the rain is new snow over a crust.
		expect(
			read([
				...run(12, [0, 1, 3, 20, 8]),
				...run(12, [0.8, 0, -2, 20, 11]),
				...run(24, [0, 0, -4, 20, 11])
			])
		).toEqual(['Fresh snow', ['4 in new', 'Over a rain crust']]);
	});
	it('reads old snow by its thaws and wind', () => {
		expect(read([...run(36, [0, 0, 4, 20, 0]), ...run(12, [0, 0, -3, 20, 0])])).toEqual([
			'Melt-freeze',
			['Firm mornings', 'High 39°']
		]);
		expect(read(run(48, [0, 0, 2, 20, 0]))).toEqual([
			'Soft, wet snow',
			['No new snow', 'High 36°']
		]);
		expect(read(run(48, [0, 0, -8, 80, 0]))).toEqual([
			'Wind-packed',
			['No new snow', 'Gusts 50 mph']
		]);
		expect(read(run(48, [0, 0, -8, 20, 0]))).toEqual(['Settled snow', ['No new snow', 'Low 18°']]);
	});
	it('needs past hours, and lists every elevation highest first', () => {
		expect(surfaceOf(mid, 'imperial')).toBeNull();
		const bands = (crystal as unknown as Snapshot).bands.map((b) =>
			band(run(48, [0, 0, -8, 20, 0]), b)
		);
		expect(surfaces(bands, 'metric').map((s) => s.band)).toEqual(['summit', 'mid', 'base']);
	});
});

describe('the heaviest part', () => {
	it('names the six hours that had the most', () => {
		const b = band([
			...run(18, [0, 0, -2, 20, 11]),
			...run(6, [1, 0, -2, 20, 11]),
			...run(24, [0, 0, -2, 20, 11])
		]);
		expect(heaviest(b)).toBe('Most snow: Thu evening');
		expect(heaviest(band(run(48, [0, 0, -2, 20, 11])))).toBeNull();
		expect(heaviest(mid)).toBeNull();
	});
});
