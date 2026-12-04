// What the Observed tab may say about the resort itself (docs/OBSERVED-PLAN.md).
//
// A snow station speaks for its own spot and height. One in another valley, or far below
// the lifts, can record rain while it snows on the slopes: Whistler's snow pillow, at
// Callaghan Creek (1,017 m, 14 km away), called a storm "Rain" while the Roundhouse
// (1,835 m) recorded snow every day. So the tab says where each number was measured,
// leads with the weather stations on the mountain where there are some, and never
// stretches a station's reading to elevations it didn't measure.
import type { BandOut, MountainDay, MountainStation, Snotel } from '../types.gen';
import { roughSnow } from '../confidence';
import { distance, elevation, type UnitSystem } from '../units';
import { weekday } from '../time';
import { roughWater, WET_MM, type DayKind, type ObsDay } from './read';

/** A snow station farther than this from the resort (km) isn't on it. */
export const NEAR_KM = 10;
/** Nor one more than this (m) below the base or above the summit. */
export const BEYOND_M = 200;
/** A gap in height (m) worth saying. */
const GAP_M = 200;

export interface StationFit {
	/** Near the resort and within its elevations: its numbers can lead the tab. */
	onMountain: boolean;
	/** Where it is against the resort, in a sentence; null when it's on the mountain. */
	note: string | null;
}

/** Whether the snow station can speak for the resort, and if not, why. */
export function stationFit(station: Snotel, bands: BandOut[], units: UnitSystem): StationFit {
	const base = bands.find((b) => b.band === 'base') ?? bands[0];
	const mid = bands.find((b) => b.band === 'mid') ?? bands[1] ?? base;
	const top = bands.find((b) => b.band === 'summit') ?? bands.at(-1) ?? mid;
	const km = station.distance_km ?? null;
	const elev = station.elev_m ?? null;
	const name = station.name ?? station.triplet;
	// Neither where nor how high it is: it can't be taken for the resort.
	if (km === null && elev === null)
		return {
			onMountain: false,
			note: `Where ${name} is against the resort isn’t known. What fell there can differ from the slopes.`
		};
	const near = km === null || km <= NEAR_KM;
	const within =
		elev === null || !base || !top
			? true
			: elev >= base.elev_m - BEYOND_M && elev <= top.elev_m + BEYOND_M;
	if (near && within) return { onMountain: true, note: null };
	const gap = elev !== null && mid ? elev - mid.elev_m : null;
	const where =
		km === null
			? `${name} isn’t on the mountain`
			: `${name} is ${distance(km, units)} from the resort`;
	const height =
		gap !== null && Math.abs(gap) >= GAP_M
			? `, ${elevation(Math.abs(gap), units)} ${gap < 0 ? 'below' : 'above'} ${mid.label}`
			: '';
	const why =
		gap !== null && gap <= -GAP_M
			? 'It can rain there while it snows higher up.'
			: 'What fell there can differ from the slopes.';
	return { onMountain: false, note: `${where}${height}. ${why}` };
}

/** Whether a station on the mountain measures snowfall (not just precipitation). */
export const measuresSnow = (st: MountainStation): boolean =>
	st.daily.some((d) => d.new_snow_cm !== null);

/**
 * Snow, rain or both on a day at a station on the mountain, from what its observer
 * recorded. A station that only measures precipitation can tell rain from snow only by
 * its temperatures: above freezing all day is rain, below all day is snow, and a day
 * across freezing can't be told (null kind, worded "rain or snow"). An observer who
 * measured no snowfall on a day that brought water saw it rain (`observer`); a depth
 * sensor's "no new snow" can't say that (snow can settle as fast as it falls).
 */
