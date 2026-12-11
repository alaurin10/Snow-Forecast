// The Observed tab's chart (docs/OBSERVED-REDESIGN-PLAN.md, section 1): the band's last
// seven days as 168 hour slots, today's at the end, so the axis never moves with the time
// of day. A slot is the past estimate's hour, or, for the hour holding now, the forecast's
// first hour; the slots after now are empty (`future`).
import type { BandOut, HourlyOut } from '../types.gen';
import { dateOf, hourOf } from '../time';

export const DAYS = 7;
export const SLOTS = DAYS * 24;
/** Hours per snow bar. */
export const BIN = 6;

export interface Hour {
	t: string;
	snow: number;
	rain: number;
	water: number;
	temp: number | null;
	wind: number | null;
	gust: number | null;
	wdir: number | null;
	cloud: number | null;
	day: boolean;
	snowLevel: number | null;
}

export interface Week {
	/** The seven dates, oldest first. */
	dates: string[];
	/** One per slot: null where there's no hour (after now, or a gap). */
	hours: (Hour | null)[];
	/** The slot holding now, and how far into it now is (0–1). */
	now: number;
	nowFrac: number;
}

export const addDays = (date: string, n: number): string => {
	const t = new Date(`${date}T12:00:00Z`);
	t.setUTCDate(t.getUTCDate() + n);
	return t.toISOString().slice(0, 10);
};

function hourAt(h: HourlyOut, i: number): Hour {
	return {
		t: h.t[i],
		snow: h.snow_cm[i] ?? 0,
		rain: h.rain_mm[i] ?? 0,
		water: h.water_mm[i] ?? 0,
		temp: h.temp_c[i] ?? null,
		wind: h.wind_kmh[i] ?? null,
		gust: h.gust_kmh[i] ?? null,
		wdir: h.wdir[i] ?? null,
		cloud: h.cloud[i] ?? null,
		day: (h.is_day[i] ?? 1) > 0,
		snowLevel: h.snow_level_m[i] ?? null
	};
}

/** The band's week ending today, `now` a local ISO time (the snapshot's). */
export function weekOf(band: BandOut, now: string): Week {
	const today = dateOf(now);
	const dates = Array.from({ length: DAYS }, (_, i) => addDays(today, i - (DAYS - 1)));
	const dayIdx = new Map(dates.map((d, i) => [d, i]));
	const slotOf = (t: string): number | null => {
		const d = dayIdx.get(dateOf(t));
		return d === undefined ? null : d * 24 + hourOf(t);
	};
	const nowSlot = (DAYS - 1) * 24 + hourOf(now);
	const hours: (Hour | null)[] = Array(SLOTS).fill(null);
	const p = band.past;
	if (p)
		p.t.forEach((t, i) => {
			const k = slotOf(t);
			if (k !== null && k <= nowSlot && !hours[k]) hours[k] = hourAt(p, i);
		});
	// Today up to now: what the past doesn't reach, from the forecast's first hours.
	const f = band.hourly;
	f.t.forEach((t, i) => {
		const k = slotOf(t);
		if (k !== null && k <= nowSlot && !hours[k]) hours[k] = hourAt(f, i);
	});
	return { dates, hours, now: nowSlot, nowFrac: Number(now.slice(14, 16)) / 60 || 0 };
}

/** Snow (cm) and rain (mm) in the `n` hours up to and including now. */
export function totals(w: Week, n: number): { snow: number; rain: number; hours: number } {
	let snow = 0;
	let rain = 0;
	let hours = 0;
	for (let k = Math.max(0, w.now - n + 1); k <= w.now; k++) {
		const h = w.hours[k];
		if (!h) continue;
		snow += h.snow;
		rain += h.rain;
		hours += 1;
	}
	return { snow, rain, hours };
}

/** The snow bars: snow and rain per `BIN` hours, and the running snow total at the end. */
export function bins(w: Week): { snow: number; rain: number; cum: number; any: boolean }[] {
	let cum = 0;
	return Array.from({ length: SLOTS / BIN }, (_, b) => {
		let snow = 0;
		let rain = 0;
		let any = false;
		for (let k = b * BIN; k < (b + 1) * BIN; k++) {
			const h = w.hours[k];
			if (!h) continue;
			snow += h.snow;
			rain += h.rain;
			any = true;
		}
		cum += snow;
		return { snow, rain, cum, any };
	});
}

/** Runs of consecutive slots with a value, as [first, last] pairs (for lines with gaps). */
export function runs(vals: (number | null)[]): [number, number][] {
	const out: [number, number][] = [];
	let start = -1;
	vals.forEach((v, i) => {
		if (v !== null && start < 0) start = i;
		if (v === null && start >= 0) {
			out.push([start, i - 1]);
			start = -1;
		}
	});
	if (start >= 0) out.push([start, vals.length - 1]);
	return out;
}

export interface DayTotal {
	date: string;
	snow: number;
	rain: number;
	/** All the water: rain and melted snow (mm). */
	water: number;
	/** The day's coldest and warmest hours (°C), null without one. */
	low: number | null;
	high: number | null;
	/** Hours with an estimate (0: nothing to show). */
	hours: number;
}

/** Each of the week's days: snow (cm), rain (mm), the high, up to now. */
export function days(w: Week): DayTotal[] {
	return w.dates.map((date, d) => {
		let snow = 0;
		let rain = 0;
		let water = 0;
		let low: number | null = null;
		let high: number | null = null;
		let hours = 0;
		for (let k = d * 24; k < (d + 1) * 24; k++) {
			const h = w.hours[k];
			if (!h) continue;
			snow += h.snow;
			rain += h.rain;
			water += h.water;
			if (h.temp !== null) {
				high = high === null ? h.temp : Math.max(high, h.temp);
				low = low === null ? h.temp : Math.min(low, h.temp);
			}
			hours += 1;
		}
		return { date, snow, rain, water, low, high, hours };
	});
}

/** The band's snow on the ground: the latest morning's depth and its change since the
 *  first of the week's mornings (null where there's none). */
export function groundOf(
	band: BandOut,
	firstDate: string
): { depth: number; change: number | null; date: string } | null {
	const rows = band.past_depth ?? [];
	const last = rows.at(-1);
	if (!last) return null;
	const first = rows.find((r) => r.date >= addDays(firstDate, -1));
	return {
		depth: last.depth_cm,
		change: first && first !== last ? last.depth_cm - first.depth_cm : null,
		date: last.date
	};
}
