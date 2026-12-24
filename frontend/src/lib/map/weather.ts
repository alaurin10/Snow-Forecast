// The map's one weather layer: what it shows, and how its controls work.
//
// Radar & forecast, snow level, temperature, wind, clouds and pressure are loops (a slider
// through frames);
// snow totals, snow on the ground and observed snowfall are pictures picked by window, and
// the ocean's temperature one picture, the newest day's.
// The server draws every picture (backend/snowwatch/maps/layers.py) and lists them in the
// same index as the precipitation frames (../radar.ts).
import type { MapLongRange, MapOcean, MapWeather, MapWind } from '../prefs.svelte';
import {
	lessCertainPos,
	totalLabel,
	totalName,
	totalSources,
	totalSpan,
	type Enso,
	type Frame,
	type LayerFrame,
	type RampStep,
	type Timeline
} from '../radar';
import {
	chosenPressure,
	cToF,
	hpaTo,
	kmhToMph,
	mToFt,
	PRESSURE_UNITS,
	type PressureChoice,
	type PressureUnit,
	type UnitSystem
} from '../units';
import type { SeaRef, WideRef } from './precip/totallayer';
import {
	isMonth,
	longLabel,
	longLayer,
	longSource,
	LONG_TEMP,
	openingFrame,
	rampColor
} from './longrange';

const HOUR = 3600;

// ---- Colours (the backend draws with the same ones: keep them in step with palette.py) --

/**
 * The snow level as what falls where (palette.py's SNOWLINE): the ground's height above
 * the snow level decides rain, mix (within MIX_BAND_M of it) or snow. The radar's hues,
 * light to dark so they part without colour too; rain is drawn lighter (`alpha`) so the
 * map shows through where most of it is.
 */
export const MIX_BAND_M = 150;
export const SNOWLINE_KINDS = [
	{ kind: 'rain', label: 'Rain', color: '#9fd49a', alpha: 0.55 },
	{ kind: 'mix', label: 'Mix', color: '#9b6be0', alpha: 1 },
	{ kind: 'snow', label: 'Snow', color: '#2c5fb8', alpha: 1 }
] as const;

/** Rain, mix or snow for a height above the snow level (m). */
export function snowlineKind(above: number): (typeof SNOWLINE_KINDS)[number] {
	return SNOWLINE_KINDS[above < -MIX_BAND_M ? 0 : above < MIX_BAND_M ? 1 : 2];
}

/**
 * Temperature, lower bound in °C, a band every 2 °C (the first also holds anything colder,
 * the last anything warmer). The colours turn from ice blue to green at 0 °C.
 */
export const TEMP: RampStep[] = [
	{ from: -30, color: '#3b0f70' },
	{ from: -28, color: '#4a1486' },
	{ from: -26, color: '#5a1f9c' },
	{ from: -24, color: '#6a2fb0' },
	{ from: -22, color: '#6a44c0' },
	{ from: -20, color: '#5c58cc' },
	{ from: -18, color: '#4d6bd6' },
	{ from: -16, color: '#3f7fdd' },
	{ from: -14, color: '#3592e0' },
	{ from: -12, color: '#33a4e0' },
	{ from: -10, color: '#3fb4dd' },
	{ from: -8, color: '#58c3dd' },
	{ from: -6, color: '#77d0e0' },
	{ from: -4, color: '#98dce6' },
	{ from: -2, color: '#c4ecf4' },
	{ from: 0, color: '#a6d96a' },
	{ from: 2, color: '#c4e35f' },
	{ from: 4, color: '#e2ea5a' },
	{ from: 6, color: '#f6e05a' },
	{ from: 8, color: '#f9cd4f' },
	{ from: 10, color: '#f8b545' },
	{ from: 12, color: '#f59c3d' },
	{ from: 14, color: '#f08336' },
	{ from: 16, color: '#e96b32' },
	{ from: 18, color: '#dd5530' },
	{ from: 20, color: '#cc3f2f' },
	{ from: 22, color: '#b52d30' },
	{ from: 24, color: '#9c1f33' },
	{ from: 26, color: '#821637' },
	{ from: 28, color: '#6a1037' },
	{ from: 30, color: '#520b33' }
];

/**
 * Sea-level pressure's colours, blended smoothly between these (hPa), as the pictures are
 * (backend palette.PRESSURE_COLOURS): deep blue in the lows, pale near the standard
 * 1013 hPa, red in the highs. The map draws the isobars (every ISOBAR_HPA) and the highs'
 * and lows' labels over them (layers/isobars.ts).
 */
export const PRESSURE_COLOURS: [number, string][] = [
	[960, '#241b5c'],
	[975, '#2c4a94'],
	[990, '#3f7bb5'],
	[1000, '#7fb0cc'],
	[1008, '#bcd6dc'],
	[1013, '#ece6d8'],
	[1018, '#efcfae'],
	[1024, '#e4a383'],
	[1030, '#d06f5c'],
	[1038, '#b23f43'],
	[1048, '#7e1f33']
];

