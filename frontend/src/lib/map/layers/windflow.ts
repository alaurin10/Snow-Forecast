// The wind aloft's flow, moving: fine white lines drifting with the wind over its colours,
// as the Weather app draws it, all the time (the timeline paused or playing), so the way
// it blows reads at a glance. The colours say how strong it is; the lines say which way,
// and move faster where it's stronger, without hiding the colours: thin, with a soft dark
// edge so they read over the palest and the darkest alike.
//
// A canvas over the map's (under its markers) draws them. From the frame's vectors
// (./windstreaks.ts reads them) it works out, for a grid of points every few pixels on
// screen, where the wind carries a line there and how fast (screenField); then each frame
// it moves a few hundred lines along that field and draws each with a fading tail of
// where it has been (Swarm). Each line lives a few seconds, fading in and out, and starts
// again somewhere else. Between two frames of the timeline the field holds both frames'
// wind and the lines follow it blended by the slider's place (setShare), smoothly; a new
// pair of frames is worked out a few rows a frame (FieldBuild), with the lines carrying on.
// While the map pans, zooms or turns the lines go along with it, drawn with each of its
// frames: carried as the map moved (a similarity, from where two points on screen went),
// and following the field they had, read through the same movement, or a quick coarser
// one once the map has moved far; a full field is worked out again once it comes to rest.
// Tilted (3D), the screen doesn't move as one picture: there they fade while it moves.
//
// It costs the most on a big screen (every line is stroked twice a frame, and its canvas
// covers the whole map), so there it has fewer lines for its size, a canvas held to a
// budget of pixels (../pixels.ts) and a coarser grid; and wherever frames come too slowly
// it draws fewer lines until they don't (Pace).
import type { Map as MlMap } from 'maplibre-gl';
import { budgetRatio, FLOW_PIXELS } from '../pixels';
import { sample, type VectorGrid } from './windstreaks';

/** The screen grid's spacing (CSS pixels), at the finest. */
export const CELL = 10;
/** The most points in the screen grid: on a bigger screen they're spaced further apart
 *  (each is several of MapLibre's projections, worked out when the map comes to rest). */
const MAX_FIELD_POINTS = 12_000;
/** The grid's spacing for a view of this size (CSS px). */
export const cellFor = (width: number, height: number) =>
	Math.max(CELL, Math.ceil(Math.sqrt((width * height) / MAX_FIELD_POINTS)));
/** A line's speed on screen (px/s) at a wind against the top (0–1): a crawl in a breeze,
 *  a brisk run in the strongest. */
export const pxPerSec = (k: number) => 14 + 96 * k;
/** One line for about this much screen (px²), and at most MAX_LINES (a 1440 × 900
 *  window's worth: a bigger one has them a little further apart). */
const AREA_PER_LINE = 520;
const MAX_LINES = 2400;
/** Each line's tail: a point kept every TAIL_EVERY seconds, TAIL of them. */
export const TAIL = 16;
const TAIL_EVERY = 0.04;
/** A line lives this long (s), fading in over FADE_IN and out over FADE_OUT. */
const LIFE_MIN = 2.2;
const LIFE_MAX = 5;
const FADE_IN = 0.5;
const FADE_OUT = 0.8;
/** Widths (CSS px) for light, moderate and strong winds; and how many shades of alpha
 *  the lines are drawn in (each shade one path). */
const WIDTHS = [1, 1.4, 1.9];
const SHADES = 16;

/** One frame's wind on the screen grid: for each point (row-major) its velocity in px/s
 *  and its strength against the top (0–1); NaN where there's none to draw. */
export interface FieldSet {
	vx: Float32Array;
	vy: Float32Array;
	k: Float32Array;
}

/** The wind on screen, `cols` by `rows` points `cell` px apart: a frame's (its arrays
 *  here), and the next frame's too (`next`) while the slider is between the two. */
export interface ScreenField extends FieldSet {
	cols: number;
	rows: number;
	cell: number;
	next?: FieldSet;
}

/** The wind (km/h, east and north) at a point, or null where there's none. */
export type Wind = (lon: number, lat: number) => [number, number] | null;

/**
 * Works out the wind on screen over a `width` by `height` view a few rows at a time
 * (step), so a new field doesn't hold up the frames being drawn: at each grid point the
 * wind there (from each of `winds`, km/h east and north: a frame, and the next) turned
 * into the way it runs on screen (`project` and `unproject` between screen and degrees,
 * so a turned, tilted or round map is right too) and a speed by its strength against
 * `top`. Below `calm` a line barely moves.
 */
