// The snow total on the map, drawn from numbers on the graphics chip like the radar
// (./layer.ts): every step of the slider (./steps.ts) is held as textures and the time on
// the slider is drawn from the two either side, so the slider moves smoothly and the map
// pans and tilts with nothing to wait for.
//
// Zoomed out it shows the plain total. Zoomed in (from ADJUST_FROM) it shows the snow at
// each pixel's elevation, so peaks get the snow above the snow level and valleys below it
// don't: the elevation comes from the terrain worker, one map tile at a time (the tiles 3D
// and the hill shading use, so they are usually on hand already). That used to be tiles
// the server painted on request, slow to come and fetched again for every window.
//
// Flat, MapLibre calls `render`: zoomed out the box is drawn in one go (on the globe
// through MapLibre's projection: ./globe.ts), zoomed in tile by
// tile (each with its own elevation). With 3D terrain it calls `renderToTerrainTile` once
// for each terrain tile. With the air's temperature or the sea's round the world (setWide,
// setSea) the box is the world's instead, and the map may go round it. All work in the
// map's WebGL context happens inside MapLibre's calls to us; what arrives from the workers
// waits in a queue until the next one.
//
// The ocean's temperature (a sea scale) is one day's: no steps, only what setSea gives.
import type { CustomLayerInterface, CustomRenderMethodInput, Map as MlMap } from 'maplibre-gl';
import { FrameLoader, frameWorker, type Want, type WorkerLike } from './loader';
import type { StepPlanes } from './steps';
import {
	CM_SCALE,
	TotalGl,
	type Draw,
	type SeaDraw,
	type SeaTex,
	type StepScale,
	type StepTex,
	type WideDraw,
	BOX_FADE
} from './totalgl';
import { globeFrame } from './globe';

/** One step of the slider, as the layer needs it. */
export interface TotalStepRef {
	/** The numbers file's name (it holds a hash of its contents). */
	file: string;
	url: string;
	/** Hours from the totals' start. */
	hours: number;
}

type Bounds = [[number, number], [number, number]];

/** The sea's temperature (backend maps/seatemp.py): its numbers over the steps' box and
 *  round the world, with the box those cover. */
export interface SeaRef {
	fine?: { file: string; url: string };
	wide?: { file: string; url: string; bounds: Bounds };
}

/** The air's temperature round the world (backend layers.py, `wide_temperature`), under the
 *  steps' own: its box and its steps, at hours of their own. */
export interface WideRef {
	bounds: Bounds;
	steps: TotalStepRef[];
}

/** A tile's elevation (Terrarium RGBA, `size` px), or null if there is none to be had. */
export type ElevationSource = (
	z: number,
	x: number,
	y: number,
	size: number,
	signal: AbortSignal
) => Promise<Uint8Array | null>;

export interface TotalOptions {
	/** [[south, west], [north, east]] the steps cover, and their box in pixels. */
	bounds: Bounds;
	width: number;
	height: number;
	beforeId?: string;
	opacity: (zoom: number) => number;
	maxzoom: number;
	/** Elevation tiles for the terrain-adjusted total; none: the plain total throughout. */
	elevation?: ElevationSource;
	onChange?: () => void;
	worker?: WorkerLike;
	/** The map layer's id (the snow total's by default). */
	id?: string;
	/** How the steps' codes read and are coloured (the snow total's by default). */
	scale?: StepScale;
	/** Before the first step, fade in from nothing (a total) rather than show the first
	 *  step (a value at an instant, such as the temperature). */
	fromNothing?: boolean;
}

/** From this zoom in, the snow at each pixel's elevation (faded in over a zoom level). */
export const ADJUST_FROM = 8;
const ELEV_PX = 256;
/** Elevation tiles past this zoom are read from their ancestor at it (30 m and 10 m
 *  terrain is plenty for colouring snow). */
const ELEV_MAX_Z = 13;
const ELEV_KEPT = 64;
const ELEV_AT_ONCE = 6;
const UPLOAD_BUDGET = 8_000_000;
/** Tiles drawn flat at most (zoomed in far, a phone sees a handful). */
const FLAT_TILES = 48;
const TERRAIN_MS = 80;
/** Steps round the world kept on hand behind and ahead of the slider: each is ~2 MB on the
 *  graphics chip, twice the box's own, so not all of them at once. */