/** The colour of a sea-level pressure (hPa), as the pictures blend it (held at the ends). */
export function pressureColor(hpa: number): [number, number, number] {
	const rgb = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
	const stops = PRESSURE_COLOURS;
	if (hpa <= stops[0][0]) return rgb(stops[0][1]) as [number, number, number];
	for (let i = 1; i < stops.length; i++) {
		if (hpa <= stops[i][0]) {
			const f = (hpa - stops[i - 1][0]) / (stops[i][0] - stops[i - 1][0]);
			const a = rgb(stops[i - 1][1]);
			const b = rgb(stops[i][1]);
			return a.map((v, k) => Math.round(v + (b[k] - v) * f)) as [number, number, number];
		}
	}
	return rgb(stops[stops.length - 1][1]) as [number, number, number];
}

const hex = (c: number[]) => `#${c.map((v) => v.toString(16).padStart(2, '0')).join('')}`;

/** The key's cells, every PRESSURE_CELL hPa from 965 to 1045, each coloured as its middle
 *  (the key draws each blending across it: pressureCell). */
export const PRESSURE_CELL = 5;
export const PRESSURE: RampStep[] = Array.from({ length: 17 }, (_, i) => {
	const from = 965 + i * PRESSURE_CELL;
	return { from, color: hex(pressureColor(from + PRESSURE_CELL / 2)) };
});

/** A key cell's background: the colours across its 5 hPa, as the map blends them. */
export function pressureCell(from: number): string {
	const rgb = (c: number[]) => `rgb(${c.join(', ')})`;
	return `linear-gradient(90deg, ${rgb(pressureColor(from))}, ${rgb(pressureColor(from + PRESSURE_CELL))})`;
}

/** The isobars' spacing (hPa) on the map. */
export const ISOBAR_HPA = 4;

/** The map's pressure unit: the one chosen in Settings, or without one hPa, or for
 *  imperial units millibars (the same number), as weather maps label isobars even where
 *  inches of mercury are the rule. */
export function pressureMapUnit(
	units: UnitSystem,
	choice: PressureChoice = chosenPressure()
): PressureUnit {
	if (choice !== 'auto') return choice;
	return units === 'imperial' ? 'mb' : 'hPa';
}

/** Digits on the map's pressure labels: whole hPa, mb and mmHg, a tenth of a kPa, a
 *  hundredth of an inch (4 hPa is 0.12 inHg). */
export const mapPressureDigits = (unit: PressureUnit): number =>
	unit === 'inHg' ? 2 : PRESSURE_UNITS[unit].digits;

/** Pressure key: a tick every 15 hPa from 970 ("970", "985", "1000" … in hPa or mb; the
 *  same places in another unit, a digit fewer for inches: "28.6", "29.1"). */
export function pressureTick(hpa: number, unit: PressureUnit = 'hPa'): string {
	if (hpa < 970 || (hpa - 970) % 15 !== 0) return '';
	return hpaTo(hpa, unit).toFixed(unit === 'inHg' ? 1 : PRESSURE_UNITS[unit].digits);
}

/**
 * The air pressure (hPa) at a height from the sea-level pressure, as weather services
 * take it down to sea level: through air at `tempC` at that height (the standard
 * atmosphere's, cooling 6.5 °C a km from 15 °C, without it).
 */
export function pressureAt(mslHpa: number, m: number, tempC?: number | null): number {
	const z = Math.max(0, m);
	const t = tempC ?? 15 - 0.0065 * z;
	return mslHpa * (1 - (0.0065 * z) / (t + 0.0065 * z + 273.15)) ** 5.257;
}

/** The cooling with height the temperature layer assumes, °C a metre (the server's too). */
export const LAPSE_C_PER_M = 0.0065;

/** Wind (gusts, or the wind at the low and mid heights), lower bound in km/h; clear below
 *  20. */
export const WIND: RampStep[] = [
	{ from: 20, color: '#d9f0d3' },
	{ from: 30, color: '#acdca5' },
	{ from: 40, color: '#f7e08a' },
	{ from: 50, color: '#f6b94f' },
	{ from: 60, color: '#ef8a3c' },
	{ from: 80, color: '#d9472f' },
	{ from: 100, color: '#a3243f' },
	{ from: 120, color: '#6b1f5c' }
];

/**
 * The jet stream (the wind at 250 hPa, about 10,000 m), lower bound in km/h; clear below 90
 * (backend palette.JET). Winds up there run two or three times those lower down, so a ramp
 * of their own, in blues and purples.
 */
export const JET: RampStep[] = [
	{ from: 90, color: '#d4ecf5' },
	{ from: 120, color: '#a3d0e8' },
	{ from: 150, color: '#6fafd9' },
	{ from: 180, color: '#4c86c9' },
	{ from: 210, color: '#5a5cb7' },
	{ from: 240, color: '#7a3fa3' },
	{ from: 270, color: '#9f2c88' },
	{ from: 300, color: '#c8246f' }
];

/** One height of the wind aloft. */
export interface WindLevel {
	id: Exclude<MapWind, 'gust'>;
	/** The pressure level (hPa). */
	hpa: number;
	/** The index's layers: fine pictures over the region (RDPS, ~3½ days) and coarse
	 *  ones over the world (GFS at 1°, 16 days). */
	local: string;
	wide: string;
	/** Its button. */
	label: string;
	/** About how high it is (m above sea level). */
	m: number;
	ramp: RampStep[];
}

/** The wind aloft's heights, low to high (backend layers.LEVELS). */
export const WIND_LEVELS: WindLevel[] = [
	{ id: 'low', hpa: 850, local: 'wind850', wide: 'wide850', label: 'Low', m: 1500, ramp: WIND },
	{ id: 'ridge', hpa: 700, local: 'ridge', wide: 'wide700', label: 'Mid', m: 3000, ramp: WIND },
	{ id: 'high', hpa: 250, local: 'wind250', wide: 'wide250', label: 'High', m: 10400, ramp: JET }
];

