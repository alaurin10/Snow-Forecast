// Data for the all-in-one forecast chart: the band's hourly series grouped into
// steps whose size follows the chosen range (hourly for a day, day and night
// halves for 10+ days). Values stay metric; the chart converts for display.
import type { HourlyOut } from '../types.gen';
import { HEAVY_CM, type PrecipKind } from '../daybars';
import { hourOf } from '../time';

export type Metric = 'precip' | 'slr' | 'temp' | 'wind' | 'cloud' | 'fl';
/** The range buttons. The chart's strip can also show any whole number of days between. */
export const RANGES = [1, 3, 5, 10, 15] as const;
/** Snow-to-liquid ratio used to show rain on the snow scale. */
export const SLR = 10;
/** Days shown: one of the buttons, or any whole number of days from 1 to 15 (15 runs to
 *  the end of the data). */
export type Range = number;
/** Hours per step for a number of days: hourly for one day, then 3, 6 and 12 hours. */
export function stepHours(days: number): number {
	return days <= 1 ? 1 : days <= 3 ? 3 : days <= 5 ? 6 : 12;
}
/** Hours per step for each range button (stepHours, spelled out for the buttons). */
export const STEP: Record<number, number> = { 1: 1, 3: 3, 5: 6, 10: 12, 15: 12 };

export interface Step {
	/** Index of the step's first hour in the hourly arrays. */
	i0: number;
	t: string;
	hours: number;
	night: boolean;
	/**
	 * All precipitation as snow depth (cm): snow as it falls, rain at the snow it would
	 * make at 10:1. One scale, in inches of snow, for every bar.
	 */
	precip: number;
	kind: PrecipKind;
	/** Snow depth (cm) and rain as liquid (cm), kept apart because their inches differ. */
	snow: number;
	rain: number;

	/** Running total of snow (cm) from the chart's first step. */
	cum: number;
	temp: number | null;
	/** Day halves of 12 h steps show the high, nights the low. */
	tempKind: 'mean' | 'high' | 'low';
	/** Spread across the weather models (the range band on the chart). */
	tempLo: number | null;
	tempHi: number | null;
	flLo: number | null;
	flHi: number | null;
	/** Snow-to-liquid ratio (e.g. 11 for 11:1) from the temperature; null when too warm. */
	slr: number | null;
	/** Highest chance of precipitation in the step (%). */
	pop: number | null;
	/** Cloud cover by height (%): low below about 3 km, mid 3–8 km, high above. */
	cloudLow: number | null;
	cloudMid: number | null;
	cloudHigh: number | null;
	wind: number | null;
	gust: number | null;
	dir: number | null;
	cloud: number | null;
	fl: number | null;
	/** Snow level (m): wet-bulb based with a self-hosted server, else freezing level − 305 m. */
	snowLevel: number | null;
	/** Wet-bulb temperature (°C), aggregated like `temp`; null without a self-hosted server. */
	wetbulb: number | null;
	/** Freezing rain or sleet in some hour of the step (freezing rain wins). */
	frz: 'freezing_rain' | 'sleet' | null;
}

/** The longest range runs to the end of the data (milestone 4B: 16 days of forecast,
 *  today and the next 15). It's offered once the data reaches this far, so a forecast
 *  ending a little short of 15 days out (late in the evening, the end of day 16 is
 *  barely 15 days away) still has it. */
export const LAST_RANGE_MIN_H = 348;

/** Ranges the data can fill. */
export function availableRanges(hours: number): Range[] {
	return RANGES.filter((r) => (r === 15 ? hours >= LAST_RANGE_MIN_H : r * 24 <= hours));
}

const num = (v: number | null | undefined): v is number => v !== null && v !== undefined;
const mean = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
const max = (xs: number[]) => (xs.length ? Math.max(...xs) : null);
const min = (xs: number[]) => (xs.length ? Math.min(...xs) : null);

/** The model range for a step's temperature: the spread of the highs, the lows, or the means. */
function band(lo: number[], hi: number[], kind: Step['tempKind']) {
	const f = kind === 'high' ? max : kind === 'low' ? min : mean;
	return { tempLo: f(lo), tempHi: f(hi) };
}

