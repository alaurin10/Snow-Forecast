// Where a slide could run (docs/MAP-PLAN.md, B7.3): the app's own experimental estimate.
//
// A grid version of Flow-Py (D'Amboise and others 2022, doi:10.5194/gmd-15-2423-2022).
// Every start cell sets off with no speed. Going from a cell to one of its eight
// neighbours, a slide gains the height it falls and loses distance × tan(angle), so it
// stops where the line back up to its start has flattened to that angle; what's left is
// how fast it's going, as a height (`energy`, at most `maxHead`), and can carry it over
// flats and up the far side. The flow splits between the neighbours by how steep the way
// is (to the power 8) and by which way it was going, and dies out where it has spread too
// thin. The power, the cut-off and the height are the ones used for western Canada in
// Sykes and others 2024 (doi:10.5194/nhess-24-947-2024), whose angle, 24°, is for the
// biggest slides; smaller ones stop on steeper ground (config `runout_angle`).
//
// Flow-Py runs each start on its own. Here they run together in one pass, from the highest
// energy line (height + energy) down, each cell keeping the most energy that reaches it and
// at most one start's worth of flow, which spreads much as separate starts do.
//
// Trees, cornices and gullies narrower than a pixel or two aren't in it.

/** The flow's spread: 1 is a fan, large is the steepest way only. */
const CUT = 0.003;
/** How finely the energy line is sorted, metres: less than any step loses. */
const STEP = 1;

/** The eight neighbours, clockwise from north. */
export const DC = [0, 1, 1, 1, 0, -1, -1, -1] as const;
export const DR = [-1, -1, 0, 1, 1, 1, 0, -1] as const;
const LEN = DC.map((c, k) => Math.hypot(c, DR[k]));

export interface Ground {
	data: Float32Array;
	width: number;
	height: number;
	/** Metres per pixel. */
	m: number;
}

export interface Flow {
	/** Speed left, as metres of height; −1 where nothing reaches. */
	energy: Float32Array;
	/** The ways the flow left each cell: bit k for neighbour k. */
	edges: Uint8Array;
	/** The angle's tangent, and the most energy. */
	tan: number;
	maxHead: number;
}

/** Cells in order of a height, taken from one end (a bucket queue). */
class Buckets {
	private heads: Int32Array;
	private next: Int32Array;
	private cells: Int32Array;
	private used = 0;
	private at: number;
	private readonly dir: 1 | -1;
	constructor(
		private lo: number,
		hi: number,
		capacity: number,
		down: boolean
	) {
		const n = Math.ceil((hi - lo) / STEP) + 2;
		this.heads = new Int32Array(n).fill(-1);
		this.next = new Int32Array(capacity);
		this.cells = new Int32Array(capacity);
		this.dir = down ? -1 : 1;
		this.at = down ? n - 1 : 0;
	}
	push(cell: number, height: number) {
		if (this.used === this.cells.length) {
			const grow = (a: Int32Array) => {
				const b = new Int32Array(a.length * 2);
				b.set(a);
				return b;
			};
			this.next = grow(this.next);
			this.cells = grow(this.cells);
		}
		const last = this.heads.length - 1;
		const b = Math.max(0, Math.min(last, Math.floor((height - this.lo) / STEP)));
		this.cells[this.used] = cell;
		this.next[this.used] = this.heads[b];
		this.heads[b] = this.used++;
	}
	/** The next cell, −1 when there are none left. */
	pop(): number {
		while (this.at >= 0 && this.at < this.heads.length) {
			const e = this.heads[this.at];
			if (e >= 0) {
				this.heads[this.at] = this.next[e];
				return this.cells[e];
			}
			this.at += this.dir;
		}
		return -1;
	}
}

function range(data: Float32Array): [number, number] {
	let lo = Infinity;
	let hi = -Infinity;
	for (let i = 0; i < data.length; i++) {
		if (data[i] < lo) lo = data[i];
		if (data[i] > hi) hi = data[i];
	}
	return [lo, hi];
}

const pow8 = (x: number) => {
	const b = x * x;
	const c = b * b;
	return c * c;
};

/**
 * Where slides from the `start` cells (1) could run, stopping at `angle` degrees.
 * `pause` lets other work in and says whether to carry on: null if not.
 */