/** The height a wind choice shows, or null for the gusts. */
export const windLevel = (wind: MapWind): WindLevel | null =>
	WIND_LEVELS.find((l) => l.id === wind) ?? null;

/** "about 1,500 m", "about 34,000 ft": a height aloft, rounded as loosely as it's known. */
export function aloftHeight(m: number, units: UnitSystem): string {
	const v = units === 'imperial' ? Math.round(mToFt(m) / 1000) * 1000 : Math.round(m / 500) * 500;
	return `about ${v.toLocaleString('en-US')} ${units === 'imperial' ? 'ft' : 'm'}`;
}

/**
 * The ocean's temperature, lower bound in °C: from the freezing point of sea water to the
 * warmest seas, running smoothly from each colour to the next.
 */
export const OCEAN: RampStep[] = [
	{ from: -2, color: '#3b2a7a' },
	{ from: 0, color: '#37459c' },
	{ from: 2, color: '#2f62b5' },
	{ from: 4, color: '#2b80c4' },
	{ from: 6, color: '#2f9dcb' },
	{ from: 8, color: '#44b7c6' },
	{ from: 10, color: '#66cbb4' },
	{ from: 12, color: '#8fd89b' },
	{ from: 14, color: '#bce283' },
	{ from: 16, color: '#e3e66f' },
	{ from: 18, color: '#f8dd5f' },
	{ from: 20, color: '#fbc34f' },
	{ from: 22, color: '#f8a042' },
	{ from: 24, color: '#f07b39' },
	{ from: 26, color: '#e05534' },
	{ from: 28, color: '#c23335' },
	{ from: 30, color: '#951f3a' }
];

/** The ocean's colours by °C, or by °C from the usual: the long range's (blue cooler, red
 *  warmer), and darker on to ±6 °C, which a strong El Niño reaches. */
export const OCEAN_RAMPS: Record<MapOcean, [number, string][]> = {
	actual: OCEAN.map((s) => [s.from, s.color]),
	anomaly: [[-6, '#15163f'], ...LONG_TEMP, [6, '#3d0a1c']]
};

/** °C in each cell of the ocean's keys. */
export const OCEAN_CELL: Record<MapOcean, number> = { actual: 2, anomaly: 0.75 };

/** The ocean against the usual, as the key draws it. */
export const OCEAN_ANOMALY: RampStep[] = Array.from({ length: 17 }, (_, i) => {
	const from = -6 + i * OCEAN_CELL.anomaly;
	return { from, color: rampColor(OCEAN_RAMPS.anomaly, from) };
});

/** Snow on the ground, lower bound in cm, on whole inches (1, 4, 8, 12, 24 … 120). */
export const DEPTH: RampStep[] = [
	{ from: 2.54, color: '#e8f4f2' },
	{ from: 10.16, color: '#c3e6e1' },
	{ from: 20.32, color: '#94d3cc' },
	{ from: 30.48, color: '#5fbcb4' },
	{ from: 60.96, color: '#2f9f9a' },
	{ from: 91.44, color: '#1b7f86' },
	{ from: 121.92, color: '#155f78' },
	{ from: 182.88, color: '#1d3f6b' },
	{ from: 243.84, color: '#2c2160' },
	{ from: 304.8, color: '#4b0f55' }
];

/** Snow level key: a tick every 1,000 m ("0", "1k" … m, or "3.3k" … ft). */
export function levelTick(m: number, units: UnitSystem): string {
	if (m === 0) return '0';
	if (m % 1000) return '';
	if (units === 'metric') return `${m / 1000}k`;
	return `${(mToFt(m) / 1000).toFixed(1).replace('.0', '')}k`;
}

/** Temperature key: a tick every 10 °C ("-10", "0", "10"; "14", "32", "50" in °F). */
export function tempTick(c: number, units: UnitSystem): string {
	if (c % 10) return '';
	return String(Math.round(units === 'imperial' ? cToF(c) : c));
}

/** The ocean's key against the usual: a tick every 3 °C ("−6", "+3"; "−11", "+5" in °F). */
export function anomalyTick(c: number, units: UnitSystem): string {
	return c % 3 ? '' : signed(units === 'imperial' ? c * 1.8 : c, 0);
}

/** "+1.5", "−0.4", "0": a difference, with its sign. */
export function signed(v: number, digits = 1): string {
	const a = Math.abs(v).toFixed(digits);
	return Number(a) === 0 ? '0' : `${v > 0 ? '+' : '−'}${a}`;
}

/**
 * The temperature (°C) at a height, from the temperature taken to sea level (a point's
 * `sea_c`) along the layer's cooling with height.
 */
export function tempAt(seaC: number, m: number, lapsePerKm = LAPSE_C_PER_M * 1000): number {
	return seaC - (lapsePerKm * Math.max(0, m)) / 1000;
}

/** A point's value at time `t`, between the two frames either side (as the map blends
 *  them); the first or last beyond them; null without any. */
