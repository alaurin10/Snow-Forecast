// The last seven days on the mountain as one grid: every elevation on the same dates,
// ending today; each day measured by a station at that elevation or, failing that, the
// estimate, marked as such; a measurement always winning.
import { describe, expect, it } from 'vitest';
import whistler from '../fixtures/whistler.json';
import type { BandOut, MountainStation, Snapshot, Snotel } from '../types.gen';
import { day, roundhouse } from '../fixtures/mountain';
import { snowStation, weekDates, weekGrid } from './grid';

const bc = whistler as unknown as Snapshot;
const TODAY = '2026-12-03';

/** Whistler - Nesters (659 m), in the village: precipitation and temperatures only. */
const nesters = (): MountainStation => ({
	band: 'base',
	id: '1100875',
	name: 'Whistler - Nesters',
	network: 'Environment Canada',
	elev_m: 659,
	daily: [
		day('2026-11-28', { precip_mm: 0, tmin_c: 0, tmax_c: 4.7 }),
		day('2026-11-29', { precip_mm: 4, tmin_c: -0.5, tmax_c: 4.4 }),
		day('2026-11-30', { precip_mm: 3.7, tmin_c: 0.7, tmax_c: 4 }),
		day('2026-12-01', { precip_mm: 4.8, tmin_c: 1, tmax_c: 4.5 }),
		day('2026-12-02', { precip_mm: 4.5, tmin_c: 0.3, tmax_c: 3.4 })
	]
});

/** A band with past hours from 1 Dec, midnight, to 3 Dec, noon: `snow` cm and `rain` mm
 * an hour, at `temp` °C. */
const withPast = (band: BandOut, snow: number, rain: number, temp: number): BandOut => {
	const t: string[] = [];
	for (let d = 1; d <= 3; d++)
		for (let h = 0; h < 24 && !(d === 3 && h > 12); h++)
			t.push(`2026-12-0${d}T${String(h).padStart(2, '0')}:00`);
	return {
		...band,
		past: {
			...band.hourly,
			t,
			snow_cm: t.map(() => snow),
			rain_mm: t.map(() => rain),
			temp_c: t.map(() => temp)
		}
	};
};

const bands = (): BandOut[] => {
	const [village, roundhouseBand, peak] = bc.bands;
	return [
		withPast(village, 0, 0.2, 2), // rain
		withPast(roundhouseBand, 0.1, 0, -4),
		withPast(peak, 0.12, 0, -7)
	];
};

