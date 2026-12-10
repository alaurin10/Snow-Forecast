// The map's Long range layer: ECMWF's weeks ahead against the usual, from its 46-day
// ensemble (EC46), then its months from the seasonal one (SEAS5). The server fetches them
// and draws a picture a week, then a month, for each view (backend snowwatch/longrange.py
// and maps/layers.py); a tap gets the area's weeks and months as numbers (GET
// /api/map/point, `long_range`). The colours are palette.py's LONG_SNOW, PATTERN,
// LONG_TEMP, LONG_PRECIP and LONG_PRESSURE: keep them in step.
import type { MapLongRange } from '../prefs.svelte';
import type { Enso, Frame } from '../radar';
import type { CpcCall, CpcOutlook, CpcSnow, LongRangeMonth, LongRangeWeek } from '../types.gen';
import { cToF, pressureChange, type UnitSystem } from '../units';

const DAY = 86400;
const WEEK = 7 * DAY;
/** The layer opens at the first week starting this far ahead: where the 16-day forecast
 *  ends, about week 3. */
export const OPEN_AHEAD_S = 13 * DAY;

/** A view of the layer: its index layer and its button. */
export interface LongView {
	id: MapLongRange;
	layer: string;
	label: string;
	title: string;
}

export const LONG_VIEWS: LongView[] = [
	{ id: 'snow', layer: 'longsnow', label: 'Snow', title: 'Snowfall against the usual' },
	{
		id: 'pattern',
		layer: 'longpattern',
		label: 'Pattern',
		title: 'Colder or milder, wetter or drier than usual'
	},
	{ id: 'temp', layer: 'longtemp', label: 'Temp', title: 'Temperature against the usual' },
	{
		id: 'precip',
		layer: 'longprecip',
		label: 'Precip',
		title: 'Rain and snow against the usual'
	},
	{
		id: 'pressure',
		layer: 'longpressure',
		label: 'Pressure',
		title: 'Sea-level pressure and wind against the usual'
	},
	{
		id: 'sst',
		layer: 'longsst',
		label: 'Sea temp',
		title: "The sea's surface temperature against the usual, a month at a time (NOAA's models)"
	}
];

/** The index's layer for a view. */
export const longLayer = (view: MapLongRange): string =>
	(LONG_VIEWS.find((v) => v.id === view) ?? LONG_VIEWS[0]).layer;

// ---- Colours ---------------------------------------------------------------------------

/** Snowfall as % of the usual, blended between these on log2(% / 100) (palette.py's
 *  LONG_SNOW): 25% to 400%, brown less, blue more, near white close to usual. */
export const LONG_SNOW: [number, string][] = [
	[-2.0, '#7f3b08'],
	[-1.2, '#b35806'],
	[-0.6, '#e0a35a'],
	[-0.2, '#f1e6d4'],
	[0.2, '#e6eef8'],
	[0.6, '#9ecae1'],
	[1.0, '#4f9bd0'],
	[1.4, '#2a5fb0'],
	[2.0, '#3f007d']
];

const rgb = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const hex = (c: number[]) =>
	`#${c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')}`;

/** The colour of a snowfall's % of usual, as the pictures blend it (held at the ends). */
export function longSnowColor(pct: number): string {
	const v = Math.log2(Math.min(Math.max(pct, 20), 500) / 100);
	const s = LONG_SNOW;
	if (v <= s[0][0]) return s[0][1];
	for (let i = 1; i < s.length; i++) {
		if (v <= s[i][0]) {
			const f = (v - s[i - 1][0]) / (s[i][0] - s[i - 1][0]);
			const a = rgb(s[i - 1][1]);
			const b = rgb(s[i][1]);
			return hex(a.map((x, k) => x + (b[k] - x) * f));
		}
	}
	return s[s.length - 1][1];
}

/** The snow key's bar, 25% at the left to 400% at the right. */
export const LONG_SNOW_GRADIENT = `linear-gradient(90deg, ${LONG_SNOW.map(
	([v, c]) => `${c} ${(((v + 2) / 4) * 100).toFixed(0)}%`
).join(', ')})`;

/** Temperature against the usual, °C (palette.py's LONG_TEMP): blue colder, red milder. */
export const LONG_TEMP: [number, string][] = [
	[-4.0, '#2b2f8c'],
	[-2.5, '#3a6fc0'],
	[-1.2, '#7fb0de'],
	[0.0, '#f2f0ec'],
	[1.2, '#f2a77a'],
	[2.5, '#d6553b'],
	[4.0, '#8c1d2f']
];
/** Rain and snow as % of the usual, on log2(% / 100) (palette.py's LONG_PRECIP): brown
 *  drier, green to blue wetter, 25% to 400%. */