export function valueAt(list: { t: number; value: number | null }[], t: number): number | null {
	const at = list.filter((x) => x.value != null) as { t: number; value: number }[];
	if (!at.length) return null;
	const j = at.findIndex((x) => x.t >= t);
	if (j === 0) return at[0].value;
	if (j < 0) return at[at.length - 1].value;
	const a = at[j - 1];
	const b = at[j];
	return a.value + ((b.value - a.value) * (t - a.t)) / (b.t - a.t);
}

/**
 * The height (m) where the temperature layer reaches 0 °C (32 °F) at a point, at time `t`:
 * the inverse of `tempAt`, between the two frames either side (the map blends them the
 * same way). 0 when it's below freezing down to sea level; null without the numbers.
 */
export function freezingHeightAt(
	temps: { t: number; sea_c: number | null }[],
	t: number,
	lapsePerKm = LAPSE_C_PER_M * 1000
): number | null {
	const sea = valueAt(
		temps.map((x) => ({ t: x.t, value: x.sea_c })),
		t
	);
	if (sea == null || lapsePerKm <= 0) return null;
	return Math.max(0, (sea / lapsePerKm) * 1000);
}

/** Wind key: "20" (km/h) or "12" (mph). */
export const windTick = (kmh: number, units: UnitSystem) =>
	String(Math.round(units === 'imperial' ? kmhToMph(kmh) : kmh));

/** Depth key: "12" (inches) or "30" (cm). */
export const depthTick = (cm: number, units: UnitSystem) =>
	String(Math.round(units === 'imperial' ? cm / 2.54 : cm));

// ---- What the controls show ---------------------------------------------------------

/** A picture chosen by window: a snow total, snow on the ground, observed snowfall. */
export interface Pick {
	/** The window in hours (0 for snow on the ground). */
	id: number;
	/** The button: "24 h", "3 days". */
	label: string;
	/** Its accessible name: "Next 24 hours", "Last 48 hours". */
	name: string;
	file: string;
	/** Under the buttons: "Sun 10 AM → Tue 4 AM". */
	span: string;
	/** Where it comes from, in a sentence. */
	sources: string;
	/** Snow totals: the terrain-adjusted tiles' URL template, when there are some. */
	tiles?: string | null;
	/** Snow totals: when the window ends ("to Fri 4 PM"). */
	until?: string;
	/** Snow totals: the slider's tick under this window ("12h", "3d"). */
	tick?: string;
}

export interface WeatherView {
	mode: 'loop' | 'pick' | 'none';
	frames: Frame[];
	/** The frame "now" sits at, or -1 (a forecast-only loop). */
	now: number;
	/** The frame the loop opens at: "now" (or the first), but the long range's week 3,
	 *  where the forecast ends. */
	start: number;
	nowcastEnd: number;
	extendedFrom: number;
	/** Where the forecast becomes less certain (10 days out) on the loop's slider: a
	 *  frame's index or between two; -1 if the loop doesn't reach past it. */
	lessCertain: number;
	picks: Pick[];
	/** The snow total as numbers (a continuous slider): its start and each step's hours. */
	steps: { start: number; hours: number[] } | null;
}

const NONE: WeatherView = {
	mode: 'none',
	frames: [],
	now: -1,
	start: -1,
	nowcastEnd: -1,
	extendedFrom: -1,
	lessCertain: -1,
	picks: [],
	steps: null
};

/** Which layer of the index a weather choice shows (for the wind aloft, the region's fine
 *  pictures: `windFrames` lays them over the world's). */
export function layerName(
	weather: MapWeather,
	wind: MapWind,
	long: MapLongRange = 'snow'
): string | null {
	if (weather === 'wind') return windLevel(wind)?.local ?? 'gust';
	if (weather === 'longrange') return longLayer(long);
	if (weather === 'snowlevel' || weather === 'clouds' || weather === 'temp') return weather;
	if (weather === 'pressure') return weather;
	if (weather === 'depth' || weather === 'snowfall') return weather;
	return null;
}

/** A layer's picture as a timeline frame (observed ones count as the past). */
export function asFrame(f: LayerFrame): Frame {
	const past = f.kind === 'observed';
	return {
		t: f.t,
		past,
		file: f.file,
		south: f.src.south ?? '',
		kind: past ? 'radar' : 'forecast',
		span_h: 0,
		src: f.src,
		valid: f.t,
		...(f.data ? { data: f.data } : {}),
		...(f.lines ? { lines: f.lines } : {}),
		...(f.vectors ? { vectors: f.vectors } : {}),
		...(f.runs?.ec46 || f.runs?.seas5 ? { run: f.runs.ec46 ?? f.runs.seas5 } : {}),
		...(f.src.with === 'nmme'
			? { systems: Object.keys(f.runs ?? {}).filter((k) => k.startsWith('nmme-')) }
			: {})
	};
}

/**
 * One height's frames: the world's coarse pictures (GFS, to 16 days), each with the
 * region's fine picture at the same time laid over it while there is one (RDPS, ~3½
 * days); just the fine ones from a server without the world's.
 */
export function windFrames(tl: Timeline, level: WindLevel): Frame[] {
	const fine = tl.layers[level.local] ?? [];
	const wide = tl.layers[level.wide] ?? [];
	if (!wide.length) return fine.map(asFrame);
	const byT = new Map(fine.map((f) => [f.t, f]));
	return wide.map((w) => {
		const over = byT.get(w.t);
		return {
			...asFrame(w),
			...(over ? { fine: over.file } : {}),
			...(over?.vectors ? { fineVectors: over.vectors } : {})
		};
	});
}