export async function runout(
	g: Ground,
	start: Uint8Array,
	angle: number,
	maxHead: number,
	pause: () => Promise<boolean> = async () => true
): Promise<Flow | null> {
	const { data: z, width: W, height: H, m } = g;
	const n = W * H;
	const tan = Math.tan((angle * Math.PI) / 180);
	const energy = new Float32Array(n).fill(-1);
	const edges = new Uint8Array(n);
	/** Flow arriving, and its direction (weighted by the flow). */
	const flow = new Float32Array(n);
	const vx = new Float32Array(n);
	const vy = new Float32Array(n);
	const done = new Uint8Array(n);
	const [lo, hi] = range(z);
	let starts = 0;
	for (let i = 0; i < n; i++) starts += start[i];
	const q = new Buckets(lo, hi + maxHead, Math.max(1024, starts * 3), true);
	for (let i = 0; i < n; i++)
		if (start[i]) {
			energy[i] = 0;
			q.push(i, z[i]);
		}
	const loss = LEN.map((l) => l * m * tan);
	const share = new Float64Array(8);
	const left = new Float64Array(8);
	for (let count = 1; ; count++) {
		if (count % 60000 === 0 && !(await pause())) return null;
		const i = q.pop();
		if (i < 0) break;
		if (done[i]) continue;
		done[i] = 1;
		const r = (i / W) | 0;
		const c = i - r * W;
		// The grid's edge: beyond it nothing is known.
		if (r === 0 || c === 0 || r === H - 1 || c === W - 1) continue;
		const own = start[i];
		const f = Math.min(1, flow[i] + own);
		const speed = Math.hypot(vx[i], vy[i]);
		const e = energy[i];
		let sum = 0;
		for (let k = 0; k < 8; k++) {
			share[k] = 0;
			const j = i + DR[k] * W + DC[k];
			const drop = z[i] - z[j];
			const e2 = e + drop - loss[k];
			if (e2 <= 0 || done[j]) continue;
			// Which way it was going counts on the flat; a start has no direction yet.
			const along = speed > 0 ? (vx[i] * DC[k] + vy[i] * DR[k]) / (speed * LEN[k]) : 0;
			const keep = own + (along > 0.01 ? flow[i] * along : 0);
			if (keep <= 0) continue;
			// Flow-Py's steepness term: tan of half the angle from straight up, so level
			// ground is 1 and uphill still has a little.
			const s = drop / (LEN[k] * m);
			const t = s + Math.sqrt(1 + s * s);
			left[k] = e2;
			sum += share[k] = pow8(t) * keep;
		}
		if (sum <= 0) continue;
		// Ways too thin to follow give their part to the others, so a slide stops for want of
		// speed and not for having spread.
		let kept = 0;
		for (let k = 0; k < 8; k++) {
			if ((share[k] / sum) * f < CUT) share[k] = 0;
			else kept += share[k];
		}
		for (let k = 0; k < 8; k++) {
			if (!share[k]) continue;
			const part = (share[k] / kept) * f;
			const j = i + DR[k] * W + DC[k];
			edges[i] |= 1 << k;
			flow[j] += part;
			vx[j] += (part * DC[k]) / LEN[k];
			vy[j] += (part * DR[k]) / LEN[k];
			const e2 = left[k] < maxHead ? left[k] : maxHead;
			if (e2 > energy[j]) {
				energy[j] = e2;
				q.push(j, z[j] + e2);
			}
		}
	}
	return { energy, edges, tan, maxHead };
}

/**
 * The start cells whose slide reaches a cell: the same steps walked back uphill, keeping
 * the least energy a slide needs at each cell to get there. A start sets off with none,
 * so it reaches the cell where none is needed.
 */
export function above(
	g: Ground,
	start: Uint8Array,
	flow: Pick<Flow, 'edges' | 'tan' | 'maxHead'>,
	cell: number
): number[] {
	const { data: z, width: W, height: H, m } = g;
	const { edges, tan, maxHead } = flow;
	const need = new Map<number, number>([[cell, 0]]);
	const done = new Set<number>();
	const out: number[] = [];
	const [lo, hi] = range(z);
	const q = new Buckets(lo, hi + maxHead, 1024, false);
	q.push(cell, z[cell]);
	for (let j = q.pop(); j >= 0; j = q.pop()) {
		if (done.has(j)) continue;
		done.add(j);
		const want = need.get(j)!;
		if (j !== cell && start[j] && want <= 0) out.push(j);
		const r = (j / W) | 0;
		const c = j - r * W;
		for (let k = 0; k < 8; k++) {
			const r2 = r - DR[k];
			const c2 = c - DC[k];
			if (r2 < 0 || c2 < 0 || r2 >= H || c2 >= W) continue;
			const i = r2 * W + c2;
			if (!(edges[i] & (1 << k)) || done.has(i)) continue;
			// Rounding of the 32-bit heights can't turn away a slide that only just got here.
			const w = want - (z[i] - z[j]) + LEN[k] * m * tan;
			const w2 = w < 0.001 ? 0 : w;
			if (w2 > maxHead || w2 >= (need.get(i) ?? Infinity)) continue;
			need.set(i, w2);
			q.push(i, z[i] + w2);
		}
	}
	return out;
}

/** Start cells in patches smaller than `min` cells taken out (joined at sides or corners). */
export function dropSmall(start: Uint8Array, W: number, H: number, min: number): Uint8Array {
	if (min <= 1) return start;
	const out = start.slice();
	const seen = new Uint8Array(start.length);
	const patch: number[] = [];
	for (let i = 0; i < start.length; i++) {
		if (!start[i] || seen[i]) continue;
		patch.length = 0;
		patch.push(i);
		seen[i] = 1;
		for (let n = 0; n < patch.length; n++) {
			const r = (patch[n] / W) | 0;
			const c = patch[n] - r * W;
			for (let k = 0; k < 8; k++) {
				const r2 = r + DR[k];
				const c2 = c + DC[k];
				if (r2 < 0 || c2 < 0 || r2 >= H || c2 >= W) continue;
				const j = r2 * W + c2;
				if (start[j] && !seen[j]) {
					seen[j] = 1;
					patch.push(j);
				}
			}
		}
		if (patch.length < min) for (const j of patch) out[j] = 0;
	}
	return out;
}
