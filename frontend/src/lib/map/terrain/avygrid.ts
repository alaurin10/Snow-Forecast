// The Avalanche layer over one elevation grid: the start zones (concern.ts) of every
// forecast zone on it and where slides from them could run (runout.ts), then what a tap or
// a line on it wants to know. Plain code, so the worker and the tests run the same.
import { contours } from 'd3-contour';
import { bilinear, halve, into, latOf, lonOf, smooth, type Grid } from './grid';
import { metresPerPixel } from './dem';
import { hornAt } from './analysis';
import {
	concernClass,
	lookup,
	Scorer,
	type ConcernFactors,
	type ConcernInputs,
	type ConcernParams
} from './concern';
import { above, dropSmall, runout, type Flow } from './runout';

/** Values over a grid of their own, read at this one's pixels (wind effect, sun hours). */
export interface Field {
	grid: Grid;
	data: Float32Array;
	scale: number;
}

export interface AvyZone {
	inputs: ConcernInputs;
	wind: Field | null;
	hours: Field | null;
}

/** Slides run on a grid of about 25 m whatever the zoom: finer changes where they get to
 *  very little (a percent or two of the ground), and takes four times as long. */
const RUN_M = 20;

/** A slope is judged at the size of one that slides, not cell by cell: the ground is
 *  smoothed over about this far (a Gaussian's sigma, metres) before its angle is taken... */
const GROUND_M = 25;
/** ...and the scores over this far, so a face is one zone and not a patchwork. */
const SCORE_M = 38;

/** The slides of one size: where they start, and how they ran, on the runouts' grid. */
interface Slides {
	size: number;
	start: Uint8Array;
	flow: Pick<Flow, 'edges' | 'tan' | 'maxHead'>;
}

export interface AvyGrid {
	grid: Grid;
	/** The zone each pixel is in: 1 for the first, 0 for none. */
	zoneOf: Uint8Array;
	zones: { inputs: ConcernInputs; scorer: Scorer; wind: Field | null; hours: Field | null }[];
	/** The ground start zones are judged on: smoothed. */
	soft: Float32Array;
	/** The score, smoothed: what's drawn. */
	score: Float32Array;
	/** The start-zone class of that (−1 none). */
	cls: Int8Array;
	/** 0 nothing reaches, 1 the largest size's slides, 2 the smallest's too. */
	reach: Uint8Array;
	/** The runouts' grid: this one, or it at half the detail (`k` pixels of it to one). */
	run: Grid;
	k: 1 | 2;
	/** The largest sizes' slides, biggest first. */
	slides: Slides[];
}

const read = (f: Field | null, g: Grid, r: number, c: number): number | null => {
	if (!f) return null;
	const [px, py] = into(g, f.grid, c + 0.5, r + 0.5);
	return bilinear(f.data, f.grid.width, f.grid.height, px, py) * f.scale;
};

const DEG = 180 / Math.PI;