export const LONG_PRECIP: [number, string][] = [
	[-2.0, '#7a4a12'],
	[-1.2, '#b07a2a'],
	[-0.5, '#dcc38a'],
	[0.0, '#efece2'],
	[0.5, '#9fd3a5'],
	[1.2, '#3e9e8e'],
	[2.0, '#1f4f8f']
];
/** Sea-level pressure against the usual, hPa (palette.py's LONG_PRESSURE): blue lower
 *  (stormier), red higher. */
export const LONG_PRESSURE: [number, string][] = [
	[-12.0, '#2a3b8f'],
	[-6.0, '#4f7cc4'],
	[-2.0, '#a9c4e6'],
	[0.0, '#f2f0ec'],
	[2.0, '#ecb9a3'],
	[6.0, '#d06a4f'],
	[12.0, '#8a2433']
];
/** The pressure's lines against the usual, every so many hPa (palette.py's
 *  LONG_PRESSURE_EVERY). */
export const LONG_LINES_HPA = 2;
/** The wind against the usual: its lines' fastest, and still below the calm. */
export const LONG_WIND_TOP_KMH = 8;
export const LONG_WIND_CALM_KMH = 1;

/** The storm pattern's nine classes (palette.py's PATTERN): the temperature colder (0),
 *  near (1) or milder (2) than usual, the precipitation drier (0), near (1) or wetter (2).
 *  Near both is clear. */
export interface PatternCell {
	t: 0 | 1 | 2;
	p: 0 | 1 | 2;
	color: string | null;
	label: string;
}

export const PATTERN_CELLS: PatternCell[] = [
	{ t: 0, p: 2, color: '#2142a2', label: 'Cold and wet: snowy' },
	{ t: 1, p: 2, color: '#16ba7a', label: 'Wetter' },
	{ t: 2, p: 2, color: '#00785e', label: 'Wet but mild: a high snow line' },
	{ t: 0, p: 1, color: '#74c5fa', label: 'Colder' },
	{ t: 1, p: 1, color: null, label: 'Near usual' },
	{ t: 2, p: 1, color: '#eadb35', label: 'Milder' },
	{ t: 0, p: 0, color: '#9759c3', label: 'Cold and dry' },
	{ t: 1, p: 0, color: '#ec8014', label: 'Drier' },
	{ t: 2, p: 0, color: '#c52321', label: 'Warm and dry' }
];
/** The key's groups, by temperature, each from wet to dry. */
const PATTERN_GROUPS: { t: 0 | 1 | 2; name: string }[] = [
	{ t: 0, name: 'Colder than usual' },
	{ t: 1, name: 'Usual warmth' },
	{ t: 2, name: 'Milder than usual' }
];
/** The pattern's thresholds: ±0.75 °C, and ±15% of the usual precipitation. */
export const PATTERN_T_C = 0.75;
export const PATTERN_PRECIP = 0.15;

/** A week's or month's pattern class, as the pictures draw it; null without the numbers. */
export function patternOf(w: LongRangeWeek | LongRangeMonth): PatternCell | null {
	if (w.t_anom_c == null || w.precip_mm == null) return null;
	const usual = w.precip_usual_mm;
	const ratio = usual != null && usual >= 2 ? w.precip_mm / usual : 1;
	const t = w.t_anom_c <= -PATTERN_T_C ? 0 : w.t_anom_c >= PATTERN_T_C ? 2 : 1;
	const p = ratio <= 1 - PATTERN_PRECIP ? 0 : ratio >= 1 + PATTERN_PRECIP ? 2 : 1;
	return PATTERN_CELLS.find((c) => c.t === t && c.p === p) ?? null;
}

// ---- The legend box ---------------------------------------------------------------------

/** A ramp's colour at a value, as the pictures blend it (held at the ends). */
export function rampColor(ramp: [number, string][], v: number): string {
	if (v <= ramp[0][0]) return ramp[0][1];
	for (let i = 1; i < ramp.length; i++) {
		if (v <= ramp[i][0]) {
			const f = (v - ramp[i - 1][0]) / (ramp[i][0] - ramp[i - 1][0]);
			const a = rgb(ramp[i - 1][1]);
			const b = rgb(ramp[i][1]);
			return hex(a.map((x, k) => x + (b[k] - x) * f));
		}
	}
	return ramp[ramp.length - 1][1];
}