const WIDE_BEHIND = 3;
const WIDE_AHEAD = 12;

const mercX = (lon: number) => (lon + 180) / 360;
const mercY = (lat: number) =>
	(1 -
		Math.log(Math.tan(Math.PI / 4 + (Math.max(-85, Math.min(85, lat)) * Math.PI) / 360)) /
			Math.PI) /
	2;

/** A box in Mercator (0..1 across the world). */
interface Box {
	x0: number;
	y0: number;
	dx: number;
	dy: number;
}

function boxOf([[south, west], [north, east]]: Bounds): Box {
	return {
		x0: mercX(west),
		y0: mercY(north),
		dx: mercX(east) - mercX(west),
		dy: mercY(south) - mercY(north)
	};
}

/** Where a grid round the world lies in the steps' box: box uv to its uv (x0, y0, width,
 *  height). */
export function widePlace(box: Bounds, wide: Bounds): [number, number, number, number] {
	const b = boxOf(box);
	const w = boxOf(wide);
	return [(b.x0 - w.x0) / w.dx, (b.y0 - w.y0) / w.dy, b.dx / w.dx, b.dy / w.dy];
}

/** The copies of the world in view (0: the first), from its edges in degrees. */
export function worldsIn(west: number, east: number): number[] {
	const out = [];
	for (let k = Math.floor((west + 180) / 360); k <= Math.floor((east + 180) / 360); k++)
		out.push(k);
	return out;
}

/** On the globe a box round the world is drawn in this many tiles a side: one grid over it
 *  all would be too coarse to follow the sphere. */
const GLOBE_TILES = 4;

/** How much of the terrain adjustment shows at a zoom: none below ADJUST_FROM − ½, all
 *  from ADJUST_FROM + ½. */
export function adjustAt(zoom: number): number {
	const x = Math.min(1, Math.max(0, zoom - (ADJUST_FROM - 0.5)));
	return x * x * (3 - 2 * x);
}

/**
 * The steps either side of `hours` and how far between (0: all `a`). `a` is -1 before the
 * first step: from nothing at the start to the first step.
 */
export function bracketHours(
	hours: number,
	steps: number[],
	fromNothing = true
): { a: number; b: number; f: number } {
	const n = steps.length;
	if (!n) return { a: -1, b: -1, f: 0 };
	if (hours <= steps[0] && !fromNothing) return { a: 0, b: 0, f: 0 };
	if (hours <= steps[0])
		return { a: -1, b: 0, f: steps[0] > 0 ? Math.max(0, hours) / steps[0] : 1 };
	for (let i = 0; i < n - 1; i++) {
		if (hours < steps[i + 1])
			return { a: i, b: i + 1, f: (hours - steps[i]) / (steps[i + 1] - steps[i]) };
	}
	return { a: n - 1, b: n - 1, f: 0 };
}

/** The steps to have on hand of those round the world, first and last, for the slider's
 *  place among them. */
export function wideWindow(hours: number, steps: number[]): [number, number] {
	const { a } = bracketHours(hours, steps, false);
	return [Math.max(0, a - WIDE_BEHIND), Math.min(steps.length - 1, a + WIDE_AHEAD)];
}

/** A pair of steps to draw: exact when both are on hand, else the nearest there is. */
interface Pair {
	a: StepTex | null;
	b: StepTex;
	f: number;
	exact: boolean;
}

function pairOf(
	hours: number,
	steps: TotalStepRef[],
	tex: Map<string, StepTex>,
	fromNothing: boolean
): Pair | null {
	const { a, b, f } = bracketHours(
		hours,
		steps.map((s) => s.hours),
		fromNothing
	);
	if (b < 0) return null;
	const ta = a < 0 ? null : tex.get(steps[a].file);
	const tb = tex.get(steps[b].file);
	if (tb && (a < 0 || ta)) return { a: a < 0 ? null : ta!, b: tb, f, exact: true };
	// Something near, until the pair arrives.
	let best: StepTex | null = null;
	let bestD = Infinity;
	steps.forEach((s, i) => {
		const t = tex.get(s.file);
		const d = Math.abs(i - (a < 0 ? b : a + f));
		if (t && d < bestD) {
			best = t;
			bestD = d;
		}
	});
	return best ? { a: best, b: best, f: 0, exact: false } : null;
}