/**
 * Steps for a range. With `all`, the steps run to the end of the data instead of stopping
 * at the range, so a chart can show any window of them at the range's step size.
 */
export function buildSteps(h: HourlyOut, range: Range, all = false): Step[] {
	const step = stepHours(range);
	const len = h.t.length;
	// Start on a clean boundary: any hour, every 3 or 6 h from midnight, or 6 AM / 6 PM.
	const aligned = (i: number) => {
		const hr = hourOf(h.t[i]);
		return step === 1 || (step === 12 ? hr % 12 === 6 : hr % step === 0);
	};
	let start = 0;
	while (start < len && !aligned(start)) start++;
	const fits = Math.floor((len - start) / step);
	// The 15-day range shows everything to the end of the data.
	const n = all || range === 15 ? fits : Math.min((range * 24) / step, fits);
	const steps: Step[] = [];
	let cum = 0;
	for (let k = 0; k < n; k++) {
		const i0 = start + k * step;
		const idx = Array.from({ length: step }, (_, j) => i0 + j);
		const mid = i0 + Math.floor(step / 2);
		// One type per step, from how much of the snow-equivalent total is rain:
		// under a fifth is snow, over four fifths is rain, anything between is mixed.
		let snow = 0;
		let rainCm = 0;
		for (const i of idx) {
			snow += h.snow_cm[i] ?? 0;
			rainCm += (h.rain_mm[i] ?? 0) / 10;
		}
		cum += snow;
		const asSnow = snow + rainCm * SLR;
		const rainShare = asSnow > 0 ? (rainCm * SLR) / asSnow : 0;
		let kind: PrecipKind =
			asSnow < 0.05 ? 'none' : rainShare < 0.2 ? 'snow' : rainShare > 0.8 ? 'rain' : 'mix';
		// Orange is for a bar that is itself 6+ in of snow, not every bar on a snowy day.
		if (kind === 'snow' && snow >= HEAVY_CM) kind = 'heavy';
		const temps = idx.map((i) => h.temp_c[i]).filter(num);
		const wbs = idx.map((i) => h.wetbulb_c?.[i]).filter(num);
		const frzs = idx.map((i) => h.frz?.[i]);
		const night = h.is_day[mid] === 0;
		const tempKind = step === 12 ? (night ? 'low' : 'high') : 'mean';
		steps.push({
			i0,
			t: h.t[i0],
			hours: step,
			night,
			precip: asSnow,
			kind,
			snow,
			rain: rainCm,
			cum,
			temp: tempKind === 'high' ? max(temps) : tempKind === 'low' ? min(temps) : mean(temps),
			tempKind,
			...band(
				idx.map((i) => h.temp_lo?.[i]).filter(num),
				idx.map((i) => h.temp_hi?.[i]).filter(num),
				tempKind
			),
			flLo: mean(idx.map((i) => h.fl_lo?.[i]).filter(num)),
			flHi: mean(idx.map((i) => h.fl_hi?.[i]).filter(num)),
			pop: max(idx.map((i) => h.pop?.[i]).filter(num)),
			slr: mean(idx.map((i) => h.slr?.[i]).filter(num)),
			cloudLow: mean(idx.map((i) => h.cloud_low?.[i]).filter(num)),
			cloudMid: mean(idx.map((i) => h.cloud_mid?.[i]).filter(num)),
			cloudHigh: mean(idx.map((i) => h.cloud_high?.[i]).filter(num)),
			wind: max(idx.map((i) => h.wind_kmh[i]).filter(num)),
			gust: max(idx.map((i) => h.gust_kmh[i]).filter(num)),
			dir: h.wdir[mid] ?? null,
			cloud: mean(idx.map((i) => h.cloud[i]).filter(num)),
			fl: mean(idx.map((i) => h.fl_m[i]).filter(num)),
			snowLevel: mean(idx.map((i) => h.snow_level_m?.[i]).filter(num)),
			wetbulb: tempKind === 'high' ? max(wbs) : tempKind === 'low' ? min(wbs) : mean(wbs),
			frz: frzs.includes('freezing_rain')
				? 'freezing_rain'
				: frzs.includes('sleet')
					? 'sleet'
					: null
		});
	}
	return steps;
}