/** The box a layer's pictures cover: its own (pressure's and the wind aloft's, the
 *  world), or the index's. */
export function pictureBox(
	tl: Timeline,
	weather: MapWeather,
	wind: MapWind = 'gust',
	long: MapLongRange = 'snow'
): { bounds: Timeline['bounds']; width: number; height: number } {
	const level = weather === 'wind' ? windLevel(wind) : null;
	const name = level ? level.wide : layerName(weather, wind, long);
	const own = name ? tl.layers[name]?.find((f) => f.bounds && f.size) : undefined;
	return own?.bounds && own.size
		? { bounds: own.bounds, width: own.size[0], height: own.size[1] }
		: { bounds: tl.bounds, width: tl.width, height: tl.height };
}

/** The index's layers for each of the ocean's views: over the region, and round the world
 *  (backend maps/seatemp.py). */
const OCEAN_LAYERS: Record<MapOcean, [string, string]> = {
	actual: ['sst', 'widesst'],
	anomaly: ['sstanom', 'widesstanom']
};

const newest = (tl: Timeline, name: string) => tl.layers[name]?.filter((f) => f.data).at(-1);

/** The ocean's temperature, or its difference from the usual: the newest day's numbers. */
export const seaRef = (tl: Timeline, view: MapOcean): SeaRef => refs(tl, OCEAN_LAYERS[view]);

/** The newest of a pair of the index's layers, over the region and round the world. */
function refs(tl: Timeline, names: [string, string]): SeaRef {
	const url = (f: LayerFrame) => ({ file: f.data!, url: `/api/precip/${f.data}` });
	const [fine, wide] = names.map((name) => newest(tl, name));
	return {
		...(fine ? { fine: url(fine) } : {}),
		...(wide?.bounds ? { wide: { ...url(wide), bounds: wide.bounds } } : {})
	};
}

/** Where the sea is (backend maps/seatemp.py, `draw_coast`), which the Temperature layer
 *  leaves out; empty until the server draws it. */
export const coastRef = (tl: Timeline): SeaRef => refs(tl, ['coast', 'widecoast']);

/** The air's temperature round the world under the box's (backend layers.py,
 *  `wide_temperature`), at hours from `t0`; null until the server draws it. */
export function wideAir(tl: Timeline, t0: number): WideRef | null {
	const frames = (tl.layers.widetemp ?? []).filter((f) => f.data && f.bounds);
	return frames.length
		? {
				bounds: frames[0].bounds!,
				steps: frames.map((f) => ({
					file: f.data!,
					url: `/api/precip/${f.data}`,
					hours: (f.t - t0) / HOUR
				}))
			}
		: null;
}

const dayHour = (s: number) =>
	new Date(s * 1000)
		.toLocaleString('en-US', { weekday: 'short', hour: 'numeric' })
		.replace(',', '');
const monthDay = (s: number) =>
	new Date(s * 1000).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });

/** The pictures picked by window, for the pick-type layers. */
function picks(tl: Timeline, weather: MapWeather, ocean: MapOcean): Pick[] {
	if (weather === 'ocean') {
		const f = OCEAN_LAYERS[ocean].map((name) => newest(tl, name)).find((x) => x);
		return f
			? [
					{
						id: 0,
						label: 'Now',
						name: ocean === 'anomaly' ? 'Ocean vs average' : 'Ocean temperature',
						file: f.data!,
						span: monthDay(f.t),
						sources:
							ocean === 'anomaly'
								? "The sea's surface temperature against the day's average over 1991–2020, from NOAA Coral Reef Watch's daily satellite analysis: blue cooler, red warmer. Sea ice has none."
								: "The sea's surface temperature: NOAA's daily analysis of the GOES, Himawari, Meteosat and polar satellites together."
					}
				]
			: [];
	}
	if (weather === 'totals') {
		return tl.totals.map((t) => ({
			id: t.window,
			label: totalLabel(t),
			name: totalName(t),
			file: t.file,
			span: totalSpan(t),
			sources: totalSources(t),
			tiles: t.tiles ?? null,
			until: `to ${dayHour(t.end)}`,
			tick: t.window < 48 ? `${t.window}h` : `${Math.round(t.window / 24)}d`
		}));
	}
	if (weather === 'depth') {
		return (tl.layers.depth ?? []).slice(-1).map((f) => ({
			id: 0,
			label: 'Now',
			name: 'Snow on the ground',
			file: f.file,
			span: depthSpan(f),
			sources: depthSources(f)
		}));
	}
	if (weather === 'snowfall') {
		return (tl.layers.snowfall ?? []).map((f) => ({
			id: f.hours,
			label: `${f.hours} h`,
			name: `Last ${f.hours} hours`,
			file: f.file,
			span: `${dayHour(f.t - f.hours * HOUR)} → ${dayHour(f.t)}`,
			sources: "Observed: NOAA's National Snowfall Analysis (the US only)."
		}));
	}
	return [];
}

/** "SNODAS Nov 11 · CaLDAS Nov 11". */
function depthSpan(f: LayerFrame): string {
	const parts: string[] = [];
	if (f.runs.snodas) parts.push(`US ${monthDay(f.runs.snodas)}`);
	if (f.runs.caldas) parts.push(`Canada ${monthDay(f.runs.caldas)}`);
	return parts.join(' · ');
}