/** The elevation tile to read for a map tile, and where the map tile sits inside it. */
export function elevationFor(
	z: number,
	x: number,
	y: number
): { z: number; x: number; y: number; at: [number, number, number] } {
	if (z <= ELEV_MAX_Z) return { z, x, y, at: [0, 0, 1] };
	const d = z - ELEV_MAX_Z;
	const k = 2 ** d;
	const ex = Math.floor(x / k);
	const ey = Math.floor(y / k);
	return { z: ELEV_MAX_Z, x: ex, y: ey, at: [(x - ex * k) / k, (y - ey * k) / k, 1 / k] };
}

export class TotalLayer {
	static readonly ID = 'snowtotal';
	readonly id: string;
	private steps: TotalStepRef[] = [];
	private hours = 24;
	private gfx: TotalGl | null = null;
	private tex = new Map<string, StepTex>();
	private queue = new Map<string, StepPlanes>();
	private loader: FrameLoader<StepPlanes>;
	private elev = new Map<string, WebGLTexture>();
	private elevQueue = new Map<string, Uint8Array>();
	private elevAsked = new Map<string, AbortController>();
	/** Elevation tiles with none to be had (open sea at zoom 12 and below, offline). */
	private elevNone = new Set<string>();
	private drawn = '';
	private box: Box;
	/** What's drawn: the steps' box, or the world's with the sea or the air round it. */
	private extent: Box;
	private sea: SeaRef = {};
	private seaTex = new Map<string, SeaTex>();
	private wide: WideRef | null = null;
	private wideTex = new Map<string, StepTex>();
	/** The files of `wide` to have on hand, near the slider. */
	private wideNear = new Set<string>();
	/** The view has reached beyond the box (or its fading edge): `wide` is wanted. */
	private beyond = false;
	private opts: TotalOptions;
	private gone = false;
	private lastTerrain = 0;
	private trailing: ReturnType<typeof setTimeout> | undefined;
	private readonly layer: CustomLayerInterface;
	private onMove = () => {
		if (this.beyond || !this.wide || !this.reachesBeyond()) return;
		this.beyond = true;
		this.rewant();
	};
	private onLost = () => this.forget();
	private onRestored = () => {
		this.attach();
		this.rewant();
		this.changed(true);
	};

	constructor(
		private map: MlMap,
		opts: TotalOptions
	) {
		this.opts = opts;
		this.id = opts.id ?? TotalLayer.ID;
		this.box = this.extent = boxOf(opts.bounds);
		this.loader = new FrameLoader<StepPlanes>(
			opts.worker ?? frameWorker(),
			(key, planes) => this.arrived(key, planes),
			(key) =>
				this.tex.has(key) || this.seaTex.has(key) || this.wideTex.has(key) || this.queue.has(key)
		);
		this.layer = {
			id: this.id,
			type: 'custom',
			renderingMode: '2d',
			terrainTileRevision: 0,
			prerender: (gl) => this.prepare(gl as WebGL2RenderingContext),
			render: (gl, args) => this.renderFlat(gl as WebGL2RenderingContext, args),
			renderToTerrainTile: (gl, tile) =>
				this.renderTile(gl as WebGL2RenderingContext, tile.tileID.canonical, tile.tileID.wrap ?? 0),
			onRemove: () => this.forget()
		};
		this.attach();
		map.on('move', this.onMove);
		map.on('webglcontextlost', this.onLost);
		map.on('webglcontextrestored', this.onRestored);
	}

	private attach() {
		const map = this.map;
		if (this.gone || map.getLayer(this.id)) return;
		const before = this.opts.beforeId;
		try {
			map.addLayer(this.layer, before && map.getLayer(before) ? before : undefined);
		} catch {
			map.once('style.load', () => this.attach());
			return;
		}
		map.setLayerZoomRange(this.id, 0, this.opts.maxzoom);
	}

	// ---- What to show ---------------------------------------------------------------

	setSteps(steps: TotalStepRef[]) {
		this.steps = [...steps].sort((a, b) => a.hours - b.hours);
		const files = new Set(this.steps.map((s) => s.file));
		for (const [key, t] of this.tex) {
			if (files.has(key)) continue;
			this.gfx?.free(t);
			this.tex.delete(key);
		}
		for (const key of [...this.queue.keys()])
			if (!files.has(key) && !this.isSea(key) && !this.wideNear.has(key)) this.queue.delete(key);
		this.rewant();
		this.changed();
	}

