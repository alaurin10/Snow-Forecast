// The last seven days on the mountain as one grid (docs/OBSERVED-PLAN.md): every
// elevation on the same dates, ending today, so the rows can't drift apart. Each cell says
// where it came from:
//
// - measured: a station on the mountain at that elevation recorded the day;
// - estimate: no record (no station there, or it hasn't published yet), so the past
//   hours at that elevation stand in, the same estimate as the chart's;
// - missing: neither.
//
// A measurement always wins: an estimate is never shown beside a record of the same day
// and elevation. Stations between the location's elevations get rows of their own, at
// their height; a second station at an elevation stays off the grid (one row each).
import type { BandOut, MountainDay, MountainStation, Snotel } from '../types.gen';
import { roughSnow } from '../confidence';
import { temperature, type UnitSystem } from '../units';
import { weekday } from '../time';
import { obsDays, roughWater, WET_MM, type DayKind } from './read';
import { measuresSnow, mountainKind } from './mountain';

/** Snow (cm) an estimate day must reach to count as snow. */
const EST_SNOW_CM = 1;
export const DAYS = 7;

export type CellSource = 'measured' | 'estimate' | 'missing';

export interface GridCell {
	date: string;
	source: CellSource;
	/** "12" (snow, in the viewer's unit), "8 mm" (water), "0" or "–". */
	amount: string;
	/** What fell; `unsure` when water fell but the station can't tell rain from snow. */
	kind: DayKind | 'unsure' | null;
	/** The day in words, for a screen reader and the cell's title. */
	label: string;
}

export interface GridRow {
	key: string;
	/** "Roundhouse", or the station's name when it's between the elevations. */
	label: string;
	elev_m: number | null;
	/** The station the row's records come from, if any. */
	station: MountainStation | null;
	/** How it's measured, in a few words: "Environment Canada observer". */
	how: string;
	cells: GridCell[];
	/** The week in a few words: "10 in new", "0.7 in of rain". */
	summary: string;
	/** Snow on the ground at the newest record, and its day. */
	depth: { cm: number; date: string } | null;
	/** Now, in a sentence: when it last snowed or rained, and how warm it is. */
	now: string | null;
}

export interface WeekGrid {
	dates: { date: string; day: string; num: string; today: boolean }[];
	rows: GridRow[];
	/** Any cell measured: false where the mountain has no station (all estimate). */
	measured: boolean;
	/** Any cell an estimate standing in for a station's day not published yet. */
	late: boolean;
}

const addDays = (date: string, n: number): string => {
	const t = new Date(`${date}T12:00:00Z`);
	t.setUTCDate(t.getUTCDate() + n);
	return t.toISOString().slice(0, 10);
};

/** The seven dates ending today, oldest first. */
export const weekDates = (today: string): string[] =>
	Array.from({ length: DAYS }, (_, i) => addDays(today, i - (DAYS - 1)));

/** A band's past hours as days: snow (cm), rain (mm) and the hours each covers. */
export function pastDays(
	band: BandOut
): Map<string, { snow: number; rain: number; hours: number }> {
	const out = new Map<string, { snow: number; rain: number; hours: number }>();
	const p = band.past;
	if (!p) return out;
	p.t.forEach((t, i) => {
		const d = t.slice(0, 10);
		const e = out.get(d) ?? { snow: 0, rain: 0, hours: 0 };
		e.snow += p.snow_cm[i] ?? 0;
		e.rain += p.rain_mm[i] ?? 0;
		e.hours += 1;
		out.set(d, e);
	});
	return out;
}

/** "Environment Canada observer", "NRCS SNOTEL snow sensor", "Environment Canada gauge". */
export const howMeasured = (st: MountainStation): string =>
	`${st.network} ${
		st.snow_method === 'sensor' ? 'snow sensor' : measuresSnow(st) ? 'observer' : 'gauge'
	}`;

const unit = (units: UnitSystem) => (units === 'imperial' ? 'in' : 'cm');

/** A station's record of a day as a cell. */
export function measuredCell(st: MountainStation, d: MountainDay, units: UnitSystem): GridCell {
	const snowy = measuresSnow(st);
	const kind = mountainKind(d, st.snow_method === 'observer');
	const day = weekday(d.date);
	let amount: string;
	if (snowy && d.new_snow_cm !== null && d.new_snow_cm >= 1)
		amount = roughSnow(d.new_snow_cm, units);
	else if ((d.rain_mm ?? 0) >= WET_MM) amount = roughWater(d.rain_mm, units);
	else if ((d.precip_mm ?? 0) >= WET_MM) amount = roughWater(d.precip_mm, units);
	else amount = d.new_snow_cm === null && d.precip_mm === null ? '–' : '0';
	const water = d.precip_mm ?? d.rain_mm;
	const what =
		kind === null
			? (water ?? 0) >= WET_MM
				? `${roughWater(water, units)} of rain or snow`
				: 'not recorded'
			: kind === 'dry'
				? st.snow_method === 'sensor'
					? 'no new snow'
					: 'dry'
				: snowy && kind !== 'rain'
					? `${roughSnow(d.new_snow_cm, units)} ${unit(units)} of ${kind === 'mix' ? 'rain and snow' : 'snow'}`
					: `${roughWater(water, units)} of ${kind === 'mix' ? 'rain and snow' : kind}`;
	return {
		date: d.date,
		source: amount === '–' ? 'missing' : 'measured',
		amount,
		kind: kind ?? (amount === '–' ? null : 'unsure'),
		label: `${day}: ${what}, measured at ${st.name}`
	};
}