/** One line of the legend box: a swatch (null: clear, the map shows through), its value
 *  and what it means. */
export interface LegendRow {
	color: string | null;
	label: string;
	note?: string;
	/** A heading over the rows from here on (the pattern's, by temperature). */
	group?: string;
}

export interface LongLegend {
	title: string;
	rows: LegendRow[];
}

/** A view's full key, for the map's (i) panel: every colour in words, most above usual at
 *  the top (the rest is in the layer's words, longWeekWords). */
export function longLegend(view: MapLongRange, units: UnitSystem): LongLegend {
	const usual: LegendRow = { color: null, label: 'Usual', note: 'clear' };
	if (view === 'pattern')
		return {
			title: 'Storm pattern vs usual',
			rows: [
				...PATTERN_GROUPS.flatMap(({ t, name }) =>
					PATTERN_CELLS.filter((c) => c.t === t && c.color)
						.sort((a, b) => b.p - a.p)
						.map((c, i) => ({ color: c.color, label: c.label, ...(i ? {} : { group: name }) }))
				),
				{ color: null, label: 'Near usual', note: 'clear' }
			]
		};
	if (view === 'temp') {
		const deg = (c: number) => {
			const v = units === 'imperial' ? Math.round(c * 1.8) : c;
			return `${c > 0 ? '+' : '−'}${Math.abs(v)} °${units === 'imperial' ? 'F' : 'C'}`;
		};
		return {
			title: 'Temperature vs usual',
			rows: [4, 2.5, 1.2, 0, -1.2, -2.5, -4].map((c) =>
				c === 0
					? usual
					: {
							color: rampColor(LONG_TEMP, c),
							label: deg(c),
							...(c === 4 ? { note: 'milder' } : c === -4 ? { note: 'colder' } : {})
						}
			)
		};
	}
	if (view === 'sst') {
		const deg = (c: number) => {
			const v = units === 'imperial' ? Math.round(c * 1.8) : c;
			return `${c > 0 ? '+' : '−'}${Math.abs(v)} °${units === 'imperial' ? 'F' : 'C'}`;
		};
		return {
			title: 'Sea temperature vs usual',
			rows: [
				...[4, 2.5, 1.2, 0, -1.2, -2.5, -4].map((c) =>
					c === 0
						? usual
						: {
								color: rampColor(LONG_TEMP, c),
								label: deg(c),
								...(c === 4 ? { note: 'warmer' } : c === -4 ? { note: 'cooler' } : {})
							}
				),
				{ color: null, label: 'Land and sea ice', note: 'clear' }
			]
		};
	}
	if (view === 'pressure')
		return {
			title: 'Pressure vs usual',
			rows: [12, 6, 2, 0, -2, -6, -12].map((h) =>
				h === 0
					? usual
					: {
							color: rampColor(LONG_PRESSURE, h),
							label: pressureChange(h, units),
							...(h === 12 ? { note: 'fair' } : h === -12 ? { note: 'stormy' } : {})
						}
			)
		};
	const wet = view === 'precip';
	const pcts = wet ? [400, 230, 140, 100, 70, 45, 25] : [400, 260, 200, 150, 100, 66, 44, 25];
	return {
		title: wet ? 'Rain & snow vs usual' : 'Snowfall vs usual',
		rows: pcts.map((p) => {
			if (p === 100) return wet ? usual : { color: longSnowColor(100), label: 'Usual' };
			const top = p === 400 ? (wet ? 'much wetter' : 'much snowier') : undefined;
			const bottom = p === 25 ? (wet ? 'much drier' : 'much less') : undefined;
			return {
				color: wet ? rampColor(LONG_PRECIP, Math.log2(p / 100)) : longSnowColor(p),
				label: `${p}%`,
				...(top || bottom ? { note: top ?? bottom } : {})
			};
		})
	};
}

// ---- Weeks -----------------------------------------------------------------------------

const md = (d: Date, month: boolean) =>
	d.toLocaleDateString('en-US', {
		...(month ? { month: 'short' } : {}),
		day: 'numeric',
		timeZone: 'UTC'
	});