	/** The sea: all a sea scale draws, and what the temperature leaves out (`{}`: nothing). */
	setSea(sea: SeaRef) {
		this.sea = sea;
		for (const [key, t] of this.seaTex) {
			if (this.isSea(key)) continue;
			this.gfx?.freeTexture(t.tex);
			this.seaTex.delete(key);
		}
		this.spread();
	}

	/** The air's temperature round the world under the steps' (null: none). */
	setWide(wide: WideRef | null) {
		this.wide = wide?.steps.length
			? { bounds: wide.bounds, steps: [...wide.steps].sort((a, b) => a.hours - b.hours) }
			: null;
		this.beyond ||= !!this.wide && this.reachesBeyond();
		this.spread();
	}

	/** What's drawn reaches as far as what there is round the box. */
	private spread() {
		const bounds = this.sea.wide?.bounds ?? this.wide?.bounds;
		this.extent = bounds ? boxOf(bounds) : this.box;
		this.rewant();
		this.changed(true);
	}

	/** Part of the view is beyond the box, or in the edge where it fades into the world's. */
	private reachesBeyond(): boolean {
		const { x0, y0, dx, dy } = this.box;
		const b = this.map.getBounds();
		return (
			mercX(b.getWest()) < x0 + dx * BOX_FADE ||
			mercX(b.getEast()) > x0 + dx * (1 - BOX_FADE) ||
			mercY(b.getNorth()) < y0 + dy * BOX_FADE ||
			mercY(b.getSouth()) > y0 + dy * (1 - BOX_FADE)
		);
	}

	private widePair(): Pair | null {
		return this.wide && this.beyond
			? pairOf(this.hours, this.wide.steps, this.wideTex, false)
			: null;
	}

	private wideDraw(): WideDraw | undefined {
		const p = this.widePair();
		if (!p) return undefined;
		return {
			a: p.a ?? p.b,
			b: p.b,
			mix: p.f,
			place: widePlace(this.opts.bounds, this.wide!.bounds)
		};
	}

	private isSea(key: string): boolean {
		return key === this.sea.fine?.file || key === this.sea.wide?.file;
	}

	private seaReady(): boolean {
		return [this.sea.fine, this.sea.wide].every(
			(s) => !s || this.seaTex.has(s.file) || this.loader.failing(s.file)
		);
	}

	private seaDraw(): SeaDraw | undefined {
		const { fine, wide } = this.sea;
		if (!fine && !wide) return undefined;
		return {
			fine: (fine && this.seaTex.get(fine.file)) ?? null,
			wide: (wide && this.seaTex.get(wide.file)) ?? null,
			place: wide ? widePlace(this.opts.bounds, wide.bounds) : [0, 0, 1, 1]
		};
	}

	/** The slider: hours from the totals' start. */
	setPosition(hours: number) {
		if (hours === this.hours) return;
		this.hours = hours;
		const { a, b, f } = bracketHours(
			hours,
			this.steps.map((s) => s.hours),
			this.opts.fromNothing ?? true
		);
		this.loader.seek(a < 0 ? b * f : a + f);
		if (this.windowMoved()) this.rewant();
		this.changed();
	}

	setOpacity(opacity: (zoom: number) => number) {
		this.opts.opacity = opacity;
		this.changed(true);
	}

	setMaxZoom(maxzoom: number) {
		if (maxzoom === this.opts.maxzoom) return;
		this.opts.maxzoom = maxzoom;
		if (this.map.getLayer(this.id)) this.map.setLayerZoomRange(this.id, 0, maxzoom);
	}

	/** Steps ready to draw (by file). */
	ready(): Set<string> {
		return new Set(this.steps.filter((s) => this.tex.has(s.file)).map((s) => s.file));
	}

	/** The steps either side of the slider aren't on hand yet. */
	get waiting(): boolean {
		if (!this.bracket()?.exact) return true;
		if (!this.wide || !this.beyond || this.widePair()?.exact) return false;
		// The world's too, unless it isn't coming.
		return ![...this.wideNear].some((key) => this.loader.failing(key));
	}

