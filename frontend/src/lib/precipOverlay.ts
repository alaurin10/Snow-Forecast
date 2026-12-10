// The weather pictures on the map: snow totals, snow level, wind, snow on the ground,
// observed snowfall and clouds, and the radar on a browser that can't draw it from numbers
// (./map/precip/layer.ts draws it everywhere else).
//
// The server draws each frame as one picture over the locations' region (see
// ../radar.ts). Here we download them all once, keep them compressed (a couple of MB for
// the whole timeline), and decode only the frame on screen and its neighbours. Showing a
// frame is a single draw into one canvas, so scrubbing is instant and memory stays flat.
import type { CanvasSource, Map as MlMap } from 'maplibre-gl';
import { frameUrl } from './radar';
import { globeSwitchOf, isFlat } from './map/globezoom';
import { GlobePicture, mercBox } from './map/precip/globepicture';

/** Anything with a picture file under /api/precip/: a frame or a snow total. */
type Pic = { file: string };

/** Decoded frames kept ready: the two on screen (blended between, `PrecipLayer.blend`),
 *  the region's fine ones laid over them, and the next. */
const DECODED = 6;

export class FrameStore {
	private blobs = new Map<string, Blob>();
	private loading = new Map<string, Promise<Blob | null>>();
	private decoded = new Map<string, ImageBitmap>();
	/** Decodes under way, so two asks for one frame share one decode (and one bitmap). */
	private decoding = new Map<string, Promise<ImageBitmap | null>>();
	/** Cancels the downloads under way when the map closes. */
	private abort = new AbortController();
	private active = 0;
	private queue: (() => void)[] = [];

	has(f: Pic) {
		return this.blobs.has(f.file);
	}

	/** The frame's compressed picture, downloaded once (a few at a time). */
	blob(f: Pic, urgent = false): Promise<Blob | null> {
		const have = this.blobs.get(f.file);
		if (have) return Promise.resolve(have);
		let p = this.loading.get(f.file);
		if (!p) {
			p = this.limited(urgent, async () => {
				const res = await fetch(frameUrl(f), { signal: this.abort.signal });
				if (!res.ok) throw new Error(`frame ${res.status}`);
				return res.blob();
			}).then(
				(b) => {
					this.blobs.set(f.file, b);
					return b;
				},
				() => null
			);
			p.finally(() => this.loading.delete(f.file));
			this.loading.set(f.file, p);
		}
		return p;
	}

	/** The frame's decoded picture if it's on hand now (else undefined: ask `bitmap`). */
	peek(f: Pic): ImageBitmap | undefined {
		const have = this.decoded.get(f.file);
		if (have) {
			this.decoded.delete(f.file);
			this.decoded.set(f.file, have);
		}
		return have;
	}

	/** The frame ready to draw. Older decoded frames are freed as new ones come in. */
	async bitmap(f: Pic): Promise<ImageBitmap | null> {
		const have = this.decoded.get(f.file);
		if (have) {
			this.decoded.delete(f.file);
			this.decoded.set(f.file, have);
			return have;
		}
		let p = this.decoding.get(f.file);
		if (!p) {
			p = this.decode(f).finally(() => this.decoding.delete(f.file));
			this.decoding.set(f.file, p);
		}
		return p;
	}

	private async decode(f: Pic): Promise<ImageBitmap | null> {
		const blob = await this.blob(f, true);
		if (!blob || !this.blobs.has(f.file)) return null;
		const bmp = await createImageBitmap(blob);
		// Forgotten while it decoded (another timeline, or the map closed).
		if (!this.blobs.has(f.file)) {
			bmp.close();
			return null;
		}
		this.decoded.set(f.file, bmp);
		while (this.decoded.size > DECODED) {
			const [file, old] = this.decoded.entries().next().value!;
			this.decoded.delete(file);
			old.close();
		}
		return bmp;
	}

