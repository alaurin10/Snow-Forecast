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
// again somewhere else. While the map moves the lines fade away, and they come back with a
// new field once it comes to rest; a new frame on the timeline only changes the field, so
// the lines carry on.
import type { Map as MlMap } from 'maplibre-gl';
import { sample, type VectorGrid } from './windstreaks';

/** The screen grid's spacing (CSS pixels). */
export const CELL = 10;
/** A line's speed on screen (px/s) at a wind against the top (0–1): a crawl in a breeze,
 *  a brisk run in the strongest. */
export const pxPerSec = (k: number) => 14 + 96 * k;
/** One line for about this much screen (px²), and at most MAX_LINES. */
const AREA_PER_LINE = 520;
const MAX_LINES = 3000;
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

/** The wind on screen: for each grid point (row-major, `cols` across) its velocity in
 *  px/s and its strength against the top (0–1); NaN where there's none to draw. */
export interface ScreenField {
	cols: number;
	rows: number;
	cell: number;
	vx: Float32Array;
	vy: Float32Array;
	k: Float32Array;
}

/**
 * The wind on screen over a `width` by `height` view: at each grid point, the wind there
 * (from `wind`, km/h east and north) turned into the way it runs on screen (`project` and
 * `unproject` between screen and degrees, so a turned, tilted or round map is right too)
 * and a speed by its strength against `top`. Below `calm` a line barely moves.
 */
export function screenField(
	width: number,
	height: number,
	cell: number,
	unproject: (x: number, y: number) => [number, number] | null,
	project: (lon: number, lat: number) => [number, number],
	wind: (lon: number, lat: number) => [number, number] | null,
	top: number,
	calm: number
): ScreenField {
	const cols = Math.ceil(width / cell) + 1;
	const rows = Math.ceil(height / cell) + 1;
	const n = cols * rows;
	const vx = new Float32Array(n).fill(NaN);
	const vy = new Float32Array(n).fill(NaN);
	const k = new Float32Array(n).fill(NaN);
	const d = 0.01;
	for (let i = 0; i < rows; i++) {
		for (let j = 0; j < cols; j++) {
			const x = j * cell;
			const y = i * cell;
			const ll = unproject(x, y);
			if (!ll || !Number.isFinite(ll[0]) || !Number.isFinite(ll[1])) continue;
			if (Math.abs(ll[1]) > 85) continue;
			const p = project(ll[0], ll[1]);
			// Off the edge of a round world: the point isn't where it was asked for.
			if (!(Math.abs(p[0] - x) <= cell && Math.abs(p[1] - y) <= cell)) continue;
			const w = wind(ll[0], ll[1]);
			if (!w) continue;
			const at = i * cols + j;
			const speed = Math.hypot(w[0], w[1]);
			const strength = Math.min(1, speed / top);
			k[at] = strength;
			if (speed < calm) {
				vx[at] = 0;
				vy[at] = 0;
				continue;
			}
			const e = project(ll[0] + d, ll[1]);
			const nn = project(ll[0], ll[1] + d);
			let ex = e[0] - p[0];
			let ey = e[1] - p[1];
			let nx = nn[0] - p[0];
			let ny = nn[1] - p[1];
			const el = Math.hypot(ex, ey) || 1;
			const nl = Math.hypot(nx, ny) || 1;
			ex /= el;
			ey /= el;
			nx /= nl;
			ny /= nl;
			let dx = w[0] * ex + w[1] * nx;
			let dy = w[0] * ey + w[1] * ny;
			const dl = Math.hypot(dx, dy) || 1;
			const s = pxPerSec(strength);
			dx = (dx / dl) * s;
			dy = (dy / dl) * s;
			vx[at] = dx;
			vy[at] = dy;
		}
	}
	return { cols, rows, cell, vx, vy, k };
}

/** The field at a point on screen, between its grid's four nearest points: [vx, vy, k],
 *  or null where any of them has none. */
export function fieldAt(f: ScreenField, x: number, y: number): [number, number, number] | null {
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
	return Number.isFinite(vx) && Number.isFinite(vy) && Number.isFinite(k) ? [vx, vy, k] : null;
}

