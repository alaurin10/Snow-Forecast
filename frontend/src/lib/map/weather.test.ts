// The map's weather layers: from the server's index to what the controls show.
import { describe, expect, it } from 'vitest';
import { toTimeline, type Frame, type PrecipIndex } from '../radar';
import type { PressureUnit } from '../units';
import type { PointOut, RoseOut } from '../types.gen';
import { isobarFeatures, labelValue } from './layers/isobars';
import { snowLineColors } from './layers/snowline';
import {
	asFrame,
	depthTick,
	layerLabel,
	mapPressureDigits,
	layerName,
	layerSource,
	levelTick,
	pictureBox,
	pressureAt,
	pressureCell,
	pressureColor,
	pressureMapUnit,
	pressureTick,
	PRESSURE,
	PRESSURE_COLOURS,
	aloftHeight,
	JET,
	WIND,
	weatherView,
	WEATHER_CHOICES,
	windFrames,
	windLevel,
	WIND_LEVELS,
	windTick
} from './weather';
import { goneAt, readsAt, weatherOpacity } from './style';
import { pointSource, windSource } from './windsource';

const H = 3600;
const T = 1_800_000_000;

const index: PrecipIndex = {
	generated: '2026-11-12T00:00:00Z',
	bounds: [
		[31, -134],
		[57, -102]
	],
	width: 1700,
	height: 1970,
	frames: [
		{ t: T - 600, past: true, file: 'r1.png', south: '', kind: 'radar', span_h: 0 },
		{ t: T + H, past: false, file: 'f1.png', south: 'hrrr', kind: 'forecast', span_h: 1 }
	],
	totals: [
		{ hours: 24, window: 24, start: T, end: T + 24 * H, file: 't24.png' },
		{ hours: 72, window: 72, start: T, end: T + 72 * H, file: 't72.png' }
	],
	layers: {
		snowlevel: {
			frames: [
				{ t: T + 6 * H, file: 'sl2.png', kind: 'forecast', src: { north: 'hrdps', south: 'nbm' } },
				{ t: T + 3 * H, file: 'sl1.png', kind: 'forecast', src: { north: 'hrdps', south: 'nbm' } }
			]
		},
		gust: { frames: [{ t: T + 3 * H, file: 'g1.png', kind: 'forecast', src: {} }] },
		ridge: { frames: [{ t: T + 3 * H, file: 'w1.png', kind: 'forecast', src: { north: 'rdps' } }] },
		clouds: {
			frames: [
				{ t: T - 1800, file: 'c2.webp', kind: 'observed', src: { north: 'goes' } },
				{ t: T - 3600, file: 'c1.webp', kind: 'observed', src: { north: 'goes' } },
				{ t: T + 3 * H, file: 'k3.png', kind: 'forecast', src: { north: 'hrdps', south: 'nbm' } }
			]
		},
		depth: {
			frames: [
				{
					t: T - 6 * H,
					file: 'd1.png',
					kind: 'observed',
					src: { north: 'caldas', south: 'snodas' },
					runs: { snodas: T - 20 * H, caldas: T - 6 * H }
				}
			]
		},
		snowfall: {
			frames: [
				{ t: T - 2 * H, file: 'o72.png', kind: 'observed', hours: 72, src: { south: 'nohrsc' } },
				{ t: T - 2 * H, file: 'o24.png', kind: 'observed', hours: 24, src: { south: 'nohrsc' } }
			]
		},
		pressure: {
			frames: [
				{
					t: T + 3 * H,
					file: 'p1.png',
					kind: 'forecast',
					src: { north: 'gfs', south: 'gfs' },
					lines: 'p1l.json',
					bounds: [
						[15, -170],
						[72, -50]
					],
					size: [600, 452]
				},
				{
					t: T + 400 * H,
					file: 'p2.png',
					kind: 'forecast',
					src: { north: 'gefs', south: 'gefs' },
					lines: 'p2l.json',
					bounds: [
						[15, -170],
						[72, -50]
					],
					size: [600, 452]
				}
			]
		},
		broken: { frames: [{ file: 'no-time.png' }] }
	}
};

