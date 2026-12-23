// The Observed tab's board: the last five days at the stations on the mountain and near it
// (/nearby's `board`), every number a station's own. What each row reads now, or at the
// hour pointed at, and what its plots draw. Pure functions, metric.
import type { BoardOut, BoardRow, BoardWind, SnowLayer } from '../types.gen';

export const DAYS = 5;
export const SLOTS = DAYS * 24;
/** Hours of new snow in one bar. */
export const BAR_H = 3;
/** A reading stands for this many hours after it, where the next ones are missing. */
const HOLDS_H = 3;
/** …and what's "now" can be this old: stations send late, and snow changes slowly. */
const TEMP_NOW_H = 5;
const DEPTH_NOW_H = 24;

export type Values = (number | null)[];

/** "Crystal - Campbell Basin" on Crystal Mountain's page is "Campbell Basin". A name with
 *  nothing else in it stays whole. */
export function shortName(name: string, place: string): string {
	const words = name.split(/\s+/);
	const own = place.toLowerCase().split(/[^\p{L}\p{N}]+/u);
	let i = 0;
	while (i < words.length && (words[i] === '-' || own.includes(words[i].toLowerCase()))) i++;
	return words.slice(i).join(' ') || name;
}

/** The newest value at or before an hour, no older than `back` hours. */
export function lastBy(v: Values | null | undefined, hour: number, back: number): number | null {
	for (let k = hour; v && k >= Math.max(0, hour - back); k--) if (v[k] !== null) return v[k];
	return null;
}

export interface Sum {
	v: number;
	/** Some of the hours are unknown: it's at least this much. */
	atLeast: boolean;
}

/** What fell over hours [from, to); null when nothing's known to have and most of them are
 *  unknown. Hours at the end of a stretch that ends `now` are still on their way: not
 *  counted as unknown. */
export function sum(v: Values, from: number, to: number, now: number): Sum | null {
	const got = v.slice(from, to);
	const known = got.filter((x): x is number => x !== null);
	const fell = known.reduce((a, b) => a + b, 0);
	if (!known.length || (!fell && known.length * 2 < got.length)) return null;
	const late = to >= now ? got.length - 1 - got.findLastIndex((x) => x !== null) : 0;
	return { v: fell, atLeast: got.length - late - known.length > 0 };
}

/** What a day got: null when most of it (so far) is unknown. */
export const daySum = (v: Values, day: number, now: number): Sum | null =>
	sum(v, day * 24, Math.min((day + 1) * 24, now), now);

/** All of it, up to an hour. A day nobody knows of makes it "at least". */
export function total(v: Values, hour: number, now: number): Sum | null {
	const days = Array.from({ length: Math.ceil(hour / 24) }, (_, d) =>
		sum(v, d * 24, Math.min((d + 1) * 24, hour), now)
	);
	const known = days.filter((d): d is Sum => d !== null);
	if (!known.length) return null;
	return {
		v: known.reduce((a, d) => a + d.v, 0),
		atLeast: known.length < days.length || known.some((d) => d.atLeast)
	};
}

export interface Reading {
	day: Sum | null;
	all: Sum | null;
	depth: number | null;
	temp: number | null;
}

/** What a row's columns say now (`hour` null) or at an hour. */
export function readRow(r: BoardRow, now: number, hour: number | null): Reading {
	const at = hour ?? now;
	return {
		// Not from before the board begins.
		day: at >= 24 ? sum(r.new_cm, at - 24, at, now) : null,
		all: total(r.new_cm, at, now),
		depth: lastBy(r.depth_cm, at, hour === null ? DEPTH_NOW_H : HOLDS_H),
		temp: lastBy(r.temp_c, at, hour === null ? TEMP_NOW_H : HOLDS_H)
	};
}

export interface WindReading {
	wind: number | null;
	gust: number | null;
	dir: number | null;
}

export function readWind(w: BoardWind, now: number, hour: number | null): WindReading {
	const at = hour ?? now;
	const back = hour === null ? TEMP_NOW_H : HOLDS_H;
	return {
		wind: lastBy(w.wind_kmh, at, back),
		// A gust is of the hour before.
		gust: lastBy(w.gust_kmh, Math.max(0, at - 1), back),
		dir: lastBy(w.wind_dir, at, back)
	};
}

