// The Observed tab's answers: what the station's last month adds up to, the storm in a
// few words and day by day, and how the forecast did over it.
import { describe, expect, it } from 'vitest';
import type { Snotel, SnotelDay, VerificationOut } from '../types.gen';
import {
	dayKind,
	forecastByDate,
	lastSnow,
	obsDays,
	roughWater,
	stationRead,
	stormCheck,
	stormOf,
	stormSteps,
	type ObsDay
} from './read';

const day = (i: number, over: Partial<SnotelDay> = {}): SnotelDay => {
	const d = new Date(Date.UTC(2026, 10, 1 + i)).toISOString().slice(0, 10);
	return { date: d, depth_cm: 50, swe_mm: 150, temp_c: -3, precip_mm: 0, ...over };
};

/** A station whose daily depths are `depths` (oldest first) and that reads `now` today. */
const station = (
	depths: (number | null)[],
	over: Partial<Snotel> = {},
	temps?: [number, number][]
): Snotel => ({
	triplet: '1:WA:SNTL',
	name: 'Test',
	elev_m: 1600,
	obs_time: null,
	depth_cm: depths.at(-1) ?? null,
	swe_mm: 150,
	change24_cm: null,
	change72_cm: null,
	daily: depths.map((d, i) =>
		day(i, {
			depth_cm: d,
			tmin_c: temps?.[i]?.[0] ?? null,
			tmax_c: temps?.[i]?.[1] ?? null
		})
	),
	...over
});

describe('new snow each day', () => {
	it('is the next morning’s depth gain, never a loss, with today running to the latest reading', () => {
		const days = obsDays(
			[day(0, { depth_cm: 10 }), day(1, { depth_cm: 25 }), day(2, { depth_cm: 20 })],
			{
				depth_cm: 26,
				swe_mm: null
			}
		);
		expect(days.map((d) => d.new_cm)).toEqual([15, 0, 6]);
	});

	it('counts snow water × 10 where there is no depth sensor', () => {
		const days = obsDays(
			[day(0, { depth_cm: null, swe_mm: 100 }), day(1, { depth_cm: null, swe_mm: 112 })],
			{ depth_cm: null, swe_mm: 112 }
		);
		expect(days.map((d) => d.new_cm)).toEqual([12, 0]);
	});
});

describe('the station in a sentence', () => {
	it('leads with the last three days when it snowed', () => {
		const r = stationRead(
			station([50, 50, 50, 50, 50, 50, 50, 50, 60, 70], { change24_cm: 4, change72_cm: 20 }),
			'metric'
		);
		expect(r.headline).toBe('20 cm of new snow in the last 3 days');
		expect(r.new24).toBe(4);
		expect(r.new72).toBe(20);
		expect(r.new7).toBe(20);
		expect(r.notes[0]).toBe('20 cm deeper than a week ago');
	});

	it('names the day of the week’s last snowfall', () => {
		// Nov 1–10 2026; 8 cm fell on Nov 5 (a Thursday), then it settled.
		const r = stationRead(station([40, 40, 40, 40, 40, 48, 47, 46, 45, 45]), 'metric');
		expect(r.headline).toBe('8 cm of new snow this week, most recently on Thu');
	});

	it('counts the days since the last snow, or says the ground is bare', () => {
		const dry = stationRead(station([60, 70, 70, 69, 68, 67, 66, 65, 64, 63, 62, 61]), 'imperial');
		expect(dry.headline).toBe('No new snow in 11 days');
		expect(dry.notes[0]).toBe('2.4 in shallower than a week ago');
		const bare = stationRead(station([0, 0, 0, 0, 0, 0, 0, 0]), 'metric');
		expect(bare.headline).toBe('No snow on the ground at the station');
		const month = stationRead(station(Array(30).fill(80)), 'metric');
		expect(month.headline).toBe('No new snow in over a month');
	});

	it('never counts settling as new snow', () => {
		const r = stationRead(
			station([50, 50, 50, 50, 50, 50, 50, 50, 50, 50], { change24_cm: -3, change72_cm: -6 }),
			'metric'
		);
		expect(r.new24).toBe(0);
		expect(r.new72).toBe(0);
	});

	it('says how many of the last seven days thawed', () => {
		const temps: [number, number][] = Array.from({ length: 10 }, (_, i) => [-8, i >= 7 ? 2 : -1]);
		const r = stationRead(station(Array(10).fill(50), {}, temps), 'metric');
		expect(r.thawDays).toBe(3);
		expect(r.notes).toContain('Above freezing on 3 of the last 7 days');
		const cold = stationRead(station(Array(10).fill(50), {}, Array(10).fill([-10, -2])), 'metric');
		expect(cold.notes).toContain('Below freezing all week');
		expect(stationRead(station(Array(10).fill(50)), 'metric').thawDays).toBeNull();
	});
});