describe('weather layers', () => {
	const tl = toTimeline(index);

	it('reads the other layers from the index, in order', () => {
		expect(tl.layers.snowlevel.map((f) => f.file)).toEqual(['sl1.png', 'sl2.png']);
		expect(tl.layers.snowfall.map((f) => f.hours)).toEqual([24, 72]);
		expect(tl.layers.broken).toEqual([]);
		expect(tl.layers.depth[0].runs.snodas).toBe(T - 20 * H);
		// An index from before the layers existed.
		expect(toTimeline({ ...index, layers: undefined }).layers).toEqual({});
	});

	it('shows the radar timeline as before', () => {
		const v = weatherView(tl, 'radar', 'gust');
		expect(v.mode).toBe('loop');
		expect(v.frames.map((f) => f.file)).toEqual(['r1.png', 'f1.png']);
		expect(v.now).toBe(0);
	});

	it('loops through snow level, wind and clouds', () => {
		const sl = weatherView(tl, 'snowlevel', 'gust');
		expect(sl.mode).toBe('loop');
		expect(sl.now).toBe(-1); // all forecast: no "now" on the slider
		expect(sl.frames[0]).toMatchObject({ kind: 'forecast', span_h: 0, past: false });
		expect(weatherView(tl, 'wind', 'gust').frames[0].file).toBe('g1.png');
		expect(weatherView(tl, 'wind', 'ridge').frames[0].file).toBe('w1.png');
		const cl = weatherView(tl, 'clouds', 'gust');
		expect(cl.frames.map((f) => f.file)).toEqual(['c1.webp', 'c2.webp', 'k3.png']);
		expect(cl.now).toBe(1); // the satellite ends now; the forecast's cloud follows
		expect(cl.frames[2].past).toBe(false);
		expect(layerSource('clouds', 'gust', cl.frames[2])).toBe(
			"Forecast cloud cover from Canadian HRDPS in Canada, NOAA's National Blend of Models in the US: the thicker the cloud, the greyer."
		);
		expect(layerName('wind', 'ridge')).toBe('ridge');
		expect(layerName('radar', 'gust')).toBeNull();
	});

	it('picks totals, snow on the ground and observed snowfall by window', () => {
		const tot = weatherView(tl, 'totals', 'gust');
		expect(tot.mode).toBe('pick');
		expect(tot.picks.map((p) => [p.id, p.label, p.file])).toEqual([
			[24, '24 h', 't24.png'],
			[72, '3 days', 't72.png']
		]);
		const depth = weatherView(tl, 'depth', 'gust').picks;
		expect(depth).toHaveLength(1);
		expect(depth[0].span).toMatch(/^US .* · Canada /);
		expect(depth[0].sources).toContain('SNODAS');
		const fell = weatherView(tl, 'snowfall', 'gust').picks;
		expect(fell.map((p) => [p.id, p.name])).toEqual([
			[24, 'Last 24 hours'],
			[72, 'Last 72 hours']
		]);
		expect(fell[0].span).toContain('→');
	});

	it('shows nothing when off or before the index loads', () => {
		expect(weatherView(tl, 'off', 'gust').mode).toBe('none');
		expect(weatherView(null, 'snowlevel', 'gust').frames).toEqual([]);
	});

	it('labels forecast and satellite frames', () => {
		const now = T * 1000;
		const f = asFrame(tl.layers.snowlevel[0]);
		expect(layerLabel(f, now).rel).toBe('forecast · in 3 h');
		expect(layerLabel(asFrame(tl.layers.snowlevel[1]), now - 3 * 24 * H * 1000).rel).toBe(
			'forecast · in 3 days'
		);
		const c = asFrame(tl.layers.clouds[0]);
		expect(layerLabel(c, now).rel).toBe('satellite · 1 h ago');
		expect(layerLabel(asFrame(tl.layers.clouds[1]), now).rel).toBe('satellite · 30 min ago');
	});

	it('says where each layer comes from', () => {
		const f = asFrame(tl.layers.snowlevel[0]);
		expect(layerSource('snowlevel', 'gust', f)).toContain(
			"Canadian HRDPS in Canada, NOAA's National Blend of Models in the US"
		);
		expect(layerSource('wind', 'ridge', asFrame(tl.layers.ridge[0]))).toContain('700 hPa');
		expect(layerSource('clouds', 'gust', undefined)).toContain('GOES-West');
	});

	it('writes key ticks in either units', () => {
		expect(levelTick(0, 'metric')).toBe('0');
		expect(levelTick(250, 'metric')).toBe('');
		expect(levelTick(2000, 'metric')).toBe('2k');
		expect(levelTick(1000, 'imperial')).toBe('3.3k');
		expect(levelTick(3000, 'imperial')).toBe('9.8k');
		expect(windTick(100, 'imperial')).toBe('62');
		expect(windTick(100, 'metric')).toBe('100');
		expect(depthTick(30.48, 'imperial')).toBe('12');
	});
});

