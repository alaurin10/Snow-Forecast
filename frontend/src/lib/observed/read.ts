// The Observed tab in plain words: what the station's numbers add up to (how much snow
// fell, how deep it is, whether it thawed) and whether the forecast got it right. Pure
// functions, so the sentences are tested apart from the cards that show them.
import type { Snotel, SnotelDay, VerificationOut, VerificationPair } from '../types.gen';
import { depthRow, waterRow } from '../scores';
import { snow, type UnitSystem } from '../units';
import { weekday } from '../time';
import { roughSnow } from '../confidence';

/** Less new snow than this (cm) isn't worth a headline. */
export const NOTABLE_CM = 2;

/** At least this much water (mm) in a day counts as rain or snow falling. */
export const WET_MM = 1;
/** A bigger drop (mm) in the gauge's season total is a reset or a fault, not a day. */
const GAUGE_FAULT_MM = -5;

/** What fell on a day, as the station saw it. */
export type DayKind = 'snow' | 'mix' | 'rain' | 'dry';

/** One day at the station: the snow that fell during it and its low and high. */
export interface ObsDay {
	date: string;
	/** Depth gain during the day (never negative); from snow water where there's no depth. */
	new_cm: number | null;
	/** Water that fell: the larger of the gauge's catch and the snow-water gain. */
	water_mm: number | null;
	kind: DayKind | null;
	depth_cm: number | null;
	swe_mm: number | null;
	tmin_c: number | null;
	tmax_c: number | null;
}

/**
 * Snow, rain or both, from the day's new snow, its water and its high. Water with no new
 * snow on a day that stayed below freezing is snow that settled; with no high, it can't
 * be told.
 */
export function dayKind(
	newCm: number | null,
	waterMm: number | null,
	tmaxC: number | null
): DayKind | null {
	const snowed = (newCm ?? 0) >= 1;
	if (waterMm === null) return newCm === null ? null : snowed ? 'snow' : 'dry';
	if (waterMm < WET_MM) return snowed ? 'snow' : 'dry';
	if (snowed) return tmaxC !== null && tmaxC > 1 ? 'mix' : 'snow';
	if (tmaxC === null) return null;
	return tmaxC <= 0 ? 'snow' : 'rain';
}

/**
 * Each day's new snow: how much deeper the snow was the next morning (as the forecast
 * scorecard counts it), or the snow-water gain × 10 where the station has no depth
 * sensor. The last day runs to the station's latest reading (`now`), so today counts.
 */
export function obsDays(
	days: SnotelDay[],
	now: { depth_cm: number | null; swe_mm: number | null } = { depth_cm: null, swe_mm: null }
): ObsDay[] {
	const gain = (a: number | null, b: number | null) =>
		a === null || b === null ? null : Math.max(0, b - a);
	return days.map((d, i) => {
		const next = days[i + 1];
		const depthNext = next ? next.depth_cm : now.depth_cm;
		const sweNext = next ? next.swe_mm : now.swe_mm;
		const byDepth = gain(d.depth_cm, depthNext);
		const sweGain = gain(d.swe_mm, sweNext);
		// The gauge has no reading for now, so today's catch is unknown.
		const caught =
			next && d.precip_mm !== null && next.precip_mm !== null ? next.precip_mm - d.precip_mm : null;
		const gauge = caught === null || caught < GAUGE_FAULT_MM ? null : Math.max(0, caught);
		const waterMm = gauge === null ? sweGain : sweGain === null ? gauge : Math.max(gauge, sweGain);
		const newCm = byDepth ?? sweGain;
		const tmax = d.tmax_c ?? null;
		return {
			date: d.date,
			new_cm: newCm,
			water_mm: waterMm,
			kind: dayKind(newCm, waterMm, tmax),
			depth_cm: d.depth_cm,
			swe_mm: d.swe_mm,
			tmin_c: d.tmin_c ?? null,
			tmax_c: tmax
		};
	});
}

