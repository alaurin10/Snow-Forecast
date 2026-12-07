// The full map is a round globe or flat, never stuck part way between.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
	ease,
	FLAT_AT,
	GLOBE_AT,
	globeSwitch,
	globeSwitchOf,
	globeZoom,
	isFlat,
	MORPH_MS,
	projectionZoom,
	wantFlat
} from './globezoom';
import { FLAT_FROM, GLOBE_UNTIL, MIN_3D_ZOOM } from './style';

/** MapLibre's own: the zoom change that keeps the globe's size from one latitude to the
 *  next (globe_utils.ts, getZoomAdjustment). */
const adjust = (from: number, to: number) =>
	Math.log2(Math.cos((to * Math.PI) / 180) / Math.cos((from * Math.PI) / 180));

describe('globe zoom', () => {
	it('is the zoom itself on the equator', () => {
		expect(globeZoom(3, 0)).toBeCloseTo(3, 10);
	});

	it('stays put while MapLibre pans the globe north or south at one size', () => {
		const z30 = 3;
		for (const lat of [-60, -20, 10, 45, 60, 75]) {
			const z = z30 + adjust(30, lat);
			expect(globeZoom(z, lat)).toBeCloseTo(globeZoom(z30, 30), 10);
		}
	});

	it('is never less than the zoom, so the map goes flat by FLAT_AT at any centre', () => {
		for (const lat of [-85, -40, 0, 30, 60, 89])
			expect(globeZoom(FLAT_AT, lat)).toBeGreaterThanOrEqual(FLAT_AT);
	});

	it('takes the centre near a pole to be at 85°', () => {
		expect(globeZoom(2, 90)).toBeCloseTo(globeZoom(2, 85), 10);
		expect(Number.isFinite(globeZoom(2, 90))).toBe(true);
	});
});

describe('globe or flat', () => {
	it('goes flat from FLAT_AT, and back to the globe only out at GLOBE_AT', () => {
		expect(GLOBE_AT).toBeLessThan(FLAT_AT);
		expect(wantFlat(FLAT_AT - 0.01, false)).toBe(false);
		expect(wantFlat(FLAT_AT, false)).toBe(true);
		// In between it stays as it is.
		const between = (GLOBE_AT + FLAT_AT) / 2;
		expect(wantFlat(between, false)).toBe(false);
		expect(wantFlat(between, true)).toBe(true);
		expect(wantFlat(GLOBE_AT, true)).toBe(false);
	});

	it('is held flat at any zoom (3D, or the flat map chosen)', () => {
		expect(wantFlat(0, false, true)).toBe(true);
		expect(wantFlat(GLOBE_AT - 1, true, true)).toBe(true);
	});

	it('hands the style the zoom where its projection is fully round, or fully flat', () => {
		expect(projectionZoom(0)).toBe(GLOBE_UNTIL);
		expect(projectionZoom(1)).toBe(FLAT_FROM);
		expect(projectionZoom(-1)).toBe(GLOBE_UNTIL);
		expect(projectionZoom(2)).toBe(FLAT_FROM);
		expect(projectionZoom(0.5)).toBeCloseTo((GLOBE_UNTIL + FLAT_FROM) / 2, 10);
	});

	it('eases in and out', () => {
		expect(ease(0)).toBe(0);
		expect(ease(1)).toBe(1);
		expect(ease(0.5)).toBeCloseTo(0.5, 10);
		expect(ease(0.1)).toBeLessThan(0.1);
		expect(ease(0.9)).toBeGreaterThan(0.9);
		expect(ease(-1)).toBe(0);
		expect(ease(3)).toBe(1);
	});
});