describe('the rain/snow line on the terrain', () => {
	it("is the layer's rain below the mix band, mix across it, snow above", () => {
		const e = snowLineColors(1500) as unknown as (string | number)[];
		expect(e.slice(3)).toEqual([
			1349.5,
			'rgba(159, 212, 154, 0.55)',
			1350,
			'rgba(155, 107, 224, 1)',
			1649.5,
			'rgba(155, 107, 224, 1)',
			1650,
			'rgba(44, 95, 184, 1)'
		]);
		// Snow to the valleys: the band starts at the ground, stops still rising.
		const low = snowLineColors(0) as unknown as number[];
		expect(low[3]).toBe(0.5);
		expect(low[9]).toBeGreaterThan(low[7]);
	});
});

describe('wind away from saved locations', () => {
	const rose = (window: string, snow_cm: number): RoseOut => ({
		window,
		sectors: [0, 0, 0, 0, 0, 0, 1, 0],
		snow_cm,
		mean_kmh: 50,
		wind_from: 'W',
		loading: ['E'],
		label: 'W wind, loading E aspects'
	});
	const point: PointOut = {
		lat: 52,
		lon: -125,
		inside: true,
		generated: '2026-11-12T00:00:00Z',
		totals: [],
		rates: [],
		snow_level: [],
		gust: [],
		ridge: [],
		depth: null,
		observed: [],
		roses: [rose('next24', 12), rose('next72', 30)],
		min_snow_cm: 2,
		min_wind_kmh: 15
	};

	it("uses the map's forecast when no location is in range", () => {
		const w = windSource(null, 52, -125, 'next24', point);
		expect(w?.model).toBe(true);
		expect(w?.rose?.snow_cm).toBe(12);
		expect(w!.scale).toBeGreaterThan(0);
		// No rose for the past 48 hours from the forecast.
		const past = windSource(null, 52, -125, 'past48', point);
		expect(past?.rose).toBeNull();
		expect(past?.scale).toBe(0);
	});

	it('only near the spot it was asked for, and inside the box', () => {
		expect(pointSource(point, 52.5, -125, 'next24')).toBeNull(); // ~55 km away
		expect(pointSource({ ...point, inside: false }, 52, -125, 'next24')).toBeNull();
		expect(windSource(null, 52, -125, 'next24')).toBeNull();
	});
});

describe('where weather layers stop being drawn', () => {
	it('is where their opacity reaches 0', () => {
		expect(goneAt(weatherOpacity('radar'))).toBe(13);
		expect(goneAt(weatherOpacity('clouds'))).toBe(13);
		expect(goneAt(weatherOpacity('totals'))).toBe(15);
		expect(goneAt(weatherOpacity('snowlevel'))).toBe(15);
	});

	it('has no limit when the opacity never reaches 0', () => {
		expect(goneAt(['interpolate', ['linear'], ['zoom'], 8, 0, 9, 0.6, 15, 0.5])).toBe(24);
		expect(goneAt(['literal', 0.7] as never)).toBe(24);
	});
});