	/** Free the decoded pictures (they're decoded again from the downloads when next
	 *  asked for): after the app was in the background, where the browser may have
	 *  dropped the memory behind them. */
	forgetDecoded() {
		for (const bmp of this.decoded.values()) bmp.close();
		this.decoded.clear();
	}

	/** Forget pictures no longer in the timeline. */
	keepOnly(frames: Pic[]) {
		const keep = new Set(frames.map((f) => f.file));
		for (const file of [...this.blobs.keys()]) if (!keep.has(file)) this.blobs.delete(file);
		for (const [file, bmp] of [...this.decoded]) {
			if (!keep.has(file)) {
				bmp.close();
				this.decoded.delete(file);
			}
		}
	}

	/** Forget everything and cancel the downloads under way (the map is closing). */
	clear() {
		this.abort.abort();
		this.abort = new AbortController();
		this.keepOnly([]);
	}

	/** At most four downloads at once; the frame being looked at jumps the queue. */
	private async limited<T>(urgent: boolean, job: () => Promise<T>): Promise<T> {
		if (this.active >= 4) {
			await new Promise<void>((r) => (urgent ? this.queue.unshift(r) : this.queue.push(r)));
		}
		this.active++;
		try {
			return await job();
		} finally {
			this.active--;
			this.queue.shift()?.();
		}
	}
}

/** Fade a canvas's picture out over `px` pixels towards each edge (to clear at the edge). */
export function featherEdges(ctx: CanvasRenderingContext2D, w: number, h: number, px: number) {
	const f = Math.min(px, w / 2, h / 2);
	if (f <= 0) return;
	ctx.save();
	ctx.globalCompositeOperation = 'destination-out';
	const edge = (x0: number, y0: number, x1: number, y1: number) => {
		const g = ctx.createLinearGradient(x0, y0, x1, y1);
		g.addColorStop(0, 'rgba(0, 0, 0, 1)');
		g.addColorStop(1, 'rgba(0, 0, 0, 0)');
		return g;
	};
	ctx.fillStyle = edge(0, 0, f, 0);
	ctx.fillRect(0, 0, f, h);
	ctx.fillStyle = edge(w, 0, w - f, 0);
	ctx.fillRect(w - f, 0, f, h);
	ctx.fillStyle = edge(0, 0, 0, f);
	ctx.fillRect(0, 0, w, f);
	ctx.fillStyle = edge(0, h, 0, h - f);
	ctx.fillRect(0, h - f, w, f);
	ctx.restore();
}

/**
 * An opacity (a number, or an opacity-by-zoom ramp) with each of its values passed through
 * `f`: a share of it, for one of two pictures blended into one.
 */
export function scaleOpacity(opacity: unknown, f: (o: number) => number): unknown {
	if (typeof opacity === 'number') return f(opacity);
	const e = opacity as unknown[];
	if (!Array.isArray(e) || e[0] !== 'interpolate') return opacity;
	return [...e.slice(0, 3), ...e.slice(3).map((v, i) => (i % 2 ? f(v as number) : v))];
}

/**
 * The two layers' opacities for two pictures blended into one, the upper with `top` of
 * the weight and the lower the rest, both at `o`: the upper at o · top, and the lower
 * just strong enough under it that together they're the blend at `o`, as either picture
 * alone would be: o · (1 − top) / (1 − o · top) (exact where the pictures are opaque).
 */
export function blendOpacity(o: number, top: number): { upper: number; lower: number } {
	const upper = o * top;
	const lower = upper >= 0.999 ? 0 : Math.min(1, (o * (1 - top)) / (1 - upper));
	return { upper, lower };
}

const mercY = (lat: number) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));

/**
 * A mask (alpha) for taking a box out of a picture under another one laid over it: fully
 * inside, less so towards the edge over `feather` of its width, where the one over it
 * fades out (`featherEdges`, a fade from each edge, multiplied). Both drawn at `opacity`,
 * the one under gives way just enough that together they're as strong as either alone:
 * where the one over has weight w, this one keeps (1 − w) / (1 − opacity · w). At least
 * 256 pixels across, so a small box keeps a smooth edge.
 */