export class FieldBuild {
	readonly field: ScreenField;
	private row = 0;
	private sets: FieldSet[];

	constructor(
		width: number,
		height: number,
		cell: number,
		private unproject: (x: number, y: number) => [number, number] | null,
		private project: (lon: number, lat: number) => [number, number],
		private winds: Wind[],
		private top: number,
		private calm: number
	) {
		const cols = Math.ceil(width / cell) + 1;
		const rows = Math.ceil(height / cell) + 1;
		const n = cols * rows;
		const set = (): FieldSet => ({
			vx: new Float32Array(n).fill(NaN),
			vy: new Float32Array(n).fill(NaN),
			k: new Float32Array(n).fill(NaN)
		});
		this.sets = winds.slice(0, 2).map(set);
		this.field = { cols, rows, cell, ...this.sets[0], next: this.sets[1] };
	}

	get done(): boolean {
		return this.row >= this.field.rows;
	}

	/** Work out rows until `budgetMs` has gone by (all of them by default); true once the
	 *  whole field is. */
	step(budgetMs = Infinity, clock: () => number = () => performance.now()): boolean {
		const end = Number.isFinite(budgetMs) ? clock() + budgetMs : Infinity;
		while (this.row < this.field.rows) {
			this.doRow(this.row++);
			if (end !== Infinity && clock() >= end) break;
		}
		return this.done;
	}

	private doRow(i: number): void {
		const { cols, cell } = this.field;
		const d = 0.01;
		for (let j = 0; j < cols; j++) {
			const x = j * cell;
			const y = i * cell;
			const ll = this.unproject(x, y);
			if (!ll || !Number.isFinite(ll[0]) || !Number.isFinite(ll[1])) continue;
			if (Math.abs(ll[1]) > 85) continue;
			const p = this.project(ll[0], ll[1]);
			// Off the edge of a round world: the point isn't where it was asked for.
			if (!(Math.abs(p[0] - x) <= cell && Math.abs(p[1] - y) <= cell)) continue;
			const at = i * cols + j;
			// Which way east and north run on screen here, worked out once, if needed.
			let basis: [number, number, number, number] | null = null;
			for (let s = 0; s < this.sets.length; s++) {
				const w = this.winds[s](ll[0], ll[1]);
				if (!w) continue;
				const set = this.sets[s];
				const speed = Math.hypot(w[0], w[1]);
				const strength = Math.min(1, speed / this.top);
				set.k[at] = strength;
				if (speed < this.calm) {
					set.vx[at] = 0;
					set.vy[at] = 0;
					continue;
				}
				if (!basis) {
					const e = this.project(ll[0] + d, ll[1]);
					const nn = this.project(ll[0], ll[1] + d);
					const ex = e[0] - p[0];
					const ey = e[1] - p[1];
					const nx = nn[0] - p[0];
					const ny = nn[1] - p[1];
					const el = Math.hypot(ex, ey) || 1;
					const nl = Math.hypot(nx, ny) || 1;
					basis = [ex / el, ey / el, nx / nl, ny / nl];
				}
				let dx = w[0] * basis[0] + w[1] * basis[2];
				let dy = w[0] * basis[1] + w[1] * basis[3];
				const dl = Math.hypot(dx, dy) || 1;
				const v = pxPerSec(strength);
				dx = (dx / dl) * v;
				dy = (dy / dl) * v;
				set.vx[at] = dx;
				set.vy[at] = dy;
			}
		}
	}
}

/** The wind on screen, all at once (FieldBuild): one frame's, or blending into `next`'s. */
export function screenField(
	width: number,
	height: number,
	cell: number,
	unproject: (x: number, y: number) => [number, number] | null,
	project: (lon: number, lat: number) => [number, number],
	wind: Wind,
	top: number,
	calm: number,
	next?: Wind
): ScreenField {
	const b = new FieldBuild(
		width,
		height,
		cell,
		unproject,
		project,
		next ? [wind, next] : [wind],
		top,
		calm
	);
	b.step();
	return b.field;
}

/** The field at a point on screen, between its grid's four nearest points, `share` of the
 *  way from the frame to the next (where the field has both): [vx, vy, k], or null where
 *  neither has wind there. */