describe('the pressure layer', () => {
	const tl = toTimeline(index);

	it('loops through GFS and then the ensemble average, each said where it is from', () => {
		expect(layerName('pressure', 'gust')).toBe('pressure');
		const v = weatherView(tl, 'pressure', 'gust');
		expect(v.mode).toBe('loop');
		expect(v.frames.map((f) => f.file)).toEqual(['p1.png', 'p2.png']);
		expect(layerSource('pressure', 'gust', v.frames[0])).toContain("NOAA's GFS");
		expect(layerSource('pressure', 'gust', v.frames[1])).toContain('ensemble (GEFS)');
		expect(WEATHER_CHOICES.map((c) => c.id)).toContain('pressure');
	});

	it("carries each frame's lines and covers a box of its own", () => {
		const v = weatherView(tl, 'pressure', 'gust');
		expect(v.frames.map((f) => f.lines)).toEqual(['p1l.json', 'p2l.json']);
		expect(pictureBox(tl, 'pressure')).toEqual({
			bounds: [
				[15, -170],
				[72, -50]
			],
			width: 600,
			height: 452
		});
		// Every other layer: the index's box.
		expect(pictureBox(tl, 'snowlevel')).toEqual({
			bounds: index.bounds,
			width: 1700,
			height: 1970
		});
		// A malformed box is left out.
		const odd = toTimeline({
			...index,
			layers: { pressure: { frames: [{ t: T, file: 'p.png', bounds: [[1, 2]], size: [0, 4] }] } }
		} as unknown as PrecipIndex);
		expect(odd.layers.pressure[0].bounds).toBeUndefined();
		expect(pictureBox(odd, 'pressure').width).toBe(1700);
	});

	it("blends its colours as the server does (palette.py's PRESSURE_COLOURS)", () => {
		expect(pressureColor(1013)).toEqual([0xec, 0xe6, 0xd8]);
		expect(pressureColor(900)).toEqual([0x24, 0x1b, 0x5c]); // held at the ends
		expect(pressureColor(1100)).toEqual([0x7e, 0x1f, 0x33]);
		const [a, b] = [pressureColor(1013), pressureColor(1018)];
		expect(pressureColor(1015.5)).toEqual(a.map((v, k) => Math.round((v + b[k]) / 2)));
		expect(PRESSURE_COLOURS.slice(1).every(([p], i) => p > PRESSURE_COLOURS[i][0])).toBe(true);
		// The key: every 5 hPa from 965 to 1045, a tick every 15, in hPa or millibars.
		expect(PRESSURE.map((s) => s.from)).toEqual(Array.from({ length: 17 }, (_, i) => 965 + 5 * i));
		expect(PRESSURE.map((s) => pressureTick(s.from)).filter(Boolean)).toEqual([
			'970',
			'985',
			'1000',
			'1015',
			'1030',
			'1045'
		]);
		expect(pressureCell(1010)).toBe(
			`linear-gradient(90deg, rgb(${pressureColor(1010).join(', ')}), rgb(${pressureColor(1015).join(', ')}))`
		);
		expect(pressureMapUnit('metric')).toBe('hPa');
		expect(pressureMapUnit('imperial')).toBe('mb');
		expect(goneAt(weatherOpacity('pressure'))).toBe(11);
		expect(readsAt('pressure')).toBe(5);
		expect(readsAt('radar')).toBe(10);
	});

	it('keys and labels in the unit chosen', () => {
		expect(pressureMapUnit('imperial', 'auto')).toBe('mb');
		expect(pressureMapUnit('imperial', 'hPa')).toBe('hPa');
		expect(pressureMapUnit('metric', 'inHg')).toBe('inHg');
		const ticks = (u: PressureUnit) => PRESSURE.map((s) => pressureTick(s.from, u)).filter(Boolean);
		expect(ticks('mmHg')).toEqual(['728', '739', '750', '761', '773', '784']);
		expect(ticks('inHg')).toEqual(['28.6', '29.1', '29.5', '30.0', '30.4', '30.9']);
		expect(ticks('kPa')[2]).toBe('100.0');
		expect([mapPressureDigits('inHg'), mapPressureDigits('kPa'), mapPressureDigits('mb')]).toEqual([
			2, 1, 0
		]);
	});

	it('says which frames are averages past the forecast, and dates them', () => {
		const now = Date.UTC(2026, 11, 5, 12) / 1000;
		const at = (days: number, north: string) =>
			layerLabel(
				{ t: now + days * 86400, past: false, src: { north } } as unknown as Frame,
				now * 1000
			);
		expect(at(2, 'gfs').rel).toBe('forecast · in 2 days');
		expect(at(2, 'gfs').when).toMatch(/^(Mon|Tue|Wed|Thu|Fri|Sat|Sun) /);
		expect(at(20, 'gefs').rel).toBe('average · in 20 days');
		expect(at(20, 'gefs').about).toContain('GEFS ensemble');
		expect(at(50, 'cfs').rel).toBe('average · in 50 days');
		expect(at(50, 'cfs').about).toContain('(CFS)');
		expect(at(2, 'gfs').about).toBeUndefined();
		expect(at(50, 'cfs').when).toMatch(/^Jan 2[34] /);
		expect(
			layerSource('pressure', 'gust', { src: { north: 'cfs' } } as unknown as Frame)
		).toContain('(CFS)');
	});

	it('labels the isobars in hPa, or works out another unit on the map', () => {
		const digits = (d: number) => ({ 'min-fraction-digits': d, 'max-fraction-digits': d });
		expect(labelValue({ per: 1, digits: 0 })).toEqual(['to-string', ['get', 'p']]); // no "1,012"
		expect(labelValue({ per: 0.0295300586, digits: 2 })).toEqual([
			'number-format',
			['*', ['get', 'p'], 0.0295300586],
			digits(2)
		]);
		// The long range's lines against the usual: signed, "+4" or "−2".
		expect(labelValue({ per: 1, digits: 0, signed: true })).toEqual([
			'concat',
			['case', ['>', ['get', 'p'], 0], '+', ['<', ['get', 'p'], 0], '−', ''],
			['to-string', ['abs', ['get', 'p']]]
		]);
	});

	it('reads the isobars and the highs and lows from a lines file', () => {
		const fc = isobarFeatures({
			every: 4,
			lines: [
				[1012, -12500, 4700, 100, 0, 0, -50],
				[1016, 1, 2], // too short: left out
				[1020, -12000, 4500, 10] // odd: left out
			],
			centres: [
				['L', 988, -14500, 5500],
				['X', 1, 2, 3] // not a high or a low
			]
		});
		expect(fc.features).toHaveLength(2);
		const [line, low] = fc.features;
		expect(line.properties).toEqual({ p: 1012 });
		expect(line.geometry).toEqual({
			type: 'LineString',
			coordinates: [
				[-125, 47],
				[-124, 47],
				[-124, 46.5]
			]
		});
		expect(low.properties).toEqual({ k: 'L', p: 988 });
		expect(low.geometry).toEqual({ type: 'Point', coordinates: [-145, 55] });
		expect(isobarFeatures(null).features).toEqual([]);
	});

	it('takes the sea-level pressure up to a height', () => {
		expect(pressureAt(1013.25, 0)).toBeCloseTo(1013.25);
		// The standard atmosphere: about 795 hPa at 2,000 m.
		expect(pressureAt(1013.25, 2000)).toBeCloseTo(795, 0);
		// Colder air is denser: the pressure falls faster with height.
		expect(pressureAt(1013.25, 2000, -10)).toBeLessThan(pressureAt(1013.25, 2000, 10));
	});
});