/** "Dec 21–27", "Dec 28 – Jan 3": a week from its Monday (00 UTC). */
export function weekSpan(t: number): string {
	const a = new Date(t * 1000);
	const b = new Date((t + 6 * DAY) * 1000);
	return a.getUTCMonth() === b.getUTCMonth()
		? `${md(a, true)}–${md(b, false)}`
		: `${md(a, true)} – ${md(b, true)}`;
}

/** The Monday (00 UTC) of the week holding a time. */
const mondayOf = (s: number) => {
	const day = Math.floor(s / DAY);
	return (day - ((day + 3) % 7)) * DAY; // 1 Jan 1970 was a Thursday
};

/** "this week", "next week", "in 3 weeks". */
export function weeksAhead(t: number, nowS: number): string {
	const n = Math.round((t - mondayOf(nowS)) / WEEK);
	if (n <= 0) return 'this week';
	if (n === 1) return 'next week';
	return `in ${n} weeks`;
}

// ---- Months ----------------------------------------------------------------------------

/** Whether a frame is a month (SEAS5's, or NOAA's alone for the sea), else one of EC46's
 *  weeks. */
export const isMonth = (f: { src?: Record<string, string> }) =>
	f.src?.north === 'seas5' || f.src?.north === 'nmme';

/** "February", or "January 2028" when it isn't this year or next. */
export function monthName(t: number, nowS = Date.now() / 1000): string {
	const d = new Date(t * 1000);
	const far = d.getUTCFullYear() > new Date(nowS * 1000).getUTCFullYear() + 1;
	return d.toLocaleDateString('en-US', {
		month: 'long',
		...(far ? { year: 'numeric' } : {}),
		timeZone: 'UTC'
	});
}

/** "Feb": a month's slider tick. */
export const monthTick = (t: number) =>
	new Date(t * 1000).toLocaleDateString('en-US', { month: 'short', timeZone: 'UTC' });

/** "next month", "in 3 months". */
export function monthsAhead(t: number, nowS: number): string {
	const a = new Date(nowS * 1000);
	const b = new Date(t * 1000);
	const n = (b.getUTCFullYear() - a.getUTCFullYear()) * 12 + b.getUTCMonth() - a.getUTCMonth();
	if (n <= 0) return 'this month';
	if (n === 1) return 'next month';
	return `in ${n} months`;
}

// ---- The seasonal models beside SEAS5 ---------------------------------------------------

/** NMME's models by the index's key (backend snowwatch/nmme.py `key`): who runs each. */
const NMME_NAMES: Record<string, string> = {
	'nmme-cfsv2': "NOAA's CFSv2",
	'nmme-canesm5': "Environment Canada's CanESM5",
	'nmme-gem52nemo': "Environment Canada's GEM5.2-NEMO",
	'nmme-gem5nemo': "Environment Canada's GEM5-NEMO",
	'nmme-ccsm4': "NCAR's CCSM4",
	'nmme-cesm1': "NCAR's CESM1",
	'nmme-geoss2s': "NASA's GEOS-S2S",
	'nmme-spear': "NOAA GFDL's SPEAR"
};

/** A model beside SEAS5 in words: "NOAA's CFSv2". */
export const systemName = (key: string) => NMME_NAMES[key] ?? key.replace(/^nmme-/, '');