describe('what fell each day', () => {
	it('tells snow, rain and both apart from the new snow, the water and the high', () => {
		expect(dayKind(10, 12, -2)).toBe('snow');
		expect(dayKind(5, 20, 3)).toBe('mix');
		expect(dayKind(0, 15, 4)).toBe('rain');
		// Water with no depth gain on a cold day is snow that settled.
		expect(dayKind(0, 8, -1)).toBe('snow');
		expect(dayKind(0, 0.4, 5)).toBe('dry');
		expect(dayKind(0, 8, null)).toBeNull();
		expect(dayKind(null, null, null)).toBeNull();
	});
	it('counts the larger of the gauge’s catch and the snow-water gain, never a gauge reset', () => {
		const days = obsDays([
			day(0, { swe_mm: 100, precip_mm: 200 }),
			day(1, { swe_mm: 110, precip_mm: 215 }),
			day(2, { swe_mm: 112, precip_mm: 100 }),
			day(3, { swe_mm: 112, precip_mm: 100 })
		]);
		// The last day runs to the latest reading; with none, its water is unknown.
		expect(days.map((d) => d.water_mm)).toEqual([15, 2, 0, null]);
	});
});

/** Days for the storm tests: [new cm, water mm, high °C] each, the last one today. */
const obs = (rows: [number | null, number | null, number | null][]): ObsDay[] =>
	rows.map(([n, w, t], i) => ({
		date: `2026-11-${String(22 + i).padStart(2, '0')}`,
		new_cm: n,
		water_mm: w,
		kind: dayKind(n, w, t),
		depth_cm: 50,
		swe_mm: 100,
		tmin_c: t === null ? null : t - 5,
		tmax_c: t
	}));
// Sun 22 … Sat 28: dry, then a storm that started wet and turned colder, then dry.
const wet = obs([
	[0, 0, -2],
	[5, 8, 0],
	[2, 15, 3],
	[8, 40, 3],
	[8, 5, 0],
	[0, 0, -1],
	[0, 0, null]
]);
const TODAY = '2026-11-28';

describe('the storm', () => {
	it('joins the days around the last big one and sums them up in a few words', () => {
		const s = stormOf(wet, TODAY)!;
		expect(s.days.map((d) => d.date)).toEqual([
			'2026-11-23',
			'2026-11-24',
			'2026-11-25',
			'2026-11-26'
		]);
		expect(s.new_cm).toBe(23);
		expect(s.water_mm).toBe(68);
		expect(s.since).toBe('since Monday');
		expect(s.title).toBe('Wet storm, then colder');
	});
	it('words a cold storm, one that ended as rain, and no storm at all', () => {
		const cold = obs([
			[0, 0, -8],
			[10, 8, -6],
			[12, 9, -5],
			[0, 0, -9]
		]);
		expect(stormOf(cold, '2026-11-25')!.title).toBe('Cold, light snow');
		const rain = obs([
			[6, 8, 0],
			[0, 20, 4]
		]);
		expect(stormOf(rain, '2026-11-23')!.title).toBe('Ended as rain');
		expect(stormOf(rain, '2026-11-23')!.since).toBe('since yesterday');
		expect(
			stormOf(
				obs([
					[0, 0, 1],
					[0.5, 0.5, 2]
				]),
				'2026-11-23'
			)
		).toBeNull();
	});
	it('says when it last snowed and what the weather did since', () => {
		expect(lastSnow(wet, TODAY)).toEqual({ day: 'Thu', since: 'cold' });
		const thaw = obs([
			[10, 10, -2],
			[0, 0, 4]
		]);
		expect(lastSnow(thaw, '2026-11-23')).toEqual({ day: 'Sun', since: 'thawed' });
		expect(lastSnow(obs([[3, 3, -1]]), '2026-11-22')).toEqual({ day: 'Today', since: 'today' });
	});
	it('steps through it day by day in short titles and numbers, then what came after', () => {
		const steps = stormSteps(wet, stormOf(wet, TODAY), TODAY, 'imperial');
		expect(steps.map((s) => [s.when, s.title])).toEqual([
			['Mon', 'Snow'],
			['Tue', 'Rain and snow'],
			['Wed', 'Storm peak'],
			['Thu', 'Snow'],
			['Since', 'Dry and cold']
		]);
		expect(steps[2].chips).toEqual(['3 in', '1.6 in water', 'High 37°']);
		expect(steps.at(-1)!.chips).toEqual(['No new snow']);
		expect(stormSteps(wet, null, TODAY, 'imperial')).toEqual([]);
	});
	it('rounds water for a big number', () => {
		expect(roughWater(76.2, 'imperial')).toBe('3.0 in');
		expect(roughWater(7.6, 'imperial')).toBe('0.3 in');
		expect(roughWater(1.3, 'imperial')).toBe('0.05 in');
		expect(roughWater(12.4, 'metric')).toBe('12 mm');
		expect(roughWater(0.4, 'metric')).toBe('0.4 mm');
	});
});

