import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Map as MlMap } from 'maplibre-gl';
import {
	blendOpacity,
	boxOn,
	FrameStore,
	holeMask,
	PrecipLayer,
	scaleOpacity
} from './precipOverlay';

/** Just enough of a MapLibre map for the precipitation layer. */
function fakeMap(terrain: boolean) {
	const sources: Record<
		string,
		{ play: ReturnType<typeof vi.fn>; pause: ReturnType<typeof vi.fn> }
	> = {};
	const layers = new Set<string>();
	const paint: Record<string, Record<string, unknown>> = {};
	const listeners: (() => void)[] = [];
	const releaseAllRTT = vi.fn();
	const map = {
		addSource: vi.fn((id: string) => (sources[id] = { play: vi.fn(), pause: vi.fn() })),
		addLayer: vi.fn((l: { id: string; paint: Record<string, unknown> }) => {
			layers.add(l.id);
			paint[l.id] = { ...l.paint };
		}),
		getLayer: (id: string) => layers.has(id),
		getSource: (id: string) => sources[id],
		removeLayer: (id: string) => layers.delete(id),
		removeSource: (id: string) => delete sources[id],
		setPaintProperty: vi.fn((id: string, k: string, v: unknown) => (paint[id][k] = v)),
		on: vi.fn((_: string, f: () => void) => listeners.push(f)),
		off: vi.fn((_: string, f: () => void) => listeners.splice(listeners.indexOf(f), 1)),
		triggerRepaint: vi.fn(),
		terrain: terrain ? { tileManager: { releaseAllRTT } } : null
	};
	return { map, sources, paint, listeners, releaseAllRTT };
}