function depthSources(f: LayerFrame): string {
	const parts: string[] = [];
	if (f.runs.snodas) parts.push("US: NOAA's SNODAS analysis");
	if (f.runs.caldas) parts.push("Canada: Environment Canada's CaLDAS analysis");
	return parts.length ? `${parts.join('; ')}, blended across the border.` : '';
}

/** What the controls show for a weather choice. */
export function weatherView(
	tl: Timeline | null,
	weather: MapWeather,
	wind: MapWind,
	long: MapLongRange = 'snow',
	ocean: MapOcean = 'actual'
): WeatherView {
	if (!tl || weather === 'off') return NONE;
	if (weather === 'radar') {
		return {
			mode: 'loop',
			frames: tl.frames,
			now: tl.now,
			start: tl.now,
			nowcastEnd: tl.nowcastEnd,
			extendedFrom: tl.extendedFrom,
			lessCertain: tl.lessCertain,
			picks: [],
			steps: null
		};
	}
	if (
		weather === 'totals' ||
		weather === 'depth' ||
		weather === 'snowfall' ||
		weather === 'ocean'
	) {
		const steps =
			weather === 'totals' && tl.steps
				? { start: tl.steps.start, hours: tl.steps.steps.map((x) => x.hours) }
				: null;
		return { ...NONE, mode: 'pick', picks: picks(tl, weather, ocean), steps };
	}
	const level = weather === 'wind' ? windLevel(wind) : null;
	const name = layerName(weather, wind, long)!;
	const frames = level ? windFrames(tl, level) : (tl.layers[name] ?? []).map(asFrame);
	// Clouds: "now" is the last satellite picture (the forecast's cloud cover follows);
	// the forecast layers start after it.
	const now = weather === 'clouds' ? frames.findLastIndex((f) => f.past) : -1;
	// The long range is all past the forecast: no "Less certain" mark (which would also
	// stop its playback at week 2), and it opens where the forecast ends.
	const weeks = weather === 'longrange';
	return {
		...NONE,
		mode: 'loop',
		frames,
		now,
		start: weeks ? openingFrame(frames) : now,
		lessCertain: weeks ? -1 : lessCertainPos(frames, tl.lessCertainAt)
	};
}

/** "in 4 h" up to two days ahead, then "in 3 days". */
function ahead(seconds: number): string {
	const h = Math.round(seconds / HOUR);
	if (h <= 0) return 'now';
	if (h < 48) return `in ${h} h`;
	return `in ${Math.round(h / 24)} days`;
}

/** What a frame past the forecast is, by its model: the pressure's averages, in a word
 *  short enough that the days ahead after it always show beside the slider, and in full
 *  (on hover). */
const AVERAGE: Record<string, { word: string; about: string }> = {
	gefs: { word: 'average', about: "The average of NOAA's GEFS ensemble" },
	cfs: { word: 'average', about: "The average of four runs of NOAA's climate model (CFS)" }
};

/** Whether a frame is one of the pressure's averages past the forecast. */
export const isAverage = (f: { src?: Record<string, string> }) => !!AVERAGE[f.src?.north ?? ''];

/**
 * The slider's label for a frame of one of the other layers: "Sat 5 AM" and
 * "forecast · in 4 h", or "2:30 PM" and "satellite · 40 min ago". More than a week out,
 * the date ("Jan 14") rather than the weekday, and past the forecast what the frame is
 * ("average · in 24 days"), with what that means in `about`.
 */
export function layerLabel(
	f: Frame,
	now = Date.now()
): { when: string; rel: string; about?: string } {
	if (f.src?.north === 'ec46' || isMonth(f)) return longLabel(f, now);
	const d = new Date(f.t * 1000);
	if (f.past) {
		const when = d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
		const ago = Math.round((now / 1000 - f.t) / 60);
		if (ago < 60) return { when, rel: `satellite · ${Math.max(0, ago)} min ago` };
		const h = Math.floor(ago / 60);
		const m = ago % 60;
		return { when, rel: `satellite · ${h} h${m ? ` ${m} min` : ''} ago` };
	}
	const far = f.t - now / 1000 > 7 * 24 * HOUR;
	const day = far
		? d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
		: d.toLocaleDateString('en-US', { weekday: 'short' });
	const when = `${day} ${d
		.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })
		.replace(':00', '')}`;
	const avg = AVERAGE[f.src?.north ?? ''];
	const rel = `${avg?.word ?? 'forecast'} · ${ahead(f.t - now / 1000)}`;
	return avg ? { when, rel, about: avg.about } : { when, rel };
}

const MODELS: Record<string, string> = {
	hrdps: 'Canadian HRDPS',
	rdps: 'Canadian RDPS',
	gdps: 'Canadian GDPS',
	nbm: "NOAA's National Blend of Models",
	gfs: "NOAA's GFS",
	gefs: "the average of NOAA's GEFS ensemble"
};

/** What a height of the wind aloft is good for, in a sentence. */
const ALOFT_ABOUT: Record<WindLevel['id'], string> = {
	low: 'The flow over the valleys and passes, below most summits: where it meets the mountains it is pushed up, and that is where the snow falls.',
	ridge:
		'Ridge level, what the summits feel and what loads the slopes: snow is moved off the side it comes from onto the other.',
	high: 'The jet stream, which steers the storms: they form and deepen under its bends and fastest streaks, and follow it. Its own colours, as it runs two or three times faster than the wind lower down.'
};