/** The past hours' estimate of a day at an elevation as a cell. */
export function estimateCell(
	date: string,
	est: { snow: number; rain: number },
	units: UnitSystem,
	why: string
): GridCell {
	const snowed = est.snow >= EST_SNOW_CM;
	const rained = est.rain >= WET_MM;
	const kind: DayKind = snowed && rained ? 'mix' : snowed ? 'snow' : rained ? 'rain' : 'dry';
	const amount = snowed ? roughSnow(est.snow, units) : rained ? roughWater(est.rain, units) : '0';
	const what = snowed
		? `about ${roughSnow(est.snow, units)} ${unit(units)} of snow${rained ? ` and ${roughWater(est.rain, units)} of rain` : ''}`
		: rained
			? `about ${roughWater(est.rain, units)} of rain`
			: 'no snow or rain';
	return {
		date,
		source: 'estimate',
		amount,
		kind,
		label: `${weekday(date)}: ${what}, estimated (${why})`
	};
}

const missingCell = (date: string, why: string): GridCell => ({
	date,
	source: 'missing',
	amount: '–',
	kind: null,
	label: `${weekday(date)}: ${why}`
});

/** The station to give an elevation's row: one that measures snow first (an observer
 * before a sensor), then the closest in height. */
function pick(stations: MountainStation[], band: BandOut): MountainStation | null {
	const rank = (s: MountainStation) =>
		(s.snow_method === 'observer' ? 0 : s.snow_method === 'sensor' ? 1 : 2) * 1e5 +
		Math.abs((s.elev_m ?? band.elev_m) - band.elev_m);
	const here = stations.filter((s) => s.band === band.band);
	return here.sort((a, b) => rank(a) - rank(b))[0] ?? null;
}

/** "Snowed Wed", "Rained Thu", "No snow or rain this week". */
function lastWet(cells: GridCell[], today: string): string | null {
	for (let i = cells.length - 1; i >= 0; i--) {
		const c = cells[i];
		if (c.kind === 'snow' || c.kind === 'mix' || c.kind === 'rain' || c.kind === 'unsure') {
			const when = c.date === today ? 'today' : weekday(c.date);
			const verb =
				c.kind === 'snow'
					? 'Snowed'
					: c.kind === 'rain'
						? 'Rained'
						: c.kind === 'mix'
							? 'Rain and snow'
							: 'Rain or snow';
			return `${verb} ${when}${c.source === 'estimate' ? ' (estimate)' : ''}`;
		}
	}
	return cells.some((c) => c.source !== 'missing') ? 'No snow or rain this week' : null;
}

function summaryOf(
	cells: GridCell[],
	row: GridRow['station'],
	days: Map<string, MountainDay>,
	est: ReturnType<typeof pastDays>,
	units: UnitSystem
): string {
	let snow = 0;
	let rain = 0;
	let water = 0;
	let estimated = false;
	let from: string | null = null;
	for (const c of cells) {
		if (c.source === 'missing') continue;
		from ??= c.date;
		if (c.source === 'measured' && row) {
			const d = days.get(c.date);
			if (!d) continue;
			snow += d.new_snow_cm ?? 0;
			if (c.kind === 'rain') rain += d.rain_mm ?? d.precip_mm ?? 0;
			else if (d.new_snow_cm === null) water += d.precip_mm ?? 0;
		} else {
			const e = est.get(c.date);
			if (!e) continue;
			estimated = true;
			snow += e.snow;
			rain += e.rain;
		}
	}
	if (from === null) return 'Nothing recorded this week';
	// Days before the first one with a record or an estimate count for nothing: say so.
	const since = from === cells[0].date ? '' : ` since ${weekday(from)}`;
	const about = estimated ? 'about ' : '';
	const parts: string[] = [];
	if (snow >= EST_SNOW_CM) parts.push(`${about}${roughSnow(snow, units)} ${unit(units)} new`);
	if (rain >= WET_MM) parts.push(`${parts.length ? '' : about}${roughWater(rain, units)} of rain`);
	if (water >= WET_MM) parts.push(`${roughWater(water, units)} of rain or snow`);
	return (parts.length ? parts.join(', ') : 'No new snow') + since;
}