export function holeMask(
	w: number,
	h: number,
	feather: number,
	opacity: number
): { width: number; height: number; alpha: Uint8ClampedArray } {
	const k = Math.max(1, 256 / w);
	const width = Math.max(1, Math.ceil(w * k));
	const height = Math.max(1, Math.ceil(h * k));
	const f = Math.min(feather * width, width / 2, height / 2);
	const ramp = (d: number) => (f > 0 ? Math.min(1, d / f) : 1);
	const op = Math.min(0.999, Math.max(0, opacity));
	const alpha = new Uint8ClampedArray(width * height);
	for (let j = 0; j < height; j++) {
		const wy = ramp(j + 0.5) * ramp(height - j - 0.5);
		for (let i = 0; i < width; i++) {
			const wt = wy * ramp(i + 0.5) * ramp(width - i - 0.5);
			alpha[j * width + i] = Math.round((255 * wt * (1 - op)) / (1 - op * wt));
		}
	}
	return { width, height, alpha };
}

/**
 * Where a box (`[[south, west], [north, east]]`) falls on a picture of `outer` that is
 * `width` × `height` pixels, both in Web Mercator: x, y, width and height in its pixels.
 */
export function boxOn(
	outer: [[number, number], [number, number]],
	width: number,
	height: number,
	box: [[number, number], [number, number]]
): [number, number, number, number] {
	const [[s0, w0], [n0, e0]] = outer;
	const [[s, w], [n, e]] = box;
	const x = (lon: number) => ((lon - w0) / (e0 - w0)) * width;
	const top = mercY(n0);
	const y = (lat: number) => ((top - mercY(lat)) / (top - mercY(s0))) * height;
	return [x(w), y(n), x(e) - x(w), y(s) - y(n)];
}

/**
 * The precipitation laid over the pictures' box in two MapLibre canvas sources, one over
 * the other. A new frame is drawn into the one not showing, which then fades in over
 * `fade` ms while the other fades out: one upload per frame, and the GPU does the fade
 * (a paint transition). It drapes over 3D terrain like the base map.
 */
export class PrecipLayer {
	/** The two layers' ids; `ID` is the lower one, which other layers are placed by. */
	static readonly ID = 'precip';
	static readonly IDS = ['precip', 'precip-b'] as const;
	/** This one's two layers' ids (IDS, or another pair for a second one over it). */
	private ids: readonly [string, string];
	private canvases: HTMLCanvasElement[] = [];
	private ctxs: CanvasRenderingContext2D[] = [];
	/** The pictures' size: each canvas takes it at its first picture (a layer drawn on the
	 *  graphics chip never draws here, and two full-size canvases are ~27 MB). */
	private size: [number, number];
	/** Which of the two shows the frame on screen (while blending, the nearer one). */
	private front = 0;
	private shown: string | null = null;
	/** The picture each canvas holds, so a blend draws only the one that's new. */
	private held: (string | null)[] = [null, null];
	/** The upper canvas's share while two pictures are blended (`blend`), else null. */
	private mix: number | null = null;
	private opacity: unknown;
	/** Zoomed in this far the pictures are hidden (they've faded out, or tiles replace them). */
	private maxzoom: number;
	/** When the fade under way ends (performance.now()), or 0. */
	private fadeEnds = 0;
	private onRender: (() => void) | null = null;
	/** Pixels over which each picture fades out towards the box's edge (0: none), so a
	 *  picture laid over another's (the wind aloft's fine one over the world's) meets it
	 *  without a seam. */
	private feather: number;
	private bounds: [[number, number], [number, number]];
	/** Where another picture lies over this one (x, y, width, height and its feather, in
	 *  this one's pixels): this one fades out under it as that one fades in, so the two
	 *  don't stack up darker where they overlap. */
	private hole: { at: [number, number, number, number]; mask: HTMLCanvasElement } | null = null;
	private holeKey = '';
	/** A picture round the whole world on the globe: drawn there by this instead (until the
	 *  map is fully flat, ./map/globezoom.ts), the canvas sources only on the flat map. */
	private globe: GlobePicture | null = null;
	/** Canvases drawn into while their source was hidden (on the globe), so not uploaded:
	 *  uploaded when the map is flat again. */
	private stale = new Set<number>();
	private offSwitch: (() => void) | null = null;
	private onFlat = () => {
		if (!this.stale.size || !isFlat(this.map)) return;
		const srcs = [...this.stale].map((i) => this.map.getSource(this.ids[i]) as CanvasSource);
		this.stale.clear();
		// Uploaded with the next frame drawn, now the layer shows again, and once more as
		// it stops.
		for (const s of srcs) s?.play();
		this.map.once('render', () => {
			for (const s of srcs) s?.pause();
		});
	};

