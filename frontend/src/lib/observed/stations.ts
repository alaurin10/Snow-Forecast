// The Observed tab's station cards (docs/OBSERVED-REDESIGN-PLAN.md, section 3): what each
// station near the location measured on the chart's seven dates, as itself. A station on
// or close to the mountain also gets "estimate there": the location's own estimate read
// at the station's height (between the elevations' estimates), so its card shows how far
// the estimate was from what it measured. Nothing a station measured goes into the
// location's chart or table.
import type { BandOut, MapStation, MountainStation, Snotel, StationHours } from '../types.gen';
import { obsDays } from './read';
import { days as weekDays, weekOf, type DayTotal } from './week';

export const MAX_STATIONS = 4;
/** "Estimate there" only for a station this close to the location … */
export const EST_KM = 15;
/** … and this far at most outside its elevations. */
export const EST_M = 300;

export interface CardDay {
	date: string;
	snow: number | null; // cm of new snow
	water: number | null; // mm of water
	depth: number | null; // cm on the ground at the day's end (today: now)
	lo: number | null; // °C
	hi: number | null;
}

export interface Card {
	id: string;
	name: string;
	kind: string;
	elev_m: number | null;
	distance_km: number | null;
	url: string | null;
	/** One per date, oldest first; nulls where it published nothing. */
	days: CardDay[];
	/** Its hourly readings from the first date's midnight to now, where it sends them. */
	hourly: { depth: (number | null)[]; temp: (number | null)[] } | null;
	/** Snow on the ground now (its latest reading). */
	depthNow: number | null;
	/** The estimate at its height, per date; null where it's too far to say. */
	est: CardDay[] | null;
	/** The snow station: its own 30 days can open under the cards. */
	snotel: boolean;
}

const blank = (date: string): CardDay => ({
	date,
	snow: null,
	water: null,
	depth: null,
	lo: null,
	hi: null
});

function onDates(dates: string[], rows: CardDay[]): CardDay[] {
	const by = new Map(rows.map((r) => [r.date, r]));
	return dates.map((d) => by.get(d) ?? blank(d));
}

const kindOf = (st: MountainStation): string =>
	st.snow_method === 'observer'
		? 'Observer'
		: st.snow_method === 'sensor'
			? /SNOTEL/.test(st.network)
				? 'SNOTEL'
				: 'Snow pillow'
			: 'Climate station';

/** The day's end: the next morning's reading, or the last day's own. */
const endDepth = (rows: { depth_cm: number | null }[], i: number): number | null =>
	i + 1 < rows.length ? rows[i + 1].depth_cm : rows[i].depth_cm;

function mountainCard(st: MountainStation, dates: string[]): Omit<Card, 'est'> {
	const rows = [...st.daily].sort((a, b) => a.date.localeCompare(b.date));
	return {
		id: st.id,
		name: st.name,
		kind: kindOf(st),
		elev_m: st.elev_m,
		distance_km: st.distance_km ?? null,
		url: st.url ?? null,
		snotel: false,
		hourly: null,
		depthNow: [...rows].reverse().find((d) => d.depth_cm !== null)?.depth_cm ?? null,
		days: onDates(
			dates,
			rows.map((d, i) => ({
				date: d.date,
				snow: st.snow_method ? d.new_snow_cm : null,
				water: d.precip_mm ?? d.rain_mm,
				depth: endDepth(rows, i),
				lo: d.tmin_c,
				hi: d.tmax_c
			}))
		)
	};
}

const GAUGE_FAULT_MM = -5;

export function median(xs: (number | null | undefined)[]): number | null {
	const v = xs.filter((x): x is number => x !== null && x !== undefined).sort((a, b) => a - b);
	if (!v.length) return null;
	const m = Math.floor(v.length / 2);
	return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}

/**
 * The snow station's days from its hourly readings (one an hour from the first date's
 * midnight): each day's new snow is how much deeper it was at the next midnight (today:
 * now), read as the middle of the readings either side so one jumpy hour doesn't count;
 * its water, the snow water or the gauge's gain; its low and high, the hours'. A day the
 * hours don't reach keeps what the daily values say.
 */
export function daysFromHours(h: StationHours, dates: string[], daily: CardDay[]): CardDay[] {
	const n = h.depth_cm.length;
	const at = (xs: (number | null)[], k: number) =>
		k >= n ? median(xs.slice(Math.max(0, n - 3))) : median(xs.slice(Math.max(0, k - 2), k + 3));
	const gain = (a: number | null, b: number | null) =>
		a === null || b === null ? null : Math.max(0, b - a);
	return dates.map((date, i) => {
		const k0 = i * 24;
		const k1 = k0 + 24;
		const day = daily[i] ?? blank(date);
		if (k0 >= n) return day;
		const d0 = at(h.depth_cm, k0);
		const d1 = at(h.depth_cm, k1);
		const sweGain = gain(at(h.swe_mm, k0), at(h.swe_mm, k1));
		const p0 = at(h.prec_mm, k0);
		const p1 = at(h.prec_mm, k1);
		const caught = p0 === null || p1 === null ? null : p1 - p0;
		const gauge = caught === null || caught < GAUGE_FAULT_MM ? null : Math.max(0, caught);
		const temps = h.temp_c.slice(k0, Math.min(k1, n)).filter((t): t is number => t !== null);
		return {
			date,
			snow: gain(d0, d1) ?? sweGain ?? day.snow,
			water:
				gauge === null
					? (sweGain ?? day.water)
					: sweGain === null
						? gauge
						: Math.max(gauge, sweGain),
			depth: d1 ?? day.depth,
			lo: temps.length ? Math.min(...temps) : day.lo,
			hi: temps.length ? Math.max(...temps) : day.hi
		};
	});
}

