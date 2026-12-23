// Zones, treeline bands and the concern index's table of cases.
import { describe, expect, it } from 'vitest';
import type { AvalancheView, AvyDay, MapWindOut, ZoneFeature, ZonesOut } from '../types.gen';
import {
	concernProblem,
	contains,
	problemRule,
	ratingsOn,
	treelineAt,
	zoneAt,
	zoneLevel,
	zoneDate,
	zoneJob,
	zoneJobs,
	zonesGeojson,
	zonesIn,
	zoneWhy
} from './avalanche';
import {
	bandOf,
	bandRanges,
	concernAt,
	concernClass,
	likelihoods,
	lookup,
	paintAvalanche,
	problemKind,
	problemWeight,
	Scorer,
	sizeRange,
	slopeFactor,
	type ConcernProblem,
	type ConcernInputs,
	type ConcernParams
} from './terrain/concern';

function view(
	over: Partial<AvalancheView> = {},
	days: AvyDay[] = [{ date: '2026-12-10', alpine: 3, treeline: 2, below: 1 }]
): AvalancheView {
	return {
		location_id: 'nac:1',
		status: 'current',
		today_max: 3,
		doc: {
			provider: 'nac',
			center: 'Northwest Avalanche Center',
			center_id: 'NWAC',
			zone: 'Mt Hood',
			link: null,
			issued_at: null,
			expires_at: null,
			days,
			problems: [
				{ name: 'Wind Slab', aspects: ['N', 'NE', 'E'], elevations: ['alpine', 'treeline'] },
				{ name: 'Wet Loose', aspects: [], elevations: [] }
			]
		},
		...over
	};
}

function square(id: string, w: number, s: number, e: number, n: number, v = view()): ZoneFeature {
	return {
		id,
		geometry: {
			type: 'MultiPolygon',
			coordinates: [
				[
					[
						[w, s],
						[e, s],
						[e, n],
						[w, n],
						[w, s]
					],
					// a hole in the middle
					[
						[w + 0.4, s + 0.4],
						[e - 0.4, s + 0.4],
						[e - 0.4, n - 0.4],
						[w + 0.4, s + 0.4]
					]
				]
			]
		},
		properties: { id, tz: 'America/Los_Angeles', today: '2026-12-10', view: v }
	};
}

describe('zones', () => {
	it('finds the zone under a spot, honouring holes', () => {
		const a = square('nac:1', -122, 45, -121, 46);
		expect(contains(a.geometry, 45.1, -121.9)).toBe(true);
		expect(contains(a.geometry, 45.5, -121.45)).toBe(false); // in the hole
		expect(zoneAt([a], 47, -121.5)).toBeNull();
		expect(zoneAt([a], 45.1, -121.9)?.id).toBe('nac:1');
	});

	it('prefers a rated zone where two overlap', () => {
		const old = square('nac:2', -122, 45, -121, 46, view({ status: 'expired' }));
		const rated = square('nac:1', -122, 45, -121, 46);
		expect(zoneAt([old, rated], 45.1, -121.9)?.id).toBe('nac:1');
		expect(zoneAt([old], 45.1, -121.9)?.id).toBe('nac:2');
	});

	it("reads today's ratings only from a current forecast", () => {
		expect(ratingsOn(view(), '2026-12-10')).toEqual({ alpine: 3, treeline: 2, below: 1 });
		expect(ratingsOn(view(), '2026-12-11')).toBeNull();
		expect(ratingsOn(view({ status: 'expired' }), '2026-12-10')).toBeNull();
		const unrated = view({}, [{ date: '2026-12-10', alpine: null, treeline: null, below: null }]);
		expect(ratingsOn(unrated, '2026-12-10')).toBeNull();
		expect(zoneLevel(square('a', 0, 0, 1, 1))).toBe(3);
		expect(zoneLevel(square('a', 0, 0, 1, 1, view({ status: 'no_rating' })))).toBe(0);
		expect(zonesGeojson([square('a', 0, 0, 1, 1)]).features[0].properties).toEqual({
			id: 'a',
			level: 3,
			status: 'current'
		});
	});
});

