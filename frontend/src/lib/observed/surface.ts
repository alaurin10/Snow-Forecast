// The snow now, estimated for each elevation from the last two days of weather there
// (the chart's past hours: measured where a station or radar could, else the models):
// how much snow fell, whether it rained, how warm it got after and how hard the wind
// blew. A label and a few facts, never a report, and never whether terrain is safe.
import type { BandOut } from '../types.gen';
import { roughSnow } from '../confidence';
import { speed, temperature, type UnitSystem } from '../units';
import { weekday } from '../time';

/** New snow worth calling fresh (cm), and any new snow at all. */
export const FRESH_CM = 5;
const SOME_CM = 1;
/** Rain that wets or crusts the surface (mm). */
export const RAIN_MM = 2;
/** Gusts that move new snow around (km/h), and that pack old snow. */
export const WINDY_KMH = 50;
const PACKED_KMH = 60;
/** An hour with this much snow (cm) or rain (mm) counts as snowing or raining. */
const HOUR_CM = 0.2;
const HOUR_MM = 0.2;

export interface Surface {
	band: string;
	label: string;
	elev_m: number;
	/** A few words: "Wind-affected". */
	title: string;
	/** Up to three short facts: "9 in new", "Gusts 44 mph". */
	chips: string[];
}

const median = (vals: number[]): number | null => {
	if (!vals.length) return null;
	const s = [...vals].sort((a, b) => a - b);
	const m = s.length >> 1;
	return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
const max = (vals: (number | null)[]): number | null => {
	const got = vals.filter((v): v is number => v !== null && v !== undefined);
	return got.length ? Math.max(...got) : null;
};
const min = (vals: (number | null)[]): number | null => {
	const got = vals.filter((v): v is number => v !== null && v !== undefined);
	return got.length ? Math.min(...got) : null;
};
const total = (vals: (number | null)[]) => vals.reduce<number>((a, v) => a + (v ?? 0), 0);

/** The surface at one elevation, or null without past hours to read. */
export function surfaceOf(band: BandOut, units: UnitSystem): Surface | null {
	const p = band.past;
	if (!p || !p.t.length) return null;
	const n = p.t.length;
	const snowAt = (i: number) => p.snow_cm[i] ?? 0;
	const rainAt = (i: number) => p.rain_mm[i] ?? 0;
	const snowCm = total(p.snow_cm);
	const rainMm = total(p.rain_mm);
	let lastSnow = -1;
	let lastRain = -1;
	for (let i = 0; i < n; i++) {
		if (snowAt(i) >= HOUR_CM) lastSnow = i;
		if (rainAt(i) >= HOUR_MM) lastRain = i;
	}
	const temps = p.temp_c;
	const now = [...temps].reverse().find((t) => t !== null) ?? null;
	const low12 = min(temps.slice(-12));
	const high = max(temps);
	const highAfter = lastSnow >= 0 && lastSnow < n - 1 ? max(temps.slice(lastSnow + 1)) : null;
	const gust = max(p.gust_kmh);
	const snowAfterRain = lastRain < 0 ? snowCm : total(p.snow_cm.slice(lastRain + 1));
	const ratio = median(
		(p.slr ?? [])
			.map((r, i) => (snowAt(i) >= HOUR_CM ? r : null))
			.filter((r): r is number => r !== null && r !== undefined)
	);
	// The day it rained most, to name it.
	let wettest = -1;
	for (let i = 0; i < n; i++) if (wettest < 0 || rainAt(i) > rainAt(wettest)) wettest = i;
	const today = p.t[n - 1].slice(0, 10);
	const rainDay = wettest >= 0 ? p.t[wettest].slice(0, 10) : today;

	const amount = (cm: number) => `${roughSnow(cm, units)} ${units === 'imperial' ? 'in' : 'cm'}`;
	const deg = (c: number | null) => temperature(c, units).replace(/[CF]$/, '');
	const chips: string[] = [];
	let title: string;

	if (rainMm >= RAIN_MM && snowAfterRain < FRESH_CM) {
		chips.push(rainDay === today ? 'Rain today' : `Rain ${weekday(rainDay)}`);
		if ((now ?? 1) <= 0 || (low12 ?? 1) <= -1) {
			title = 'Crust likely';
			chips.push('Then a freeze');
		} else {
			title = 'Wet snow';
			chips.push('Above freezing');
		}
		if (snowAfterRain >= SOME_CM) chips.push(`${amount(snowAfterRain)} on top`);
	} else if (snowCm >= FRESH_CM) {
		chips.push(`${amount(snowCm)} new`);
		if ((gust ?? 0) >= WINDY_KMH) {
			title = 'Wind-affected';
			chips.push(`Gusts ${speed(gust, units)}`);
		} else if ((highAfter ?? -1) > 1) {
			title = 'Heavy new snow';
			chips.push('Warmed after');
		} else if (ratio !== null && ratio >= 14) title = 'Fresh powder';
		else if (ratio !== null && ratio <= 9) title = 'Dense new snow';
		else title = 'Fresh snow';
		if (rainMm >= RAIN_MM) chips.push('Over a rain crust');
		else if (high !== null && high <= 0) chips.push('Below freezing');
	} else if (snowCm >= SOME_CM) {
		title = 'A little new snow';
		chips.push(`${amount(snowCm)} new`);
		if (high !== null) chips.push(`High ${deg(high)}`);
	} else if ((high ?? -1) > 1 && (low12 ?? 1) < -1) {
		title = 'Melt-freeze';
		chips.push('Firm mornings', `High ${deg(high)}`);
	} else if ((high ?? -1) > 1 || (now ?? -1) > 0) {
		title = 'Soft, wet snow';
		chips.push('No new snow', `High ${deg(high)}`);
	} else if ((gust ?? 0) >= PACKED_KMH) {
		title = 'Wind-packed';
		chips.push('No new snow', `Gusts ${speed(gust, units)}`);
	} else {
		title = 'Settled snow';
		chips.push('No new snow');
		if (low12 !== null) chips.push(`Low ${deg(low12)}`);
	}
	return {
		band: band.band,
		label: band.label,
		elev_m: band.elev_m,
		title,
		chips: chips.slice(0, 3)
	};
}

/** Every elevation's surface, highest first. */
export function surfaces(bands: BandOut[], units: UnitSystem): Surface[] {
	return bands
		.map((b) => surfaceOf(b, units))
		.filter((s): s is Surface => s !== null)
		.sort((a, b) => b.elev_m - a.elev_m);
}

/** When the past hours' snow (or rain) fell heaviest, in a few words: "Wed evening". */
export function heaviest(band: BandOut | undefined): string | null {
	const p = band?.past;
	if (!p || !p.t.length) return null;
	const snowy = total(p.snow_cm) >= 0.5;
	const series = snowy ? p.snow_cm : p.rain_mm;
	if (!snowy && total(p.rain_mm) < 0.5) return null;
	// The six-hour block with the most.
	let best = -1;
	let bestSum = -1;
	for (let i = 0; i + 6 <= p.t.length; i += 1) {
		const s = total(series.slice(i, i + 6));
		if (s > bestSum) [best, bestSum] = [i, s];
	}
	if (best < 0) best = 0;
	const at = p.t[Math.min(p.t.length - 1, best + 3)];
	const hour = Number(at.slice(11, 13));
	const part = hour < 6 ? 'night' : hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening';
	const day =
		at.slice(0, 10) === p.t[p.t.length - 1].slice(0, 10) ? 'Today' : weekday(at.slice(0, 10));
	return `${snowy ? 'Most snow' : 'Most rain'}: ${day} ${part}`;
}