/** The bits of a MapLibre map the switch touches. */
function fakeMap(view: { zoom: number; lat: number }) {
	const seen: number[] = [];
	class Params {
		constructor(public zoom: number) {}
		double() {
			return this.zoom * 2;
		}
	}
	const recalculating = () => ({
		recalculate(p: Params) {
			seen.push(p.zoom, p.double());
		}
	});
	const handlers = new Map<string, () => void>();
	let terrain: object | null = null;
	const updates: boolean[] = [];
	const map = {
		style: { projection: recalculating(), sky: recalculating() },
		getCenter: () => ({ lat: view.lat, lng: 0 }),
		getZoom: () => view.zoom,
		getTerrain: () => terrain,
		on: (name: string, fn: () => void) => handlers.set(name, fn),
		off: (name: string) => handlers.delete(name),
		triggerRepaint: () => {},
		_update: (style: boolean) => updates.push(style)
	};
	/** Move the view, as MapLibre does, then say so. */
	const move = (zoom: number, lat = view.lat) => {
		view.zoom = zoom;
		view.lat = lat;
		handlers.get('move')?.();
	};
	const setTerrain = (on: boolean) => {
		terrain = on ? {} : null;
		handlers.get('terrain')?.();
	};
	/** What the projection is worked out from now. */
	const projected = () => {
		seen.length = 0;
		map.style.projection.recalculate(new Params(view.zoom));
		return seen[0];
	};
	return { map, seen, handlers, updates, Params, move, setTerrain, projected };
}

