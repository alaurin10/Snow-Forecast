// How sure the forecast is, read from what the snapshot already holds: the ensembles'
// 10–90% range against the consensus, each model's own total, and how the consensus
// has moved over the last runs. Pure, so the rules are easy to test and to change.
import type { BandOut, DailyRow, TrendRun } from './types.gen';
import { MODEL_NAMES } from './models';
import { cmToIn, type UnitSystem } from './units';

export type Confidence = 'high' | 'medium' | 'low';

export const CONFIDENCE_WORD: Record<Confidence, string> = {
	high: 'High',
	medium: 'Medium',
	low: 'Low'
};

/** A range this narrow (2 in) is agreement, whatever the total. */
export const AGREE_CM = 5;
/** Small totals are judged against this (4 in), so 1 cm vs 3 cm isn't "they disagree". */
const FLOOR_CM = 10;
/** The range as a share of the total: up to this is high confidence… */
const HIGH = 0.75;
/** …up to this is medium, wider is low. */
const MEDIUM = 1.5;
/** A total that moved less than this (1 in) between runs held steady. */
export const STEADY_CM = 2.5;

/**
 * Where the total sits against its likely range: well above it ('more'), well below it
 * ('less'), or in it (null). "Well" is more than 1 in, or a quarter of the total, so a
 * total just past an edge still counts as in.
 */
export function apartOf(
	center: number | null | undefined,
	lo: number | null | undefined,
	hi: number | null | undefined
): 'more' | 'less' | null {
	if (center === null || center === undefined) return null;
	if (lo === null || lo === undefined || hi === null || hi === undefined) return null;
	const slack = Math.max(STEADY_CM, 0.25 * Math.abs(center));
	if (center > hi + slack) return 'more';
	if (center < lo - slack) return 'less';
	return null;
}

/**
 * Confidence from a likely range (the ensembles' 10–90%, or the models' lowest and
 * highest) around a total. Null when there is no range to judge by. A total that sits
 * well outside its range is low, however narrow the range: the two sources disagree.
 */
export function confidenceOf(
	center: number | null | undefined,
	lo: number | null | undefined,
	hi: number | null | undefined
): Confidence | null {
	if (lo === null || lo === undefined || hi === null || hi === undefined) return null;
	if (apartOf(center, lo, hi)) return 'low';
	const spread = Math.max(0, hi - lo);
	if (spread <= AGREE_CM) return 'high';
	const rel = spread / Math.max(center ?? 0, FLOOR_CM);
	return rel <= HIGH ? 'high' : rel <= MEDIUM ? 'medium' : 'low';
}

export interface ModelTotal {
	model: string;
	cm: number;
}

export type WindowKey = 'next5' | 'd6_10';

/** The periods each window covers (as the server's `WINDOWS`). */
const WINDOW_PERIODS: Record<WindowKey, [number, number]> = { next5: [0, 10], d6_10: [10, 20] };
export const WINDOW_LABEL: Record<WindowKey, string> = {
	next5: 'Next 5 days',
	d6_10: 'Days 6–10'
};

export interface WindowRead {
	key: WindowKey;
	label: string;
	/** The consensus total. */
	snow_cm: number | null;
	/** The likely range, and where it comes from. */
	lo: number | null;
	hi: number | null;
	basis: 'ensemble' | 'models' | null;
	/** The ensemble range is scaled from mid-mountain, not run at this elevation. */
	estimated: boolean;
	/** Each model that covers the whole window, least snow first. */
	models: ModelTotal[];
	/** The total sits well above or below the likely range. */
	apart: 'more' | 'less' | null;
	confidence: Confidence | null;
}