	constructor(
		private map: MlMap,
		bounds: [[number, number], [number, number]],
		width: number,
		height: number,
		opacity: unknown,
		beforeId?: string,
		maxzoom = 24,
		opts: { feather?: number; ids?: readonly [string, string] } = {}
	) {
		this.opacity = opacity;
		this.maxzoom = maxzoom;
		this.feather = opts.feather ?? 0;
		this.ids = opts.ids ?? PrecipLayer.IDS;
		this.bounds = bounds;
		const [[south, west], [north, east]] = bounds;
		const coordinates: [[number, number], [number, number], [number, number], [number, number]] = [
			[west, north],
			[east, north],
			[east, south],
			[west, south]
		];
		this.size = [width, height];
		this.ids.forEach((id, i) => {
			const canvas = document.createElement('canvas');
			canvas.width = canvas.height = 1;
			this.canvases.push(canvas);
			this.ctxs.push(canvas.getContext('2d')!);
			map.addSource(id, { type: 'canvas', canvas, animate: false, coordinates });
			map.addLayer(
				{
					id,
					type: 'raster',
					source: id,
					maxzoom,
					paint: {
						'raster-opacity': (i === this.front ? opacity : 0) as number,
						'raster-opacity-transition': { duration: 0, delay: 0 },
						'raster-fade-duration': 0,
						'raster-resampling': 'linear'
					}
				},
				// Each under `beforeId`, so the second lands just above the first.
				beforeId
			);
		});
		const projection = (map.getProjection?.() as { type?: unknown } | undefined)?.type;
		if (east - west > 180 && projection !== undefined && projection !== 'mercator') {
			this.globe = new GlobePicture(
				map,
				`${this.ids[0]}-globe`,
				this.canvases,
				mercBox(bounds),
				(i) => this.paintOpacity(this.ids[i])
			);
			// Just over the two (only one or the other draws at any zoom).
			map.addLayer(this.globe.layer, beforeId);
			map.on('render', this.onFlat);
			// Flat or not, which shows before the frame that's drawn so.
			this.offSwitch =
				globeSwitchOf(map)?.onChange(() => {
					this.zoomRanges();
					this.onFlat();
				}) ?? null;
			this.zoomRanges();
		}
	}

	/** The topmost of this one's layers: one laid over it goes just above this. */
	get topId(): string {
		return this.globe ? this.globe.layer.id : this.ids[1];
	}

	/** A layer's opacity as MapLibre has it now (by zoom, part way through a fade). */
	private paintOpacity(id: string): number {
		const layer = this.map.style?.getLayer(id) as
			{ paint?: { get(name: string): unknown } } | undefined;
		const v = layer?.paint?.get('raster-opacity');
		return typeof v === 'number' ? v : 0;
	}

	/** Shown up to `maxzoom`; a picture round the world only once the map is fully flat
	 *  (on the globe, and on the way between, it's GlobePicture's, which draws nothing
	 *  flat). */
	private zoomRanges() {
		const hidden = !!this.globe && !isFlat(this.map);
		for (const id of this.ids)
			if (this.map.getLayer(id))
				this.map.setLayerZoomRange(id, hidden ? 24 : 0, hidden ? 24 : this.maxzoom);
		const g = this.globe?.layer.id;
		if (g && this.map.getLayer(g)) this.map.setLayerZoomRange(g, 0, this.maxzoom);
	}