describe('PrecipLayer', () => {
	afterEach(() => vi.unstubAllGlobals());
	const ctx = {
		clearRect: vi.fn(),
		drawImage: vi.fn(),
		globalAlpha: 1,
		globalCompositeOperation: 'source-over'
	};
	// These tests run without a DOM: the layer only needs canvases with a 2D context.
	const withCanvas = () =>
		vi.stubGlobal('document', { createElement: () => ({ getContext: () => ctx }) });
	const bounds: [[number, number], [number, number]] = [
		[31, -134],
		[57, -102]
	];
	const bmp = {} as ImageBitmap;
	const [A, B] = PrecipLayer.IDS;

	it('draws each frame into the layer not showing, then fades it in over the other', () => {
		withCanvas();
		const { map, sources, paint } = fakeMap(false);
		const layer = new PrecipLayer(map as unknown as MlMap, bounds, 4, 4, 0.7);
		expect(paint[A]['raster-opacity']).toBe(0.7);
		expect(paint[B]['raster-opacity']).toBe(0);
		layer.draw('f1.png', bmp, 200);
		expect(sources[B].pause).toHaveBeenCalledTimes(1); // uploaded once
		expect(paint[B]).toMatchObject({
			'raster-opacity': 0.7,
			'raster-opacity-transition': { duration: 200, delay: 0 }
		});
		expect(paint[A]).toMatchObject({
			'raster-opacity': 0,
			'raster-opacity-transition': { duration: 200, delay: 0 }
		});
		layer.draw('f2.png', bmp, 200);
		expect(sources[A].pause).toHaveBeenCalledTimes(1);
		expect(paint[A]['raster-opacity']).toBe(0.7);
		expect(paint[B]['raster-opacity']).toBe(0);
		expect(layer.showing).toBe('f2.png');
		// The opacity follows the layer on screen.
		layer.setOpacity(0.5);
		expect(paint[A]['raster-opacity']).toBe(0.5);
		expect(paint[B]['raster-opacity']).toBe(0);
	});

	it('in 3D, redraws the drape through the fade, then stops', () => {
		withCanvas();
		const { map, listeners, releaseAllRTT } = fakeMap(true);
		let now = 1000;
		vi.stubGlobal('performance', { now: () => now });
		const layer = new PrecipLayer(map as unknown as MlMap, bounds, 4, 4, 0.7);
		layer.draw('f1.png', bmp, 200);
		expect(releaseAllRTT).toHaveBeenCalledTimes(1);
		expect(listeners).toHaveLength(1);
		listeners[0]();
		expect(releaseAllRTT).toHaveBeenCalledTimes(2);
		now += 300;
		listeners[0]();
		expect(listeners).toHaveLength(0);
		expect(map.triggerRepaint).toHaveBeenCalledTimes(2);
	});

	it('blends two frames by the slider, drawing only the picture that is new', () => {
		withCanvas();
		const { map, sources, paint } = fakeMap(false);
		const layer = new PrecipLayer(map as unknown as MlMap, bounds, 4, 4, 0.8);
		layer.blend({ file: 'f1.png', bmp }, { file: 'f2.png', bmp }, 0.25);
		// One picture in each, both uploaded, the nearer one "showing".
		expect(sources[A].pause).toHaveBeenCalledTimes(1);
		expect(sources[B].pause).toHaveBeenCalledTimes(1);
		expect(layer.showing).toBe('f1.png');
		const want = blendOpacity(0.8, 0.25);
		expect(paint[B]['raster-opacity']).toBeCloseTo(want.upper);
		expect(paint[A]['raster-opacity']).toBeCloseTo(want.lower);
		expect(paint[B]['raster-opacity-transition']).toEqual({ duration: 0, delay: 0 });
		// Further on: the same two pictures, the opacities alone change.
		layer.blend({ file: 'f1.png', bmp }, { file: 'f2.png', bmp }, 0.75);
		expect(sources[A].pause).toHaveBeenCalledTimes(1);
		expect(layer.showing).toBe('f2.png');
		// The next pair: f2 stays where it is, f3 goes where f1 was.
		layer.blend({ file: 'f2.png', bmp }, { file: 'f3.png', bmp }, 0.1);
		expect(sources[A].pause).toHaveBeenCalledTimes(2);
		expect(sources[B].pause).toHaveBeenCalledTimes(1);
		// f3 is in the lower layer now: the upper (f2) keeps 0.9 of it.
		expect(paint[B]['raster-opacity']).toBeCloseTo(blendOpacity(0.8, 0.9).upper);
		// The opacity changing (by zoom) keeps the blend.
		layer.setOpacity(0.5);
		expect(paint[B]['raster-opacity']).toBeCloseTo(blendOpacity(0.5, 0.9).upper);
		expect(paint[A]['raster-opacity']).toBeCloseTo(blendOpacity(0.5, 0.9).lower);
		// A plain frame afterwards fades in as before.
		layer.draw('f4.png', bmp, 0);
		expect(layer.showing).toBe('f4.png');
		expect(paint[A]['raster-opacity']).toBe(0.5);
		expect(paint[B]['raster-opacity']).toBe(0);
	});

	it('in 2D there is no drape to redraw', () => {
		withCanvas();
		const { map, listeners } = fakeMap(false);
		new PrecipLayer(map as unknown as MlMap, bounds, 4, 4, 0.7).draw('f1.png', null, 200);
		expect(map.triggerRepaint).not.toHaveBeenCalled();
		expect(listeners).toHaveLength(0);
	});
});

describe('FrameStore', () => {
	afterEach(() => vi.unstubAllGlobals());
	/** Bitmaps that record being closed; decodes finish when `finish` is called. */
	function stubs() {
		const made: { file: string; closed: boolean; close: () => void }[] = [];
		const pending: (() => void)[] = [];
		vi.stubGlobal(
			'fetch',
			vi.fn(async (url: string) => ({ ok: true, blob: async () => ({ url }) }))
		);
		vi.stubGlobal(
			'createImageBitmap',
			vi.fn(
				(blob: { url: string }) =>
					new Promise((resolve) =>
						pending.push(() => {
							const b = {
								file: blob.url,
								closed: false,
								close() {
									b.closed = true;
								}
							};
							made.push(b);
							resolve(b);
						})
					)
			)
		);
		const finish = async () => {
			while (!pending.length) await new Promise((r) => setTimeout(r));
			pending.shift()!();
		};
		return { made, finish };
	}

	it('decodes a frame once when it is asked for twice at the same time', async () => {
		const { made, finish } = stubs();
		const store = new FrameStore();
		const f = { file: 'r1-000000000000.png' };
		const a = store.bitmap(f);
		const b = store.bitmap(f);
		await finish();
		expect(await a).toBe(await b);
		expect(made).toHaveLength(1);
		expect(createImageBitmap).toHaveBeenCalledTimes(1);
	});

	it('closes a bitmap that finishes decoding after the map closed', async () => {
		const { made, finish } = stubs();
		const store = new FrameStore();
		const p = store.bitmap({ file: 'r1-000000000000.png' });
		while (!vi.mocked(createImageBitmap).mock.calls.length) await new Promise((r) => setTimeout(r));
		store.clear();
		await finish();
		expect(await p).toBeNull();
		expect(made[0].closed).toBe(true);
	});

	it('cancels downloads under way when the map closes', async () => {
		let signal: AbortSignal | undefined;
		vi.stubGlobal(
			'fetch',
			vi.fn((_url: string, init: { signal: AbortSignal }) => {
				signal = init.signal;
				return new Promise(() => {});
			})
		);
		const store = new FrameStore();
		void store.blob({ file: 'r1-000000000000.png' });
		await new Promise((r) => setTimeout(r));
		expect(signal?.aborted).toBe(false);
		store.clear();
		expect(signal?.aborted).toBe(true);
	});
});