describe('treeline', () => {
	const data: Pick<ZonesOut, 'treeline' | 'treeline_spots' | 'spot_km'> = {
		treeline: [
			{ name: 'Mt Hood', center: 'NWAC', zone: 'Mt Hood', band: [1500, 2000] },
			{ name: 'NWAC', center: 'NWAC', band: [1200, 1550] },
			{ name: 'Coast', center: 'avcan', box: [49, -125, 51, -121], band: [1500, 1900] },
			{ name: 'Default', band: [1600, 2100] }
		],
		treeline_spots: [
			{ location_id: 'x', name: 'Whistler', lat: 50.06, lon: -122.95, band: [1550, 1850] }
		],
		spot_km: 40
	};

	it('takes the first rule that matches', () => {
		const hood = square('nac:1', -122, 45, -121, 46);
		expect(treelineAt(data, hood, 45.3, -121.7)).toEqual({
			band: [1500, 2000],
			name: 'Mt Hood',
			own: false
		});
		const other = square(
			'nac:2',
			-122,
			45,
			-121,
			46,
			view({ doc: { ...view().doc!, zone: 'Olympics' } })
		);
		expect(treelineAt(data, other, 45.3, -121.7).name).toBe('NWAC');
		const ca = square(
			'avcan:1',
			-125,
			49,
			-121,
			51,
			view({ doc: { ...view().doc!, center_id: 'avcan' } })
		);
		expect(treelineAt(data, ca, 49.5, -123.5).name).toBe('Coast');
		expect(treelineAt(data, ca, 52, -118).name).toBe('Default'); // outside the box
		expect(treelineAt(data, null, 40, -110).band).toEqual([1600, 2100]);
	});

	it("uses the owner's numbers near a location", () => {
		const ca = square(
			'avcan:1',
			-125,
			49,
			-121,
			51,
			view({ doc: { ...view().doc!, center_id: 'avcan' } })
		);
		expect(treelineAt(data, ca, 50.1, -122.9)).toEqual({
			band: [1550, 1850],
			name: 'Whistler',
			own: true
		});
	});

	it('turns bands into elevation ranges', () => {
		const tl: [number, number] = [1500, 2000];
		expect(bandOf(1499, tl)).toBe('below');
		expect(bandOf(1500, tl)).toBe('treeline');
		expect(bandOf(2000, tl)).toBe('alpine');
		expect(bandRanges(['alpine', 'treeline'], tl)).toEqual([[1500, 9000]]);
		expect(bandRanges(['alpine', 'below'], tl)).toEqual([
			[-500, 1500],
			[2000, 9000]
		]);
		const [wind, wet] = view().doc!.problems!;
		expect(problemRule(wind, tl)).toEqual({ aspects: ['N', 'NE', 'E'], ranges: [[1500, 9000]] });
		// No aspects or bands listed: everywhere.
		expect(problemRule(wet, tl)).toEqual({
			aspects: ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'],
			ranges: []
		});
		expect(
			concernProblem({ name: 'x', aspects: ['NE', 'bogus', 'N'], elevations: ['alpine', 'mid'] })
		).toEqual({
			name: 'x',
			aspects: ['N', 'NE'],
			bands: ['alpine'],
			likelihood: null,
			sizes: null
		});
	});
});

const params: ConcernParams = {
	slope: [
		[25, 0.3],
		[30, 0.75],
		[35, 1],
		[42, 1],
		[48, 0.7]
	],
	likelihood: {
		unlikely: 0.7,
		possible: 0.85,
		likely: 1,
		'very likely': 1.1,
		'almost certain': 1.2
	},
	size: [
		[1, 0.85],
		[2, 1],
		[3, 1.1]
	],
	matchOther: 0.6,
	matchNone: 0.8,
	windLoaded: 0.5,
	windScoured: -0.25,
	windEffect: 0.2,
	sun: 0.5,
	sunHours: 3,
	classes: [1.5, 2.5, 3.5],
	runout: { minClass: 1, slope: [30, 55], minArea: 1000, angle: [[1, 38]], maxHead: 270 }
};