export function mountainKind(d: MountainDay, observer = false): DayKind | null {
	const snowCm = d.new_snow_cm;
	const rainMm = d.rain_mm;
	if (snowCm !== null || rainMm !== null) {
		const snowed = (snowCm ?? 0) >= 1;
		const rained = (rainMm ?? 0) >= WET_MM;
		if (snowed && rained) return 'mix';
		if (snowed) return 'snow';
		if (rained) return 'rain';
		// Snow measured as none and rain not measured: dry only if the gauge agrees.
		if (rainMm === null && (d.precip_mm ?? 0) >= WET_MM)
			return observer && snowCm === 0 ? 'rain' : null;
		return 'dry';
	}
	if (d.precip_mm === null) return null;
	if (d.precip_mm < WET_MM) return 'dry';
	if (d.tmin_c !== null && d.tmin_c > 0) return 'rain';
	if (d.tmax_c !== null && d.tmax_c < 0) return 'snow';
	return null;
}

/** A station on the mountain's days, shaped like the snow station's for the storm logic. */
export function mountainDays(st: MountainStation): ObsDay[] {
	const observer = st.snow_method === 'observer';
	return st.daily.map((d) => ({
		date: d.date,
		new_cm: d.new_snow_cm,
		water_mm: d.precip_mm ?? d.rain_mm,
		kind: mountainKind(d, observer),
		depth_cm: d.depth_cm,
		swe_mm: null,
		tmin_c: d.tmin_c,
		tmax_c: d.tmax_c
	}));
}

/** The station the storm timeline follows: one that measures snow, mid first, then the
 * highest of those between the bands. */
export function timelineStation(stations: MountainStation[]): MountainStation | null {
	for (const band of ['mid', 'summit', 'base'])
		for (const st of stations) if (st.band === band && measuresSnow(st)) return st;
	const rest = stations.filter(measuresSnow);
	return rest.sort((a, b) => (b.elev_m ?? 0) - (a.elev_m ?? 0))[0] ?? null;
}

/** Snow rounded as the rest of the tab rounds it: "12 cm", "0.8 in", "22 in". */
const amountOf = (cm: number | null, units: UnitSystem): string =>
	`${roughSnow(cm, units)} ${units === 'imperial' ? 'in' : 'cm'}`;

const addDays = (date: string, n: number): string => {
	const t = new Date(`${date}T12:00:00Z`);
	t.setUTCDate(t.getUTCDate() + n);
	return t.toISOString().slice(0, 10);
};

/** One day in a station's week: what fell, in a word or a number. */
export interface MountainCell {
	date: string;
	/** "Tue". */
	day: string;
	/** New snow as a bare number ("12"), water with its unit ("8 mm"), "0", or "–". */
	amount: string;
	/** `unsure`: water fell but the station can't tell rain from snow. */
	kind: DayKind | 'missing' | 'unsure';
	/** The whole day for a screen reader. */
	label: string;
}

export interface MountainRead {
	band: string | null;
	name: string;
	elev_m: number | null;
	/** The newest day with a record (ECCC publishes a day or two late). */
	latest: string | null;
	/** Seven days, oldest first, ending at the newest record. */
	week: MountainCell[];
	/** The week in a few words: "38 cm of snow, no rain". */
	headline: string;
	/** Snow on the ground at the newest reading, and its day. */
	depth: { cm: number; date: string } | null;
	/** Days after the newest record, up to today, not published yet: "Wed–Thu". */
	pending: string | null;
}

const KIND_WORD: Record<DayKind, string> = {
	snow: 'snow',
	mix: 'rain and snow',
	rain: 'rain',
	dry: 'dry'
};