describe('the switch', () => {
	let clock = 0;
	let frames: FrameRequestCallback[] = [];
	/** Run the animation on by `ms`. */
	const run = (ms: number) => {
		const end = clock + ms;
		while (clock < end) {
			clock = Math.min(end, clock + 16);
			const due = frames;
			frames = [];
			for (const f of due) f(clock);
		}
	};
	beforeEach(() => {
		clock = 0;
		frames = [];
		vi.stubGlobal('performance', { now: () => clock });
		vi.stubGlobal('requestAnimationFrame', (f: FrameRequestCallback) => frames.push(f));
		vi.stubGlobal('cancelAnimationFrame', () => {
			frames = [];
		});
	});
	afterEach(() => vi.unstubAllGlobals());

	it('starts as it should be, at once', () => {
		const out = fakeMap({ zoom: 2.8, lat: 0 });
		const a = globeSwitch(out.map as never);
		expect(a.flat).toBe(false);
		expect(out.projected()).toBe(GLOBE_UNTIL);
		a.remove();
		const near = fakeMap({ zoom: 6, lat: 47 });
		const b = globeSwitch(near.map as never);
		expect(b.flat).toBe(true);
		expect(near.projected()).toBe(FLAT_FROM);
		b.remove();
	});

	it('is round or flat at any zoom in between, never part way, once it has changed', () => {
		const m = fakeMap({ zoom: 2.5, lat: 0 });
		const sw = globeSwitch(m.map as never);
		for (const z of [2.8, 3.1, 3.4, 3.7, 3.9]) {
			m.move(z);
			run(MORPH_MS + 50);
			expect(m.projected()).toBe(GLOBE_UNTIL);
		}
		m.move(4.1);
		run(MORPH_MS + 50);
		expect(m.projected()).toBe(FLAT_FROM);
		for (const z of [3.9, 3.7]) {
			m.move(z);
			run(MORPH_MS + 50);
			expect(m.projected()).toBe(FLAT_FROM);
		}
		m.move(GLOBE_AT - 0.05);
		run(MORPH_MS + 50);
		expect(m.projected()).toBe(GLOBE_UNTIL);
		sw.remove();
	});

	it('changes in one short animation, the style evaluated again each frame', () => {
		const m = fakeMap({ zoom: 3, lat: 0 });
		const sw = globeSwitch(m.map as never);
		m.move(FLAT_AT + 0.1);
		run(MORPH_MS / 2);
		const mid = m.projected();
		expect(mid).toBeGreaterThan(GLOBE_UNTIL);
		expect(mid).toBeLessThan(FLAT_FROM);
		expect(sw.flat).toBe(false);
		expect(m.updates.length).toBeGreaterThan(3);
		expect(m.updates.every(Boolean)).toBe(true);
		run(MORPH_MS);
		expect(m.projected()).toBe(FLAT_FROM);
		expect(sw.flat).toBe(true);
		expect(frames).toHaveLength(0);
		sw.remove();
	});

	it('turns back from part way without a jump', () => {
		const m = fakeMap({ zoom: 3, lat: 0 });
		const sw = globeSwitch(m.map as never);
		m.move(FLAT_AT + 0.1);
		run(MORPH_MS / 2);
		const mid = m.projected();
		m.move(GLOBE_AT - 0.1);
		run(16);
		expect(Math.abs(m.projected() - mid)).toBeLessThan(0.1);
		run(MORPH_MS);
		expect(m.projected()).toBe(GLOBE_UNTIL);
		sw.remove();
	});

	it('decides by the globe’s size, so a pan at one size doesn’t change it', () => {
		// Flat just inside FLAT_AT on the equator...
		const m = fakeMap({ zoom: FLAT_AT + 0.2, lat: 0 });
		const sw = globeSwitch(m.map as never);
		m.move(FLAT_AT - 0.05);
		run(MORPH_MS + 50);
		expect(sw.flat).toBe(true);
		// ...panned north at that size: MapLibre lowers the zoom (a zoom out past GLOBE_AT,
		// read as it is), but the map is as big as it was.
		for (const lat of [20, 40, 60]) {
			m.move(FLAT_AT - 0.05 + adjust(0, lat), lat);
			run(MORPH_MS + 50);
			expect(sw.flat).toBe(true);
		}
		expect(m.map.getZoom()).toBeLessThan(GLOBE_AT);
		sw.remove();
	});

	it('is flat at once in close enough for 3D', () => {
		const m = fakeMap({ zoom: 3, lat: 0 });
		const sw = globeSwitch(m.map as never);
		m.move(MIN_3D_ZOOM + 0.2);
		expect(sw.flat).toBe(true);
		expect(m.projected()).toBe(FLAT_FROM);
		sw.remove();
	});

	it('is held flat in 3D, and when the flat map is chosen', () => {
		const m = fakeMap({ zoom: 3, lat: 0 });
		const sw = globeSwitch(m.map as never);
		m.setTerrain(true);
		run(MORPH_MS + 50);
		expect(sw.flat).toBe(true);
		m.setTerrain(false);
		run(MORPH_MS + 50);
		expect(sw.flat).toBe(false);
		sw.holdFlat(true);
		run(MORPH_MS + 50);
		expect(sw.flat).toBe(true);
		m.move(2.5);
		run(MORPH_MS + 50);
		expect(sw.flat).toBe(true);
		sw.holdFlat(false);
		run(MORPH_MS + 50);
		expect(sw.flat).toBe(false);
		sw.remove();
	});

	it('says when it becomes fully flat and when it leaves it, before that frame', () => {
		const m = fakeMap({ zoom: 3, lat: 0 });
		const sw = globeSwitch(m.map as never);
		const said: [boolean, number][] = [];
		sw.onChange((flat) => said.push([flat, m.updates.length]));
		m.move(FLAT_AT + 0.1);
		run(MORPH_MS + 50);
		m.move(GLOBE_AT - 0.1);
		run(MORPH_MS + 50);
		expect(said.map(([f]) => f)).toEqual([true, false]);
		// Each said before the style was evaluated for that frame.
		for (const [, n] of said) expect(m.updates.length).toBeGreaterThan(n);
		sw.remove();
	});

	it('hands the projection and sky its zoom, the evaluation otherwise the same', () => {
		const m = fakeMap({ zoom: 2.8, lat: 60 });
		const sw = globeSwitch(m.map as never);
		m.map.style.projection.recalculate(new m.Params(3));
		m.map.style.sky.recalculate(new m.Params(3));
		expect(m.seen).toEqual([GLOBE_UNTIL, GLOBE_UNTIL * 2, GLOBE_UNTIL, GLOBE_UNTIL * 2]);
		sw.remove();
	});

	it('patches a new projection once, and stops watching when removed', () => {
		const m = fakeMap({ zoom: 6, lat: 0 });
		const sw = globeSwitch(m.map as never);
		expect(globeSwitchOf(m.map as never)).toBe(sw);
		expect(isFlat(m.map as never)).toBe(true);
		const fresh = { recalculate: (p: { zoom: number }) => m.seen.push(p.zoom) };
		m.map.style.projection = fresh as never;
		m.handlers.get('projectiontransition')!();
		m.handlers.get('styledata')!();
		m.seen.length = 0;
		m.map.style.projection.recalculate(new m.Params(5));
		expect(m.seen).toEqual([FLAT_FROM]);
		sw.remove();
		expect(m.handlers.size).toBe(0);
		expect(globeSwitchOf(m.map as never)).toBeUndefined();
		// A map without a switch has no globe.
		expect(isFlat(m.map as never)).toBe(true);
	});
});
