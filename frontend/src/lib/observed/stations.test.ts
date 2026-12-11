// The Observed tab's station cards (docs/OBSERVED-REDESIGN-PLAN.md, section 3).
import { describe, expect, it } from 'vitest';
import whistler from '../fixtures/whistler.json';
import type { BandOut, MountainStation, Snapshot } from '../types.gen';
import { estimateAt, stationCards } from './stations';
import type { DayTotal } from './week';

const snap = whistler as unknown as Snapshot;
const NOW = '2026-12-03T12:00-08:00';

const day = (date: string, snow: number, low: number, high: number): DayTotal => ({
	date,
	snow,
	rain: 0,
	water: snow,
	low,
	high,
	hours: 24
});

describe('estimate there', () => {
	it('reads the estimate between the elevations at the station’s height', () => {
		const bands = [
			{ elev: 1000, days: [day('2026-12-01', 2, -2, 4)] },
			{ elev: 1500, days: [day('2026-12-01', 6, -5, 1)] },
			{ elev: 2000, days: [day('2026-12-01', 10, -8, -2)] }
		];
		const [at1250] = estimateAt(1250, bands);
		expect(at1250.snow).toBe(4);
		expect(at1250.lo).toBe(-3.5);
		expect(estimateAt(2300, bands)[0].snow).toBe(10); // above: the summit's
		expect(estimateAt(800, bands)[0].hi).toBe(4); // below: the base's
	});
});

describe('station cards', () => {
	const pastBand = (b: BandOut): BandOut => {
		const t = Array.from({ length: 36 }, (_, h) => {
			const d = h < 24 ? '2026-12-02' : '2026-12-03';
			return `${d}T${String(h % 24).padStart(2, '0')}:00-08:00`;
		});
		const n = t.length;
		return {
			...b,
			past: {
				...b.hourly,
				t,
				snow_cm: Array(n).fill(0.5),
				rain_mm: Array(n).fill(0),
				water_mm: Array(n).fill(0.5),
				temp_c: Array(n).fill(-3)
			}
		};
	};
	const bands = snap.bands.map(pastBand);
	const roundhouse: MountainStation = {
		band: 'mid',
		id: 'rh',
		name: 'Roundhouse',
		network: 'Environment Canada',
		elev_m: 1835,
		snow_method: 'observer',
		distance_km: 1,
		daily: [
			{
				date: '2026-12-02',
				new_snow_cm: 9,
				rain_mm: 0,
				precip_mm: 8,
				depth_cm: 80,
				tmin_c: -6,
				tmax_c: -2
			}
		]
	};

	it('shows a station’s own days on the chart’s dates, a dash where it published none', () => {
		const [rh] = stationCards(bands, NOW, [roundhouse], null, []);
		expect(rh.kind).toBe('Observer');
		expect(rh.days.map((d) => d.date)).toEqual([
			'2026-11-29',
			'2026-11-30',
			'2026-12-01',
			'2026-12-02',
			'2026-12-03'
		]);
		expect(rh.days[3].snow).toBe(9);
		expect(rh.days[4].snow).toBeNull();
		// Estimate there: 12 cm on 2 Dec at every band, so 12 at its height.
		expect(rh.est?.[3].snow).toBe(12);
	});

	it('gives no estimate for a station far off or far outside the elevations', () => {
		const far = { ...roundhouse, id: 'far', distance_km: 40 };
		const low = { ...roundhouse, id: 'low', elev_m: 200 };
		const cards = stationCards(bands, NOW, [far, low], null, []);
		expect(cards.map((c) => c.est)).toEqual([null, null]);
	});

	it('keeps at most four, without repeats', () => {
		const many = Array.from({ length: 6 }, (_, i) => ({ ...roundhouse, id: `s${i % 5}` }));
		expect(stationCards(bands, NOW, many, null, []).map((c) => c.id)).toEqual([
			's0',
			's1',
			's2',
			's3'
		]);
	});
});

describe('a station’s days from its hours', () => {
	const dates = ['2026-12-01', '2026-12-02', '2026-12-03'];
	const flat = (n: number, v: number | null) => Array<number | null>(n).fill(v);
	it('counts each day’s new snow to the next midnight, and today’s to now', async () => {
		const { daysFromHours } = await import('./stations');
		// 40 cm, 46 cm from the 2nd's noon, a jumpy hour at 23:00 on the 2nd, 50 cm from 06:00 today.
		const depth = [...flat(36, 40), ...flat(12, 46), ...flat(6, 46), ...flat(4, 50)];
		depth[47] = 70;
		const temp = depth.map((_, k) => (k < 24 ? -5 : k < 48 ? -2 + (k % 3) : 1));
		const days = daysFromHours(
			{
				start: '2026-12-01T00:00-08:00',
				depth_cm: depth,
				swe_mm: flat(58, null),
				prec_mm: flat(58, null),
				temp_c: temp
			},
			dates,
			[]
		);
		expect(days.map((d) => d.snow)).toEqual([0, 6, 4]);
		expect(days.map((d) => d.depth)).toEqual([40, 46, 50]);
		expect(days[1].lo).toBe(-2);
		expect(days[1].hi).toBe(0);
	});
	it('rounds a scale to whole steps', async () => {
		const { niceScale } = await import('./stations');
		expect(niceScale(31, 47)).toEqual({ lo: 30, hi: 50, ticks: [30, 40, 50] });
		expect(niceScale(-7.2, 3.1).ticks).toEqual([-10, 0, 10]);
		expect(niceScale(11, 16).ticks).toEqual([10, 15, 20]);
	});
});
