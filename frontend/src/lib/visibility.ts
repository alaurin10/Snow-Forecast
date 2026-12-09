// The cloud through the mountain's heights: the snapshot's `sky` (backend
// analysis/visibility.py), for the forecast chart's detailed cloud view. Each hour, the
// cloud cover at each height of a cross-section from below the base up to ~10 km, one
// digit (tenths) a height. An estimate: the models' levels are ~500 m apart.
import type { SkyOut } from './types.gen';

/** A tenths digit as a percentage; null for "-" or past the end. */
export const chanceOf = (digit: string | undefined): number | null =>
	digit !== undefined && digit >= '0' && digit <= '9' ? Number(digit) * 10 : null;

/** Hours from the sky's first hour to a local ISO time. */
export const skyIndex = (sky: SkyOut, iso: string): number =>
	Math.round((Date.parse(iso) - Date.parse(sky.start)) / 3.6e6);

/** The cloud cover (%) at each of the cross-section's heights at an hour of the sky; null
 *  without data. */
export function cloudAt(sky: SkyOut, k: number): number[] | null {
	const row = k >= 0 ? sky.cloud[k] : undefined;
	if (!row) return null;
	return Array.from(row, (d) => chanceOf(d) ?? 0);
}