	get showing() {
		return this.shown;
	}

	/** The pictures' opacity (by zoom), for whichever layer is showing. */
	setOpacity(opacity: unknown) {
		this.opacity = opacity;
		if (this.mix !== null) return this.setMix(this.mix);
		const id = this.ids[this.front];
		if (this.map.getLayer(id)) this.map.setPaintProperty(id, 'raster-opacity', opacity as number);
	}

	/** Hide the pictures from this zoom in. */
	setMaxZoom(maxzoom: number) {
		if (maxzoom === this.maxzoom) return;
		this.maxzoom = maxzoom;
		this.zoomRanges();
	}

	/**
	 * The next pictures drawn give way under a box another picture covers (null: none),
	 * faded in from its edge over `feather` of its width, as that picture fades out there.
	 */
	setHole(box: [[number, number], [number, number]] | null, feather = 0, opacity = 1) {
		const c = this.canvases[0];
		const key = JSON.stringify([box, feather, opacity]);
		if (!box || !c) {
			if (this.hole) this.held = [null, null]; // drawn again without it
			this.hole = null;
			this.holeKey = '';
			return;
		}
		if (key === this.holeKey) return;
		this.held = [null, null];
		const at = boxOn(this.bounds, ...this.size, box);
		const { width, height, alpha } = holeMask(at[2], at[3], feather, opacity);
		const mask = document.createElement('canvas');
		mask.width = width;
		mask.height = height;
		const m = mask.getContext('2d');
		if (!m) return;
		const img = m.createImageData(width, height);
		for (let i = 0; i < alpha.length; i++) img.data[i * 4 + 3] = alpha[i];
		m.putImageData(img, 0, 0);
		this.hole = { at, mask };
		this.holeKey = key;
	}

	/** Show a picture (null: nothing), fading from the one on screen over `fade` ms. */
	draw(file: string | null, bmp: ImageBitmap | null, fade = 0) {
		const t0 = performance.now();
		const back = 1 - this.front;
		const [idFront, idBack] = [this.ids[this.front], this.ids[back]];
		if (!this.map.getLayer(idFront) || !this.map.getLayer(idBack)) return;
		// A fade still under way: the layer it fades out is about to be drawn into, so it
		// goes at once rather than showing the new picture before its turn.
		this.setFade(idBack, 0, 0);
		this.mix = null;
		this.paint(back, file, bmp);
		this.shown = file;
		this.setFade(idBack, this.opacity, fade);
		this.setFade(idFront, 0, fade);
		this.front = back;
		this.redrape(fade);
		// A frame's cost on the main thread (read by e2e/perf.spec.ts, and in DevTools).
		performance.measure?.('map:draw', { start: t0 });
	}

	/**
	 * Show the slider part way between two pictures: `a`, and `t` of the way on to `b`
	 * (null: `a` alone). Each stays in the canvas it's in, or goes into the other, so moving
	 * on to the next pair draws one picture; the two layers' opacities blend them, with no
	 * transition (the slider, or the playing clock, moves `t`).
	 */
	blend(
		a: { file: string; bmp: ImageBitmap },
		b: { file: string; bmp: ImageBitmap } | null,
		t: number
	) {
		if (!this.ids.every((id) => this.map.getLayer(id))) return;
		if (!b || b.file === a.file) b = null;
		const w = b ? Math.min(1, Math.max(0, t)) : 0;
		let ia = this.held.indexOf(a.file);
		const ib0 = b ? this.held.indexOf(b.file) : -1;
		if (ia < 0) ia = ib0 >= 0 ? 1 - ib0 : this.front;
		const ib = 1 - ia;
		if (this.held[ia] !== a.file) this.paint(ia, a.file, a.bmp);
		if (b && this.held[ib] !== b.file) this.paint(ib, b.file, b.bmp);
		this.front = b && w >= 0.5 ? ib : ia;
		this.shown = this.held[this.front];
		// The upper layer (the second)'s share.
		this.setMix(ia === 1 ? 1 - w : w);
		this.redrape(0);
	}