/** "a, b and c". */
const listed = (xs: string[]) =>
	xs.length < 2 ? (xs[0] ?? '') : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`;

/** The slider's label for a week, "Dec 21–27" and "ECMWF · in 2 weeks", or a month,
 *  "February" and "ECMWF · in 2 months" ("6 models · in 2 months" with NMME's beside
 *  SEAS5, "5 models" for NOAA's alone). */
export function longLabel(f: Frame, now = Date.now()): { when: string; rel: string } {
	if (isMonth(f)) {
		const n = (f.systems?.length ?? 0) + (f.src?.north === 'seas5' ? 1 : 0);
		return {
			when: monthName(f.t, now / 1000),
			rel: `${f.systems?.length ? `${n} models` : 'ECMWF'} · ${monthsAhead(f.t, now / 1000)}`
		};
	}
	return { when: weekSpan(f.t), rel: `ECMWF · ${weeksAhead(f.t, now / 1000)}` };
}

/** The frame the layer opens at: the first week starting OPEN_AHEAD_S or more ahead (where
 *  the forecast ends), else the last. */
export function openingFrame(frames: { t: number }[], nowS = Date.now() / 1000): number {
	if (!frames.length) return -1;
	const i = frames.findIndex((f) => f.t >= nowS + OPEN_AHEAD_S);
	return i >= 0 ? i : frames.length - 1;
}

// ---- Words -----------------------------------------------------------------------------

const runDay = (run: number | undefined) =>
	run
		? new Date(run * 1000).toLocaleDateString('en-US', {
				month: 'short',
				day: 'numeric',
				timeZone: 'UTC'
			})
		: '';

/** What El Niño and La Niña winters usually bring to the West, in a sentence. */
const ENSO_LEAN: Record<'el_nino' | 'la_nina', string> = {
	el_nino:
		'El Niño winters often lean milder and drier across the Pacific Northwest, BC and the northern Rockies, and wetter across California and the southern US.',
	la_nina:
		'La Niña winters often lean colder and snowier across the Pacific Northwest, BC and the northern Rockies, and drier across the southern US.'
};

/** NOAA's El Niño / La Niña status in a few sentences, or '' when neither is on. */
export function ensoWords(enso: Enso | null | undefined): string {
	if (!enso?.phase) return '';
	const day = enso.issued
		? ` (${new Date(`${enso.issued}T00:00:00Z`).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })})`
		: '';
	return `NOAA: ${enso.status}${day}. ${enso.synopsis} ${ENSO_LEAN[enso.phase]}`;
}

/** Where a frame of the layer came from and how to read it, for the map's info panel: a
 *  month's other seasonal models beside SEAS5 (`systems`, by key) and the El Niño / La
 *  Niña status at the end. */
export function longSource(
	view: MapLongRange,
	run?: number,
	month = false,
	systems: string[] = [],
	enso: Enso | null = null,
	beyond = false
): string {
	if (view === 'sst') return seaSource(systems, enso);
	const together = month && systems.length > 0 && view !== 'snow' && view !== 'pressure';
	const seas5 = `ECMWF's seasonal forecast (SEAS5, 51 runs of its model${run ? `, started ${runDay(run)}` : ''}), via Open-Meteo`;
	const from = together
		? `${systems.length + 1} seasonal models together: ${seas5}, and from NOAA's North American Multi-Model Ensemble ${listed(systems.map(systemName))}; for the months after the 46-day ensemble's weeks.`
		: month
			? `${seas5}, for the months after the 46-day ensemble's weeks.`
			: `ECMWF's 46-day ensemble (EC46, 101 runs of its model${run ? `, started ${runDay(run)}` : ''}), via Open-Meteo; then its seasonal forecast (SEAS5) a month at a time.`;
	const usual = together
		? '"Usual" is each model\'s own climate, from its re-runs of past years.'
		: month
			? '"Usual" is the model\'s own climate, from its re-runs of past years.'
			: '"Usual" is the model\'s own climate: the same forecast re-run for each of the past 20 years.';
	const read = month
		? "A month ahead is a lean at most: a season's tilt, right somewhat more often than chance. Cells are about 36 km across, so it speaks for an area, never a single mountain."
		: 'Weeks ahead show the pattern that is favoured, not storms: a lean, more likely than not. Cells are about 36 km across, so it speaks for an area, never a single mountain.';
	const each = month ? 'each month' : 'each week';
	const sure = together
		? `The colour is their average, as strong as they agree: full where all ${systems.length + 1} lean the same way, faint where they split.${beyond ? " Out over the ocean, past ECMWF's area, NOAA's models go on alone." : ''}`
		: month
			? 'SEAS5 gives no chances, so its months are one strength throughout.'
			: 'The colour is as strong as the members are sure.';
	const tail = ensoWords(enso);
	return `${longSourceBody(view, each, sure, from, usual, read)}${tail ? ` ${tail}` : ''}`;
}

/** The sea's temperature in the info panel: NOAA's models alone. */
function seaSource(systems: string[], enso: Enso | null): string {
	const n = systems.length;
	const from = n
		? `${n} seasonal models from NOAA's North American Multi-Model Ensemble: ${listed(systems.map(systemName))}.`
		: "Seasonal models from NOAA's North American Multi-Model Ensemble.";
	const tail = ensoWords(enso);
	return `The sea's surface temperature each month against the usual: red warmer, blue cooler, clear within a few tenths of a degree of it, and over land and sea ice. The colour is their average, as strong as they agree: full where all ${n || 'the models'} lean the same way, faint where they split. ${from} "Usual" is each model's own climate, from its re-runs of past years. Warm water leans the air over it and downwind milder and wetter, cool water the other way; El Niño is the warm band along the equator. A month ahead is a lean at most, and cells are about 100 km across.${tail ? ` ${tail}` : ''}`;
}