describe('start zones', () => {
	const problem = (p: Partial<ConcernProblem>): ConcernProblem => ({
		name: 'Persistent Slab',
		aspects: [],
		bands: [],
		likelihood: 'likely',
		sizes: [1, 2],
		...p
	});
	const slab = problem({
		name: 'Wind Slab',
		aspects: ['N', 'NE', 'E'],
		bands: ['alpine', 'treeline']
	});
	const inputs: ConcernInputs = {
		danger: { alpine: 3, treeline: 2, below: 1 },
		treeline: [1500, 2000],
		problems: [slab],
		only: false,
		wind: true,
		deepSnow: false,
		warmDay: false
	};
	const spot = { elev: 2200, slope: 38, aspect: 10, wind: null, sunHours: null };
	const south = { aspect: 180, sunHours: 5 };

	it('reads tables along straight lines', () => {
		expect([0, 1, 1.5, 3, 5].map((s) => lookup(params.size, s))).toEqual([
			0.85, 0.85, 0.925, 1.1, 1.1
		]);
		expect([10, 24.9, 25, 30, 38, 48, 70].map((d) => slopeFactor(d, params.slope))).toEqual([
			0, 0, 0.3, 0.75, 1, 0.7, 0.7
		]);
		expect(slopeFactor(32.5, params.slope)).toBeCloseTo(0.875);
	});

	it("reads both providers' likelihoods and sizes", () => {
		expect(likelihoods('likely–very likely')).toEqual(['likely', 'very likely']);
		expect(likelihoods('Almost Certain')).toEqual(['almost certain']);
		expect(likelihoods('unlikely to possible')).toEqual(['unlikely', 'possible']);
		expect(likelihoods("anyone's guess")).toEqual([]);
		expect(sizeRange('1–2.5')).toEqual([1, 2.5]);
		expect(sizeRange('1.0–2.0')).toEqual([1, 2]);
		expect(sizeRange('3')).toEqual([3, 3]);
		expect(sizeRange(null)).toBeNull();
		expect(problemWeight(problem({ likelihood: 'likely–very likely' }), params)).toBeCloseTo(1.05);
		expect(problemWeight(problem({ sizes: [2, 3] }), params)).toBeCloseTo(1.1);
		expect(problemWeight(problem({ likelihood: null, sizes: null }), params)).toBe(1);
	});

	// Each case: what changes from `spot` and `inputs`, then the score and class.
	const cases: [string, object, Partial<ConcernInputs>, number, number][] = [
		['listed problem, alpine, 38°', {}, {}, 3, 2],
		['same slope facing south: not listed', { aspect: 180 }, {}, 1.8, 1],
		['below treeline: the below rating, not listed', { elev: 1200 }, {}, 0.6, 0],
		['treeline band', { elev: 1700 }, {}, 2, 1],
		['gentle ground is not drawn', { slope: 20 }, {}, 0, -1],
		['30° counts less than 38°', { slope: 30 }, {}, 2.25, 1],
		['wind-loaded adds in a wind slab problem', { wind: 0.4 }, {}, 3.5, 3],
		['scoured takes away', { wind: -0.4 }, {}, 2.75, 2],
		['slight wind effect does nothing', { wind: 0.1 }, {}, 3, 2],
		['loading needs a reason', { wind: 0.4 }, { problems: [problem({})] }, 3, 2],
		['deep new snow is one', { wind: 0.4 }, { problems: [problem({})], deepSnow: true }, 3.5, 3],
		['scouring needs no reason', { wind: -0.4 }, { problems: [problem({})] }, 2.75, 2],
		['no wind known: no wind factor', { wind: 0.4 }, { wind: false }, 3, 2],
		['sun in a wet problem', south, { problems: [problem({ name: 'Wet Loose' })] }, 3.5, 3],
		['sun in another problem does nothing', south, { problems: [problem({})] }, 3, 2],
		['unless it warms', south, { problems: [problem({})], warmDay: true }, 3.5, 3],
		['sun needs enough hours', { aspect: 180, sunHours: 2 }, { warmDay: true }, 1.8, 1],
		['sun only on E–W aspects', { sunHours: 5 }, { warmDay: true }, 3, 2],
		['no problems listed', {}, { problems: [] }, 2.4, 1],
		['no rating for the band', {}, { danger: { alpine: null, treeline: 2, below: 1 } }, 0, -1],
		['High danger, listed', {}, { danger: { alpine: 4, treeline: 4, below: 3 } }, 4, 3],
		['one problem picked: nothing elsewhere', { aspect: 180 }, { only: true }, 0, -1]
	];

	it.each(cases)('%s', (_name, s, inp, score, cls) => {
		const f = concernAt({ ...spot, ...s }, { ...inputs, ...inp }, params);
		expect(f.score).toBeCloseTo(score, 6);
		expect(f.cls).toBe(cls);
	});

	it('takes the problem that scores highest', () => {
		const small = problem({ name: 'Dry Loose', likelihood: 'possible', sizes: [1, 1] });
		const big = problem({ name: 'Deep Persistent Slab', sizes: [2, 3] });
		const f = concernAt(spot, { ...inputs, problems: [small, big] }, params);
		expect(f.problem?.name).toBe('Deep Persistent Slab');
		expect(f.match).toBeCloseTo(1.1);
		// Loaded, the wind slab beats it.
		const g = concernAt({ ...spot, wind: 0.5 }, { ...inputs, problems: [big, slab] }, params);
		expect(g).toMatchObject({ problem: { name: 'Wind Slab' }, wind: 0.5, band: 'alpine', base: 3 });
	});

	it('says which problems a slide could start in', () => {
		const loose = problem({ name: 'Dry Loose', likelihood: 'unlikely', sizes: [1, 1] });
		const k = new Scorer({ ...inputs, problems: [loose, slab] }, params);
		k.at(2200, 38, 0, null, null);
		expect(k.starts).toBe(0b11);
		k.at(1700, 32, 0, null, null); // loose: 2 × 0.85 × 0.595 is under "elevated"
		expect(k.starts).toBe(0b10);
		k.at(2200, 28, 0, null, null); // too gentle to start
		expect(k.starts).toBe(0);
		k.at(2200, 38, 4, null, null); // south: only the loose snow is listed
		expect(k.starts).toBe(0b01);
		// Terrain in no listed problem starts nothing, unless none is listed.
		const only = new Scorer(inputs, params);
		expect(only.at(2200, 38, 4, null, null)).toBe(1);
		expect(only.starts).toBe(0);
		const none = new Scorer({ ...inputs, problems: [] }, params);
		none.at(2200, 38, 4, null, null);
		expect(none.starts).toBe(1);
		expect(none.sizes(0)).toEqual([1, 2]);
	});

	it('classes and paints, start zones over runouts', () => {
		expect([0, 1, 1.5, 2.49, 2.5, 3.5, 6].map((s) => concernClass(s, params.classes))).toEqual([
			-1, 0, 1, 1, 2, 3, 3
		]);
		// Bands wide enough to have a middle: bare, lower, very high, outer and inner runout,
		// lower ground in a runout, very high in one.
		const W = 9;
		const bands: [number, number][] = [
			[0, 0],
			[1, 0],
			[4, 0],
			[0, 1],
			[0, 2],
			[1, 1],
			[4, 2]
		];
		const all = (k: 0 | 1) => bands.flatMap((b) => Array<number>(W * 9).fill(b[k]));
		const px = paintAvalanche(
			Float32Array.from(all(0)),
			[1.5, 2.5, 3.5],
			W,
			9 * bands.length,
			Uint8Array.from(all(1))
		);
		const at = (i: number) => {
			const j = ((i * 9 + 4) * W + 4) * 4;
			return Array.from(px.slice(j, j + 4));
		};
		expect(at(0)).toEqual([0, 0, 0, 0]);
		// The lowest class isn't drawn: what's coloured is what to look out for.
		expect(at(1)).toEqual([0, 0, 0, 0]);
		expect(at(2)).toEqual([0x7d, 0x0a, 0x45, 255]);
		expect(at(4)[3]).toBeGreaterThan(at(3)[3]);
		expect(at(5)).toEqual(at(3));
		expect(at(6)).toEqual(at(2));
		// Runouts off: the start zones alone.
		const bare = paintAvalanche(Float32Array.from([0, 4]), [1.5, 2.5, 3.5], 2, 1);
		expect([bare[3], bare[7]]).toEqual([0, 255]);
	});

	it('reads problem names from both providers', () => {
		expect(
			[
				'Wind Slab',
				'Storm Slab',
				'Wet Loose',
				'Wet Slabs',
				'Glide Avalanches',
				'Persistent Slab',
				'Cornices'
			].map(problemKind)
		).toEqual(['wind', 'storm', 'wet', 'wet', 'wet', 'other', 'other']);
	});
});