/** Where the wind aloft's frame on screen came from, and what it shows. */
export function aloftSource(level: WindLevel, f: Frame | undefined, units: UnitSystem): string {
	const where = `Wind at ${aloftHeight(level.m, units)} (${level.hpa} hPa), as it blows in the open air above the terrain. ${ALOFT_ABOUT[level.id]}`;
	const from =
		f?.src.north === 'gfs'
			? f.fine
				? " Over the map's area from Environment Canada's RDPS (10 km); beyond it from NOAA's GFS at 1°, coarse but round the world."
				: " From NOAA's GFS at 1°, round the world: coarse, so it shows the pattern rather than the wind over a single range."
			: " From Environment Canada's RDPS (10 km), which covers the whole map's area.";
	return `${where}${from} The colours are its strength and the moving lines drift the way it blows, faster where it's stronger; the isobars, where shown, are the sea-level pressure's at the same time, faint and every 8 hPa so the wind stays clear, the darker one (1012 hPa) dividing the highs from the lows.`;
}

/** Where a frame of one of the loop layers came from, for the map's info panel. */
export function layerSource(
	weather: MapWeather,
	wind: MapWind,
	f: Frame | undefined,
	units: UnitSystem = 'metric',
	long: MapLongRange = 'snow',
	enso: Enso | null = null
): string {
	if (weather === 'longrange')
		return longSource(
			long,
			f?.run,
			!!f && isMonth(f),
			f?.systems ?? [],
			enso,
			f?.src?.beyond === 'nmme'
		);
	if (weather === 'clouds') {
		if (f && !f.past) {
			const north = MODELS[f.src.north ?? ''] ?? f.src.north ?? '';
			const south = MODELS[f.src.south ?? ''] ?? f.src.south ?? '';
			const from =
				north && south && north !== south
					? `${north} in Canada, ${south} in the US`
					: north || south;
			const heights = f.data
				? " Zoomed in, where NOAA's National Blend of Models gives the cloud's top (the US and southern Canada, about 1½ days ahead), summits standing above it show through. An estimate."
				: '';
			return `Forecast cloud cover from ${from}: the thicker the cloud, the greyer.${heights}`;
		}
		return 'GOES-West satellite, GeoColor: true colour by day, infrared with city lights by night (NOAA, CIRA; via NASA GIBS). After it, the forecast cloud cover.';
	}
	const north = MODELS[f?.src.north ?? ''] ?? '';
	const south = MODELS[f?.src.south ?? ''] ?? '';
	const models =
		north && south && north !== south
			? `${north} in Canada, ${south} in the US, blended across the border`
			: north || south;
	const level = weather === 'wind' ? windLevel(wind) : null;
	if (level) return aloftSource(level, f, units);
	if (weather === 'wind') return `Wind gusts near the ground (10 m): ${models}.`;
	if (weather === 'snowlevel') {
		return `Snow level: what falls where, from the snow level (the height where falling snow turns to rain) of ${models}. Snow where the ground stands more than 150 m (500 ft) above it, mix within 150 m of it, rain below; zoomed in, each spot by its own height. The snow level sits below where the air is 32 °F (the temperature layer's line), usually by about 300 m (1,000 ft) and sometimes much more: snow takes a while to melt as it falls into warmer air.`;
	}
	if (weather === 'pressure') {
		if (f?.src.north === 'gefs')
			return "Sea-level pressure past the forecast's 16 days: the average of NOAA's ensemble (GEFS) of 31 runs, to about 5 weeks. The average smooths highs and lows away, so read it as where higher or lower pressure is favoured, not as a storm's track. Isobars every 4 hPa (mb).";
		if (f?.src.north === 'cfs')
			return "Sea-level pressure past 5 weeks: NOAA's climate model (CFS), its four newest runs averaged, to about 2 months. Hardly more than a hint of the season's pattern: where higher or lower pressure might be favoured. Isobars every 4 hPa (mb).";
		return "Sea-level pressure from NOAA's GFS, as weather maps show it: the air's weight brought down to sea level, so highs and lows compare across the mountains. H and L mark the highs and lows with their central pressure; storms form round lows and fair weather sits under highs. Isobars every 4 hPa (mb): the closer they are, the stronger the wind. The bold dark line, 1012 hPa, divides the highs (red lines) from the lows (blue). Tap the map for the pressure at that spot's height.";
	}
	if (weather === 'temp') {
		return `Temperature 2 m above the ground, from ${models}, moved from each model's smoothed ground to the real terrain at 6.5 °C a kilometre: colder on the ridges, warmer in the valleys. Zoomed in, each spot gets the temperature at its own height. An estimate: cold air pooled in valleys (an inversion) isn't in it. Beyond western North America, from NOAA's GFS, a coarser model of the whole world.`;
	}
	return '';
}

/** "Clouds" and the like, for the "Zoom out to see …" note. */
export const WEATHER_WORDS: Record<MapWeather, string> = {
	radar: 'precipitation',
	totals: 'snow totals',
	snowlevel: 'the snow level',
	temp: 'the temperature',
	ocean: 'the ocean temperature',
	wind: 'the wind',
	depth: 'snow on the ground',
	snowfall: 'observed snowfall',
	clouds: 'clouds',
	pressure: 'the air pressure',
	longrange: 'the long range',
	off: ''
};

