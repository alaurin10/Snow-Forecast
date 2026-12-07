// The wind aloft's streaks: reading the vectors files and laying the streaks out.
import { describe, expect, it } from 'vitest';
import {
	CALM_KMH,
	lerpGrid,
	sample,
	spacingDeg,
	streakFeatures,
	streakLength,
	toGrid,
	towards,
	type VectorsDoc
} from './windstreaks';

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

describe('wind streaks', () => {
	it('blends the wind between two frames, point by point', () => {
		const a = toGrid(world(10, 0))!;
		const b = toGrid(world(30, -20))!;
		const mid = lerpGrid(a, b, 0.25);
		expect(mid.u[5]).toBeCloseTo(15);
		expect(mid.v[5]).toBeCloseTo(-5);
		expect(mid.round).toBe(true);
		expect(lerpGrid(a, b, 0)).toBe(a);
		expect(lerpGrid(a, b, 1)).toBe(b);
		// Laid out differently: the nearer one.
		const part = toGrid({ ...world(1, 1), cols: 2, u: [1, 2, 3, 4, 5, 6], v: [0, 0, 0, 0, 0, 0] })!;
		expect(lerpGrid(a, part, 0.4)).toBe(a);
		expect(lerpGrid(a, part, 0.6)).toBe(part);
	});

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
		// About 30 px apart: a world (512 px at zoom 0) every 16°.
		expect(spacingDeg(0)).toBe(16);
		expect(spacingDeg(1)).toBe(8);
		expect(spacingDeg(4)).toBe(1);
		expect(spacingDeg(6)).toBe(0.25);
	});

	it('runs each streak with the wind, tail to head, longer the stronger it blows', () => {
		// Due east everywhere, at half the top speed.
		const fc = streakFeatures([-20, -10, 20, 10], 3, [toGrid(world(50, 0))], 100);
		expect(fc.features.length).toBeGreaterThan(10);
		for (const f of fc.features) {
			const line = (f.geometry as GeoJSON.LineString).coordinates;
			expect(line.length).toBeGreaterThanOrEqual(3);
			expect(f.properties).toEqual({ r: 90, k: 0.5 });
			// Every step east, along its row.
			for (let i = 1; i < line.length; i++) {
				expect(line[i][0]).toBeGreaterThan(line[i - 1][0]);
				expect(line[i][1]).toBe(line[0][1]);
			}
			const len = line[line.length - 1][0] - line[0][0];
			expect(len).toBeCloseTo(streakLength(0.5) * spacingDeg(3), 4);
		}
		expect(streakLength(1)).toBeGreaterThan(streakLength(0.2));
	});

	it('bends with the flow', () => {
		// East in the west of the grid, north in the east: a streak turning left.
		const doc = world(0, 0);
		doc.u = [40, 40, 0, 0, 40, 40, 0, 0, 40, 40, 0, 0];
		doc.v = [0, 0, 40, 40, 0, 0, 40, 40, 0, 0, 40, 40];
		const fc = streakFeatures([-20, -5, 20, 5], 3, [toGrid(doc)], 40);
		// West of 0° every streak turns north (left) along its length.
		const west = fc.features.filter(
			(f) => (f.geometry as GeoJSON.LineString).coordinates[0][0] < -5
		);
		expect(west.length).toBeGreaterThan(0);
		for (const f of west) {
			const line = (f.geometry as GeoJSON.LineString).coordinates;
			const heading = (p: number[], q: number[]) => Math.atan2(q[1] - p[1], q[0] - p[0]);
			const n = line.length;
			expect(heading(line[n - 2], line[n - 1])).toBeGreaterThan(heading(line[0], line[1]));
		}
	});

	it("reads the fine grid first, and draws none where it's calm", () => {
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
		const fc = streakFeatures([-124, 40, -110, 50], 4, [fine, coarse], 200);
		const kinds = new Set(fc.features.map((f) => f.properties!.r));
		expect(kinds.has(180)).toBe(true); // the region's: blowing south
		expect(kinds.has(90)).toBe(true); // beyond it, the world's
		// A calm wind has no streak.
		expect(
			streakFeatures([-10, -10, 10, 10], 4, [toGrid(world(CALM_KMH - 1, 0))], 200).features
		).toEqual([]);
		expect(streakFeatures([-10, -10, 10, 10], 4, [null], 200).features).toEqual([]);
		// A lower calm (the long range's wind against the usual) keeps a gentle one.
		expect(
			streakFeatures([-10, -10, 10, 10], 4, [toGrid(world(2, 0))], 8, 1).features.length
		).toBeGreaterThan(0);
	});

	it('stays put while the map pans', () => {
		const g = [toGrid(world(50, 20))];
		const a = streakFeatures([-20, -10, 20, 10], 3, g, 100);
		const b = streakFeatures([-15, -8, 25, 12], 3, g, 100);
		const key = (f: GeoJSON.Feature) =>
			JSON.stringify((f.geometry as GeoJSON.LineString).coordinates[0]);
		const inB = new Set(b.features.map(key));
		const shared = a.features.filter((f) => inB.has(key(f)));
		expect(shared.length).toBeGreaterThan(a.features.length / 2);
	});

	it('draws each place once however many worlds the screen shows', () => {
		const fc = streakFeatures([-540, -60, 540, 60], 0, [toGrid(world(50, 0))], 100);
		const starts = fc.features.map((f) => (f.geometry as GeoJSON.LineString).coordinates[0]);
		expect(new Set(starts.map((c) => c.join())).size).toBe(starts.length);
		// One seed per grid point round the world, a row beyond the view each side.
		const s = spacingDeg(0);
		expect(starts.length).toBeLessThanOrEqual((360 / s) * (120 / s + 3));
	});
});