function longSourceBody(
	view: MapLongRange,
	each: string,
	sure: string,
	from: string,
	usual: string,
	read: string
): string {
	if (view === 'pattern')
		return `The storm pattern ${each}: colder or milder (by ${PATTERN_T_C} °C) and wetter or drier (by ${Math.round(PATTERN_PRECIP * 100)}%) than usual. Deep blue is cold and wet (snowy), sky blue colder, purple cold and dry; green wetter, orange drier; dark green wet but mild (a high snow line), yellow milder, red warm and dry. ${sure} ${from} ${usual} ${read}`;
	if (view === 'temp')
		return `The temperature 2 m above the ground ${each} against the usual: blue colder, red milder, clear within a few tenths of a degree of it. ${sure} ${from} ${usual} ${read}`;
	if (view === 'precip')
		return `Rain and snow together ${each} (as water) against the usual: green and blue wetter, brown drier, clear close to usual and where little usually falls. ${sure} ${from} ${usual} ${read}`;
	if (view === 'pressure')
		return `Sea-level pressure ${each} against the usual: blue lower, where storms are favoured, red higher, where fair weather is. Lines every ${LONG_LINES_HPA} hPa (mb) away from usual, dashed below it, the usual itself bold; the moving lines are the wind against the usual, the way the pattern leans to blow (from the south ahead of a low, from the north behind it). ${from} ${usual} ${read}`;
	return `Snowfall ${each} (as water) against the usual: blue snowier, brown less snowy. Land only, and blank where little snow usually falls. ${from} ${usual} ${read}`;
}

/** A month's models together in words: "6 models: +1.4 °C on average, 5 of 6 milder;
 *  rain and snow 85% of usual, 4 of 6 drier". '' without NMME's. */
export function monthModelsWords(m: LongRangeMonth, units: UnitSystem): string {
	const systems = m.systems ?? [];
	if (!systems.length) return '';
	const all = [m, ...systems];
	const n = all.length;
	const parts: string[] = [];
	const ts = all.map((x) => x.t_anom_c).filter((v): v is number => v != null);
	if (ts.length >= 3) {
		const avg = ts.reduce((a, b) => a + b, 0) / ts.length;
		const up = ts.filter((v) => v >= 0.25).length;
		const down = ts.filter((v) => v <= -0.25).length;
		const lean =
			Math.max(up, down) > ts.length / 2
				? `${Math.max(up, down)} of ${ts.length} ${up >= down ? 'milder' : 'colder'}`
				: 'split';
		parts.push(`${signedC(avg, units)} on average, ${lean}`);
	}
	const shares = all
		.map((x) => percentOfUsual(x.precip_mm, x.precip_usual_mm, 2))
		.filter((v): v is number => v != null && v > 0)
		.map((v) => Math.log2(Math.min(Math.max(v, 20), 500) / 100));
	if (shares.length >= 3) {
		const avg = 100 * 2 ** (shares.reduce((a, b) => a + b, 0) / shares.length);
		const up = shares.filter((v) => v >= 0.1).length;
		const down = shares.filter((v) => v <= -0.1).length;
		const lean =
			Math.max(up, down) > shares.length / 2
				? `${Math.max(up, down)} of ${shares.length} ${up >= down ? 'wetter' : 'drier'}`
				: 'split';
		parts.push(`rain and snow ${Math.round(avg)}% of usual, ${lean}`);
	}
	return parts.length ? `${n} models: ${parts.join('; ')}` : '';
}

// ---- NOAA's forecasters (CPC) ------------------------------------------------------------

const isoDay = (d: string) => new Date(`${d}T00:00:00Z`);

/** "Dec 15–21", "Dec 28 – Jan 3": a span of days given as ISO dates. */
export function daySpan(start: string, end: string): string {
	const a = isoDay(start);
	const b = isoDay(end);
	return a.getUTCMonth() === b.getUTCMonth()
		? `${md(a, true)}–${md(b, false)}`
		: `${md(a, true)} – ${md(b, true)}`;
}