const scores = (over: Partial<VerificationOut> = {}): VerificationOut => ({
	location_id: 'x',
	station: '1:WA:SNTL',
	station_name: 'Test',
	station_elev_m: 1600,
	band_elev_m: 1800,
	since: '2026-11-23',
	n_days: 3,
	ready: false,
	needs_days: 4,
	headline: 'cons_slr',
	rows: [],
	water_rows: [],
	pairs: [
		{
			date: '2026-11-23',
			observed_cm: 5,
			from_swe: false,
			cons_cm: 0,
			cons_slr_cm: 0,
			cons_settled_cm: 4,
			observed_water_mm: 8,
			cons_water_mm: 6,
			models_water_mm: { ecmwf_ifs025: 7, gfs_seamless: 4, gem_seamless: 6 }
		},
		{
			date: '2026-11-24',
			observed_cm: 2,
			from_swe: false,
			skip: 'warm',
			cons_cm: 0,
			cons_slr_cm: 0,
			cons_settled_cm: 6,
			observed_water_mm: 15,
			cons_water_mm: 8,
			models_water_mm: { ecmwf_ifs025: 12, gfs_seamless: 7, gem_seamless: null }
		},
		{
			date: '2026-11-25',
			observed_cm: 8,
			from_swe: false,
			cons_cm: 0,
			cons_slr_cm: 0,
			cons_settled_cm: 12,
			observed_water_mm: 40,
			cons_water_mm: 22,
			models_water_mm: { ecmwf_ifs025: 30, gfs_seamless: 18, gem_seamless: 25 }
		}
	],
	...over
});

describe('how the forecast did', () => {
	it('sums what fell and what was forecast over the storm, and ranks the models', () => {
		const c = stormCheck(scores(), ['2026-11-23', '2026-11-24', '2026-11-25'])!;
		// The warm day is left out of the snow (the depth can't measure it), not the water.
		expect(c.snow).toEqual({ forecast: 16, observed: 13 });
		expect(c.water).toEqual({ forecast: 36, observed: 63 });
		expect(c.verdict).toBe('wetter');
		expect(c.title).toBe('Wetter than forecast');
		// GEM missed a day, so it isn't ranked; ECMWF was closest.
		expect(c.models).toEqual([
			{ model: 'ecmwf_ifs025', mm: 49 },
			{ model: 'gfs_seamless', mm: 29 }
		]);
		expect(c.days).toBe(3);
	});
	it('reads snow alone when the water was about right', () => {
		const data = scores();
		data.pairs = data.pairs.map((p) => ({
			...p,
			cons_water_mm: p.observed_water_mm,
			cons_settled_cm: (p.observed_cm ?? 0) * 2
		}));
		expect(stormCheck(data, ['2026-11-23', '2026-11-25'])!.title).toBe('Less snow than forecast');
		data.pairs = data.pairs.map((p) => ({ ...p, cons_settled_cm: p.observed_cm }));
		expect(stormCheck(data, ['2026-11-23', '2026-11-25'])!.title).toBe('About as forecast');
	});
	it('has nothing to say about days that weren’t checked', () => {
		expect(stormCheck(scores(), ['2026-11-26'])).toBeNull();
	});
	it('maps each checked day to its forecast', () => {
		expect([...forecastByDate(scores()).entries()]).toEqual([
			['2026-11-23', 4],
			['2026-11-24', 6],
			['2026-11-25', 12]
		]);
		expect(forecastByDate(null).size).toBe(0);
	});
});