export function fieldAt(
	f: ScreenField,
	x: number,
	y: number,
	share = 0
): [number, number, number] | null {
	const fj = x / f.cell;
	const fi = y / f.cell;
	if (!(fj >= 0 && fi >= 0 && fj <= f.cols - 1 && fi <= f.rows - 1)) return null;
	const j0 = Math.min(Math.floor(fj), f.cols - 2);
	const i0 = Math.min(Math.floor(fi), f.rows - 2);
	const wj = fj - j0;
	const wi = fi - i0;
	const a = i0 * f.cols + j0;
	const b = a + 1;
	const c = a + f.cols;
	const d = c + 1;
	const mix = (arr: Float32Array) =>
		(arr[a] * (1 - wj) + arr[b] * wj) * (1 - wi) + (arr[c] * (1 - wj) + arr[d] * wj) * wi;
	const vx = mix(f.vx);
	const vy = mix(f.vy);
	const k = mix(f.k);
	const has = Number.isFinite(vx) && Number.isFinite(vy) && Number.isFinite(k);
	const n = f.next;
	if (!n || share <= 0) return has ? [vx, vy, k] : null;
	const vx2 = mix(n.vx);
	const vy2 = mix(n.vy);
	const k2 = mix(n.k);
	const has2 = Number.isFinite(vx2) && Number.isFinite(vy2) && Number.isFinite(k2);
	if (has && has2) {
		const s = Math.min(1, share);
		return [vx + (vx2 - vx) * s, vy + (vy2 - vy) * s, k + (k2 - k) * s];
	}
	return has ? [vx, vy, k] : has2 ? [vx2, vy2, k2] : null;
}

/** A turn, a change of scale and a shift of the screen, z → a·z + b with points as
 *  complex numbers (x + iy): how the map moved under the lines between two moments. */
export interface Similarity {
	ar: number;
	ai: number;
	br: number;
	bi: number;
}

/** The similarity that takes `p0` to `q0` and `p1` to `q1` (null if p0 and p1 meet). */
export function similarity(
	p0: [number, number],
	p1: [number, number],
	q0: [number, number],
	q1: [number, number]
): Similarity | null {
	const dx = p1[0] - p0[0];
	const dy = p1[1] - p0[1];
	const ex = q1[0] - q0[0];
	const ey = q1[1] - q0[1];
	const dd = dx * dx + dy * dy;
	if (!(dd > 0)) return null;
	const ar = (ex * dx + ey * dy) / dd;
	const ai = (ey * dx - ex * dy) / dd;
	const s = {
		ar,
		ai,
		br: q0[0] - (ar * p0[0] - ai * p0[1]),
		bi: q0[1] - (ar * p0[1] + ai * p0[0])
	};
	return Object.values(s).every(Number.isFinite) ? s : null;
}

/** Where `s` takes the point (x, y). */
export function moved(s: Similarity, x: number, y: number): [number, number] {
	return [s.ar * x - s.ai * y + s.br, s.ar * y + s.ai * x + s.bi];
}

/** The similarity that undoes `s`. */
export function undo(s: Similarity): Similarity {
	const m = s.ar * s.ar + s.ai * s.ai;
	const ir = s.ar / m;
	const ii = -s.ai / m;
	return { ar: ir, ai: ii, br: -(ir * s.br - ii * s.bi), bi: -(ir * s.bi + ii * s.br) };
}

/** Near enough no movement at all. */
const still = (s: Similarity) =>
	Math.abs(s.ar - 1) + Math.abs(s.ai) < 1e-6 && Math.abs(s.br) + Math.abs(s.bi) < 1e-3;

/** How many lines for a view of this size (CSS px). */
export const linesFor = (width: number, height: number) =>
	Math.max(0, Math.min(MAX_LINES, Math.round((width * height) / AREA_PER_LINE)));

/**
 * How many of the lines to draw, by how fast frames come: fewer while they come slower
 * than SLOW_MS apart, more again (up to all of them) while they come faster than FAST_MS,
 * but not back to a number that was too many. The lines are the only thing the map draws
 * every frame while it's still, so on a machine that can't keep up they make way. It
 * looks at about half a second of frames at a time, each at the number it's trying.
 */
export class Pace {
	/** Lines to draw now. */
	active: number;
	/** The most it will go back up to: just under a number that proved too many. */
	private ceiling: number;
	private spent = 0;
	private frames = 0;
	static readonly SLOW_MS = 24;
	static readonly FAST_MS = 18;
	/** How long (ms), and how many frames at the least, it watches before a change. */
	static readonly WINDOW_MS = 500;
	static readonly MIN_FRAMES = 6;
	static readonly FLOOR = 250;

	constructor(private total: number) {
		this.active = total;
		this.ceiling = total;
	}