describe('the week on one grid', () => {
	it('puts every elevation on the same seven dates, ending today', () => {
		const g = weekGrid(bands(), [roundhouse(), nesters()], TODAY, 'metric');
		expect(weekDates(TODAY)).toEqual([
			'2026-11-27',
			'2026-11-28',
			'2026-11-29',
			'2026-11-30',
			'2026-12-01',
			'2026-12-02',
			'2026-12-03'
		]);
		expect(g.dates.map((d) => d.day)).toEqual(['Fri', 'Sat', 'Sun', 'Mon', 'Tue', 'Wed', 'Today']);
		expect(g.dates.map((d) => d.num)).toEqual(['27', '28', '29', '30', '1', '2', '3']);
		expect(g.rows.map((r) => r.label)).toEqual(['Peak', 'Roundhouse', 'Village']);
		for (const r of g.rows) expect(r.cells.map((c) => c.date)).toEqual(weekDates(TODAY));
	});

	it('shows what a station measured, and the estimate for days it hasn’t published', () => {
		const g = weekGrid(bands(), [roundhouse(), nesters()], TODAY, 'metric');
		const mid = g.rows.find((r) => r.label === 'Roundhouse')!;
		expect(mid.how).toBe('Whistler Roundhouse · Environment Canada observer');
		expect(mid.cells.map((c) => [c.source, c.amount])).toEqual([
			['measured', '2'],
			['measured', '0'],
			['measured', '4'],
			['measured', '9'],
			['measured', '2'], // 1 Dec: the record wins over the estimate of the same day
			['estimate', '2'], // 2 Dec: not published yet, 24 h × 0.1 cm
			['estimate', '1'] // today so far
		]);
		expect(mid.cells[5].label).toBe(
			'Wed: about 2 cm of snow, estimated (Whistler Roundhouse hasn’t reported it yet)'
		);
		expect(g.late).toBe(true);
		expect(mid.summary).toBe('about 21 cm new');
		expect(mid.depth).toEqual({ cm: 101, date: '2026-12-01' });
		expect(mid.now).toBe('Snowed today (estimate) · -4°C now (estimate)');
	});

	it('never calls the village snowy where its gauge and thermometer say rain', () => {
		const g = weekGrid(bands(), [roundhouse(), nesters()], TODAY, 'metric');
		const base = g.rows.find((r) => r.label === 'Village')!;
		expect(base.cells.map((c) => [c.source, c.kind, c.amount])).toEqual([
			['missing', null, '–'], // no record, and before the estimate's hours
			['measured', 'dry', '0'],
			['measured', 'unsure', '4 mm'], // across freezing: rain or snow
			['measured', 'rain', '4 mm'],
			['measured', 'rain', '5 mm'],
			['measured', 'rain', '5 mm'],
			['estimate', 'rain', '3 mm']
		]);
		expect(base.cells.every((c) => c.kind !== 'snow')).toBe(true);
	});

	it('estimates an elevation without a station, and says so', () => {
		const g = weekGrid(bands(), [roundhouse(), nesters()], TODAY, 'imperial');
		const peak = g.rows.find((r) => r.label === 'Peak')!;
		expect(peak.station).toBeNull();
		expect(peak.how).toBe('No station here · estimate');
		expect(peak.cells.map((c) => c.source)).toEqual([
			'missing',
			'missing',
			'missing',
			'missing',
			'estimate',
			'estimate',
			'estimate'
		]);
		expect(peak.cells[4].amount).toBe('1.1'); // 24 h × 0.12 cm, in inches
		// Its total covers only the days with an estimate, and says from when.
		expect(peak.summary).toMatch(/^about \S+ in new since Tue$/);
	});

	it('is all estimate where the mountain has no station', () => {
		const g = weekGrid(bands(), [], TODAY, 'metric');
		expect(g.measured).toBe(false);
		expect(g.late).toBe(false);
		expect(g.rows.flatMap((r) => r.cells).some((c) => c.source === 'measured')).toBe(false);
	});

	it('gives a station between the elevations a row of its own, at its height', () => {
		const between: MountainStation = {
			...roundhouse(),
			band: null,
			id: 'x',
			name: 'Midway',
			elev_m: 1300
		};
		const g = weekGrid(bands(), [roundhouse(), between], TODAY, 'metric');
		expect(g.rows.map((r) => r.label)).toEqual(['Peak', 'Roundhouse', 'Midway', 'Village']);
		const mid = g.rows.find((r) => r.label === 'Midway')!;
		// Measured or nothing: no estimate is made at its height.
		expect(mid.cells.every((c) => c.source !== 'estimate')).toBe(true);
	});

	it('keeps one station per elevation, an observer before a sensor', () => {
		const sensor: MountainStation = {
			...roundhouse(),
			id: 's',
			name: 'Sensor',
			snow_method: 'sensor'
		};
		const observer: MountainStation = { ...roundhouse(), snow_method: 'observer' };
		const g = weekGrid(bands(), [sensor, observer], TODAY, 'metric');
		expect(g.rows.map((r) => r.station?.name ?? null)).toEqual([null, 'Whistler Roundhouse', null]);
	});
});

describe('the snow station on the grid', () => {
	/** A snow sensor near the Roundhouse's height: 10 cm and 12 mm of water on 1 Dec. */
	const sensor = (elev_m: number): Snotel => ({
		triplet: '999:BC:SNTL',
		name: 'Pillow',
		elev_m,
		distance_km: 2,
		depth_cm: 112,
		swe_mm: 312,
		change24_cm: null,
		change72_cm: null,
		obs_time: null,
		daily: [
			{ date: '2026-12-01', depth_cm: 100, swe_mm: 300, precip_mm: 500, temp_c: -3, tmax_c: -1 },
			{ date: '2026-12-02', depth_cm: 110, swe_mm: 312, precip_mm: 512, temp_c: -4, tmax_c: -2 }
		]
	});

	it('measures the elevation it stands at, as a snow sensor', () => {
		const roundhouseBand = bc.bands[1];
		const st = snowStation(sensor(roundhouseBand.elev_m + 100), bc.bands);
		expect(st.band).toBe(roundhouseBand.band);
		const g = weekGrid(bands(), [st], TODAY, 'metric');
		const row = g.rows.find((r) => r.label === 'Roundhouse')!;
		expect(row.how).toBe('Pillow · NRCS SNOTEL snow sensor');
		expect(row.cells[4]).toMatchObject({ source: 'measured', kind: 'snow', amount: '10' });
		// Its gain to the reading now is today's so far.
		expect(row.cells[5]).toMatchObject({ source: 'measured', amount: '2' });
	});

	it('gets a row of its own between the elevations', () => {
		const [village, mid] = bc.bands;
		const st = snowStation(sensor((village.elev_m + mid.elev_m) / 2), bc.bands);
		expect(st.band).toBeNull();
		const g = weekGrid(bands(), [st], TODAY, 'metric');
		expect(g.rows.map((r) => r.label)).toContain('Pillow');
	});
});