const sum = (vals: (number | null)[]) => vals.reduce<number>((a, v) => a + (v ?? 0), 0);

export interface StationRead {
	/** The last 30 days, oldest first. */
	days: ObsDay[];
	hasDepth: boolean;
	/** Snow on the ground now (the latest hourly reading). */
	depth_cm: number | null;
	/** New snow (depth gain, never negative) over the last 24 h, 72 h and 7 days. */
	new24: number | null;
	new72: number | null;
	new7: number | null;
	/** Depth now against a week ago (negative: settled or melted). */
	weekChange: number | null;
	/** Days in the last 7 whose high went above freezing (null: no highs reported). */
	thawDays: number | null;
	headline: string;
	/** Short facts under the headline. */
	notes: string[];
}

/** What the station's last month adds up to, in words. */
export function stationRead(station: Snotel, units: UnitSystem): StationRead {
	const all = obsDays(station.daily ?? [], {
		depth_cm: station.depth_cm,
		swe_mm: station.swe_mm
	});
	const days = all.slice(-30);
	const hasDepth = days.some((d) => d.depth_cm !== null);
	const any = days.some((d) => d.new_cm !== null);
	const last = (n: number) => days.slice(-n).map((d) => d.new_cm);
	// The hourly changes are the freshest for a day or three; settling can make them
	// negative, which isn't new snow. Each total is at least the shorter one inside it.
	const clamp = (v: number | null | undefined) =>
		v === null || v === undefined ? null : Math.max(0, v);
	const new24 = hasDepth ? (clamp(station.change24_cm) ?? (any ? sum(last(1)) : null)) : null;
	const new72raw = hasDepth ? (clamp(station.change72_cm) ?? (any ? sum(last(3)) : null)) : null;
	const new72 = new72raw === null ? null : Math.max(new72raw, new24 ?? 0);
	const new7raw = any ? sum(last(7)) : null;
	const new7 = new7raw === null ? null : Math.max(new7raw, new72 ?? 0);

	const depthNow =
		station.depth_cm ?? [...days].reverse().find((d) => d.depth_cm !== null)?.depth_cm ?? null;
	const weekAgo = days.length >= 7 ? days[days.length - 7].depth_cm : null;
	const weekChange = depthNow === null || weekAgo === null ? null : depthNow - weekAgo;

	const highs = days.slice(-7).filter((d) => d.tmax_c !== null);
	const thawDays = highs.length ? highs.filter((d) => (d.tmax_c as number) > 0).length : null;

	// Days since the last notable snowfall, counting back from today.
	const sinceSnow = (() => {
		for (let i = days.length - 1; i >= 0; i--)
			if ((days[i].new_cm ?? 0) >= NOTABLE_CM) return days.length - 1 - i;
		return null;
	})();
	const lastSnowDay = sinceSnow === null ? null : days[days.length - 1 - sinceSnow];

	let headline: string;
	if ((new72 ?? 0) >= NOTABLE_CM) headline = `${snow(new72, units)} of new snow in the last 3 days`;
	else if ((new7 ?? 0) >= NOTABLE_CM)
		headline = `${snow(new7, units)} of new snow this week${lastSnowDay ? `, most recently on ${weekday(lastSnowDay.date)}` : ''}`;
	else if (hasDepth && (depthNow === null || depthNow < 1))
		headline = 'No snow on the ground at the station';
	else if (!any) headline = 'No recent readings from the station';
	else if (sinceSnow === null)
		headline =
			days.length >= 28 ? 'No new snow in over a month' : `No new snow in ${days.length} days`;
	else headline = `No new snow in ${sinceSnow} days`;

	const notes: string[] = [];
	if (weekChange !== null && depthNow !== null && depthNow >= 1) {
		const d = Math.abs(weekChange);
		notes.push(
			d < 1
				? 'About as deep as a week ago'
				: `${snow(d, units)} ${weekChange > 0 ? 'deeper' : 'shallower'} than a week ago`
		);
	}
	if (thawDays !== null)
		notes.push(
			thawDays === 0
				? `Below freezing all ${highs.length === 7 ? 'week' : `${highs.length} days`}`
				: `Above freezing on ${thawDays} of the last ${highs.length} days`
		);

	return {
		days,
		hasDepth,
		depth_cm: hasDepth ? depthNow : null,
		new24,
		new72,
		new7,
		weekChange,
		thawDays,
		headline,
		notes
	};
}

