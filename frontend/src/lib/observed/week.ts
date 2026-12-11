// The Observed tab's days (docs/OBSERVED-REDESIGN-PLAN.md): the band's last four days as
// hour slots, today's at the end. A slot is the past estimate's hour, or, for today up to
// now, the forecast's first hours; the slots after now are empty.
import type { BandOut, HourlyOut } from '../types.gen';
import { dateOf, hourOf } from '../time';

/** The past days and today (the snapshot's past is three whole days before today). */
export const DAYS = 4;
const SLOTS = DAYS * 24;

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
	/** The dates, oldest first. */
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

/** Each day: snow (cm), rain (mm), the high, up to now. */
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
 *  morning before the first date (null where there's none). */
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