/** A tidy axis: about `count` round steps covering [lo, hi]. */
export function niceAxis(
	lo: number,
	hi: number,
	count = 5
): { min: number; max: number; ticks: number[] } {
	if (!(hi > lo)) hi = lo + 1;
	const raw = (hi - lo) / count;
	const mag = 10 ** Math.floor(Math.log10(raw));
	const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
	const a = Math.floor(lo / step) * step;
	const b = Math.ceil(hi / step) * step;
	const ticks: number[] = [];
	for (let v = a; v <= b + step / 1e6; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
	return { min: a, max: b, ticks };
}

/**
 * Two axes that share gridlines (the same number of steps), each as tight as it can be:
 * the step count (3 to 6) that leaves the least empty space over the fuller-looking of
 * the two wins. Both start at 0. Steps are round numbers (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8
 * times a power of ten), so a total of 30.9 gets 0-8-16-24-32 rather than 0 to 40.
 */
export function pairedAxes(
	hiA: number,
	hiB: number
): [{ min: number; max: number; ticks: number[] }, { min: number; max: number; ticks: number[] }] {
	const M = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10];
	const stepFor = (hi: number, n: number) => {
		const raw = hi / n;
		const mag = 10 ** Math.floor(Math.log10(raw));
		const m = M.find((x) => x * mag >= raw * (1 - 1e-9)) ?? 10;
		return Math.round(m * mag * 1e6) / 1e6;
	};
	const axis = (step: number, n: number) => ({
		min: 0,
		max: Math.round(step * n * 1e6) / 1e6,
		ticks: Array.from({ length: n + 1 }, (_, k) => Math.round(step * k * 1e6) / 1e6)
	});
	const a = hiA > 0 ? hiA : 1;
	const b = hiB > 0 ? hiB : 1;
	let best: { fill: number; n: number; sa: number; sb: number } | null = null;
	for (const n of [4, 3, 5, 6]) {
		const sa = stepFor(a, n);
		const sb = stepFor(b, n);
		const fill = Math.min(a / (sa * n), b / (sb * n));
		if (!best || fill > best.fill + 1e-9) best = { fill, n, sa, sb };
	}
	const { n, sa, sb } = best!;
	return [axis(sa, n), axis(sb, n)];
}

/**
 * A second axis on another's gridlines: exactly `n` round steps (as pairedAxes') that
 * cover [lo, hi], as tight as they can be. With `zero` it starts at 0; else it starts at
 * the round step at or below `lo`. `M` lists the round steps (times a power of ten).
 */
export function fitAxis(
	lo: number,
	hi: number,
	n: number,
	zero = false,
	M = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8]
): { min: number; max: number; ticks: number[] } {
	const r6 = (v: number) => Math.round(v * 1e6) / 1e6;
	n = Math.max(1, Math.round(n));
	if (zero) lo = Math.min(0, lo);
	if (!(hi > lo)) hi = lo + 1;
	let mag = 10 ** Math.floor(Math.log10((hi - lo) / n));
	// The smallest round step whose n intervals, from the round start below lo, reach hi.
	for (let guard = 0; guard < 4; guard++, mag *= 10)
		for (const m of M) {
			const step = r6(m * mag);
			const min = zero ? 0 : r6(Math.floor(lo / step + 1e-9) * step);
			if (min + step * n >= hi - 1e-9)
				return {
					min,
					max: r6(min + step * n),
					ticks: Array.from({ length: n + 1 }, (_, k) => r6(min + step * k))
				};
		}
	return niceAxis(lo, hi, n);
}

/**
 * The past days (docs/PAST-DAY-PLAN.md) and the forecast as one hourly series, past
 * first, so the chart reads both alike. A field one side lacks (an empty list, as the
 * past's wet-bulb can be) is filled with nulls to keep every list aligned.
 */
