// How well you'll see at each band: the snapshot's `sky` (backend
// analysis/visibility.py), one character an hour. In the cloud, under it or above it, and
// what's falling, as five words; and the chance of cloud through the mountain's heights.
// An estimate: the models' cloud is at levels ~500 m apart, so a cloud base can be a few
// hundred metres off.
import type { HourlyOut, SkyOut } from './types.gen';
import { dateOf, hourOf } from './time';

export type Vis = 'clear' | 'above' | 'grey' | 'flat' | 'whiteout';
/** Best to worst. */
export const VIS_ORDER: readonly Vis[] = ['clear', 'above', 'grey', 'flat', 'whiteout'];
const LETTER: Record<string, Vis> = {
	c: 'clear',
	a: 'above',
	g: 'grey',
	f: 'flat',
	w: 'whiteout'
};
export const VIS_WORD: Record<Vis, string> = {
	clear: 'Clear',
	above: 'Above the clouds',
	grey: 'Overcast',
	flat: 'Flat light',
	whiteout: 'Whiteout'
};
/** For a table cell or a label: the words, the longest cut down. */
export const VIS_MID: Record<Vis, string> = {
	clear: 'Clear',
	above: 'Above cloud',
	grey: 'Overcast',
	flat: 'Flat light',
	whiteout: 'Whiteout'
};
/** For tight spots (a phone's metric chip, the map's pins). */
export const VIS_SHORT: Record<Vis, string> = {
	clear: 'Clear',
	above: 'Above',
	grey: 'Grey',
	flat: 'Flat',
	whiteout: 'White'
};
/** What each word means, in a few words. */
export const VIS_NOTE: Record<Vis, string> = {
	clear: 'little cloud overhead',
	above: 'cloud below, clear sky above',
	grey: 'under the cloud: the terrain stands out',
	flat: 'in cloud or fog: little contrast',
	whiteout: 'in cloud with snow, or heavy or blowing snow'
};
/** Clear and above the clouds share the sun's colour: both are bright days. */
export const VIS_COLOR: Record<Vis, string> = {
	clear: 'var(--vis-clear)',
	above: 'var(--vis-clear)',
	grey: 'var(--vis-grey)',
	flat: 'var(--vis-flat)',
	whiteout: 'var(--vis-white)'
};
/** Text on each colour. */
export const VIS_INK: Record<Vis, string> = {
	clear: 'var(--vis-clear-ink)',
	above: 'var(--vis-clear-ink)',
	grey: 'var(--vis-grey-ink)',
	flat: 'var(--vis-flat-ink)',
	whiteout: 'var(--vis-white-ink)'
};
/** The legend's swatches: clear and above share one. */
export const VIS_KEY: { vis: Vis; label: string }[] = [
	{ vis: 'clear', label: 'Clear or above the clouds' },
	{ vis: 'grey', label: 'Overcast' },
	{ vis: 'flat', label: 'Flat light' },
	{ vis: 'whiteout', label: 'Whiteout' }
];

export const visOf = (letter: string | undefined): Vis | null => (letter && LETTER[letter]) || null;
/** A tenths digit as a chance (%); null for "-" or past the end. */
export const chanceOf = (digit: string | undefined): number | null =>
	digit !== undefined && digit >= '0' && digit <= '9' ? Number(digit) * 10 : null;

/** Hours from the sky's first hour to a local ISO time. */
export const skyIndex = (sky: SkyOut, iso: string): number =>
	Math.round((Date.parse(iso) - Date.parse(sky.start)) / 3.6e6);

/** One band's word at an hour of the sky. */
export const visAt = (sky: SkyOut, band: number, k: number): Vis | null =>
	k < 0 ? null : visOf(sky.vis[band]?.[k]);

/** The chance (%) one band is in cloud at an hour of the sky. */
export const inCloudAt = (sky: SkyOut, band: number, k: number): number | null =>
	k < 0 ? null : chanceOf(sky.in_cloud[band]?.[k]);

/** One word for several hours: the commonest, a tie going to the worse. */
export function summarise(vs: readonly (Vis | null)[]): Vis | null {
	const n = new Map<Vis, number>();
	for (const v of vs) if (v) n.set(v, (n.get(v) ?? 0) + 1);
	let best: Vis | null = null;
	for (const v of VIS_ORDER)
		if ((n.get(v) ?? 0) > 0 && (n.get(v) ?? 0) >= (n.get(best!) ?? 0)) best = v;
	return best;
}

/** The worst word among several hours. */
export function worst(vs: readonly (Vis | null)[]): Vis | null {
	let w = -1;
	for (const v of vs) if (v) w = Math.max(w, VIS_ORDER.indexOf(v));
	return w < 0 ? null : VIS_ORDER[w];
}