	/** One frame drawn, `ms` after the one before. */
	frame(ms: number): void {
		// Not a frame drawn on time: a stalled tab, or the first after a pause.
		if (!(ms > 0) || ms > 1000) return;
		this.spent += ms;
		if (++this.frames < Pace.MIN_FRAMES || this.spent < Pace.WINDOW_MS) return;
		const avg = this.spent / this.frames;
		this.spent = 0;
		this.frames = 0;
		const floor = Math.min(this.total, Pace.FLOOR);
		if (avg > Pace.SLOW_MS && this.active > floor) {
			this.ceiling = Math.max(floor, Math.round(this.active * 0.95));
			this.active = Math.max(floor, Math.round(this.active * 0.7));
		} else if (avg < Pace.FAST_MS && this.active < this.ceiling) {
			this.active = Math.min(this.ceiling, Math.round(this.active * 1.1) + 1);
		}
	}
}

/** A line's alpha by its age: in over FADE_IN, out over FADE_OUT. */
export function envelope(age: number, life: number): number {
	return Math.max(0, Math.min(1, age / FADE_IN, (life - age) / FADE_OUT));
}

/**
 * The lines: where each is, where it has been (its tail, newest last), its age and life.
 */
export class Swarm {
	readonly n: number;
	readonly x: Float32Array;
	readonly y: Float32Array;
	readonly age: Float32Array;
	readonly life: Float32Array;
	/** The strength where each is (0–1). */
	readonly k: Float32Array;
	/** Each line's tail, TAIL points of x, y. */
	readonly tail: Float32Array;
	/** How many of its tail points each has. */
	readonly kept: Uint8Array;
	/** Time since each kept its last tail point. */
	readonly since: Float32Array;

	constructor(
		n: number,
		private width: number,
		private height: number,
		private rand: () => number = Math.random
	) {
		this.n = n;
		this.x = new Float32Array(n);
		this.y = new Float32Array(n);
		this.age = new Float32Array(n);
		this.life = new Float32Array(n);
		this.k = new Float32Array(n);
		this.tail = new Float32Array(n * TAIL * 2);
		this.kept = new Uint8Array(n);
		this.since = new Float32Array(n);
		for (let p = 0; p < n; p++) {
			this.spawn(p);
			// Not all born at once.
			this.age[p] = this.rand() * this.life[p];
		}
	}

	/** Start a line again somewhere else. */
	spawn(p: number): void {
		this.x[p] = this.rand() * this.width;
		this.y[p] = this.rand() * this.height;
		this.age[p] = 0;
		this.life[p] = LIFE_MIN + this.rand() * (LIFE_MAX - LIFE_MIN);
		this.kept[p] = 0;
		this.since[p] = TAIL_EVERY;
	}

	/** Carry every line, and its tail, with the map as it moved (`s`). */
	carry(s: Similarity): void {
		const { ar, ai, br, bi } = s;
		for (let p = 0; p < this.n; p++) {
			const x = this.x[p];
			const y = this.y[p];
			this.x[p] = ar * x - ai * y + br;
			this.y[p] = ar * y + ai * x + bi;
		}
		const t = this.tail;
		for (let i = 0; i < t.length; i += 2) {
			const x = t[i];
			const y = t[i + 1];
			t[i] = ar * x - ai * y + br;
			t[i + 1] = ar * y + ai * x + bi;
		}
	}

	/** Move the first `count` lines (all of them unless told) along the field by `dt`
	 *  seconds. A line with no wind under it, off the screen or at the end of its life
	 *  starts again elsewhere. */
	step(f: ScreenField | Sampler, dt: number, count = this.n): void {
		const at: Sampler = typeof f === 'function' ? f : (x, y) => fieldAt(f, x, y);
		for (let p = 0; p < Math.min(count, this.n); p++) {
			this.age[p] += dt;
			const v = at(this.x[p], this.y[p]);
			if (!v || this.age[p] >= this.life[p]) {
				this.spawn(p);
				continue;
			}
			// Keep a tail point every TAIL_EVERY seconds, dropping the oldest.
			this.since[p] += dt;
			if (this.since[p] >= TAIL_EVERY) {
				this.since[p] = 0;
				const base = p * TAIL * 2;
				if (this.kept[p] === TAIL) this.tail.copyWithin(base, base + 2, base + TAIL * 2);
				else this.kept[p]++;
				const at = base + (this.kept[p] - 1) * 2;
				this.tail[at] = this.x[p];
				this.tail[at + 1] = this.y[p];
			}
			this.x[p] += v[0] * dt;
			this.y[p] += v[1] * dt;
			this.k[p] = v[2];
			if (
				this.x[p] < -2 ||
				this.y[p] < -2 ||
				this.x[p] > this.width + 2 ||
				this.y[p] > this.height + 2
			)
				this.spawn(p);
		}
	}
}

