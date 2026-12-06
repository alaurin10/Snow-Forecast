// The wind aloft's arrows: reading the vectors files and laying the arrows out.
import { describe, expect, it } from 'vitest';
import {
	arrowFeatures,
	CALM_KMH,
	sample,
	spacingDeg,
	toGrid,
	towards,
	type VectorsDoc
} from './windarrows';

/** A world grid every 90° (rows 90, 0, -90; cols -180, -90, 0, 90), all one wind. */
function world(u: number, v: number): VectorsDoc {
	return {
		lat0: 90,
		lon0: -180,
		dlat: -90,
		dlon: 90,
		rows: 3,
		cols: 4,
		u: Array(12).fill(u),
		v: Array(12).fill(v)
	};
}

describe('wind arrows', () => {
	it('reads a vectors file, and refuses a malformed one', () => {
		const g = toGrid(world(10, 0))!;
		expect(g.round).toBe(true);
		expect(g.u).toHaveLength(12);
		expect(toGrid(null)).toBeNull();
		expect(toGrid({ ...world(1, 1), rows: 4 })).toBeNull(); // too few numbers
		expect(toGrid({ ...world(1, 1), dlon: 0 })).toBeNull();
		expect(toGrid({ ...world(1, 1), lat0: Number.NaN })).toBeNull();
		const part = toGrid({ ...world(1, 1), cols: 2, u: [1, 2, 3, 4, 5, 6], v: [0, 0, 0, 0, 0, 0] })!;
		expect(part.round).toBe(false);
	});

	it('reads the wind between grid points, wrapping round the world', () => {
		const doc = world(0, 0);
		// u rises 0, 10, 20, 30 from west to east on every row.
		doc.u = [0, 10, 20, 30, 0, 10, 20, 30, 0, 10, 20, 30];
		const g = toGrid(doc)!;
		expect(sample(g, -135, 45)).toEqual([5, 0]);
		expect(sample(g, 90, -90)).toEqual([30, 0]);
		// Between 90° and 180° (= -180°): from 30 back to 0.
		expect(sample(g, 135, 0)).toEqual([15, 0]);
		expect(sample(g, -225, 0)).toEqual([15, 0]); // the same place, a world to the west
		expect(sample(g, 0, 91)).toBeNull(); // off the grid
	});

	it("says nothing where the region's grid stops or has no wind", () => {
		const g = toGrid({
			lat0: 50,
			lon0: -125,
			dlat: -0.25,
			dlon: 0.25,
			rows: 2,
			cols: 2,
			u: [10, 10, null, 10],
			v: [0, 0, 0, 0]
		})!;
		expect(g.round).toBe(false);
		expect(sample(g, -124.9, 49.95)).toBeNull(); // a corner has none
		expect(sample(g, -124.9, 50)).toEqual([10, 0]); // along the top row
		expect(sample(g, -126, 50)).toBeNull();
	});

	it('points the way the wind blows', () => {
		expect(towards(0, 10)).toBe(0); // from the south, blowing north
		expect(towards(10, 0)).toBe(90);
		expect(towards(0, -10)).toBe(180);
		expect(towards(-10, 0)).toBe(270);
	});

	it('spaces them by powers of two, halving as you zoom in', () => {
		expect(spacingDeg(0)).toBe(32);
		expect(spacingDeg(1)).toBe(16);
		expect(spacingDeg(5)).toBe(1);
		expect(spacingDeg(7)).toBe(0.25);
	});

	it("lays them out over the view, the fine grid first, none where it's calm", () => {
		const coarse = toGrid(world(100, 0));
		const fine = toGrid({
			lat0: 48,
			lon0: -124,
			dlat: -2,
			dlon: 2,
			rows: 2,
			cols: 2,
			u: [0, 0, 0, 0],
			v: [-50, -50, -50, -50]
		});
		// Zoom 4: every 2°.
		const fc = arrowFeatures([-124, 46, -120, 48], 4, [fine, coarse], 200);
		const at = (lon: number, lat: number) =>
			fc.features.find((f) => {
				const [x, y] = (f.geometry as GeoJSON.Point).coordinates;
				return x === lon && y === lat;
			})?.properties;
		expect(fc.features).toHaveLength(6);
		expect(at(-124, 48)).toEqual({ r: 180, k: 0.25 }); // the region's: blowing south
		expect(at(-120, 46)).toEqual({ r: 90, k: 0.5 }); // beyond it, the world's
		// A calm wind has no arrow.
		expect(
			arrowFeatures([-10, -10, 10, 10], 4, [toGrid(world(CALM_KMH - 1, 0))], 200).features
		).toEqual([]);
		expect(arrowFeatures([-10, -10, 10, 10], 4, [null], 200).features).toEqual([]);
		// A lower calm (the long range's wind against the usual) keeps a gentle one.
		expect(
			arrowFeatures([-10, -10, 10, 10], 4, [toGrid(world(2, 0))], 8, 1).features.length
		).toBeGreaterThan(0);
	});

	it('draws each place once however many worlds the screen shows', () => {
		const fc = arrowFeatures([-540, -60, 540, 60], 0, [toGrid(world(50, 0))], 100);
		const lons = fc.features.map((f) => (f.geometry as GeoJSON.Point).coordinates[0]);
		expect(new Set(lons).size).toBe(
			lons.length /
				new Set(fc.features.map((f) => (f.geometry as GeoJSON.Point).coordinates[1])).size
		);
		expect(Math.min(...lons)).toBeGreaterThanOrEqual(-180);
		expect(Math.max(...lons)).toBeLessThan(180);
		expect(lons.length).toBeLessThanOrEqual((360 / 32) * 4);
	});
});
