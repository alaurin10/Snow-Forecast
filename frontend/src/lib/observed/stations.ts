// The Observed tab's station cards (docs/OBSERVED-REDESIGN-PLAN.md, section 3): what each
// station near the location measured on the chart's seven dates, as itself. A station on
// or close to the mountain also gets "estimate there": the location's own estimate read
// at the station's height (between the elevations' estimates), so its card shows how far
// the estimate was from what it measured. Nothing a station measured goes into the
// location's chart or table.
import type { BandOut, MapStation, MountainStation, Snotel } from '../types.gen';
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
	depth: number | null; // cm on the ground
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

function mountainCard(st: MountainStation, dates: string[]): Omit<Card, 'est'> {
	return {
		id: st.id,
		name: st.name,
		kind: kindOf(st),
		elev_m: st.elev_m,
		distance_km: st.distance_km ?? null,
		url: st.url ?? null,
		snotel: false,
		days: onDates(
			dates,
			st.daily.map((d) => ({
				date: d.date,
				snow: st.snow_method ? d.new_snow_cm : null,
				water: d.precip_mm ?? d.rain_mm,
				depth: d.depth_cm,
				lo: d.tmin_c,
				hi: d.tmax_c
			}))
		)
	};
}

function snotelCard(st: Snotel, dates: string[]): Omit<Card, 'est'> {
	const obs = obsDays(st.daily ?? [], { depth_cm: st.depth_cm, swe_mm: st.swe_mm });
	return {
		id: st.triplet,
		name: st.name ?? st.triplet,
		kind: /SNTL/.test(st.triplet) ? 'SNOTEL' : 'Snow pillow',
		elev_m: st.elev_m,
		distance_km: st.distance_km ?? null,
		url: null,
		snotel: true,
		days: onDates(
			dates,
			obs.map((d) => ({
				date: d.date,
				snow: d.new_cm,
				water: d.water_mm,
				depth: d.depth_cm,
				lo: d.tmin_c,
				hi: d.tmax_c
			}))
		)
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
		days: onDates(
			dates,
			rows.map((d, i) => {
				const next = rows[i + 1]?.depth_cm ?? null;
				const gain = d.depth_cm === null || next === null ? null : Math.max(0, next - d.depth_cm);
				return { date: d.date, snow: gain, water: null, depth: d.depth_cm, lo: null, hi: null };
			})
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