/** A station on the mountain's last week, in numbers and a few words. */
export function mountainRead(st: MountainStation, today: string, units: UnitSystem): MountainRead {
	const byDate = new Map(st.daily.map((d) => [d.date, d]));
	const latest = st.daily.length ? st.daily[st.daily.length - 1].date : null;
	const snowy = measuresSnow(st);
	// A snowpack sensor's new snow is how much deeper the snow got (its water, the gauge's
	// catch or what the snowpack gained): no gain means no new snow, not a dry day (rain
	// can run off, and snow can settle as fast as it falls).
	const sensor = st.snow_method === 'sensor';
	const observer = st.snow_method === 'observer';
	const kindOf = (d: MountainDay) => mountainKind(d, observer);
	const week: MountainCell[] = [];
	const days: MountainDay[] = [];
	if (latest)
		for (let i = 6; i >= 0; i--) {
			const date = addDays(latest, -i);
			const d = byDate.get(date);
			const day = weekday(date);
			if (!d) {
				week.push({ date, day, amount: '–', kind: 'missing', label: `${day}: not recorded` });
				continue;
			}
			days.push(d);
			const kind = kindOf(d);
			let amount: string;
			if (snowy && d.new_snow_cm !== null && d.new_snow_cm >= 1)
				amount = roughSnow(d.new_snow_cm, units);
			else if ((d.rain_mm ?? 0) >= WET_MM) amount = roughWater(d.rain_mm, units);
			else if ((d.precip_mm ?? 0) >= WET_MM) amount = roughWater(d.precip_mm, units);
			else amount = d.new_snow_cm === null && d.precip_mm === null ? '–' : '0';
			const what =
				kind === null
					? (d.precip_mm ?? 0) >= WET_MM
						? `${roughWater(d.precip_mm, units)} of rain or snow`
						: 'not recorded'
					: kind === 'dry'
						? sensor
							? 'no new snow'
							: 'dry'
						: snowy && kind !== 'rain'
							? `${amountOf(d.new_snow_cm, units)} of ${KIND_WORD[kind]}`
							: `${roughWater(d.precip_mm ?? d.rain_mm, units)} of ${KIND_WORD[kind]}`;
			week.push({
				date,
				day,
				amount,
				kind: kind ?? (amount === '–' ? 'missing' : 'unsure'),
				label: `${day}: ${what}`
			});
		}

	const total = (vals: (number | null)[]) =>
		vals.some((v) => v !== null) ? vals.reduce<number>((a, v) => a + (v ?? 0), 0) : null;
	const snow7 = total(days.map((d) => d.new_snow_cm));
	// Rain as measured, or an observer's water on a day with no snowfall.
	const rain7 = total(days.map((d) => d.rain_mm ?? (kindOf(d) === 'rain' ? d.precip_mm : null)));
	const precip7 = total(days.map((d) => d.precip_mm));
	let headline: string;
	if (!days.length) headline = 'Nothing recorded this week';
	else if (snowy) {
		const s = (snow7 ?? 0) >= 1 ? `${amountOf(snow7, units)} of snow` : 'No new snow';
		const r =
			rain7 === null
				? ''
				: rain7 >= WET_MM
					? `, ${roughWater(rain7, units)} of rain`
					: (snow7 ?? 0) >= 1
						? ', no rain'
						: '';
		headline = s + r;
	} else if ((precip7 ?? 0) < WET_MM)
		headline = precip7 === null ? 'Nothing recorded this week' : 'Dry';
	else {
		const kinds = days.filter((d) => (d.precip_mm ?? 0) >= WET_MM).map(kindOf);
		const all = (k: DayKind) => kinds.every((x) => x === k);
		headline = `${roughWater(precip7, units)} of ${all('rain') ? 'rain' : all('snow') ? 'snow' : 'rain or snow'}`;
	}

	const lastDepth = [...st.daily].reverse().find((d) => d.depth_cm !== null);
	let pending: string | null = null;
	if (latest && latest < today) {
		const first = addDays(latest, 1);
		const last = addDays(today, -1);
		if (first <= last)
			pending = first === last ? weekday(first) : `${weekday(first)}–${weekday(last)}`;
	}
	return {
		band: st.band,
		name: st.name,
		elev_m: st.elev_m ?? null,
		latest,
		week,
		headline,
		depth: lastDepth ? { cm: lastDepth.depth_cm as number, date: lastDepth.date } : null,
		pending
	};
}