	/** Set the two layers' opacities for a blend with `top` of it in the upper one. */
	private setMix(top: number) {
		this.mix = top;
		const [lower, upper] = this.ids;
		if (!this.map.getLayer(lower) || !this.map.getLayer(upper)) return;
		this.setFade(
			upper,
			scaleOpacity(this.opacity, (o) => blendOpacity(o, top).upper),
			0
		);
		this.setFade(
			lower,
			scaleOpacity(this.opacity, (o) => blendOpacity(o, top).lower),
			0
		);
	}

	/** Draw a picture (null: nothing) into one of the two canvases and upload it. */
	private paint(i: number, file: string | null, bmp: ImageBitmap | null) {
		const ctx = this.ctxs[i];
		const canvas = this.canvases[i];
		if (bmp && canvas.width !== this.size[0]) [canvas.width, canvas.height] = this.size;
		ctx.clearRect(0, 0, canvas.width, canvas.height);
		if (bmp) {
			ctx.drawImage(bmp, 0, 0, canvas.width, canvas.height);
			if (this.feather > 0) featherEdges(ctx, canvas.width, canvas.height, this.feather);
			if (this.hole) {
				ctx.save();
				ctx.globalCompositeOperation = 'destination-out';
				ctx.drawImage(this.hole.mask, ...this.hole.at);
				ctx.restore();
			}
		}
		this.held[i] = bmp ? file : null;
		const src = this.map.getSource(this.ids[i]) as CanvasSource | undefined;
		// play() marks it changed and asks for a repaint; pause() uploads it right away
		// (unless the layer is hidden: on the globe it's drawn by `globe`).
		src?.play();
		src?.pause();
		if (this.globe) {
			this.globe.changed(i);
			if (!isFlat(this.map)) this.stale.add(i);
		}
	}

	private setFade(id: string, opacity: unknown, ms: number) {
		this.map.setPaintProperty(id, 'raster-opacity-transition', { duration: ms, delay: 0 });
		this.map.setPaintProperty(id, 'raster-opacity', opacity as number);
	}

	/**
	 * In 3D, MapLibre drapes layers over the terrain from a cached texture per terrain
	 * tile, redrawn when an image source changes but not a canvas source or a fade.
	 * Without this, the frame on screen stays the same while the slider moves: the cache
	 * is dropped now and on every frame drawn until the fade ends.
	 */
	private redrape(fade: number) {
		const terrain = this.map.terrain;
		if (!terrain) return;
		terrain.tileManager.releaseAllRTT();
		this.map.triggerRepaint();
		if (fade <= 0) return;
		this.fadeEnds = performance.now() + fade + 50;
		if (this.onRender) return;
		this.onRender = () => {
			const t = this.map.terrain;
			if (t) t.tileManager.releaseAllRTT();
			if (performance.now() >= this.fadeEnds && this.onRender) {
				this.map.off('render', this.onRender);
				this.onRender = null;
				// One last redraw, at the fade's end.
				if (t) {
					t.tileManager.releaseAllRTT();
					this.map.triggerRepaint();
				}
			}
		};
		this.map.on('render', this.onRender);
	}

	remove() {
		if (this.onRender) this.map.off('render', this.onRender);
		this.onRender = null;
		if (this.globe) {
			this.map.off('render', this.onFlat);
			this.offSwitch?.();
			this.offSwitch = null;
			const g = this.globe.layer.id;
			if (this.map.getLayer(g)) this.map.removeLayer(g);
			this.globe = null;
		}
		for (const id of this.ids) {
			if (this.map.getLayer(id)) this.map.removeLayer(id);
			if (this.map.getSource(id)) this.map.removeSource(id);
		}
		for (const c of this.canvases) c.width = c.height = 0;
	}
}
