// What the charts draw, as SVG path data: bars, lines, ranges and shading for a run of
// steps across a plot. The forecast chart (ForecastChart.svelte) and Compare
// (CompareChart.svelte) both draw with these, so a mark looks the same on either.
// Plots are 1000 units wide; `W` is one step's width and `H` the plot's height.
import type { Step } from './forecast';

/** A drop or a number that isn't there leaves a gap. */
type Value = (st: Step) => number | null;
type Scale = (v: number) => number;

/** A line through the middle of each step, broken where a step has no value. */
export function linePath(
	steps: (Step | null)[],
	f: (st: Step, k: number) => number | null,
	y: Scale,
	W: number
): string {
	let p = '';
	let pen = false;
	steps.forEach((st, k) => {
		const v = st ? f(st, k) : null;
		if (v === null) {
			pen = false;
			return;
		}
		p += `${pen ? 'L' : 'M'}${(k * W + W / 2).toFixed(1)} ${y(v).toFixed(1)}`;
		pen = true;
	});
	return p;
}

export type SnowKind = 'snow' | 'heavy' | 'mix';
export const SNOW_KINDS: readonly SnowKind[] = ['snow', 'heavy', 'mix'];

/** The share of a step's width a bar takes. */
export const BAR = 0.72;

/** Snow per step as bars, by kind (a mixed step shows its snow part; its rain is a rain
 *  mark). `snow` gives a step's snow in the scale's units. */
export function snowBars(
	steps: (Step | null)[],
	snow: (st: Step) => number,
	y: Scale,
	W: number,
	H: number
): Record<SnowKind, string> {
	const out: Record<SnowKind, string> = { snow: '', heavy: '', mix: '' };
	const bw = W * BAR;
	steps.forEach((st, k) => {
		if (!st || st.kind === 'rain' || st.kind === 'none') return;
		const top = y(snow(st));
		if (H - top < 0.3) return;
		const x = k * W + (W - bw) / 2;
		out[st.kind] += `M${x.toFixed(2)} ${top.toFixed(1)}h${bw.toFixed(2)}V${H}h-${bw.toFixed(2)}z`;
	});
	return out;
}

/** Several locations' snow side by side in each step: bar `i` of `n`, the group a little
 *  wider than one bar would be. */
export function groupBars(
	steps: (Step | null)[],
	snow: (st: Step) => number,
	y: Scale,
	W: number,
	H: number,
	i: number,
	n: number
): string {
	const group = W * (n > 1 ? 0.84 : BAR);
	const bw = group / n;
	let p = '';
	steps.forEach((st, k) => {
		const top = st ? y(snow(st)) : H;
		if (H - top < 0.3) return;
		const x = k * W + (W - group) / 2 + i * bw;
		const w = bw * (n > 1 ? 0.88 : 1);
		p += `M${x.toFixed(2)} ${top.toFixed(1)}h${w.toFixed(2)}V${H.toFixed(1)}h-${w.toFixed(2)}z`;
	});
	return p;
}

/** Where a step's rain mark stands: narrower than a snow bar, in the step's middle. */
export const rainBox = (k: number, W: number) => ({ x: k * W + (W - W * 0.5) / 2, w: W * 0.5 });

/** Rain: short solid marks along the bottom on their own small scale, never the snow's
 *  (the two kinds of inch aren't comparable). `height` is null where there's no mark. */
export function rainBars(steps: (Step | null)[], height: Value, W: number, H: number): string {
	let p = '';
	steps.forEach((st, k) => {
		const h = st ? height(st) : null;
		if (h === null) return;
		const { x, w } = rainBox(k, W);
		p += `M${x.toFixed(2)} ${(H - h).toFixed(1)}h${w.toFixed(2)}V${H}h-${w.toFixed(2)}z`;
	});
	return p;
}

