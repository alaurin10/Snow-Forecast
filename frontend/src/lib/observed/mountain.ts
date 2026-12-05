// What the Observed tab may say about the resort itself (docs/OBSERVED-PLAN.md).
//
// A snow station speaks for its own spot and height. One in another valley, or far below
// the lifts, can record rain while it snows on the slopes: Whistler's snow pillow, at
// Callaghan Creek (1,017 m, 14 km away), called a storm "Rain" while the Roundhouse
// (1,835 m) recorded snow every day. So the tab says where each number was measured,
// leads with the weather stations on the mountain where there are some, and never
// stretches a station's reading to elevations it didn't measure.
import type { BandOut, MountainDay, MountainStation, Snotel } from '../types.gen';
import { distance, elevation, type UnitSystem } from '../units';
import { WET_MM, type DayKind } from './read';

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