export function joinHourly(past: HourlyOut, hourly: HourlyOut): HourlyOut {
	const a = past.t.length;
	const b = hourly.t.length;
	const out: Record<string, unknown[]> = {};
	const keys = new Set([...Object.keys(past), ...Object.keys(hourly)]);
	for (const k of keys) {
		const x = (past as unknown as Record<string, unknown[] | undefined>)[k] ?? [];
		const y = (hourly as unknown as Record<string, unknown[] | undefined>)[k] ?? [];
		if (!x.length && !y.length) {
			out[k] = [];
			continue;
		}
		out[k] = [
			...(x.length === a ? x : Array(a).fill(null)),
			...(y.length === b ? y : Array(b).fill(null))
		];
	}
	return out as unknown as HourlyOut;
}

/** Where a past value came from, best first (the snapshot's `past_src` codes). */
export type PastSource = 'stn' | 'obs' | 'mdl';
const SOURCE_ORDER: PastSource[] = ['stn', 'obs', 'mdl'];

/** The least certain source among some hours: what a step mixing them may claim. */
export function lowestSource(codes: (string | null | undefined)[]): PastSource | null {
	let worst = -1;
	for (const c of codes) {
		const k = SOURCE_ORDER.indexOf(c as PastSource);
		if (k > worst) worst = k;
	}
	return worst < 0 ? null : SOURCE_ORDER[worst];
}

export const SOURCE_WORDS: Record<PastSource, string> = {
	stn: 'measured nearby',
	obs: 'observed (radar and stations)',
	mdl: 'model estimate'
};

/** The first `n` hours of a series (every aligned list cut; empty ones left empty). */
export function firstHours(h: HourlyOut, n: number): HourlyOut {
	const len = h.t.length;
	const out: Record<string, unknown[]> = {};
	for (const [k, v] of Object.entries(h as unknown as Record<string, unknown[]>))
		out[k] = Array.isArray(v) && v.length === len ? v.slice(0, n) : v;
	return out as unknown as HourlyOut;
}

/** Cloud cover on a second scale: on the left's gridlines when they divide 0–100% evenly,
 *  else its own quarters (never past 100%). */
export function cloudAxis(n: number): { min: number; max: number; ticks: number[] } {
	const a = fitAxis(0, 100, n, true);
	return a.max === 100 ? a : { min: 0, max: 100, ticks: [0, 25, 50, 75, 100] };
}

// ---- The window of days a chart shows ---------------------------------------------------
// In "strip hours" (hours from the timeline's first midnight), as LensStrip draws them.

/** Where a window of `s` hours may start: its first bar, each midnight, its last place. */
export function windowStarts([lo, hi]: [number, number], midnights: number[], s: number): number[] {
	return [lo, ...midnights.filter((h) => h > lo && h < hi - s), Math.max(lo, hi - s)];
}

export const nearest = (v: number, c: number[]): number =>
	c.reduce((p, q) => (Math.abs(q - v) < Math.abs(p - v) ? q : p), c[0]);

/** A window of `s` hours kept within what it may show. */
export const clampWindow = (a: number, s: number, [lo, hi]: [number, number]): number =>
	Math.max(lo, Math.min(hi - s, a));

/**
 * A window pinched by `scale` (over 1: fingers apart, fewer days) about the point `f`
 * (0–1 across the plot), from one starting at `a0` and `s0` hours long. The hour under the
 * fingers stays under them as far as the data allows; `f1` is where they are now.
 */
export function pinchWindow(
	from: { a: number; s: number },
	scale: number,
	f0: number,
	f1: number,
	maxH: number
): { a: number; s: number } {
	const s = Math.max(24, Math.min(maxH, from.s / Math.max(0.01, scale)));
	return { a: from.a + f0 * from.s - f1 * s, s };
}

/** What falls between two steps, either way round (the held and dragged stretch). */
export function stretch(
	steps: Step[],
	i: number,
	j: number
): { a: number; b: number; snow: number; rain: number; hours: number } | null {
	const a = Math.max(0, Math.min(i, j));
	const b = Math.min(steps.length - 1, Math.max(i, j));
	if (!steps.length || b < a) return null;
	const win = steps.slice(a, b + 1);
	return {
		a,
		b,
		snow: win.reduce((t, st) => t + st.snow, 0),
		rain: win.reduce((t, st) => t + st.rain, 0),
		hours: win.reduce((t, st) => t + st.hours, 0)
	};
}