/** The chance of cloud (%) at each of the cross-section's heights at an hour of the sky;
 *  null without data. */
export function cloudAt(sky: SkyOut, k: number): number[] | null {
	const row = k >= 0 ? sky.cloud[k] : undefined;
	if (!row) return null;
	return Array.from(row, (d) => chanceOf(d) ?? 0);
}

/** The lowest deck through the cross-section at an hour: where the chance of cloud first
 *  reaches `min` (%) going up, and where it drops below it again; null if nowhere. The
 *  top is null when the cloud runs past the section's top. */
export function deckAt(
	sky: SkyOut,
	k: number,
	min = 50
): { base: number; top: number | null } | null {
	const row = cloudAt(sky, k);
	if (!row) return null;
	const z = sky.z_m;
	const i = row.findIndex((v) => v >= min);
	if (i < 0) return null;
	let j = i;
	while (j + 1 < row.length && row[j + 1] >= min) j++;
	return { base: z[i], top: j + 1 < row.length ? z[j] : null };
}

export interface DaySight {
	/** Each band's word over the lift hours (base first), and its worst hour. */
	bands: (Vis | null)[];
	worst: (Vis | null)[];
}

/** Each day's sight at each band over the lift hours (9 am to 4 pm, local), by date.
 *  `hourly` is any band's hourly series: its times say which hour is which. */
export function daySight(
	sky: SkyOut | null | undefined,
	hourly: HourlyOut,
	start = 9,
	end = 16
): Map<string, DaySight> {
	const out = new Map<string, DaySight>();
	if (!sky || !hourly.t.length) return out;
	const off = skyIndex(sky, hourly.t[0]);
	const n = sky.vis.length;
	const by = new Map<string, (Vis | null)[][]>();
	hourly.t.forEach((t, j) => {
		const h = hourOf(t);
		if (h < start || h >= end) return;
		const k = j + off;
		if (k < 0 || k >= (sky.vis[0]?.length ?? 0)) return;
		const day = by.get(dateOf(t)) ?? Array.from({ length: n }, () => []);
		for (let b = 0; b < n; b++) day[b].push(visAt(sky, b, k));
		by.set(dateOf(t), day);
	});
	for (const [date, day] of by) {
		const bands = day.map((hs) => summarise(hs));
		if (bands.some((v) => v)) out.set(date, { bands, worst: day.map((hs) => worst(hs)) });
	}
	return out;
}

/** "Summit whiteout · Mid flat light · Base overcast", summit first: how a stack of
 *  bands reads aloud. */
export function sightWords(names: readonly string[], vs: readonly (Vis | null)[]): string {
	return vs
		.map((v, i) => (v ? `${names[i]} ${VIS_WORD[v].toLowerCase()}` : null))
		.filter(Boolean)
		.reverse()
		.join(' · ');
}

/** A mountain cut into `n` slices, tip down, as polygon points in an 18 × 15 box (base
 *  first, so slice i is band i): the summit's slice is the smallest, as on a mountain. */
export function mountainSlices(n: number, W = 18, H = 15, gap = 1.2): string[] {
	if (n <= 0) return [];
	const step = (H - gap * (n - 1)) / n;
	const half = (y: number) => ((W / 2) * y) / H;
	return Array.from({ length: n }, (_, i) => {
		const top = (n - 1 - i) * (step + gap);
		const bot = top + step;
		const pts =
			top < 0.01
				? [
						[W / 2, 0],
						[W / 2 + half(bot), bot],
						[W / 2 - half(bot), bot]
					]
				: [
						[W / 2 - half(top), top],
						[W / 2 + half(top), top],
						[W / 2 + half(bot), bot],
						[W / 2 - half(bot), bot]
					];
		return pts.map(([x, y]) => `${x.toFixed(2)},${y.toFixed(2)}`).join(' ');
	});
}

/** The same mountain as SVG markup, for places drawn outside Svelte (the map's pins). */
export function mountainSvg(vs: readonly (Vis | null)[], width = 16): string {
	const polys = mountainSlices(vs.length)
		.map((pts, i) => {
			const v = vs[i];
			return v
				? `<polygon points="${pts}" style="fill:${VIS_COLOR[v]}"/>`
				: `<polygon points="${pts}" class="none"/>`;
		})
		.join('');
	return `<svg viewBox="0 0 18 15" width="${width}" height="${((width * 15) / 18).toFixed(1)}" aria-hidden="true">${polys}</svg>`;
}

/** Names for a stack of bands when only their count is known (the map's pins). */
export const bandNames = (n: number): string[] =>
	n === 3
		? ['Base', 'Mid', 'Summit']
		: n === 2
			? ['Base', 'Summit']
			: Array.from({ length: n }, (_, i) => `Band ${i + 1}`);