	/** What's on screen is the snow at each pixel's elevation (zoomed in, with bands). */
	adjusted(zoom = this.map.getZoom()): boolean {
		if (!this.opts.elevation || adjustAt(zoom) < 0.5) return false;
		const p = this.bracket();
		return !!p && p.b.bandCount > 0;
	}

	/** Which of the world's steps to have on hand now; true if that changed. */
	private windowMoved(): boolean {
		const steps = this.wide && this.beyond ? this.wide.steps : [];
		const [from, to] = wideWindow(
			this.hours,
			steps.map((s) => s.hours)
		);
		const near = new Set(steps.slice(from, to + 1).map((s) => s.file));
		if (near.size === this.wideNear.size && [...near].every((f) => this.wideNear.has(f)))
			return false;
		for (const key of this.wideNear) if (!near.has(key)) this.queue.delete(key);
		this.wideNear = near;
		for (const [key, t] of this.wideTex) {
			if (near.has(key)) continue;
			this.gfx?.free(t);
			this.wideTex.delete(key);
		}
		return true;
	}

	private rewant() {
		this.windowMoved();
		const wants: Want[] = this.steps.map((s, i) => ({
			key: s.file,
			url: s.url,
			half: false,
			at: i
		}));
		for (const s of [this.sea.fine, this.sea.wide])
			if (s) wants.push({ key: s.file, url: s.url, half: false, at: 0, first: true });
		const hours = this.steps.map((s) => s.hours);
		for (const s of this.wide?.steps ?? []) {
			if (!this.wideNear.has(s.file)) continue;
			// Its place among the box's steps, so both come nearest the slider first.
			const { a, f } = bracketHours(s.hours, hours, false);
			wants.push({ key: s.file, url: s.url, half: false, at: Math.max(0, a) + f });
		}
		this.loader.want(wants);
	}

	private arrived(key: string, planes: StepPlanes) {
		this.queue.set(key, planes);
		this.map.triggerRepaint();
	}

	// ---- Drawing ----------------------------------------------------------------------

	private prepare(gl: WebGL2RenderingContext) {
		if (this.gone) return;
		if (this.gfx && !this.gfx.alive()) this.forget();
		if (!this.gfx) {
			try {
				this.gfx = new TotalGl(gl, this.opts.width, this.opts.height, this.opts.scale ?? CM_SCALE);
			} catch (e) {
				console.error(e);
				return;
			}
		}
		let spent = 0;
		for (const [key, planes] of this.queue) {
			if (spent > UPLOAD_BUDGET) break;
			this.queue.delete(key);
			if (this.isSea(key)) {
				const t = this.gfx.uploadSea(planes);
				if (t) this.seaTex.set(key, t);
				spent += planes.area.length * 2;
				continue;
			}
			if (this.wideNear.has(key)) {
				this.wideTex.set(key, this.gfx.upload(planes));
				spent += planes.area.length + planes.bands.length;
				continue;
			}
			if (!this.steps.some((s) => s.file === key)) continue;
			this.tex.set(key, this.gfx.upload(planes));
			spent += planes.area.length + planes.bands.length;
		}
		for (const [key, rgba] of this.elevQueue) {
			this.elevQueue.delete(key);
			const old = this.elev.get(key);
			if (old) this.gfx.freeTexture(old);
			this.elev.set(key, this.gfx.elevation(rgba, ELEV_PX));
			while (this.elev.size > ELEV_KEPT) {
				const [k, t] = this.elev.entries().next().value!;
				this.elev.delete(k);
				this.gfx.freeTexture(t);
			}
		}
		if (this.queue.size) this.map.triggerRepaint();
		if (spent) this.changed();
	}

	/** The pair to draw: exact when both are on hand, else the nearest step there is. */
	private bracket(): Pair | null {
		if (this.opts.scale?.sea) {
			if (!this.gfx || !this.seaTex.size) return null;
			return { a: null, b: this.gfx.blank(), f: 0, exact: this.seaReady() };
		}
		// The land's temperature waits for the coast it ends at.
		if (!this.seaReady()) return null;
		return pairOf(this.hours, this.steps, this.tex, this.opts.fromNothing ?? true);
	}

