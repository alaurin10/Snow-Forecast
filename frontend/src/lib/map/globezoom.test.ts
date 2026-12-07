// The globe keeps its shape while it's panned: the projection reads the globe's size.
import { describe, expect, it } from 'vitest';
import { globeZoom, steadyGlobe } from './globezoom';
import { FLAT_FROM } from './style';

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

	it('is never less than the zoom, so the map is still flat from FLAT_FROM in', () => {
		for (const lat of [-85, -40, 0, 30, 60, 89])
			expect(globeZoom(FLAT_FROM, lat)).toBeGreaterThanOrEqual(FLAT_FROM);
	});

	it('takes the centre near a pole to be at 85°', () => {
		expect(globeZoom(2, 90)).toBeCloseTo(globeZoom(2, 85), 10);
		expect(Number.isFinite(globeZoom(2, 90))).toBe(true);
	});
});

describe('steady globe', () => {
	/** The bits of a MapLibre map it touches. */
	function fakeMap(lat: number) {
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
		const map = {
			style: { projection: recalculating(), sky: recalculating() },
			getCenter: () => ({ lat }),
			on: (name: string, fn: () => void) => handlers.set(name, fn),
			off: (name: string) => handlers.delete(name)
		};
		return { map, seen, handlers, Params };
	}

	it('hands the projection and the sky the globe zoom, the evaluation otherwise the same', () => {
		const { map, seen, Params } = fakeMap(60);
		const off = steadyGlobe(map as never);
		map.style.projection.recalculate(new Params(2));
		map.style.sky.recalculate(new Params(2));
		const z = globeZoom(2, 60);
		expect(seen).toEqual([z, z * 2, z, z * 2]);
		off();
	});

	it('patches a new projection once, and stops watching when asked', () => {
		const { map, seen, handlers, Params } = fakeMap(0);
		const off = steadyGlobe(map as never);
		const fresh = { recalculate: (p: { zoom: number }) => seen.push(p.zoom) };
		map.style.projection = fresh as never;
		handlers.get('projectiontransition')!();
		handlers.get('styledata')!();
		map.style.projection.recalculate(new Params(5));
		expect(seen).toEqual([5]);
		off();
		expect(handlers.size).toBe(0);
	});
});