/** How many lines for a view of this size (CSS px). */
export const linesFor = (width: number, height: number) =>
	Math.max(0, Math.min(MAX_LINES, Math.round((width * height) / AREA_PER_LINE)));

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

	/** Move every line along the field by `dt` seconds. A line with no wind under it, off
	 *  the screen or at the end of its life starts again elsewhere. */
	step(f: ScreenField, dt: number): void {
		for (let p = 0; p < this.n; p++) {
			this.age[p] += dt;
			const v = fieldAt(f, this.x[p], this.y[p]);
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

/** The wind at a point from the first grid that has it, wrapping round the world. */
function windAt(grids: VectorGrid[], lon: number, lat: number): [number, number] | null {
	const wrapped = ((((lon + 180) % 360) + 360) % 360) - 180;
	for (const g of grids) {
		const got = sample(g, wrapped, lat);
		if (got) return got;
	}
	return null;
}

/** The moving lines over a map. */
export class WindFlow {
	private canvas: HTMLCanvasElement;
	private ctx: CanvasRenderingContext2D | null;
	private grids: VectorGrid[] = [];
	private top = 100;
	private calm = 5;
	private maxzoom = 24;
	private field: ScreenField | null = null;
	private swarm: Swarm | null = null;
	private width = 0;
	private height = 0;
	private ratio = 1;
	private frame = 0;
	private last = 0;
	private moving = false;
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
		map.on('resize', this.onMoveEnd);
		document.addEventListener('visibilitychange', this.onVisibility);
	}

	/** Draw this wind (the frame's vectors, the region's fine ones first) against `top`,
	 *  hidden from `maxzoom` in. The lines carry on where they are. */
	setField(grids: (VectorGrid | null | undefined)[], top: number, calm: number, maxzoom = 24) {
		this.grids = grids.filter((g): g is VectorGrid => !!g);
		this.top = top;
		this.calm = calm;
		this.maxzoom = maxzoom;
		if (!this.moving) this.rebuild(false);
	}

	remove(): void {
		this.gone = true;
		cancelAnimationFrame(this.frame);
		this.map.off('movestart', this.onMoveStart);
		this.map.off('moveend', this.onMoveEnd);
		this.map.off('resize', this.onMoveEnd);
		document.removeEventListener('visibilitychange', this.onVisibility);
		this.canvas.remove();
	}

	private onMoveStart = () => {
		this.moving = true;
		this.canvas.style.opacity = '0';
	};

	private onMoveEnd = () => {
		this.moving = false;
		this.rebuild(true);
	};

	private onVisibility = () => {
		if (!document.hidden) this.start();
	};

	/** A new field for the view as it is; `fresh` also starts the lines again (the view
	 *  changed under them). */
	private rebuild(fresh: boolean): void {
		if (this.gone || !this.ctx) return;
		const el = this.map.getContainer();
		const width = el.clientWidth;
		const height = el.clientHeight;
		const hidden = !this.grids.length || this.map.getZoom() >= this.maxzoom || !width || !height;
		if (hidden) {
			this.field = null;
			this.canvas.style.opacity = '0';
			this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
			return;
		}
		const ratio = Math.min(2, globalThis.devicePixelRatio || 1);
		if (width !== this.width || height !== this.height || ratio !== this.ratio) {
			this.width = width;
			this.height = height;
			this.ratio = ratio;
			this.canvas.width = Math.round(width * ratio);
			this.canvas.height = Math.round(height * ratio);
			fresh = true;
		}
		const m = this.map;
		this.field = screenField(
			width,
			height,
			CELL,
			(x, y) => {
				const ll = m.unproject([x, y]);
				return [ll.lng, ll.lat];
			},
			(lon, lat) => {
				const p = m.project([lon, lat]);
				return [p.x, p.y];
			},
			(lon, lat) => windAt(this.grids, lon, lat),
			this.top,
			this.calm
		);
		if (fresh || !this.swarm) this.swarm = new Swarm(linesFor(width, height), width, height);
		this.canvas.style.opacity = '1';
		this.start();
	}

	private start(): void {
		if (this.frame || this.gone) return;
		this.last = performance.now();
		this.frame = requestAnimationFrame(this.tick);
	}

	private tick = (now: number) => {
		this.frame = 0;
		if (this.gone || document.hidden || !this.field || !this.swarm || !this.ctx) return;
		const dt = Math.min(0.05, Math.max(0, (now - this.last) / 1000));
		this.last = now;
		if (!this.moving) {
			this.swarm.step(this.field, dt);
			this.draw(this.ctx, this.swarm);
		}
		this.frame = requestAnimationFrame(this.tick);
	};

	private draw(ctx: CanvasRenderingContext2D, s: Swarm): void {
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
		for (let p = 0; p < s.n; p++) {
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