/** Whether the depth chart scores the forecast for the station's own spot. */
export const snowAtStation = (data: VerificationOut): boolean =>
	depthRow(data)?.source === 'stn_settled';

/** Whether the precipitation chart scores the forecast for the station's own spot. */
export const waterAtStation = (data: VerificationOut): boolean =>
	waterRow(data)?.source === 'stn_cons';

/** The forecast new snow a day is scored against (cm). */
export function forecastSnow(data: VerificationOut, p: VerificationPair): number | null {
	if (snowAtStation(data)) return p.stn_settled_cm ?? null;
	const headline =
		data.headline === 'cons_slr'
			? p.cons_slr_cm
			: data.headline === 'cons_col'
				? (p.cons_col_cm ?? p.cons_slr_cm)
				: p.cons_cm;
	return p.cons_settled_cm ?? headline;
}

/** The forecast precipitation a day is scored against (mm). */
export const forecastWater = (data: VerificationOut, p: VerificationPair): number | null =>
	(waterAtStation(data) ? p.stn_water_mm : p.cons_water_mm) ?? null;

const LONG_DAY: Record<string, string> = {
	Mon: 'Monday',
	Tue: 'Tuesday',
	Wed: 'Wednesday',
	Thu: 'Thursday',
	Fri: 'Friday',
	Sat: 'Saturday',
	Sun: 'Sunday'
};

/** "today", "yesterday" or the weekday ("Tuesday"), counted back from `today`. */
export function dayName(date: string, today: string): string {
	if (date === today) return 'today';
	if ((Date.parse(today) - Date.parse(date)) / 86_400_000 === 1) return 'yesterday';
	const wd = weekday(date);
	return LONG_DAY[wd] ?? wd;
}

/** "Today" or the short weekday ("Tue"): fits a narrow column. */
export const shortDay = (date: string, today: string): string =>
	date === today ? 'Today' : weekday(date);

/** Water rounded for a big number: tenths of an inch (hundredths under 0.1), whole mm. */
export function roughWater(mm: number | null | undefined, units: UnitSystem): string {
	if (mm === null || mm === undefined) return '–';
	if (units === 'metric') return `${mm < 1 ? mm.toFixed(1) : Math.round(mm)} mm`;
	const v = mm / 25.4;
	return `${v < 0.095 ? v.toFixed(2) : v.toFixed(1)} in`;
}

/** A day that's part of a storm: any new snow or water. */
const stormy = (d: ObsDay) => (d.new_cm ?? 0) >= 1 || (d.water_mm ?? 0) >= WET_MM;
/** A day worth calling a storm: notable snow or 3 mm of water. */
const notable = (d: ObsDay) => (d.new_cm ?? 0) >= NOTABLE_CM || (d.water_mm ?? 0) >= 3;

/** The last week's storm at the station, as the tab's headline. */
export interface Storm {
	/** Its days, oldest first. */
	days: ObsDay[];
	new_cm: number;
	/** Null when neither the gauge nor the snow water can say. */
	water_mm: number | null;
	/** "since Tuesday", "since yesterday", "today". */
	since: string;
	/** The big idea, in a few words: "Wet storm, then colder". */
	title: string;
}