/** The field at a point on screen, however it's worked out. */
export type Sampler = (x: number, y: number) => [number, number, number] | null;

/** The wind at a point from the first grid that has it, wrapping round the world. */
function windAt(grids: VectorGrid[], lon: number, lat: number): [number, number] | null {
	const wrapped = ((((lon + 180) % 360) + 360) % 360) - 180;
	for (const g of grids) {
		const got = sample(g, wrapped, lat);
		if (got) return got;
	}
	return null;
}

/** The most points in a quick field worked out while the map moves (coarser: it's done
 *  between two frames of a drag). */
const QUICK_FIELD_POINTS = 2500;
/** Time (ms) a frame may spend on a field being worked out in the background. */
const BUILD_BUDGET_MS = 4;
/** While the map moves the lines ride along with it on the field they had, moved as the
 *  map moved; once the map has moved this far from where the field was worked out (a
 *  share of the view's shorter side, a turn in radians, a change of scale), and no
 *  sooner than QUICK_EVERY_MS after the last, a quick one for the view as it is. */
const DRIFT_SHIFT = 0.12;
const DRIFT_TURN = 0.12;
const DRIFT_SCALE = 1.2;
const QUICK_EVERY_MS = 200;
/** Tilted more than this (degrees), the screen doesn't move as a flat picture, so the
 *  lines fade while the map moves, as before. */
const FOLLOW_MAX_PITCH = 5;

/** Which frames a field is of: the frame's name and the next's (null: one frame). */
type Pair = readonly [string, string | null];

/** A field and where on the map it was worked out: the places under the two anchor
 *  points on screen then. */
interface Placed {
	field: ScreenField;
	pair: Pair;
	at: [[number, number], [number, number]];
}

/** The moving lines over a map. */
export class WindFlow {
	private canvas: HTMLCanvasElement;
	private ctx: CanvasRenderingContext2D | null;
	private grids: VectorGrid[] = [];
	private nextGrids: VectorGrid[] | null = null;
	private pair: Pair = ['', null];
	/** How far the slider is from the frame to the next (0–1). */
	private share = 0;
	private top = 100;
	private calm = 5;
	private maxzoom = 24;
	private placed: Placed | null = null;
	/** A field being worked out a few rows a frame, to replace `placed` when done. */
	private building: (Omit<Placed, 'field'> & { build: FieldBuild }) | null = null;
	private swarm: Swarm | null = null;
	private pace: Pace | null = null;
	private width = 0;
	private height = 0;
	private ratio = 1;
	private frame = 0;
	private last = 0;
	private moving = false;
	/** Moving, and the lines go along with it. */
	private following = false;
	/** Where the anchors were on the map at the last frame drawn (to carry the lines). */
	private lastAt: [[number, number], [number, number]] | null = null;
	private lastQuick = 0;
	private gone = false;

	constructor(private map: MlMap) {
		this.canvas = document.createElement('canvas');
		this.canvas.className = 'wind-flow';
		Object.assign(this.canvas.style, {
			position: 'absolute',
			left: '0',
			top: '0',
			width: '100%',
			height: '100%',
			pointerEvents: 'none',
			transition: 'opacity 0.25s ease-out'
		});
		this.canvas.setAttribute('aria-hidden', 'true');
		// Over the map, under its markers (which come after the map's canvas).
		const mapCanvas = map.getCanvas();
		mapCanvas.insertAdjacentElement('afterend', this.canvas);
		this.ctx = this.canvas.getContext('2d');
		map.on('movestart', this.onMoveStart);
		map.on('moveend', this.onMoveEnd);
		map.on('render', this.onRender);
		map.on('resize', this.onResize);
		document.addEventListener('visibilitychange', this.onVisibility);
	}