describe('the wind aloft', () => {
	const world: [[number, number], [number, number]] = [
		[-80, -180],
		[80, 180]
	];
	const aloft = toTimeline({
		...index,
		layers: {
			ridge: {
				frames: [
					{
						t: T + 3 * H,
						file: 'w1.png',
						kind: 'forecast',
						src: { north: 'rdps' },
						vectors: 'vm1.json'
					},
					{
						t: T + 6 * H,
						file: 'w2.png',
						kind: 'forecast',
						src: { north: 'rdps' },
						vectors: 'vm2.json'
					}
				]
			},
			wide700: {
				frames: [
					{
						t: T + 3 * H,
						file: 'gm1.png',
						kind: 'forecast',
						src: { north: 'gfs', south: 'gfs' },
						vectors: 'um1.json',
						bounds: world,
						size: [720, 558]
					},
					{
						t: T + 90 * H,
						file: 'gm2.png',
						kind: 'forecast',
						src: { north: 'gfs', south: 'gfs' },
						vectors: 'um2.json',
						bounds: world,
						size: [720, 558]
					}
				]
			},
			wind250: {
				frames: [{ t: T + 3 * H, file: 'hw1.png', kind: 'forecast', src: { north: 'rdps' } }]
			}
		}
	} as PrecipIndex);

	it('has three heights, the jet stream in its own colours', () => {
		expect(WIND_LEVELS.map((l) => [l.id, l.hpa, l.local, l.wide])).toEqual([
			['low', 850, 'wind850', 'wide850'],
			['ridge', 700, 'ridge', 'wide700'],
			['high', 250, 'wind250', 'wide250']
		]);
		expect(windLevel('gust')).toBeNull();
		expect(windLevel('high')?.ramp).toBe(JET);
		expect(windLevel('low')?.ramp).toBe(WIND);
		// Higher up runs faster: the jet's colours start where the wind's leave off.
		expect(JET[0].from).toBeGreaterThan(WIND[0].from);
		expect(JET.slice(1).every((s, i) => s.from > JET[i].from)).toBe(true);
		expect(layerName('wind', 'low')).toBe('wind850');
		expect(layerName('wind', 'high')).toBe('wind250');
	});

	it("lays the region's fine pictures over the world's coarse ones", () => {
		const level = windLevel('ridge')!;
		const frames = windFrames(aloft, level);
		expect(frames.map((f) => [f.file, f.fine, f.vectors, f.fineVectors])).toEqual([
			['gm1.png', 'w1.png', 'um1.json', 'vm1.json'],
			// Past the region's 3½ days: the world's alone.
			['gm2.png', undefined, 'um2.json', undefined]
		]);
		expect(weatherView(aloft, 'wind', 'ridge').frames).toEqual(frames);
		// No world pictures (an older server): the region's, as before.
		expect(windFrames(aloft, windLevel('high')!).map((f) => [f.file, f.fine])).toEqual([
			['hw1.png', undefined]
		]);
	});

	it("draws on the world's box, the gusts on the region's", () => {
		expect(pictureBox(aloft, 'wind', 'ridge')).toEqual({ bounds: world, width: 720, height: 558 });
		expect(pictureBox(aloft, 'wind', 'gust').width).toBe(1700);
		expect(pictureBox(aloft, 'wind', 'high').width).toBe(1700); // no world pictures yet
	});

	it('says what each height shows and where it comes from', () => {
		const [both, coarse] = windFrames(aloft, windLevel('ridge')!);
		const a = layerSource('wind', 'ridge', both);
		expect(a).toContain('about 3,000 m (700 hPa)');
		expect(a).toContain('RDPS');
		expect(a).toContain('GFS');
		expect(layerSource('wind', 'ridge', coarse, 'imperial')).toContain('about 10,000 ft');
		expect(layerSource('wind', 'ridge', coarse)).not.toContain('RDPS');
		expect(layerSource('wind', 'high', asFrame(aloft.layers.wind250[0]))).toContain('jet stream');
		expect(aloftHeight(1500, 'metric')).toBe('about 1,500 m');
		expect(aloftHeight(10400, 'metric')).toBe('about 10,500 m');
		expect(aloftHeight(10400, 'imperial')).toBe('about 34,000 ft');
	});
});
