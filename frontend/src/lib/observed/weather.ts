// The Observed tab's weather stations on the mountain: its own first, else the
// closest to it (/nearby's `resort`), on the tab's five days. Their hourly readings are laid on the
// same hour slots, so every station shares one chart and its days line up with the table
// under it. Pure functions.
import type { NearbyResort } from '../types.gen';
import { dateOf } from '../time';
import { compass } from '../conditions';
import { addDays, DAYS } from './week';

export type View = 'temp' | 'wind' | 'gust' | 'humidity';
export const VIEWS: { id: View; label: string }[] = [
	{ id: 'temp', label: 'Temp' },
	{ id: 'wind', label: 'Wind' },
	{ id: 'gust', label: 'Gusts' },
	{ id: 'humidity', label: 'Humidity' }
];
const FIELD = {
	temp: 'temp_c',
	wind: 'wind_kmh',
	gust: 'gust_kmh',
	humidity: 'humidity'
} as const;

export const SLOTS = DAYS * 24;
type Values = (number | null)[];

export interface Line {
	id: string;
	/** Short: without the resort's own name in front ("Campbell Basin"). */
	name: string;
	full: string;
	elev_m: number | null;
	/** From the location. */
	km: number;
	/** One an hour from the first day's midnight, on the location's clock. */
	v: Record<View, Values>;
	dir: Values;
	now: Record<View, number | null> & { dir: number | null };
}

/** The five dates ending today, `now` a local ISO time (the snapshot's). */
export const datesTo = (now: string): string[] =>
	Array.from({ length: DAYS }, (_, i) => addDays(dateOf(now), i - (DAYS - 1)));

/** "Crystal - Campbell Basin" on Crystal Mountain's page is "Campbell Basin". A name with
 *  nothing else in it stays whole. */
export function shortName(name: string, place: string): string {
	const words = name.split(/\s+/);
	const own = place.toLowerCase().split(/[^\p{L}\p{N}]+/u);
	let i = 0;
	while (i < words.length && (words[i] === '-' || own.includes(words[i].toLowerCase()))) i++;
	return words.slice(i).join(' ') || name;
}

/** Which slot each of `n` hours from `from` falls in, on a clock; null off the days. */
export function slotsOf(from: string, n: number, tz: string, dates: string[]): (number | null)[] {
	const f = new Intl.DateTimeFormat('en-CA', {
		timeZone: tz,
		year: 'numeric',
		month: '2-digit',
		day: '2-digit',
		hour: '2-digit',
		hourCycle: 'h23'
	});
	const t0 = Date.parse(from);
	return Array.from({ length: n }, (_, i) => {
		const p = Object.fromEntries(
			f.formatToParts(new Date(t0 + i * 3600_000)).map((x) => [x.type, x.value])
		);
		const d = dates.indexOf(`${p.year}-${p.month}-${p.day}`);
		return d < 0 ? null : d * 24 + Number(p.hour);
	});
}

function lay(xs: Values, slots: (number | null)[]): Values {
	const out: Values = Array(SLOTS).fill(null);
	slots.forEach((k, i) => {
		if (k !== null && out[k] === null) out[k] = xs[i] ?? null;
	});
	return out;
}

/** The stations as lines, highest first as they come. */
export function weatherLines(
	near: NearbyResort[],
	from: string,
	dates: string[],
	place: string
): Line[] {
	return near.map(({ station: s, distance_km: km }) => {
		const h = s.hourly;
		const n = Math.max(...Object.values(h).map((v) => v?.length ?? 0), 0);
		const slots = slotsOf(from, n, s.tz, dates);
		return {
			id: s.id,
			name: shortName(s.name, place),
			full: s.name,
			elev_m: s.elev_m ?? null,
			km,
			v: {
				temp: lay(h.temp_c ?? [], slots),
				wind: lay(h.wind_kmh ?? [], slots),
				gust: lay(h.gust_kmh ?? [], slots),
				humidity: lay(h.humidity ?? [], slots)
			},
			dir: lay(h.wind_dir ?? [], slots),
			now: {
				temp: s[FIELD.temp] ?? null,
				wind: s[FIELD.wind] ?? null,
				gust: s[FIELD.gust] ?? null,
				humidity: s[FIELD.humidity] ?? null,
				dir: s.wind_dir ?? null
			}
		};
	});
}

/** The views any of the stations measures. */
export const viewsOf = (lines: Line[]) =>
	VIEWS.filter((w) => lines.some((l) => l.v[w.id].some((v) => v !== null)));

export interface DayCell {
	/** The day's high, or its strongest wind or gust. */
	top: number | null;
	/** Its low (temperature, humidity). */
	low: number | null;
	/** Where that wind came from ("SW"). */
	from: string | null;
}

/** Each day in a few numbers. A gust is the strongest of the hour before, so midnight's
 *  belongs to the day that ends. */
export function dayCells(l: Line, view: View): DayCell[] {
	const after = view === 'gust' ? 1 : 0;
	return Array.from({ length: DAYS }, (_, d) => {
		let top: number | null = null;
		let low: number | null = null;
		let at = -1;
		for (let k = d * 24 + after; k < (d + 1) * 24 + after && k < SLOTS; k++) {
			const v = l.v[view][k];
			if (v === null) continue;
			if (top === null || v > top) [top, at] = [v, k];
			if (low === null || v < low) low = v;
		}
		const windy = view === 'wind' || view === 'gust';
		const dir = windy && top ? l.dir[at] : null;
		return { top, low: windy ? null : low, from: dir === null ? null : compass(dir) };
	});
}

/** The hour nearest `k` that has a reading, `k` or the one either side; null without. */
export function readAt(v: (number | null)[], k: number): number | null {
	return [k, k - 1, k + 1].find((i) => (v[i] ?? null) !== null) ?? null;
}

/** Labels beside the ends of lines: each as near its own height as it can be, none on top
 *  of another, all between `lo` and `hi`. */
export function spread(ys: number[], gap: number, lo: number, hi: number): number[] {
	const order = ys.map((y, i) => ({ y, i })).sort((a, b) => a.y - b.y);
	let floor = lo;
	for (const o of order) {
		o.y = Math.max(o.y, floor);
		floor = o.y + gap;
	}
	let ceil = hi;
	for (const o of [...order].reverse()) {
		o.y = Math.min(o.y, ceil);
		ceil = o.y - gap;
	}
	const out: number[] = [];
	for (const o of order) out[o.i] = o.y;
	return out;
}