/** The latest storm in the last 7 days: its days around the last notable one, joined up. */
export function stormOf(days: ObsDay[], today: string): Storm | null {
	const week = days.slice(-7);
	let end = -1;
	for (let i = week.length - 1; i >= 0; i--)
		if (notable(week[i])) {
			end = i;
			break;
		}
	if (end < 0) return null;
	let start = end;
	while (start > 0 && stormy(week[start - 1])) start--;
	while (end < week.length - 1 && stormy(week[end + 1])) end++;
	const span = week.slice(start, end + 1);
	const waters = span.map((d) => d.water_mm);
	const kinds = span.map((d) => d.kind ?? ((d.new_cm ?? 0) >= 1 ? 'snow' : 'dry'));
	const wet = kinds.some((k) => k === 'rain' || k === 'mix');
	const last = span[span.length - 1];
	const lastKind = kinds[kinds.length - 1];
	const highs = span.map((d) => d.tmax_c).filter((t): t is number => t !== null);
	let title: string;
	if (!wet) title = highs.length && Math.max(...highs) <= -3 ? 'Cold, light snow' : 'All snow';
	else if (lastKind === 'rain') title = 'Ended as rain';
	else if (lastKind === 'snow' && (last.tmax_c ?? 0) <= 1) title = 'Wet storm, then colder';
	else title = 'Wet, heavy storm';
	const first = span[0].date;
	const name = dayName(first, today);
	return {
		days: span,
		new_cm: sum(span.map((d) => d.new_cm)),
		water_mm: waters.every((w) => w === null) ? null : sum(waters),
		since: name === 'today' ? 'today' : `since ${name}`,
		title
	};
}

/** When it last snowed, and what the weather did since. */
export function lastSnow(
	days: ObsDay[],
	today: string
): { day: string; since: 'today' | 'thawed' | 'cold' | null } | null {
	for (let i = days.length - 1; i >= 0; i--) {
		if ((days[i].new_cm ?? 0) < NOTABLE_CM) continue;
		if (days[i].date === today) return { day: 'Today', since: 'today' };
		const after = days.slice(i + 1).map((d) => d.tmax_c);
		const known = after.filter((t): t is number => t !== null);
		return {
			day: shortDay(days[i].date, today),
			since: !known.length ? null : known.some((t) => t > 0) ? 'thawed' : 'cold'
		};
	}
	return null;
}

/** One step of the storm, for the timeline: a day and what it brought. */
export interface StormStep {
	when: string;
	title: string;
	chips: string[];
	kind: DayKind | 'now';
}

/** The storm day by day, then what's happened since, in short titles and numbers. */
export function stormSteps(
	days: ObsDay[],
	storm: Storm | null,
	today: string,
	units: UnitSystem,
	/** `water: false`: no water chips (a station whose water is its snow converted). */
	opts: { water?: boolean } = {}
): StormStep[] {
	if (!storm) return [];
	const amount = (cm: number) => `${roughSnow(cm, units)} ${units === 'imperial' ? 'in' : 'cm'}`;
	const peak =
		storm.days.length >= 3
			? storm.days.reduce((a, b) => ((b.water_mm ?? 0) > (a.water_mm ?? 0) ? b : a))
			: null;
	const steps: StormStep[] = storm.days.map((d) => {
		const k = d.kind ?? ((d.new_cm ?? 0) >= 1 ? 'snow' : 'dry');
		const big = (d.new_cm ?? 0) >= 15;
		const title =
			d === peak
				? 'Storm peak'
				: k === 'mix'
					? 'Rain and snow'
					: k === 'rain'
						? 'Rain'
						: k === 'dry'
							? 'A break'
							: (d.tmax_c ?? -1) > 0
								? 'Wet snow'
								: big
									? 'Heavy snow'
									: (d.new_cm ?? 0) >= NOTABLE_CM
										? 'Snow'
										: 'Light snow';
		const chips: string[] = [];
		if ((d.new_cm ?? 0) >= 0.5) chips.push(amount(d.new_cm!));
		if (opts.water !== false && (d.water_mm ?? 0) >= WET_MM)
			chips.push(`${roughWater(d.water_mm, units)} water`);
		if ((k === 'rain' || k === 'mix') && d.tmax_c !== null && d.tmax_c > 0)
			chips.push(`High ${Math.round(units === 'imperial' ? (d.tmax_c * 9) / 5 + 32 : d.tmax_c)}°`);
		return { when: shortDay(d.date, today), title, chips, kind: k };
	});
	const lastDay = storm.days[storm.days.length - 1].date;
	const afterDays = days.filter((d) => d.date > lastDay);
	// Only days the station has a record for: one that publishes late (a climate station
	// on the mountain) says nothing yet about the days since, and neither does this.
	if (lastDay !== today && afterDays.length) {
		const after = afterDays.map((d) => d.tmax_c);
		const known = after.filter((t): t is number => t !== null);
		const thawed = known.some((t) => t > 0);
		steps.push({
			when: 'Since',
			title: known.length ? (thawed ? 'Dry, above freezing' : 'Dry and cold') : 'Dry',
			chips: ['No new snow'],
			kind: 'now'
		});
	}
	return steps;
}

