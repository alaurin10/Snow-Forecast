import { describe, expect, it } from 'vitest';
import {
	bestHeading,
	DEFAULT_BEARING,
	gridPoints,
	nearbyRuns,
	resampleRuns,
	viewpoint,
	VIEW_ZOOM,
	type LngLat
} from './viewpoint';

const AT: LngLat = [-121.475, 46.935];
const K = Math.cos((AT[1] * Math.PI) / 180);
/** Metres east and north of AT. */
const xy = (p: LngLat): [number, number] => [
	(p[0] - AT[0]) * 111_320 * K,
	(p[1] - AT[1]) * 111_320
];
const pt = (e: number, n: number): LngLat => [AT[0] + e / (111_320 * K), AT[1] + n / 111_320];
/** Elevations from a function of metres east and north. */
const terrain = (f: (e: number, n: number) => number) => async (pts: LngLat[]) =>
	pts.map((p) => f(...xy(p)));

const run = (coords: LngLat[], type = 'downhill'): GeoJSON.Feature => ({
	type: 'Feature',
	geometry: { type: 'LineString', coordinates: coords },
	properties: { kind: 'run', type }
});
const fc = (...features: GeoJSON.Feature[]): GeoJSON.FeatureCollection => ({
	type: 'FeatureCollection',
	features
});

describe('bestHeading', () => {
	it('faces the way the climb goes', () => {
		expect(bestHeading([{ e: 1, n: 0, w: 1 }])).toBe(90);
		expect(bestHeading([{ e: 0, n: -1, w: 1 }])).toBe(180);
		expect(bestHeading([{ e: -1, n: 0, w: 1 }])).toBe(-90);
	});
	it('picks the bigger of two opposite faces, not a heading between them', () => {
		const h = bestHeading([
			{ e: 1, n: 0, w: 3 },
			{ e: -1, n: 0, w: 2 }
		]);
		expect(h).toBe(90);
	});
	it('between two like faces, looks north at the sunlit one', () => {
		const h = bestHeading([
			{ e: 0, n: -1, w: 1 },
			{ e: 0, n: 1, w: 0.95 }
		]);
		expect(h).toBe(0);
	});
	it('gives up on a cone, flat ground and nothing', () => {
		const cone = Array.from({ length: 36 }, (_, i) => ({
			e: Math.sin((i * Math.PI) / 18),
			n: Math.cos((i * Math.PI) / 18),
			w: 1
		}));
		expect(bestHeading(cone)).toBeNull();
		expect(bestHeading([{ e: 1, n: 0, w: 0 }])).toBeNull();
		expect(bestHeading([])).toBeNull();
	});
});

describe('nearbyRuns', () => {
	it('keeps downhill runs that come within reach, whole', () => {
		const near = run([pt(0, 0), pt(5000, 0)]);
		const far = run([pt(9000, 0), pt(9000, 500)]);
		const tour = run([pt(0, 0), pt(0, 500)], 'skitour');
		const lift: GeoJSON.Feature = { ...run([pt(0, 0), pt(0, 1)]), properties: { kind: 'lift' } };
		const got = nearbyRuns(fc(near, far, tour, lift), AT);
		expect(got).toHaveLength(1);
		expect(got[0]).toHaveLength(2);
		expect(nearbyRuns(null, AT)).toEqual([]);
	});
});

describe('resampleRuns', () => {
	it('fills long segments and thins big resorts', () => {
		const [one] = resampleRuns([[pt(0, 0), pt(0, 800)]], AT);
		expect(one.length).toBe(11);
		const many = Array.from({ length: 40 }, (_, i) => [pt(i * 50, 0), pt(i * 50, 2000)]);
		const thin = resampleRuns(many, AT);
		expect(thin.reduce((s, l) => s + l.length, 0)).toBeLessThanOrEqual(900);
	});
});

describe('viewpoint', () => {
	it('looks up the runs from below, centred on them', async () => {
		// Runs on a face rising to the east, east of the pin (the pin is at the base).
		const runs = [0, 300, 600].map((n) => [pt(2500, n), pt(500, n)]);
		const v = await viewpoint(
			AT,
			runs,
			terrain((e) => e * 0.4)
		);
		expect(v.bearing).toBe(90);
		const [e, n] = xy(v.center);
		expect(e).toBeCloseTo(1500, -2);
		expect(n).toBeCloseTo(300, -2);
	});
	it("follows the runs over the land's general lean", async () => {
		// The valley rises east, but the resort's face is on a ridge rising north.
		const runs = [[pt(0, 1500), pt(0, 0)]];
		const v = await viewpoint(
			AT,
			runs,
			terrain((e, n) => e * 0.05 + n * 0.4)
		);
		expect(v.bearing).toBeGreaterThanOrEqual(0);
		expect(v.bearing).toBeLessThanOrEqual(10);
	});
	it('without runs, faces the slopes round the spot', async () => {
		const v = await viewpoint(
			AT,
			[],
			terrain((_, n) => -n * 0.3)
		);
		expect(v).toEqual({ center: AT, bearing: 180, zoom: VIEW_ZOOM });
	});
	it('looks at a summit’s big face', async () => {
		// Steep to the west of the top, gentle to the east: look east, up the steep side.
		const v = await viewpoint(
			AT,
			[],
			terrain((e) => (e < 0 ? 3000 + e * 0.8 : 3000 - e * 0.1))
		);
		expect(v.bearing).toBe(90);
	});
	it('keeps the old heading on flat ground', async () => {
		const v = await viewpoint(
			AT,
			[],
			terrain(() => 500)
		);
		expect(v).toEqual({ center: AT, bearing: DEFAULT_BEARING, zoom: VIEW_ZOOM });
	});
	it('asks for one elevation per grid point', () => {
		expect(gridPoints(AT)).toHaveLength(625);
	});
});