function snotelCard(st: Snotel, dates: string[]): Omit<Card, 'est'> {
	const obs = obsDays(st.daily ?? [], { depth_cm: st.depth_cm, swe_mm: st.swe_mm });
	const daily = onDates(
		dates,
		obs.map((d, i) => ({
			date: d.date,
			snow: d.new_cm,
			water: d.water_mm,
			depth: i + 1 < obs.length ? obs[i + 1].depth_cm : st.depth_cm,
			lo: d.tmin_c,
			hi: d.tmax_c
		}))
	);
	const h = st.hours ?? null;
	return {
		id: st.triplet,
		name: st.name ?? st.triplet,
		kind: /SNTL/.test(st.triplet) ? 'SNOTEL' : 'Snow pillow',
		elev_m: st.elev_m,
		distance_km: st.distance_km ?? null,
		url: null,
		snotel: true,
		hourly: h ? { depth: h.depth_cm, temp: h.temp_c } : null,
		depthNow: st.depth_cm,
		days: h ? daysFromHours(h, dates, daily) : daily
	};
}

function mapCard(st: MapStation, km: number, dates: string[]): Omit<Card, 'est'> {
	const rows = [...st.daily].sort((a, b) => a.date.localeCompare(b.date));
	return {
		id: st.id,
		name: st.name,
		kind: st.network === 'snotel' ? 'SNOTEL' : 'Snow pillow',
		elev_m: st.elev_m,
		distance_km: km,
		url: st.url ?? null,
		snotel: false,
		hourly: null,
		depthNow: st.depth_cm,
		days: onDates(
			dates,
			rows.map((d, i) => {
				// The last day runs to its latest reading.
				const next = i + 1 < rows.length ? rows[i + 1].depth_cm : st.depth_cm;
				const gain = d.depth_cm === null || next === null ? null : Math.max(0, next - d.depth_cm);
				return { date: d.date, snow: gain, water: null, depth: next, lo: null, hi: null };
			})
		).map((d) =>
			// Its latest reading is how deep it is today, though the day isn't in yet.
			d.date === dates[dates.length - 1] && d.depth === null ? { ...d, depth: st.depth_cm } : d
		)
	};
}

/** A value between the bands' at a height (clamped to the nearest band outside them). */
function atHeight(elev: number, bands: { elev: number; v: number | null }[]): number | null {
	const pts = bands.filter((b) => b.v !== null) as { elev: number; v: number }[];
	if (!pts.length) return null;
	if (elev <= pts[0].elev) return pts[0].v;
	for (let i = 1; i < pts.length; i++)
		if (elev <= pts[i].elev) {
			const a = pts[i - 1];
			const b = pts[i];
			return a.v + ((b.v - a.v) * (elev - a.elev)) / (b.elev - a.elev);
		}
	return pts[pts.length - 1].v;
}

/** The location's estimate at a height, day by day (bands base first). */
export function estimateAt(elev: number, bands: { elev: number; days: DayTotal[] }[]): CardDay[] {
	const dates = bands[0]?.days.map((d) => d.date) ?? [];
	return dates.map((date, i) => {
		const at = (f: (d: DayTotal) => number | null) =>
			atHeight(
				elev,
				bands.map((b) => ({ elev: b.elev, v: b.days[i].hours ? f(b.days[i]) : null }))
			);
		return {
			date,
			snow: at((d) => d.snow),
			water: at((d) => d.water),
			depth: null,
			lo: at((d) => d.low),
			hi: at((d) => d.high)
		};
	});
}

/** The cards, nearest kinds first: on the mountain, the snow station, then the nearest. */
export function stationCards(
	bands: BandOut[],
	now: string,
	mountain: MountainStation[],
	snotel: Snotel | null,
	nearby: { station: MapStation; distance_km: number }[]
): Card[] {
	const weeks = bands.map((b) => ({ elev: b.elev_m, days: weekDays(weekOf(b, now)) }));
	const dates = weeks[0]?.days.map((d) => d.date) ?? [];
	const out: Omit<Card, 'est'>[] = [];
	const seen = new Set<string>();
	const add = (c: Omit<Card, 'est'>) => {
		if (seen.has(c.id) || out.length >= MAX_STATIONS) return;
		seen.add(c.id);
		out.push(c);
	};
	mountain.forEach((m) => add(mountainCard(m, dates)));
	if (snotel) add(snotelCard(snotel, dates));
	[...nearby]
		.sort((a, b) => a.distance_km - b.distance_km)
		.forEach((n) => add(mapCard(n.station, n.distance_km, dates)));
	const lo = Math.min(...bands.map((b) => b.elev_m)) - EST_M;
	const hi = Math.max(...bands.map((b) => b.elev_m)) + EST_M;
	return out.map((c) => ({
		...c,
		est:
			c.elev_m !== null &&
			c.elev_m >= lo &&
			c.elev_m <= hi &&
			(c.distance_km ?? Infinity) <= EST_KM &&
			weeks.some((w) => w.days.some((d) => d.hours))
				? estimateAt(c.elev_m, weeks)
				: null
	}));
}

/** A scale over [lo, hi] on round steps: its ends and about `n` ticks between. */
export function niceScale(
	lo: number,
	hi: number,
	n = 3
): { lo: number; hi: number; ticks: number[] } {
	if (!(hi > lo)) {
		lo -= 1;
		hi += 1;
	}
	const raw = (hi - lo) / Math.max(1, n - 1);
	const mag = 10 ** Math.floor(Math.log10(raw));
	const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
	const a = Math.floor(lo / step) * step;
	const b = Math.ceil(hi / step) * step;
	const ticks: number[] = [];
	for (let v = a; v <= b + step / 1e6; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
	return { lo: a, hi: b, ticks };
}