/** The snow ratio: solid where snow is falling, faint where it's dry (as it would fall). */
export function ratioLines(
	steps: (Step | null)[],
	y: Scale,
	W: number
): { solid: string; dry: string } {
	let solid = '';
	let dry = '';
	const at = (k: number, slr: number) => `${(k * W + W / 2).toFixed(1)} ${y(slr).toFixed(1)}`;
	for (let k = 1; k < steps.length; k++) {
		const a = steps[k - 1];
		const b = steps[k];
		if (!a || !b || a.slr === null || b.slr === null) continue;
		const seg = `M${at(k - 1, a.slr)}L${at(k, b.slr)}`;
		if (a.snow > 0.05 || b.snow > 0.05) solid += seg;
		else dry += seg;
	}
	return { solid, dry };
}

/** The models' spread as a band behind the line. */
export function rangeBand(steps: (Step | null)[], lo: Value, hi: Value, y: Scale, W: number) {
	const ok = steps.flatMap((st, k) => {
		const a = st ? lo(st) : null;
		const b = st ? hi(st) : null;
		return a === null || b === null ? [] : [{ x: k * W + W / 2, a, b }];
	});
	if (ok.length < 2) return '';
	const pt = (x: number, v: number) => `${x.toFixed(1)} ${y(v).toFixed(1)}`;
	return (
		ok.map((p, k) => `${k ? 'L' : 'M'}${pt(p.x, p.b)}`).join('') +
		[...ok]
			.reverse()
			.map((p) => `L${pt(p.x, p.a)}`)
			.join('') +
		'Z'
	);
}

/** Cloud cover (0–100) as a band about a lane's middle, as thick as the cover. */
export function coverBand(steps: (Step | null)[], f: Value, y0: number, h: number, W: number) {
	if (!steps.length) return '';
	const mid = y0 + h / 2;
	const pts = steps.map((st, k) => ({
		x: k * W + W / 2,
		h: (((st ? f(st) : null) ?? 0) / 100) * (h / 2 - 2)
	}));
	const top = [{ x: 0, h: pts[0].h }, ...pts, { x: 1000, h: pts[pts.length - 1].h }];
	return (
		top.map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(1)} ${(mid - p.h).toFixed(1)}`).join('') +
		[...top]
			.reverse()
			.map((p) => `L${p.x.toFixed(1)} ${(mid + p.h).toFixed(1)}`)
			.join('') +
		'Z'
	);
}

/** Night shading. It helps where steps are hours; at 6 and 12 hours, where each bar is
 *  already a block of the day, shading every other one just makes stripes. */
export const nightsShown = (stepHours: number) => stepHours < 6;
export const nightPath = (steps: Step[], W: number, H: number) =>
	steps.length && nightsShown(steps[0].hours)
		? steps
				.map((st, k) =>
					st.night ? `M${(k * W).toFixed(2)} 0h${W.toFixed(2)}v${H}h-${W.toFixed(2)}z` : ''
				)
				.join('')
		: '';

/** Snow ratio zones (the backend's bands: 8, 11, 14 and 17 to 1). */
export const ZONES = [
	{ lo: 4, hi: 9.5, name: 'Heavy & wet', cls: 'z-wet' },
	{ lo: 9.5, hi: 12.5, name: 'Average', cls: 'z-avg' },
	{ lo: 12.5, hi: 15.5, name: 'Light', cls: 'z-light' },
	{ lo: 15.5, hi: 20, name: 'Dry powder', cls: 'z-dry' }
];
export const ratioWord = (v: number) =>
	v < 9.5 ? 'heavy & wet' : v < 12.5 ? 'average' : v < 15.5 ? 'light' : 'dry powder';

/** The scale the snow ratio is always on: its zones' edges. */
export const RATIO_AXIS = { min: 4, max: 20, ticks: [5, 8, 11, 14, 17, 20] };
/** Cloud cover's: 0 to 100%. */
export const COVER_AXIS = { min: 0, max: 100, ticks: [0, 25, 50, 75, 100] };