/** One window at one elevation: the total, its likely range and each model's total. */
export function windowRead(band: BandOut, key: WindowKey): WindowRead {
	const w = band.windows[key];
	const [a, b] = WINDOW_PERIODS[key];
	const periods = band.periods.slice(a, b);
	const sums: Record<string, number> = {};
	const seen: Record<string, number> = {};
	for (const p of periods) {
		for (const [m, v] of Object.entries(p.models)) {
			if (v === null || v === undefined) continue;
			sums[m] = (sums[m] ?? 0) + v;
			seen[m] = (seen[m] ?? 0) + 1;
		}
	}
	const models = Object.keys(sums)
		.filter((m) => periods.length > 0 && seen[m] === periods.length)
		.map((m) => ({ model: m, cm: sums[m] }))
		.sort((x, y) => x.cm - y.cm);
	const ens = w?.ens ?? null;
	let lo: number | null = null;
	let hi: number | null = null;
	let basis: WindowRead['basis'] = null;
	if (ens && ens.p10 !== null && ens.p90 !== null) {
		[lo, hi, basis] = [ens.p10, ens.p90, 'ensemble'];
	} else if (models.length >= 3) {
		[lo, hi, basis] = [models[0].cm, models[models.length - 1].cm, 'models'];
	}
	const snow = w?.snow_cm ?? null;
	return {
		key,
		label: WINDOW_LABEL[key],
		snow_cm: snow,
		lo,
		hi,
		basis,
		estimated: ens?.estimated ?? false,
		models,
		apart: apartOf(snow, lo, hi),
		confidence: snow === null ? null : confidenceOf(snow, lo, hi)
	};
}