/** A day's strongest gust (the wind, where a station sends no gusts), and where from. */
export function dayWind(w: BoardWind, day: number): { v: number; dir: number | null } | null {
	const from = day * 24;
	const gusts = w.gust_kmh.slice(from, from + 24).some((x) => x !== null);
	const of = gusts ? w.gust_kmh : w.wind_kmh;
	let at = -1;
	for (let k = from; k < from + 24; k++) if (of[k] !== null && (at < 0 || of[k]! > of[at]!)) at = k;
	if (at < 0) return null;
	// A gust is of the hour before the direction read with it.
	const k = Math.min(gusts ? at + 1 : at, SLOTS - 1);
	return { v: of[at]!, dir: lastBy(w.wind_dir, k, HOLDS_H) };
}

/** A day's low and high. */
export function daySpan(v: Values | null | undefined, day: number): [number, number] | null {
	const got = (v ?? []).slice(day * 24, day * 24 + 24).filter((x): x is number => x !== null);
	return got.length ? [Math.min(...got), Math.max(...got)] : null;
}

/** The bars: what fell in each `BAR_H` hours; null where nothing is known. */
export function bars(v: Values): Values {
	return Array.from({ length: SLOTS / BAR_H }, (_, i) => {
		const got = v.slice(i * BAR_H, (i + 1) * BAR_H).filter((x): x is number => x !== null);
		return got.length ? got.reduce((a, b) => a + b, 0) : null;
	});
}

/** The tallest bar of all the rows (cm), so they compare; never so little that a dusting
 *  fills the plot. */
export const tallest = (rows: BoardRow[], least = 5): number =>
	Math.max(least, ...rows.flatMap((r) => bars(r.new_cm).map((b) => b ?? 0)));

/** Runs of hours at one temperature, each reading standing until the next, over gaps of a
 *  few hours. */
export function tempRuns(v: Values | null | undefined, now: number): TempRun[] {
	const out: TempRun[] = [];
	for (let k = 0; v && k <= Math.min(now, SLOTS - 1); k++) {
		const t = lastBy(v, k, HOLDS_H);
		if (t === null) continue;
		const at = Math.round(t);
		const last = out.at(-1);
		if (last && last.to === k && last.t === at) last.to = k + 1;
		else out.push({ from: k, to: k + 1, t: at });
	}
	return out;
}
export interface TempRun {
	from: number;
	to: number;
	/** °C, whole. */
	t: number;
}

/** The hours any row has something to say at. */
export function heard(b: BoardOut): number[] {
	const all = [
		...(b.rows ?? []).flatMap((r) => [r.depth_cm, r.temp_c ?? []]),
		...(b.wind ? [b.wind.wind_kmh] : [])
	];
	return Array.from({ length: b.now + 1 }, (_, k) => k).filter((k) =>
		all.some((v) => (v[k] ?? null) !== null)
	);
}

/** The row nearest in height to an elevation: the one the page's own choice lights. */
export function nearestRow(rows: BoardRow[], elev_m: number | null | undefined): string | null {
	if (elev_m == null) return null;
	const on = rows.filter((r) => r.group === 'on' && r.elev_m !== null);
	const far = (r: BoardRow) => Math.abs(r.elev_m! - elev_m);
	return on.length ? on.reduce((a, b) => (far(b) < far(a) ? b : a)).id : null;
}

// ---- Layers ---------------------------------------------------------------------------

export interface Pit {
	id: string;
	name: string;
	elev_m: number | null;
	/** How far off, for one that isn't on the mountain. */
	km: number | null;
	layers: SnowLayer[];
	/** The snow these days fell on. */
	old_cm: number;
	depth_cm: number;
}

/** The stations whose layers are drawn: the mountain's, and where it has only a few the
 *  nearby ones. */
export function pits(b: BoardOut, place: string, few = 3): Pit[] {
	const rows = (b.rows ?? []).filter((r) => r.old_cm != null);
	const on = rows.filter((r) => r.group === 'on').length;
	return rows.slice(0, Math.max(on, few)).map((r) => {
		const layers = r.layers ?? [];
		return {
			id: r.id,
			name: shortName(r.name, place),
			elev_m: r.elev_m,
			km: r.group === 'near' ? r.km : null,
			layers,
			old_cm: r.old_cm!,
			depth_cm: r.old_cm! + layers.reduce((a, x) => a + (x.cm ?? 0), 0)
		};
	});
}

/** Labels beside marks: each as near its own height as it can be, none on top of another,
 *  all between `lo` and `hi`. Heights from the top down. */
export function spread(ys: number[], gap: number, lo: number, hi: number): number[] {
	const out: number[] = [];
	let floor = lo;
	for (const y of ys) {
		out.push(Math.max(y, floor));
		floor = out.at(-1)! + gap;
	}
	let ceil = hi;
	for (let i = out.length - 1; i >= 0; i--) {
		out[i] = Math.min(out[i], ceil);
		ceil = out[i] - gap;
	}
	return out;
}