/** Work out a grid. `pause` lets other work in and says whether to go on: null if not. */
export async function avyGrid(
	grid: Grid,
	zoneOf: Uint8Array,
	list: AvyZone[],
	params: ConcernParams,
	pause: () => Promise<boolean> = async () => true
): Promise<AvyGrid | null> {
	const { width: W, height: H, data } = grid;
	const zones = list.map((z) => ({ ...z, scorer: new Scorer(z.inputs, params) }));
	const soft = smooth(data, W, H, GROUND_M / grid.m);
	const own = new Float32Array(W * H);
	const start = new Uint8Array(W * H);
	/** The size of slide each start sets off, in tenths. */
	const largest = new Uint8Array(W * H);
	const smallest = new Uint8Array(W * H);
	const minSlope = params.slope[0][0];
	const minTan2 = Math.tan(minSlope / DEG) ** 2;
	for (let r = 1; r < H - 1; r++) {
		if (r % 128 === 0 && !(await pause())) return null;
		const m8 = 8 * metresPerPixel(latOf(grid.y0 + r + 0.5, grid.z), grid.z);
		for (let c = 1; c < W - 1; c++) {
			const i = r * W + c;
			if (!zoneOf[i] || data[i] === 0) continue;
			// hornAt, written out: no object per pixel.
			const a = soft[i - W - 1];
			const b = soft[i - W];
			const cc = soft[i - W + 1];
			const d = soft[i - 1];
			const f = soft[i + 1];
			const gg = soft[i + W - 1];
			const h = soft[i + W];
			const ii = soft[i + W + 1];
			const dzdx = (cc + 2 * f + ii - (a + 2 * d + gg)) / m8;
			const dzdy = (gg + 2 * h + ii - (a + 2 * b + cc)) / m8;
			const t2 = dzdx * dzdx + dzdy * dzdy;
			if (t2 < minTan2) continue;
			let aspect = Math.atan2(-dzdx, dzdy) * DEG;
			if (aspect < 0) aspect += 360;
			const z = zones[zoneOf[i] - 1];
			const s = z.scorer;
			const drawn = s.at(
				soft[i],
				Math.atan(Math.sqrt(t2)) * DEG,
				Math.round(aspect / 45) % 8,
				z.wind && read(z.wind, grid, r, c),
				z.hours && read(z.hours, grid, r, c)
			);
			if (drawn >= 0) own[i] = s.score;
			if (!s.starts) continue;
			start[i] = 1;
			for (let k = 0; s.starts >> k; k++) {
				if (!(s.starts & (1 << k))) continue;
				const [lo, hi] = s.sizes(k);
				largest[i] = Math.max(largest[i], Math.round(hi * 10));
				smallest[i] = Math.max(smallest[i], Math.round(lo * 10));
			}
		}
	}
	if (!(await pause())) return null;
	const score = smooth(own, W, H, SCORE_M / grid.m);
	const cls = new Int8Array(W * H).fill(-1);
	for (let i = 0; i < score.length; i++) {
		// Gentle ground takes a class from the slopes beside it only once it's a drawn one.
		if (!zoneOf[i] || data[i] === 0 || (!own[i] && score[i] < params.classes[0])) score[i] = 0;
		cls[i] = concernClass(score[i], params.classes);
		// Slides start where a start zone is drawn, nowhere else.
		if (cls[i] < params.runout.minClass) start[i] = 0;
	}
	// The starts and their sizes on the runouts' grid: half a cell of starts makes one.
	const k = grid.m < RUN_M ? 2 : 1;
	const run = k === 2 ? halve(grid) : grid;
	const { width: w, height: h } = run;
	let from = start;
	let big = largest;
	let small = smallest;
	if (k === 2) {
		from = new Uint8Array(w * h);
		big = new Uint8Array(w * h);
		small = new Uint8Array(w * h);
		for (let i = 0; i < from.length; i++) {
			const r = (i / w) | 0;
			const a = 2 * r * W + 2 * (i - r * w);
			const b = a + W;
			from[i] = start[a] + start[a + 1] + start[b] + start[b + 1] >= 2 ? 1 : 0;
			big[i] = Math.max(largest[a], largest[a + 1], largest[b], largest[b + 1]);
			small[i] = Math.max(smallest[a], smallest[a + 1], smallest[b], smallest[b + 1]);
		}
	}
	const reached = new Uint8Array(w * h);
	const slides: Slides[] = [];
	const kept = dropSmall(from, w, h, params.runout.minArea / (run.m * run.m));
	for (const [sizes, mark] of [
		[big, 1],
		[small, 2]
	] as const) {
		const there = new Set<number>();
		for (let i = 0; i < kept.length; i++) if (kept[i]) there.add(sizes[i]);
		for (const s of [...there].sort((a, b) => b - a)) {
			const these = new Uint8Array(w * h);
			for (let i = 0; i < these.length; i++) these[i] = kept[i] && sizes[i] === s ? 1 : 0;
			const angle = lookup(params.runout.angle, s / 10);
			const flow = await runout(run, these, angle, params.runout.maxHead, pause);
			if (!flow) return null;
			const { energy, edges, tan, maxHead } = flow;
			for (let i = 0; i < reached.length; i++)
				if (energy[i] >= 0 && reached[i] < mark) reached[i] = mark;
			if (mark === 1) slides.push({ size: s / 10, start: these, flow: { edges, tan, maxHead } });
		}
	}
	let reach = reached;
	if (k === 2) {
		reach = new Uint8Array(W * H);
		for (let r = 0; r < 2 * h; r++)
			for (let c = 0; c < 2 * w; c++) reach[r * W + c] = reached[(r >> 1) * w + (c >> 1)];
	}
	return { grid, zoneOf, zones, soft, score, cls, reach, run, k, slides };
}

/** What could come down on a spot. */
export interface Above {
	/** The problem it would be, as listed; null when the bulletin lists none. */
	problem: string | null;
	/** The largest size that reaches here. */
	size: number;
	/** The highest start's height over the spot, metres. */
	up: number;
	/** The starts, outlined: [lon, lat] rings. */
	outline: number[][][][];
}

export interface AvySpot {
	factors: ConcernFactors;
	above: Above | null;
}