	/**
	 * Draw this wind (the frame's vectors, the region's fine ones first) against `top`,
	 * hidden from `maxzoom` in; with `next`, the next frame's too, blended by setShare.
	 * `pair` names the two frames. The lines carry on where they are, and the field they
	 * follow is worked out in the background (the one on hand till then).
	 */
	setField(
		grids: (VectorGrid | null | undefined)[],
		top: number,
		calm: number,
		maxzoom = 24,
		next: (VectorGrid | null | undefined)[] | null = null,
		pair: Pair = ['', null]
	) {
		const ok = (g: VectorGrid | null | undefined): g is VectorGrid => !!g;
		const same =
			pair[0] !== '' &&
			pair[0] === this.pair[0] &&
			pair[1] === this.pair[1] &&
			top === this.top &&
			calm === this.calm &&
			maxzoom === this.maxzoom;
		this.grids = grids.filter(ok);
		this.nextGrids = next ? next.filter(ok) : null;
		if (this.nextGrids && !this.nextGrids.length) this.nextGrids = null;
		this.pair = this.nextGrids ? pair : [pair[0], null];
		this.top = top;
		this.calm = calm;
		this.maxzoom = maxzoom;
		if (same && (this.placed || this.building)) return;
		// The first field, or one while the map moves: at once (a quick one if moving).
		if (!this.placed) this.rebuild(true);
		else if (this.moving) this.rebuildNow(true);
		else this.startBuild();
	}

	/** How far the slider is from the frame to the next (0–1). */
	setShare(share: number) {
		this.share = Math.min(1, Math.max(0, share));
	}

	remove(): void {
		this.gone = true;
		cancelAnimationFrame(this.frame);
		this.map.off('movestart', this.onMoveStart);
		this.map.off('moveend', this.onMoveEnd);
		this.map.off('render', this.onRender);
		this.map.off('resize', this.onResize);
		document.removeEventListener('visibilitychange', this.onVisibility);
		this.canvas.remove();
	}

	private onMoveStart = () => {
		this.moving = true;
		// A field half worked out is for the view the map is leaving.
		this.building = null;
		this.following = this.map.getPitch() <= FOLLOW_MAX_PITCH && !!this.placed;
		this.lastQuick = performance.now();
		if (!this.following) this.canvas.style.opacity = '0';
	};

	private onMoveEnd = () => {
		const followed = this.following;
		this.moving = false;
		this.following = false;
		// Lines that rode along carry on; faded ones start again.
		if (followed) this.startBuild();
		else this.rebuild(true);
	};

	/** While the map moves, the lines are drawn with each of its frames, so the two keep
	 *  together. */
	private onRender = () => {
		if (this.following) this.drawFrame(performance.now());
	};

	private onResize = () => {
		this.rebuild(true);
	};

	private onVisibility = () => {
		if (!document.hidden) this.start();
	};

	/** The two anchor points on screen: the middle, and a little right of it (inside the
	 *  smallest globe). */
	private anchors(): [[number, number], [number, number]] {
		const w = this.width;
		const h = this.height;
		return [
			[w / 2, h / 2],
			[w / 2 + Math.min(w, h) / 8, h / 2]
		];
	}

	/** Where the anchor points are on the map now (null if either is off it). */
	private anchorsAt(): [[number, number], [number, number]] | null {
		const out: [number, number][] = [];
		for (const [x, y] of this.anchors()) {
			const ll = this.map.unproject([x, y]);
			if (!ll || !Number.isFinite(ll.lng) || !Number.isFinite(ll.lat)) return null;
			const back = this.map.project([ll.lng, ll.lat]);
			if (!(Math.abs(back.x - x) < 1 && Math.abs(back.y - y) < 1)) return null;
			out.push([ll.lng, ll.lat]);
		}
		return [out[0], out[1]];
	}

	/** How the map has moved since the anchors were at `at` on it (null: can't tell). */
	private movedSince(at: [[number, number], [number, number]]): Similarity | null {
		const [p0, p1] = this.anchors();
		const q0 = this.map.project(at[0]);
		const q1 = this.map.project(at[1]);
		return similarity(p0, p1, [q0.x, q0.y], [q1.x, q1.y]);
	}

	/** The canvas fitted to the map; false if there's nothing to draw. */
	private fit(): boolean {
		if (this.gone || !this.ctx) return false;
		const el = this.map.getContainer();
		const width = el.clientWidth;
		const height = el.clientHeight;
		const hidden = !this.grids.length || this.map.getZoom() >= this.maxzoom || !width || !height;
		if (hidden) {
			this.placed = null;
			this.building = null;
			this.canvas.style.opacity = '0';
			this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
			return false;
		}
		const ratio = budgetRatio(width, height, globalThis.devicePixelRatio || 1, FLOW_PIXELS);
		if (width !== this.width || height !== this.height || ratio !== this.ratio) {
			this.width = width;
			this.height = height;
			this.ratio = ratio;
			this.canvas.width = Math.round(width * ratio);
			this.canvas.height = Math.round(height * ratio);
			this.swarm = null;
		}
		return true;
	}