function cpcCall(c: CpcCall | null, warm: string, cold: string): string | null {
	if (!c) return null;
	if (c.cat === 'equal')
		return `${cold.startsWith('dri') ? 'wet or dry' : 'mild or cold'}: equal chances`;
	if (c.cat === 'normal') return `${c.prob}% chance of near usual`;
	return `${c.prob}% chance of ${c.cat === 'above' ? warm : cold}`;
}

/** One of CPC's outlooks at a spot in words: "50% chance of milder than usual · 40 %
 *  chance of wetter". */
export function cpcWords(o: CpcOutlook): string {
	const t = cpcCall(o.temp, 'milder than usual', 'colder than usual');
	const p = cpcCall(o.precip, 'wetter', 'drier');
	const text = [t, p].filter(Boolean).join(' · ');
	return text ? text[0].toUpperCase() + text.slice(1) : '';
}

/** One of CPC's calls as a short value: "Milder 50%", "Drier 40%", "Usual 40%", "Even". */
export function cpcShort(c: CpcCall | null, kind: 'temp' | 'precip'): string | null {
	if (!c) return null;
	if (c.cat === 'equal') return 'Even';
	if (c.cat === 'normal') return `Usual ${c.prob}%`;
	const word =
		kind === 'temp'
			? c.cat === 'above'
				? 'Milder'
				: 'Colder'
			: c.cat === 'above'
				? 'Wetter'
				: 'Drier';
	return `${word} ${c.prob}%`;
}

/** One of CPC's outlooks as short values: "Milder 50% · Drier 40%". */
export const cpcValues = (o: CpcOutlook) =>
	[cpcShort(o.temp, 'temp'), cpcShort(o.precip, 'precip')].filter(Boolean).join(' · ');

/** A heavy-snow risk in words: "Slight risk of heavy snow, Dec 17–21". */
export const cpcSnowWords = (s: CpcSnow) =>
	`${s.risk[0].toUpperCase()}${s.risk.slice(1)} risk of heavy snow, ${daySpan(s.start, s.end)}`;

const signedC = (c: number, units: UnitSystem) => {
	const v = units === 'imperial' ? cToF(c) - 32 : c;
	const shown = Math.abs(v) < 0.05 ? '0' : `${v > 0 ? '+' : '−'}${Math.abs(v).toFixed(1)}`;
	return `${shown} °${units === 'imperial' ? 'F' : 'C'}`;
};

/** "a" or "an" before a number as it's said: an 8, an 11, an 18, an 80–89. */
const article = (n: number) =>
	n === 8 || n === 11 || n === 18 || (n >= 80 && n < 90) ? 'an' : 'a';

/** A share of the usual: "about 94% of usual". */
export function percentOfUsual(
	mm: number | null,
	usual: number | null,
	min: number
): number | null {
	if (mm == null || usual == null || usual < min) return null;
	return (100 * Math.max(0, mm)) / usual;
}

/** A week or month at a tapped spot in words: "Snowfall about 94% of usual · +0.6 °C, a
 *  71% chance of milder than usual · pressure 3.8 hPa below usual" (a month has no
 *  chances). */
export function longWeekWords(w: LongRangeWeek | LongRangeMonth, units: UnitSystem): string {
	const parts: string[] = [];
	const snow = percentOfUsual(w.snow_mm, w.snow_usual_mm, 3);
	if (snow != null) parts.push(`snowfall about ${Math.round(snow)}% of usual`);
	else if (w.snow_usual_mm != null) parts.push('little snow usually falls');
	if (w.t_anom_c != null) {
		let t = `${signedC(w.t_anom_c, units)} against the usual`;
		if ('t_warmer_pct' in w && w.t_warmer_pct != null) {
			const milder = w.t_warmer_pct >= 50;
			const pct = Math.round(milder ? w.t_warmer_pct : 100 - w.t_warmer_pct);
			t += `, ${article(pct)} ${pct}% chance of ${milder ? 'milder' : 'colder'}`;
		}
		parts.push(t);
	}
	const wet = percentOfUsual(w.precip_mm, w.precip_usual_mm, 2);
	if (wet != null) parts.push(`rain and snow ${Math.round(wet)}% of usual`);
	if (w.msl_anom_hpa != null && Math.abs(w.msl_anom_hpa) >= 0.5) {
		const by = pressureChange(Math.abs(w.msl_anom_hpa), units).replace('+', '');
		parts.push(`pressure ${by} ${w.msl_anom_hpa < 0 ? 'below' : 'above'} usual`);
	}
	if ('systems' in w) {
		const together = monthModelsWords(w, units);
		if (together) parts.push(together);
	}
	const text = parts.join(' · ');
	return text ? text[0].toUpperCase() + text.slice(1) : '';
}