/** The forecast new snow for each day it was checked (cm), by date. */
export function forecastByDate(data: VerificationOut | null): Map<string, number> {
	const out = new Map<string, number>();
	for (const p of data?.pairs ?? []) {
		const f = forecastSnow(data!, p);
		if (f !== null && f !== undefined) out.set(p.date, f);
	}
	return out;
}

/** The storm (or the week) checked: what was forecast the evening before each day, and what fell. */
export interface StormCheck {
	days: number;
	snow: { forecast: number; observed: number } | null;
	water: { forecast: number; observed: number } | null;
	/** Each model's water over the same days, closest to the gauge first. */
	models: { model: string; mm: number }[];
	verdict: 'wetter' | 'drier' | 'more' | 'less' | 'close';
	title: string;
}

const VERDICT_TITLE: Record<StormCheck['verdict'], string> = {
	wetter: 'Wetter than forecast',
	drier: 'Drier than forecast',
	more: 'More snow than forecast',
	less: 'Less snow than forecast',
	close: 'About as forecast'
};

/** The forecast against what fell over these days; null when none of them was checked. */
export function stormCheck(data: VerificationOut, dates: string[]): StormCheck | null {
	const want = new Set(dates);
	const pairs = data.pairs.filter((p) => want.has(p.date));
	let fs = 0;
	let os = 0;
	let ns = 0;
	let fw = 0;
	let ow = 0;
	const waterDays: VerificationPair[] = [];
	for (const p of pairs) {
		const f = forecastSnow(data, p);
		if (!p.skip && p.observed_cm !== null && f !== null && f !== undefined) {
			fs += f;
			os += p.observed_cm;
			ns++;
		}
		const w = forecastWater(data, p);
		if (p.observed_water_mm !== null && p.observed_water_mm !== undefined && w !== null) {
			fw += w;
			ow += p.observed_water_mm;
			waterDays.push(p);
		}
	}
	if (!ns && !waterDays.length) return null;
	const names = new Set(waterDays.flatMap((p) => Object.keys(p.models_water_mm ?? {})));
	const models = [...names]
		.map((m) => {
			const vals = waterDays.map((p) => p.models_water_mm?.[m]);
			return vals.some((v) => v === null || v === undefined)
				? null
				: { model: m, mm: sum(vals as number[]) };
		})
		.filter((m): m is { model: string; mm: number } => m !== null)
		.sort((a, b) => Math.abs(a.mm - ow) - Math.abs(b.mm - ow));
	let verdict: StormCheck['verdict'] = 'close';
	if (waterDays.length && ow >= 2.5 && fw < 0.8 * ow) verdict = 'wetter';
	else if (waterDays.length && ow >= 2.5 && fw > 1.25 * ow) verdict = 'drier';
	else if (ns && Math.abs(fs - os) >= Math.max(2.5, 0.25 * os)) verdict = fs > os ? 'less' : 'more';
	return {
		days: new Set(pairs.map((p) => p.date)).size,
		snow: ns ? { forecast: fs, observed: os } : null,
		water: waterDays.length ? { forecast: fw, observed: ow } : null,
		models,
		verdict,
		title: VERDICT_TITLE[verdict]
	};
}