/** A spot on a worked-out grid, or null off it (or outside every zone, with nothing above). */
export function avySpot(g: AvyGrid, px: number, py: number): AvySpot | null {
	const { grid, zones } = g;
	const { width: W, height: H, data } = grid;
	const c = Math.floor(px);
	const r = Math.floor(py);
	if (r < 1 || c < 1 || r >= H - 1 || c >= W - 1) return null;
	const cell = r * W + c;
	const zone = zones[g.zoneOf[cell] - 1];
	if (!zone) return null;
	score(g, cell);
	// The class is the drawn one; the factors are this very spot's.
	const factors = { ...zone.scorer.factors(g.soft[cell]), cls: g.cls[cell] };
	const { run, k } = g;
	const spot = Math.min(run.height - 1, (r / k) | 0) * run.width + ((c / k) | 0);
	const from: number[] = [];
	let found: Omit<Above, 'outline'> | null = null;
	for (const s of g.slides) {
		const cells = above(run, s.start, s.flow, spot);
		if (!cells.length) continue;
		for (const i of cells) from.push(i);
		const top = cells.reduce((a, b) => (run.data[b] > run.data[a] ? b : a));
		// The biggest slide names it; the height is the highest start's, whatever its size.
		if (!found) found = { problem: problemOf(g, top, s.size), size: s.size, up: 0 };
		found.up = Math.max(found.up, run.data[top] - data[cell]);
	}
	return { factors, above: found && { ...found, outline: outline(run, from) } };
}

/** Score one cell again, with its own zone's scorer. */
function score(g: AvyGrid, cell: number): Scorer | null {
	const { grid, soft } = g;
	const { width: W } = grid;
	const zone = g.zones[g.zoneOf[cell] - 1];
	if (!zone) return null;
	const r = (cell / W) | 0;
	const c = cell - r * W;
	const m = metresPerPixel(latOf(grid.y0 + r + 0.5, grid.z), grid.z);
	const { slope, aspect } = hornAt(soft, W, r, c, m, m);
	zone.scorer.at(
		soft[cell],
		slope,
		Math.round(aspect / 45) % 8,
		read(zone.wind, grid, r, c),
		read(zone.hours, grid, r, c)
	);
	return zone.scorer;
}

/** The listed problem behind a start's slide of a size (`cell` on the runouts' grid). */
function problemOf(g: AvyGrid, cell: number, size: number): string | null {
	const { run, k, grid } = g;
	const r = (cell / run.width) | 0;
	const c = cell - r * run.width;
	for (let dr = 0; dr < k; dr++)
		for (let dc = 0; dc < k; dc++) {
			const i = (r * k + dr) * grid.width + c * k + dc;
			const s = score(g, i);
			if (!s) continue;
			const { problems } = g.zones[g.zoneOf[i] - 1].inputs;
			const n = problems.findIndex((_, j) => s.starts & (1 << j) && s.sizes(j)[1] === size);
			if (n >= 0) return problems[n].name;
		}
	return null;
}

/** Cells as outlines in degrees. */
function outline(g: Grid, cells: number[]): number[][][][] {
	const W = g.width;
	let r0 = Infinity;
	let r1 = -Infinity;
	let c0 = Infinity;
	let c1 = -Infinity;
	for (const i of cells) {
		const r = (i / W) | 0;
		const c = i - r * W;
		r0 = Math.min(r0, r);
		r1 = Math.max(r1, r);
		c0 = Math.min(c0, c);
		c1 = Math.max(c1, c);
	}
	// A clear cell all round, so every outline closes.
	const w = c1 - c0 + 3;
	const h = r1 - r0 + 3;
	const mask = new Array<number>(w * h).fill(0);
	for (const i of cells) {
		const r = (i / W) | 0;
		mask[(r - r0 + 1) * w + (i - r * W) - c0 + 1] = 1;
	}
	const [shape] = contours().size([w, h]).thresholds([0.5])(mask);
	return shape.coordinates.map((poly) =>
		poly.map((ring) =>
			ring.map(([x, y]) => [lonOf(g.x0 + c0 - 1 + x, g.z), latOf(g.y0 + r0 - 1 + y, g.z)])
		)
	);
}

/** A spot on a line: 2 in a start zone (elevated or higher), 1 in a runout, 0 in neither. */
export type Exposure = 0 | 1 | 2;

export function exposureAt(g: AvyGrid, px: number, py: number): Exposure {
	const { width: W, height: H } = g.grid;
	const c = Math.floor(px);
	const r = Math.floor(py);
	if (r < 0 || c < 0 || r >= H || c >= W) return 0;
	const i = r * W + c;
	return g.cls[i] >= 1 ? 2 : g.reach[i] ? 1 : 0;
}