// ---- A week or month at a tapped spot, as the chosen view shows it ---------------------

/** Dark or light text, whichever reads on a fill (white below a mid luminance). */
export function inkOn(fill: string): string {
	if (!/^#[0-9a-f]{6}$/i.test(fill)) return 'var(--text)';
	const [r, g, b] = rgb(fill).map((c) => {
		const s = c / 255;
		return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
	});
	return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.24 ? '#fff' : '#1b1d24';
}

/** A pattern cell's name in a word or two, by temperature then precipitation. */
const PATTERN_SHORT = [
	['Cold dry', 'Cold', 'Cold wet'],
	['Dry', 'Usual', 'Wet'],
	['Mild dry', 'Mild', 'Mild wet']
];

/** A week's or month's cell for a view: its value, short, and its colour as the map
 *  draws it (null: no number, or the pattern near usual). */
export function longCell(
	w: LongRangeWeek | LongRangeMonth,
	view: MapLongRange,
	units: UnitSystem
): { text: string; color: string | null } {
	const none = { text: '–', color: null };
	if (view === 'temp' || view === 'sst') {
		if (w.t_anom_c == null) return none;
		const v = units === 'imperial' ? w.t_anom_c * 1.8 : w.t_anom_c;
		const r = Math.round(v);
		return {
			text: r === 0 ? '0°' : `${r > 0 ? '+' : '−'}${Math.abs(r)}°`,
			color: rampColor(LONG_TEMP, w.t_anom_c)
		};
	}
	if (view === 'precip') {
		const pct = percentOfUsual(w.precip_mm, w.precip_usual_mm, 2);
		if (pct == null) return none;
		return {
			text: `${Math.round(pct)}%`,
			color: rampColor(LONG_PRECIP, Math.log2(Math.min(Math.max(pct, 25), 400) / 100))
		};
	}
	if (view === 'pressure') {
		if (w.msl_anom_hpa == null) return none;
		const by = pressureChange(w.msl_anom_hpa, units).replace(/\s\S+$/, '');
		return { text: by, color: rampColor(LONG_PRESSURE, w.msl_anom_hpa) };
	}
	if (view === 'pattern') {
		const cell = patternOf(w);
		if (!cell) return none;
		return { text: PATTERN_SHORT[cell.t][cell.p], color: cell.color };
	}
	const pct = percentOfUsual(w.snow_mm, w.snow_usual_mm, 3);
	return pct == null ? none : { text: `${Math.round(pct)}%`, color: longSnowColor(pct) };
}

/** The cells' caption for a view. */
export const LONG_CELL_CAPTION: Record<MapLongRange, string> = {
	snow: 'Snow, % of usual',
	pattern: 'Pattern',
	temp: 'Temp vs usual',
	precip: 'Precip, % of usual',
	pressure: 'Pressure vs usual',
	sst: 'Temp vs usual'
};

/** A view's key in the bottom panel's one row: its colours as a bar with the two ends'
 *  values (or, for the pattern, the nine classes as a grid, colder to milder and wetter
 *  at the top). */
export interface LongKey {
	title: string;
	ramp?: { gradient: string; lo: string; hi: string };
	pattern?: PatternCell[][];
}

export function longKey(view: MapLongRange, units: UnitSystem): LongKey {
	const full = longLegend(view, units);
	if (view === 'pattern')
		return {
			title: full.title,
			pattern: ([2, 1, 0] as const).map((p) =>
				([0, 1, 2] as const).map((t) => PATTERN_CELLS.find((c) => c.t === t && c.p === p)!)
			)
		};
	const steps = full.rows.filter((r) => r.label !== 'Land and sea ice').reverse();
	const color = (r: LegendRow) => r.color ?? '#f2f0ec';
	const gradient = `linear-gradient(90deg, ${steps.map(color).join(', ')})`;
	// "+4 °C" → "+4°"; "+12 hPa" keeps its unit at the top end only.
	const bare = (l: string) => l.replace(/ °[CF]$/, '°').replace(/ (hPa|mb|inHg|mmHg|kPa)$/, '');
	const lo = bare(steps[0].label);
	const hi = view === 'pressure' ? steps.at(-1)!.label : bare(steps.at(-1)!.label);
	return { title: full.title, ramp: { gradient, lo, hi } };
}
