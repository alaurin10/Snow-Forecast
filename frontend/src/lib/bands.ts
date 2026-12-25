// The three elevations: their names, and the overview's rows at one of them.
import type { OverviewRow } from './types.gen';

export type BandName = 'base' | 'mid' | 'summit';
export const BANDS: readonly BandName[] = ['base', 'mid', 'summit'];
export const BAND_WORD: Record<BandName, string> = { base: 'Base', mid: 'Mid', summit: 'Summit' };

/** Something for each elevation. */
export const eachBand = <T>(f: (b: BandName) => T): Record<BandName, T> => ({
	base: f('base'),
	mid: f('mid'),
	summit: f('summit')
});

/** The next one up, and from the summit back to the base. */
export const nextBand = (b: BandName): BandName => BANDS[(BANDS.indexOf(b) + 1) % BANDS.length];

/** A row as the server sends it, whose own numbers are mid-mountain's, with its totals and
 *  its periods' amounts at `band` instead. */
export function atBand(row: OverviewRow, band: BandName): OverviewRow {
	const at = row.bands?.find((b) => b.band === band);
	if (!at) return row;
	const { snow_cm, rain_mm, ptype, ...totals } = at;
	const periods = row.periods?.map((p, i) => ({
		...p,
		snow_cm: snow_cm[i],
		rain_mm: rain_mm[i],
		ptype: ptype[i]
	}));
	return { ...row, ...totals, periods };
}