	private signature(): string {
		const p = this.bracket();
		if (!p) return '';
		const name = (t: StepTex | null) => (t ? String(t.area) : '-');
		return `${name(p.a)}>${name(p.b)}@${p.f.toFixed(4)}|${this.tex.size}|${this.elev.size}|${this.seaTex.size}|${this.wideTex.size}`;
	}

	private changed(force = false) {
		if (this.gone) return;
		const sig = this.signature();
		if (force || sig !== this.drawn) {
			const wait = this.map.terrain ? this.lastTerrain + TERRAIN_MS - performance.now() : 0;
			if (wait > 0 && !force) {
				if (!this.trailing)
					this.trailing = setTimeout(() => {
						this.trailing = undefined;
						this.changed();
					}, wait);
			} else {
				this.drawn = sig;
				this.lastTerrain = performance.now();
				this.layer.terrainTileRevision = (this.layer.terrainTileRevision ?? 0) + 1;
				this.map.triggerRepaint();
			}
		}
		this.opts.onChange?.();
	}

	/** A map tile's elevation texture, asked for if it isn't on hand. */
	private elevation(z: number, x: number, y: number) {
		const src = this.opts.elevation;
		if (!src) return undefined;
		const e = elevationFor(z, x, y);
		const key = `${e.z}/${e.x}/${e.y}`;
		const tex = this.elev.get(key);
		if (tex) {
			// Most recently used last.
			this.elev.delete(key);
			this.elev.set(key, tex);
			return { tex, at: e.at };
		}
		if (!this.elevAsked.has(key) && !this.elevNone.has(key) && this.elevAsked.size < ELEV_AT_ONCE) {
			const ctl = new AbortController();
			this.elevAsked.set(key, ctl);
			src(e.z, e.x, e.y, ELEV_PX, ctl.signal)
				.then(
					(rgba) => {
						if (this.gone) return;
						if (rgba && rgba.length === ELEV_PX * ELEV_PX * 4) this.elevQueue.set(key, rgba);
						else this.elevNone.add(key);
					},
					() => {
						// Tried again the next time the tile is drawn.
					}
				)
				.finally(() => {
					this.elevAsked.delete(key);
					if (!this.gone) this.changed(true);
				});
		}
		return undefined;
	}

	private opacity(): number {
		return this.opts.opacity(this.map.getZoom());
	}

	private renderFlat(gl: WebGL2RenderingContext, args: CustomRenderMethodInput) {
		const p = this.gfx && this.bracket();
		if (!p || !this.gfx) return;
		const m = args.defaultProjectionData.mainMatrix as ArrayLike<number>;
		const zoom = this.map.getZoom();
		const adjust = this.opts.elevation ? adjustAt(zoom) : 0;
		const place = (x0: number, y0: number, dx: number, dy: number) => {
			const out = new Float32Array(16);
			for (let r = 0; r < 4; r++) {
				out[r] = m[r] * dx;
				out[4 + r] = m[4 + r] * dy;
				out[8 + r] = m[8 + r];
				out[12 + r] = m[r] * x0 + m[4 + r] * y0 + m[12 + r];
			}
			return out;
		};
		const { x0, y0, dx, dy } = this.box;
		const opacity = this.opacity();
		const sea = this.seaDraw();
		const wide = this.wideDraw();
		/** One quad, in Mercator, in the world's copy `k`. */
		const quad = (x: number, y: number, w: number, h: number, k = 0, elev?: Draw['elev']) =>
			this.gfx!.draw(p.a, p.b, p.f, {
				matrix: place(x + k, y, w, h),
				quad: [(x - x0) / dx, (y - y0) / dy, w / dx, h / dy],
				elev,
				adjust,
				opacity,
				sea,
				wide,
				globe: globeFrame(args, [x, y, w, h])
			});
		if (adjust <= 0) {
			const e = this.extent;
			if (e === this.box) quad(e.x0, e.y0, e.dx, e.dy);
			else if (globeFrame(args, [0, 0, 1, 1])) {
				const s = 1 / GLOBE_TILES;
				for (let i = 0; i < GLOBE_TILES ** 2; i++)
					quad((i % GLOBE_TILES) * s, Math.floor(i / GLOBE_TILES) * s, s, s);
			} else for (const k of this.worlds()) quad(e.x0, e.y0, e.dx, e.dy, k);
			return;
		}
		for (const k of this.worlds())
			for (const t of this.flatTiles(zoom, k)) {
				const size = 1 / 2 ** t.z;
				quad(t.x * size, t.y * size, size, size, k, this.elevation(t.z, t.x, t.y));
			}
	}