	/** A field for the view as it is now, worked out a few rows at a time (`cell` apart). */
	private newBuild(cell: number): (Omit<Placed, 'field'> & { build: FieldBuild }) | null {
		const at = this.anchorsAt();
		if (!at) return null;
		const m = this.map;
		const winds: Wind[] = [(lon, lat) => windAt(this.grids, lon, lat)];
		const next = this.nextGrids;
		if (next) winds.push((lon, lat) => windAt(next, lon, lat));
		const build = new FieldBuild(
			this.width,
			this.height,
			cell,
			(x, y) => {
				const ll = m.unproject([x, y]);
				return [ll.lng, ll.lat];
			},
			(lon, lat) => {
				const p = m.project([lon, lat]);
				return [p.x, p.y];
			},
			winds,
			this.top,
			this.calm
		);
		return { build, pair: this.pair, at };
	}

	/** A new field at once; `fresh` also starts the lines again. */
	private rebuild(fresh: boolean): void {
		if (!this.fit()) return;
		const b = this.newBuild(cellFor(this.width, this.height));
		if (!b) return;
		b.build.step();
		this.placed = { field: b.build.field, pair: b.pair, at: b.at };
		this.building = null;
		if (fresh || !this.swarm) this.newSwarm();
		this.canvas.style.opacity = '1';
		this.start();
	}

	/** A quick, coarser field at once, for the view while the map moves. */
	private rebuildNow(quick: boolean): void {
		if (!this.fit()) return;
		const cell = quick
			? Math.max(CELL, Math.ceil(Math.sqrt((this.width * this.height) / QUICK_FIELD_POINTS)))
			: cellFor(this.width, this.height);
		const b = this.newBuild(cell);
		if (!b) return;
		b.build.step();
		this.placed = { field: b.build.field, pair: b.pair, at: b.at };
		this.lastQuick = performance.now();
		if (!this.swarm) this.newSwarm();
	}

	/** A field for the view as it is, worked out in the background. */
	private startBuild(): void {
		if (!this.fit()) return;
		if (!this.swarm) return this.rebuild(true);
		this.building = this.newBuild(cellFor(this.width, this.height));
		this.canvas.style.opacity = '1';
		this.start();
	}

	private newSwarm(): void {
		const n = linesFor(this.width, this.height);
		// The same view size keeps what the pace learnt.
		if (this.swarm?.n !== n || !this.pace) this.pace = new Pace(n);
		this.swarm = new Swarm(n, this.width, this.height);
		this.lastAt = null;
	}

	/** How far between its two frames to read a field: the slider's share if it's of the
	 *  frames on the slider; one that ends where they begin, at its end (till the new one
	 *  is worked out). */
	private shareFor(pair: Pair): number {
		const want = this.pair;
		if (pair[0] === want[0] && pair[1] === want[1]) return this.share;
		if (pair[1] !== null && pair[1] === want[0]) return 1;
		if (pair[0] === want[0]) return 0;
		return this.share;
	}

	private start(): void {
		if (this.frame || this.gone) return;
		this.last = performance.now();
		this.frame = requestAnimationFrame(this.tick);
	}

	private tick = (now: number) => {
		this.frame = 0;
		if (this.gone || document.hidden || !this.placed || !this.swarm || !this.ctx) return;
		// Moving, the map's own frames draw the lines (onRender).
		if (!this.moving) this.drawFrame(now);
		this.frame = requestAnimationFrame(this.tick);
	};