const median = (vals: number[]): number => {
	const s = [...vals].sort((a, b) => a - b);
	const m = s.length >> 1;
	return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

/** A model far from the others, which all agree: "three of the four agree; GEM has less". */
export interface Outlier {
	model: string;
	side: 'less' | 'more';
	/** The others' lowest and highest totals (cm). */
	lo: number;
	hi: number;
	/** How many models agree, and how many there are in all. */
	agree: number;
	of: number;
}

/**
 * The one model that stands apart, when every other model agrees. Needs four models:
 * with three, "two of three agree" says too little to lean on.
 */
export function outlierOf(models: ModelTotal[]): Outlier | null {
	if (models.length < 4) return null;
	const sorted = [...models].sort((a, b) => a.cm - b.cm);
	// The others agree when they're within AGREE_CM, or a quarter of their middle value.
	const tight = (vals: number[]) =>
		vals[vals.length - 1] - vals[0] <= Math.max(AGREE_CM, 0.25 * median(vals));
	const test = (odd: ModelTotal, rest: ModelTotal[], side: Outlier['side']): Outlier | null => {
		const vals = rest.map((m) => m.cm);
		if (!tight(vals)) return null;
		const spread = vals[vals.length - 1] - vals[0];
		const gap = side === 'less' ? vals[0] - odd.cm : odd.cm - vals[vals.length - 1];
		// Far enough out to say so: twice the others' spread and more than a quarter of their
		// middle value, and never less than two AGREE_CMs (4 in).
		if (gap < Math.max(2 * AGREE_CM, 2 * spread, 0.25 * median(vals))) return null;
		return {
			model: odd.model,
			side,
			lo: vals[0],
			hi: vals[vals.length - 1],
			agree: rest.length,
			of: models.length
		};
	};
	return (
		test(sorted[0], sorted.slice(1), 'less') ??
		test(sorted[sorted.length - 1], sorted.slice(0, -1), 'more')
	);
}

const COUNT = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight'];
/** "three", or the number past eight. */
export const countWord = (n: number): string => COUNT[n] ?? String(n);
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const modelName = (m: string): string => MODEL_NAMES[m] ?? m;

/** Little or no snow, and the range says so. */
export const isDry = (r: WindowRead): boolean =>
	r.confidence !== null && (r.hi ?? 0) <= AGREE_CM && (r.snow_cm ?? 0) < STEADY_CM;

/** One sentence for a window's confidence. */
export function confidenceNote(r: WindowRead): string {
	if (r.confidence === null) return 'Not enough models reach this far to say how sure.';
	if (isDry(r)) return 'Little or no snow, and the models agree on that.';
	if (r.apart)
		return r.basis === 'ensemble'
			? `The models expect much ${r.apart} than the ensemble runs, so how much is uncertain.`
			: 'This total is well outside what the models say, so how much is uncertain.';
	if (r.confidence === 'high') return 'The models agree closely.';
	const odd = outlierOf(r.models);
	if (odd)
		return `${capital(countWord(odd.agree))} of the ${countWord(odd.of)} models agree; ${modelName(odd.model)} has much ${odd.side}.`;
	// Medium and low say how wide the range is, not that the models disagree: a wide
	// ensemble range can sit around models that agree.
	if (r.confidence === 'medium') return 'Snow looks likely; how much is less certain.';
	return 'How much is uncertain: take the total as a rough guide.';
}

/**
 * A snow amount rounded to what a forecast can know: whole inches from 2 in, whole
 * centimetres; tenths only for the smallest amounts. No unit.
 */
export function roughSnow(cm: number | null | undefined, units: UnitSystem): string {
	if (cm === null || cm === undefined) return '–';
	if (units === 'metric') return String(Math.round(cm));
	const v = cmToIn(cm);
	if (v < 0.05) return '0';
	return v < 1.95 ? v.toFixed(1) : String(Math.round(v));
}

/** The amounts the chances are given for, in the viewer's units: 1 in to 2 ft, or 2 to 60 cm. */
export const chanceSteps = (units: UnitSystem): number[] =>
	units === 'imperial' ? [1, 3, 6, 12, 18, 24] : [2, 5, 15, 30, 45, 60];

/** The share of ensemble members (totals in cm) with at least `amount` (viewer's units), 0–100. */
export function chanceOf(members: number[], amount: number, units: UnitSystem): number | null {
	if (!members.length) return null;
	const toUnits = (cm: number) => (units === 'imperial' ? cmToIn(cm) : cm);
	return Math.round((100 * members.filter((v) => toUnits(v) >= amount).length) / members.length);
}

/**
 * The one chance worth saying: the biggest amount that's still more likely than not, or
 * the smallest when none is.
 */
export function headlineChance(
	members: number[],
	units: UnitSystem
): { amount: number; pct: number } | null {
	if (!members.length) return null;
	const all = chanceSteps(units).map((amount) => ({
		amount,
		pct: chanceOf(members, amount, units) ?? 0
	}));
	return all.filter((c) => c.pct >= 50).at(-1) ?? all[0];
}

export interface DayRead {
	date: string;
	/** Each model's snow that day (cm); null where it has ended. */
	models: Record<string, number | null>;
	/** The models' median, while at least three cover the day. */
	median: number | null;
	/** The ensembles' 10–90% range and median for the day alone. */
	lo: number | null;
	hi: number | null;
	mid: number | null;
	confidence: Confidence | null;
}

/** Day by day at mid-mountain: each model, the models' median and the ensemble range. */
export function dayReads(daily: DailyRow[]): DayRead[] {
	return daily.map((d) => {
		const vals = Object.values(d.models).filter((v): v is number => v !== null && v !== undefined);
		const med = vals.length >= 3 ? median(vals) : null;
		const lo = d.ens_day?.p10 ?? null;
		const hi = d.ens_day?.p90 ?? null;
		const mid = d.ens_day?.p50 ?? null;
		return {
			date: d.date,
			models: d.models,
			median: med,
			lo,
			hi,
			mid,
			confidence: confidenceOf(med ?? mid, lo, hi)
		};
	});
}

export interface TrendRead {
	/** Change in the total over the days both runs cover (cm, + is more snow now). */
	change_cm: number;
	direction: 'up' | 'down' | 'steady';
	/** When the earlier run was issued. */
	since: string;
	/** How many runs back that is. */
	runs_back: number;
	/** How many days the two runs share. */
	days: number;
}

/**
 * How the consensus has moved: the newest run against the oldest of the last `count`,
 * over the same calendar days (up to five), so a storm sliding out of the window
 * doesn't read as the forecast changing.
 */
export function trendRead(runs: TrendRun[], count = 5): TrendRead | null {
	const recent = runs.slice(-count);
	if (recent.length < 2) return null;
	const latest = recent[recent.length - 1];
	const first = recent[0];
	const has = (r: TrendRun, d: string) => r.daily[d] !== null && r.daily[d] !== undefined;
	const dates = Object.keys(latest.daily)
		.sort()
		.filter((d) => has(latest, d) && has(first, d))
		.slice(0, 5);
	if (!dates.length) return null;
	const sum = (r: TrendRun) => dates.reduce((acc, d) => acc + (r.daily[d] ?? 0), 0);
	const change = sum(latest) - sum(first);
	return {
		change_cm: change,
		direction: Math.abs(change) < STEADY_CM ? 'steady' : change > 0 ? 'up' : 'down',
		since: first.issued_at,
		runs_back: recent.length - 1,
		days: dates.length
	};
}