describe("a fine picture laid over a coarse one (the wind aloft's)", () => {
	const world: [[number, number], [number, number]] = [
		[-80, -180],
		[80, 180]
	];

	it('finds where the fine box falls on the coarse picture, in Web Mercator', () => {
		expect(boxOn(world, 720, 558, world)).toEqual([0, 0, 720, 558]);
		const [x, y, w, h] = boxOn(world, 720, 558, [
			[31, -134],
			[57, -102]
		]);
		expect(x).toBeCloseTo(92);
		expect(w).toBeCloseTo(64);
		// Mercator: north of the equator, nearer the top than a plain share of 160° would say.
		expect(y).toBeGreaterThan(0);
		expect(y + h).toBeLessThan(279);
		expect(h / w).toBeCloseTo(
			(Math.log(Math.tan(Math.PI / 4 + (57 * Math.PI) / 360)) -
				Math.log(Math.tan(Math.PI / 4 + (31 * Math.PI) / 360))) /
				((32 * Math.PI) / 180),
			2
		);
	});

	it('gives way under it just enough that the two are as strong as either alone', () => {
		const op = 0.62;
		const { width, height, alpha } = holeMask(64, 80, 0.04, op);
		expect(width).toBe(256); // drawn finely, however small the box
		expect(height).toBe(320);
		expect(alpha[160 * width + 128]).toBe(255); // inside: all gone
		expect(alpha[0]).toBeLessThan(5); // at the corner: nearly all kept
		// Across the left edge's fade, the fine picture's weight w rises from 0 to 1; with
		// this one's share kept (1 - mask), the two over each other stay at `op`.
		const f = 0.04 * width;
		for (let i = 0; i < f; i++) {
			const w = Math.min(1, (i + 0.5) / f);
			const kept = 1 - alpha[160 * width + i] / 255;
			expect(op * w + op * kept * (1 - op * w)).toBeCloseTo(op, 2);
		}
		// No feather: a plain hole.
		expect(holeMask(10, 10, 0, op).alpha.every((a) => a === 255)).toBe(true);
	});
});

describe('two pictures blended into one', () => {
	it('is as strong together as either alone, where they are opaque', () => {
		for (const o of [0.3, 0.7, 1])
			for (const top of [0, 0.2, 0.5, 0.9, 1]) {
				const { upper, lower } = blendOpacity(o, top);
				// Coverage of the upper over the lower: as much as one picture at `o`.
				expect(upper + lower * (1 - upper)).toBeCloseTo(o);
				// The upper picture's share of what shows.
				if (o < 1) expect(upper / o).toBeCloseTo(top);
			}
		expect(blendOpacity(0.8, 0)).toEqual({ upper: 0, lower: 0.8 });
	});

	it("scales an opacity ramp's values, not its zooms", () => {
		const ramp = ['interpolate', ['linear'], ['zoom'], 5, 0.8, 10, 0];
		expect(scaleOpacity(ramp, (o) => o / 2)).toEqual([
			'interpolate',
			['linear'],
			['zoom'],
			5,
			0.4,
			10,
			0
		]);
		expect(scaleOpacity(0.6, (o) => o / 2)).toBe(0.3);
	});
});