/** The weather choices, in the order the controls list them: the snow forecast, what's
 *  on the ground, then the bigger picture (wind, pressure and the weeks ahead). */
export const WEATHER_CHOICES: { id: MapWeather; label: string }[] = [
	{ id: 'radar', label: 'Radar & forecast' },
	{ id: 'totals', label: 'Snow total' },
	{ id: 'snowlevel', label: 'Snow level' },
	{ id: 'temp', label: 'Temperature' },
	{ id: 'ocean', label: 'Ocean temperature' },
	{ id: 'clouds', label: 'Clouds' },
	{ id: 'depth', label: 'Snow depth' },
	{ id: 'snowfall', label: 'Observed snow' },
	{ id: 'wind', label: 'Wind' },
	{ id: 'pressure', label: 'Pressure' },
	{ id: 'longrange', label: 'Long range' }
];

// ---- The snow total's continuous slider ------------------------------------------------

/** The windows the slider marks, evenly spaced along it (between them it is continuous):
 *  to 10 days, then 14 days and the end (~16 days, from GFS: milestone 4B). */
export const TOTAL_MARKS = [12, 24, 48, 72, 120, 168, 240, 336];

/** The marks a total's steps reach (the last may stop short of a window: it is the end). */
export function totalMarks(stepHours: number[]): number[] {
	const last = Math.max(0, ...stepHours);
	const marks = TOTAL_MARKS.filter((h) => h <= last);
	if (!marks.length) return last ? [last] : [];
	if (marks[marks.length - 1] < last && last - marks[marks.length - 1] >= 6) marks.push(last);
	return marks;
}

/** Hours at a slider position (0 … marks − 1, the marks evenly spaced). */
export function hoursAt(pos: number, marks: number[]): number {
	if (!marks.length) return 0;
	const p = Math.min(Math.max(pos, 0), marks.length - 1);
	const i = Math.min(Math.floor(p), marks.length - 2);
	if (i < 0) return marks[0];
	return marks[i] + (marks[i + 1] - marks[i]) * (p - i);
}

/** The slider position for a number of hours (hoursAt's inverse). */
export function posAt(hours: number, marks: number[]): number {
	if (marks.length < 2) return 0;
	if (hours <= marks[0]) return 0;
	for (let i = 0; i < marks.length - 1; i++)
		if (hours <= marks[i + 1]) return i + (hours - marks[i]) / (marks[i + 1] - marks[i]);
	return marks.length - 1;
}

/** "Next 18 hours", "Next 2½ days". */
export function totalWords(hours: number): string {
	if (hours < 47.5) return `Next ${Math.round(hours)} hours`;
	const halves = Math.round(hours / 12);
	const whole = Math.floor(halves / 2);
	return `Next ${whole}${halves % 2 ? '½' : ''} days`;
}

/** A mark's tick: "12h", "3d". */
export const markTick = (h: number) => (h < 48 ? `${h}h` : `${Math.round(h / 24)}d`);

// ---- The temperature's continuous slider ----------------------------------------------

/** Hours ahead the temperature slider marks, evenly spaced along it (between them it is
 *  continuous): fine in the first days, coarse beyond, as the snow total's. Past 10 days
 *  (milestone 4B) the end follows: ~16 days. */
export const TEMP_MARKS = [12, 24, 48, 72, 120, 168, 240];
/** The mark where the forecast becomes less certain: playing stops there. */
export const LESS_CERTAIN_H = 240;

/** The temperature slider: its frames' hours from the first, and its marks (hours from the
 *  first frame) with their ticks, from "now" (the first frame) to the last frame. */
export function tempSlider(
	frames: { t: number }[],
	nowS = Date.now() / 1000
): {
	t0: number;
	hours: number[];
	marks: number[];
	ticks: string[];
	/** The 10-day mark's index (playing stops there), or -1 if the frames end by then. */
	stop: number;
} | null {
	if (frames.length < 2) return null;
	const t0 = frames[0].t;
	const hours = frames.map((f) => (f.t - t0) / HOUR);
	const last = hours[hours.length - 1];
	const ahead = (t0 - nowS) / HOUR; // the first frame is up to a few hours ahead
	const marks = [0];
	const ticks = ['Now'];
	let stop = -1;
	for (const h of TEMP_MARKS) {
		const at = h - ahead;
		if (at > marks[marks.length - 1] + 1 && at < last - 6) {
			if (h === LESS_CERTAIN_H) stop = marks.length;
			marks.push(at);
			ticks.push(aheadTick(h));
		}
	}
	marks.push(last);
	ticks.push(aheadTick(Math.round(last + ahead)));
	return { t0, hours, marks, ticks, stop };
}

/** A temperature mark's tick: "12h", then whole days ("1d", "10d"). */
const aheadTick = (h: number) => (h < 24 ? `${h}h` : `${Math.round(h / 24)}d`);

/** "Sun 4 PM" and "forecast · in 26 h" for a time on the temperature slider (to the
 *  nearest hour: between frames the slider slides freely). */
export function tempLabel(t: number, now = Date.now()): { when: string; rel: string } {
	return layerLabel({ t: Math.round(t / HOUR) * HOUR, past: false } as Frame, now);
}

/** "to Fri 4 PM": when a total of so many hours from `start` ends. */
export function totalUntil(start: number, hours: number): string {
	return `to ${dayHour(start + Math.round(hours) * HOUR)}`;
}