/** Within this of an elevation, a station is that elevation's (the server's BAND_M). */
export const BAND_M = 250;

/**
 * The snow station, where it's on the mountain, as one more station for the grid: its days'
 * depth gain and water, under the elevation it's within BAND_M of (or a row of its own).
 */
export function snowStation(st: Snotel, bands: BandOut[]): MountainStation {
	const elev = st.elev_m ?? null;
	const near =
		elev === null
			? undefined
			: [...bands].sort((a, b) => Math.abs(a.elev_m - elev) - Math.abs(b.elev_m - elev))[0];
	const name = st.name ?? st.triplet;
	return {
		band: near && elev !== null && Math.abs(near.elev_m - elev) <= BAND_M ? near.band : null,
		id: st.triplet,
		name,
		network: st.network ?? 'NRCS SNOTEL',
		elev_m: elev,
		distance_km: st.distance_km ?? null,
		snow_method: 'sensor',
		daily: obsDays(st.daily ?? [], { depth_cm: st.depth_cm, swe_mm: st.swe_mm }).map((d) => ({
			date: d.date,
			depth_cm: d.depth_cm,
			new_snow_cm: d.new_cm,
			precip_mm: d.water_mm,
			rain_mm: null,
			tmin_c: d.tmin_c,
			tmax_c: d.tmax_c
		}))
	};
}

/**
 * The grid: one row per elevation (highest first), plus a row for each station between
 * them, all on the same seven dates ending today.
 */
export function weekGrid(
	bands: BandOut[],
	stations: MountainStation[],
	today: string,
	units: UnitSystem
): WeekGrid {
	const dates = weekDates(today);
	const rows: GridRow[] = [];
	let late = false;
	const used = new Set<string>();
	const bandRow = (band: BandOut, st: MountainStation | null): GridRow => {
		const days = new Map((st?.daily ?? []).map((d) => [d.date, d]));
		const latest = st?.daily.at(-1)?.date ?? null;
		const est = pastDays(band);
		const cells = dates.map((date) => {
			const d = days.get(date);
			if (st && d) {
				const c = measuredCell(st, d, units);
				if (c.source === 'measured') return c;
			}
			const e = est.get(date);
			const pending = !!st && (latest === null || date > latest);
			if (e) {
				if (pending) late = true;
				return estimateCell(
					date,
					e,
					units,
					st
						? pending
							? `${st.name} hasn’t reported it yet`
							: `no record at ${st.name}`
						: 'no station here'
				);
			}
			return missingCell(date, st ? `no record at ${st.name}` : 'no station here, and no estimate');
		});
		const lastDepth = [...(st?.daily ?? [])].reverse().find((d) => d.depth_cm !== null);
		const temp = band.past ? [...band.past.temp_c].reverse().find((t) => t !== null) : null;
		const wet = lastWet(cells, today);
		const now = [
			wet,
			temp !== null && temp !== undefined ? `${temperature(temp, units)} now (estimate)` : null
		]
			.filter(Boolean)
			.join(' · ');
		return {
			key: band.band,
			label: band.label,
			elev_m: st?.elev_m ?? band.elev_m,
			station: st,
			how: st ? `${st.name} · ${howMeasured(st)}` : 'No station here · estimate',
			cells,
			summary: summaryOf(cells, st, days, est, units),
			depth: lastDepth ? { cm: lastDepth.depth_cm as number, date: lastDepth.date } : null,
			now: now || null
		};
	};
	for (const band of bands) {
		const st = pick(stations, band);
		if (st) used.add(st.id);
		rows.push(bandRow(band, st));
	}
	// Stations between the elevations: rows of their own, measured or nothing.
	for (const st of stations) {
		if (st.band || used.has(st.id)) continue;
		const days = new Map(st.daily.map((d) => [d.date, d]));
		const cells = dates.map((date) => {
			const d = days.get(date);
			return d ? measuredCell(st, d, units) : missingCell(date, `no record at ${st.name}`);
		});
		const lastDepth = [...st.daily].reverse().find((d) => d.depth_cm !== null);
		rows.push({
			key: st.id,
			label: st.name,
			elev_m: st.elev_m ?? null,
			station: st,
			how: howMeasured(st),
			cells,
			summary: summaryOf(cells, st, days, new Map(), units),
			depth: lastDepth ? { cm: lastDepth.depth_cm as number, date: lastDepth.date } : null,
			now: lastWet(cells, today)
		});
	}
	rows.sort((a, b) => (b.elev_m ?? 0) - (a.elev_m ?? 0));
	return {
		dates: dates.map((date) => ({
			date,
			day: date === today ? 'Today' : weekday(date),
			num: String(Number(date.slice(8, 10))),
			today: date === today
		})),
		rows,
		measured: rows.some((r) => r.cells.some((c) => c.source === 'measured')),
		late
	};
}
