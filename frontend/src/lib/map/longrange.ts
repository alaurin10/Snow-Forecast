// The map's Long range layer: ECMWF's weeks ahead against the usual, from its 46-day
// ensemble (EC46). The server fetches it and draws a picture a week for each view
// (backend snowwatch/longrange.py and maps/layers.py); a tap gets the area's weeks as
// numbers (GET /api/map/point, `long_range`). The colours are palette.py's LONG_SNOW and
// PATTERN: keep them in step.
import type { MapLongRange } from '../prefs.svelte';
import type { Frame } from '../radar';
import type { LongRangeWeek } from '../types.gen';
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
	}
];

/** The index's layer for a view. */
export const longLayer = (view: MapLongRange): string =>
	(LONG_VIEWS.find((v) => v.id === view) ?? LONG_VIEWS[0]).layer;

// ---- Colours ---------------------------------------------------------------------------

/** Snowfall as % of the usual, blended between these on log2(% / 100) (palette.py's
 *  LONG_SNOW): 25 % to 400 %, brown less, blue more, near white close to usual. */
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

/** The snow key's bar, 25 % at the left to 400 % at the right. */
export const LONG_SNOW_GRADIENT = `linear-gradient(90deg, ${LONG_SNOW.map(
	([v, c]) => `${c} ${(((v + 2) / 4) * 100).toFixed(0)}%`
).join(', ')})`;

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
	{ t: 0, p: 2, color: '#3d3f9e', label: 'Cold and wet: snowy' },
	{ t: 1, p: 2, color: '#4f86c6', label: 'Wetter' },
	{ t: 2, p: 2, color: '#1f9e89', label: 'Wet but mild: a high snow line' },
	{ t: 0, p: 1, color: '#86a9e6', label: 'Colder' },
	{ t: 1, p: 1, color: null, label: 'Near usual' },
	{ t: 2, p: 1, color: '#f2b27e', label: 'Milder' },
	{ t: 0, p: 0, color: '#b7acd6', label: 'Cold and dry' },
	{ t: 1, p: 0, color: '#e3cf9f', label: 'Drier' },
	{ t: 2, p: 0, color: '#d9772b', label: 'Warm and dry' }
];
/** The pattern's thresholds: ±0.75 °C, and ±15 % of the usual precipitation. */
export const PATTERN_T_C = 0.75;
export const PATTERN_PRECIP = 0.15;

/** A week's pattern class, as the pictures draw it; null without the numbers. */
export function patternOf(w: LongRangeWeek): PatternCell | null {
	if (w.t_anom_c == null || w.precip_mm == null) return null;
	const usual = w.precip_usual_mm;
	const ratio = usual != null && usual >= 2 ? w.precip_mm / usual : 1;
	const t = w.t_anom_c <= -PATTERN_T_C ? 0 : w.t_anom_c >= PATTERN_T_C ? 2 : 1;
	const p = ratio <= 1 - PATTERN_PRECIP ? 0 : ratio >= 1 + PATTERN_PRECIP ? 2 : 1;
	return PATTERN_CELLS.find((c) => c.t === t && c.p === p) ?? null;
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

/** The slider's label for a week: "Dec 21–27" and "ECMWF · in 2 weeks". */
export function longLabel(f: Frame, now = Date.now()): { when: string; rel: string } {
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

/** Where a frame of the layer came from and how to read it, for the map's info panel. */
export function longSource(view: MapLongRange, run?: number): string {
	const from = `ECMWF's 46-day ensemble (EC46, 101 runs of its model${run ? `, started ${runDay(run)}` : ''}), via Open-Meteo.`;
	const usual =
		'"Usual" is the model\'s own climate: the same forecast re-run for each of the past 20 years.';
	const read =
		'Weeks ahead show the pattern that is favoured, not storms: a lean, more likely than not. Cells are about 36 km across, so it speaks for an area, never a single mountain.';
	if (view === 'pattern')
		return `The storm pattern each week: colder or milder (by ${PATTERN_T_C} °C) and wetter or drier (by ${Math.round(PATTERN_PRECIP * 100)} %) than usual. Indigo is cold and wet (snowy), teal wet but mild (a high snow line), orange warm and dry, lilac cold and dry; lighter shades are one of the two. The colour is as strong as the members are sure. ${from} ${usual} ${read}`;
	return `Snowfall each week (as water) against the usual for that week: blue snowier, brown less snowy. Land only, and blank where little snow usually falls. ${from} ${usual} ${read}`;
}

const signedC = (c: number, units: UnitSystem) => {
	const v = units === 'imperial' ? cToF(c) - 32 : c;
	const shown = Math.abs(v) < 0.05 ? '0' : `${v > 0 ? '+' : '−'}${Math.abs(v).toFixed(1)}`;
	return `${shown} °${units === 'imperial' ? 'F' : 'C'}`;
};

/** "a" or "an" before a number as it's said: an 8, an 11, an 18, an 80–89. */
const article = (n: number) =>
	n === 8 || n === 11 || n === 18 || (n >= 80 && n < 90) ? 'an' : 'a';

/** A share of the usual: "about 94 % of usual". */
export function percentOfUsual(
	mm: number | null,
	usual: number | null,
	min: number
): number | null {
	if (mm == null || usual == null || usual < min) return null;
	return (100 * Math.max(0, mm)) / usual;
}

/** A week at a tapped spot in words: "Snowfall about 94 % of usual · +0.6 °C, a 71 % chance
 *  of milder than usual · pressure 3.8 hPa below usual". */
export function longWeekWords(w: LongRangeWeek, units: UnitSystem): string {
	const parts: string[] = [];
	const snow = percentOfUsual(w.snow_mm, w.snow_usual_mm, 3);
	if (snow != null) parts.push(`snowfall about ${Math.round(snow)} % of usual`);
	else if (w.snow_usual_mm != null) parts.push('little snow usually falls');
	if (w.t_anom_c != null) {
		let t = `${signedC(w.t_anom_c, units)} against the usual`;
		if (w.t_warmer_pct != null) {
			const milder = w.t_warmer_pct >= 50;
			const pct = Math.round(milder ? w.t_warmer_pct : 100 - w.t_warmer_pct);
			t += `, ${article(pct)} ${pct} % chance of ${milder ? 'milder' : 'colder'}`;
		}
		parts.push(t);
	}
	const wet = percentOfUsual(w.precip_mm, w.precip_usual_mm, 2);
	if (wet != null) parts.push(`rain and snow ${Math.round(wet)} % of usual`);
	if (w.msl_anom_hpa != null && Math.abs(w.msl_anom_hpa) >= 0.5) {
		const by = pressureChange(Math.abs(w.msl_anom_hpa), units).replace('+', '');
		parts.push(`pressure ${by} ${w.msl_anom_hpa < 0 ? 'below' : 'above'} usual`);
	}
	const text = parts.join(' · ');
	return text ? text[0].toUpperCase() + text.slice(1) : '';
}