describe('the zones in view, on a day', () => {
	const days: AvyDay[] = [
		{ date: '2026-12-10', alpine: 3, treeline: 2, below: 1 },
		{ date: '2026-12-11', alpine: 4, treeline: 3, below: 2 }
	];
	const west = square('a', -122, 45, -121.3, 46, view({}, days));
	const east = square('b', -121.3, 45, -120, 46);
	const tl = { band: [1500, 2000] as [number, number], name: 'x', own: false };
	const rose = (window: string, sector: number) => ({
		window,
		sectors: Array.from({ length: 8 }, (_, i) => (i === sector ? 1 : 0)),
		snow_cm: 30,
		mean_kmh: 40,
		wind_from: 'SW',
		loading: ['NE'],
		label: ''
	});
	const wind = {
		min_snow_cm: 2,
		min_wind_kmh: 15,
		locations: [
			{
				id: 'x',
				name: 'X',
				lat: 45.1,
				lon: -121.9,
				generated_at: '',
				roses: [rose('past48', 5), rose('next24', 6)],
				flags: [{ type: 'rapid_warming', date: '2026-12-11' }]
			}
		]
	} as unknown as MapWindOut;

	it('puts the zone in the middle first, then by area', () => {
		const ids = (w: number, e: number) =>
			zonesIn([west, east], [w, 45.02, e, 45.2]).map((z) => z.zone.id);
		expect(ids(-121.9, -121)).toEqual(['a', 'b']);
		expect(ids(-121.5, -120.5)).toEqual(['b', 'a']);
		expect(ids(-120.9, -120.5)).toEqual(['b']);
		expect(ids(-100, -99)).toEqual([]);
		// The middle is in the smaller part here: it still comes first.
		expect(ids(-121.62, -121)).toEqual(['a', 'b']);
		const spot = zonesIn([west, east], [-121.9, 45.02, -121, 45.2])[1];
		expect(contains(spot.zone.geometry, spot.lat, spot.lon)).toBe(true);
	});

	it("tomorrow takes tomorrow's rating, flags and wind", () => {
		expect(zoneDate(west, 'tomorrow')).toBe('2026-12-11');
		expect([zoneLevel(west), zoneLevel(west, 'tomorrow')]).toEqual([3, 4]);
		const data = { features: [west, east], treeline: [], treeline_spots: [], spot_km: 40 };
		const jobs = (day: 'today' | 'tomorrow') =>
			zoneJobs(data as unknown as ZonesOut, wind, [-121.95, 45.02, -121, 45.2], {
				windSnowCm: 20,
				day
			}).map((j) => j.job);
		const [a, b] = jobs('today');
		expect([a.id, b.id]).toEqual(['a', 'b']);
		expect(a.inputs).toMatchObject({
			danger: { alpine: 3 },
			wind: true,
			deepSnow: true,
			warmDay: false
		});
		expect(a.windSectors?.[5]).toBe(1);
		// A wet problem is listed, so the sun counts.
		expect(a.sunDate).toEqual([2026, 12, 10]);
		// Only the first zone is rated tomorrow.
		const next = jobs('tomorrow');
		expect(next).toHaveLength(1);
		expect(next[0]).toMatchObject({
			inputs: { danger: { alpine: 4 }, warmDay: true },
			sunDate: [2026, 12, 11]
		});
		expect(next[0].windSectors?.[6]).toBe(1);
	});

	it('keeps to the problem picked', () => {
		const job = zoneJob(west, tl, null, 20, 'today', 'Wind Slab')!;
		expect(job.inputs.problems.map((p) => p.name)).toEqual(['Wind Slab']);
		expect(job.inputs.only).toBe(true);
		expect(job).toMatchObject({ windSectors: null, windScale: 0, sunDate: null });
		expect(zoneJob(west, tl, null, 20, 'today', 'Cornices')).toBeNull();
	});

	it('says why there is nothing, in a word or two', () => {
		expect(zoneWhy(null, 'today')).toBe('No zone');
		expect(zoneWhy(square('e', 0, 0, 1, 1, view({ status: 'expired' })), 'today')).toBe('Expired');
		expect(zoneWhy(east, 'tomorrow')).toBe('No rating');
		expect(zoneWhy(west, 'tomorrow')).toBeNull();
	});
});