	/** The copies of the world to draw: the first alone unless the map goes round it. */
	private worlds(): number[] {
		if (this.extent === this.box || !this.map.getRenderWorldCopies()) return [0];
		const b = this.map.getBounds();
		return worldsIn(b.getWest(), b.getEast());
	}

	/** The map tiles that cover the view and what's drawn, in the world's copy `k`, at about
	 *  the screen's resolution. */
	private flatTiles(zoom: number, k = 0): { z: number; x: number; y: number }[] {
		const z = Math.max(0, Math.min(ELEV_MAX_Z + 3, Math.round(zoom)));
		const n = 2 ** z;
		const b = this.map.getBounds();
		const { x0, y0, dx, dy } = this.extent;
		const west = Math.max(mercX(b.getWest()) - k, x0);
		const east = Math.min(mercX(b.getEast()) - k, x0 + dx);
		const north = Math.max(mercY(b.getNorth()), y0);
		const south = Math.min(mercY(b.getSouth()), y0 + dy);
		if (west >= east || north >= south) return [];
		const out = [];
		for (let y = Math.floor(north * n); y <= Math.min(n - 1, Math.floor(south * n)); y++)
			for (let x = Math.floor(west * n); x <= Math.min(n - 1, Math.floor(east * n)); x++) {
				out.push({ z, x, y });
				if (out.length >= FLAT_TILES) return out;
			}
		return out;
	}

	/** Draw the part of the box inside one terrain tile: clip space (-1, -1) is the tile's
	 *  south-west corner, (1, 1) its north-east. */
	private renderTile(
		gl: WebGL2RenderingContext,
		tile: { x: number; y: number; z: number },
		wrap: number
	) {
		const p = this.gfx && this.bracket();
		if (!p || !this.gfx) return;
		const size = 1 / 2 ** tile.z;
		const { x0, y0, dx, dy } = this.box;
		const e = this.extent;
		// Round the world, every copy of a tile is the same.
		const tx = (tile.x + (e === this.box ? wrap : 0) * 2 ** tile.z) * size;
		const ty = tile.y * size;
		if (e.x0 + e.dx <= tx || e.x0 >= tx + size || e.y0 + e.dy <= ty || e.y0 >= ty + size) return;
		const adjust = this.opts.elevation ? adjustAt(this.map.getZoom()) : 0;
		const draw: Draw = {
			matrix: [2, 0, 0, 0, 0, -2, 0, 0, 0, 0, 1, 0, -1, 1, 0, 1],
			quad: [(tx - x0) / dx, (ty - y0) / dy, size / dx, size / dy],
			elev: adjust > 0 ? this.elevation(tile.z, tile.x, tile.y) : undefined,
			adjust,
			opacity: this.opacity(),
			sea: this.seaDraw(),
			wide: this.wideDraw()
		};
		this.gfx.draw(p.a, p.b, p.f, draw);
	}

	/** Drop everything held in the WebGL context (it was lost, or we're leaving). */
	private forget() {
		this.gfx = null;
		this.tex.clear();
		this.seaTex.clear();
		this.wideTex.clear();
		this.queue.clear();
		this.elev.clear();
		this.elevQueue.clear();
		this.drawn = '';
	}

	remove() {
		this.gone = true;
		clearTimeout(this.trailing);
		this.map.off('move', this.onMove);
		this.map.off('webglcontextlost', this.onLost);
		this.map.off('webglcontextrestored', this.onRestored);
		this.loader.dispose();
		for (const c of this.elevAsked.values()) c.abort();
		if (this.gfx && !this.gfx.gl.isContextLost()) {
			for (const t of this.tex.values()) this.gfx.free(t);
			for (const t of this.seaTex.values()) this.gfx.freeTexture(t.tex);
			for (const t of this.wideTex.values()) this.gfx.free(t);
			for (const t of this.elev.values()) this.gfx.freeTexture(t);
			this.gfx.dispose();
		}
		this.forget();
		if (this.map.getLayer(this.id)) this.map.removeLayer(this.id);
	}
}