	/** Move the lines on by the time since the last frame, and draw them. */
	private drawFrame(now: number): void {
		const swarm = this.swarm;
		const ctx = this.ctx;
		if (!swarm || !ctx || !this.placed) return;
		if (this.map.getZoom() >= this.maxzoom) {
			if (this.canvas.style.opacity !== '0') this.canvas.style.opacity = '0';
			return;
		}
		const ms = now - this.last;
		const dt = Math.min(0.05, Math.max(0, ms / 1000));
		this.last = now;

		// The lines go with the map as it moved since the last frame.
		if (this.lastAt) {
			const s = this.movedSince(this.lastAt);
			if (s && !still(s)) swarm.carry(s);
		}
		this.lastAt = this.anchorsAt();

		// A field worked out in the background, a few rows a frame.
		if (this.building && !this.moving && this.building.build.step(BUILD_BUDGET_MS)) {
			const b = this.building;
			this.placed = { field: b.build.field, pair: b.pair, at: b.at };
			this.building = null;
		}

		// Read the field through how the map moved since it was worked out.
		let fieldMoved = this.movedSince(this.placed.at);
		if (this.moving && fieldMoved && now - this.lastQuick > QUICK_EVERY_MS) {
			const scale = Math.hypot(fieldMoved.ar, fieldMoved.ai);
			const shift = Math.hypot(
				fieldMoved.ar * (this.width / 2) -
					fieldMoved.ai * (this.height / 2) +
					fieldMoved.br -
					this.width / 2,
				fieldMoved.ar * (this.height / 2) +
					fieldMoved.ai * (this.width / 2) +
					fieldMoved.bi -
					this.height / 2
			);
			if (
				shift > DRIFT_SHIFT * Math.min(this.width, this.height) ||
				Math.abs(Math.atan2(fieldMoved.ai, fieldMoved.ar)) > DRIFT_TURN ||
				scale > DRIFT_SCALE ||
				scale < 1 / DRIFT_SCALE
			) {
				this.rebuildNow(true);
				fieldMoved = this.movedSince(this.placed.at);
			}
		}
		const field = this.placed.field;
		const share = this.shareFor(this.placed.pair);
		let sampler: Sampler = (x, y) => fieldAt(field, x, y, share);
		if (fieldMoved && !still(fieldMoved)) {
			const back = undo(fieldMoved);
			const len = Math.hypot(fieldMoved.ar, fieldMoved.ai) || 1;
			const rr = fieldMoved.ar / len;
			const ri = fieldMoved.ai / len;
			sampler = (x, y) => {
				const [ox, oy] = moved(back, x, y);
				const v = fieldAt(field, ox, oy, share);
				return v ? [rr * v[0] - ri * v[1], rr * v[1] + ri * v[0], v[2]] : null;
			};
		}

		const count = this.pace?.active ?? swarm.n;
		swarm.step(sampler, dt, count);
		this.draw(ctx, swarm, count);
		if (this.canvas.style.opacity !== '1') this.canvas.style.opacity = '1';
		// Frames drawn with the map's own aren't the lines' alone to pace.
		if (!this.moving) this.pace?.frame(ms);
	}

	private draw(ctx: CanvasRenderingContext2D, s: Swarm, count: number): void {
		ctx.setTransform(1, 0, 0, 1, 0, 0);
		ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
		ctx.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
		// Butt ends: a tail's segments meet without overlapping, so it reads as one line.
		ctx.lineCap = 'butt';
		ctx.lineJoin = 'round';
		// One path per width and shade, each segment in the shade nearest its alpha.
		const paths: Path2D[] = [];
		for (let i = 0; i < WIDTHS.length * SHADES; i++) paths.push(new Path2D());
		const used = new Uint8Array(WIDTHS.length * SHADES);
		for (let p = 0; p < Math.min(count, s.n); p++) {
			const kept = s.kept[p];
			if (!kept) continue;
			const k = s.k[p];
			const w = k < 0.33 ? 0 : k < 0.66 ? 1 : 2;
			const strength = (0.5 + 0.5 * k) * envelope(s.age[p], s.life[p]);
			if (strength <= 0.02) continue;
			const base = p * TAIL * 2;
			// Oldest to newest, then to where it is now.
			let px = s.tail[base];
			let py = s.tail[base + 1];
			for (let t = 1; t <= kept; t++) {
				const x = t < kept ? s.tail[base + t * 2] : s.x[p];
				const y = t < kept ? s.tail[base + t * 2 + 1] : s.y[p];
				const a = strength * (t / kept) ** 1.4;
				const shade = Math.min(SHADES - 1, Math.floor(a * SHADES));
				if (a > 0.04) {
					const path = paths[w * SHADES + shade];
					path.moveTo(px, py);
					path.lineTo(x, y);
					used[w * SHADES + shade] = 1;
				}
				px = x;
				py = y;
			}
		}
		// A soft dark edge first, then the white over it.
		for (const pass of [0, 1]) {
			for (let w = 0; w < WIDTHS.length; w++) {
				for (let shade = 0; shade < SHADES; shade++) {
					const i = w * SHADES + shade;
					if (!used[i]) continue;
					const a = (shade + 1) / SHADES;
					if (pass === 0) {
						ctx.strokeStyle = `rgba(8, 16, 30, ${(a * 0.3).toFixed(3)})`;
						ctx.lineWidth = WIDTHS[w] + 1.6;
					} else {
						ctx.strokeStyle = `rgba(255, 255, 255, ${a.toFixed(3)})`;
						ctx.lineWidth = WIDTHS[w];
					}
					ctx.stroke(paths[i]);
				}
			}
		}
	}
}
