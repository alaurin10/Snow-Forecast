// The Avalanche layer over a grid: what a tap and a line are told is what's drawn.
import { describe, expect, it } from 'vitest';
import { avyGrid, avySpot, exposureAt, type AvyGrid, type AvyZone } from './avygrid';
import type { ConcernInputs, ConcernParams } from './concern';
import { worldX, worldY, type Grid } from './grid';

const params: ConcernParams = {
	slope: [
		[25, 0.3],
		[30, 0.75],
		[35, 1]
	],
	likelihood: { possible: 0.85, likely: 1 },
	size: [
		[1, 0.85],
		[2, 1]
	],
	matchOther: 0.6,
	matchNone: 0.8,
	windLoaded: 0.5,
	windScoured: -0.25,
	windEffect: 0.2,
	sun: 0.5,
	sunHours: 3,
	classes: [1.5, 2.5, 3.5],
	runout: {
		minClass: 1,
		slope: [30, 55],
		minArea: 1000,
		angle: [
			[1, 37],
			[3, 24]
		],
		maxHead: 270
	}
};
const inputs = (over: Partial<ConcernInputs> = {}): ConcernInputs => ({
	danger: { alpine: 3, treeline: 3, below: 3 },
	treeline: [1500, 2000],
	problems: [
		{ name: 'Storm Slab', aspects: [], bands: ['alpine'], likelihood: 'likely', sizes: [1, 3] }
	],
	only: false,
	wind: false,
	deepSnow: false,
	warmDay: false,
	...over
});
const zone = (over: Partial<ConcernInputs> = {}): AvyZone => ({
	inputs: inputs(over),
	wind: null,
	hours: null
});

/** A 37° face down to the south from 2,400 m, flat below 1,500 m, in the Cascades. */
function face(m: number, z: number): Grid {
	const W = 160;
	const H = 400;
	const data = new Float32Array(W * H);
	const fall = Math.tan((37 * Math.PI) / 180) * m;
	for (let r = 0; r < H; r++)
		for (let c = 0; c < W; c++) data[r * W + c] = Math.max(1500, 2400 - Math.max(0, r - 10) * fall);
	const x0 = 2 * Math.round(worldX(-121.5, z) / 2);
	const y0 = 2 * Math.round(worldY(47, z) / 2);
	return { z, x0, y0, width: W, height: H, data, m };
}
const make = async (g: Grid, zones: AvyZone[], of?: Uint8Array) =>
	(await avyGrid(g, of ?? new Uint8Array(g.width * g.height).fill(1), zones, params))!;
const row = (g: AvyGrid, r: number) => r * g.grid.width + 80;

describe.each([
	['about 13 m, slides on 26 m', 13.03, 12, 2],
	['about 26 m', 26.06, 11, 1]
])('a face at %s', (_name, m, z, k) => {
	it('starts in the listed band, runs out below, and says so at a tap', async () => {
		const g = await make(face(m, z), [zone()]);
		expect(g.k).toBe(k);
		const { data } = g.grid;
		const high = [...Array(400).keys()].find((r) => data[row(g, r)] < 2200)!;
		const low = [...Array(400).keys()].find((r) => data[row(g, r)] < 1700)!;
		const flat = [...Array(400).keys()].find((r) => data[row(g, r)] === 1500)!;
		expect(g.cls[row(g, high)]).toBe(2);
		// Below the band the ground isn't in the problem, but slides run over it.
		expect(g.cls[row(g, low)]).toBe(1);
		expect(g.reach[row(g, low)]).toBeGreaterThan(0);
		expect(g.reach[row(g, flat + 4)]).toBe(1);
		expect(g.reach[row(g, 395)]).toBe(0);

		const at = avySpot(g, 80.5, flat + 4.5)!;
		expect(at.factors).toMatchObject({ cls: -1, band: 'treeline', problem: null });
		expect(at.above).toMatchObject({ problem: 'Storm Slab', size: 3 });
		expect(at.above!.up).toBeGreaterThan(450);
		expect(at.above!.up).toBeLessThanOrEqual(900);
		// The outline is up the hill, to the north, and round the starts only.
		const ys = at.above!.outline.flat(2).map((p) => p[1]);
		const spotY = worldY(Math.min(...ys), z) - g.grid.y0;
		expect(data[row(g, Math.floor(spotY) - k)]).toBeGreaterThan(1960);

		const inZone = avySpot(g, 80.5, high + 0.5)!;
		expect(inZone.factors).toMatchObject({ cls: 2, problem: { name: 'Storm Slab' } });
		expect(avySpot(g, 80.5, 395.5)!.above).toBeNull();
		expect(avySpot(g, -3, 20)).toBeNull();

		expect([high, flat + 4, 395].map((r) => exposureAt(g, 80.5, r + 0.5))).toEqual([2, 1, 0]);
	});

	it('a tap says something is above exactly where a runout is drawn', async () => {
		const g = await make(face(m, z), [zone()]);
		for (let r = 14; r < 200; r += 7) {
			const above = avySpot(g, 80.5, r + 0.5)!.above;
			if (above) expect(g.reach[row(g, r)]).toBeGreaterThan(0);
			else if (g.reach[row(g, r)]) expect(g.cls[row(g, r)]).toBeGreaterThanOrEqual(1);
		}
	});
});

it('each zone keeps its own bulletin; slides cross into the next', async () => {
	const grid = face(26.06, 11);
	const cut = [...Array(400).keys()].find((r) => grid.data[r * 160 + 80] < 2100)!;
	const of = new Uint8Array(160 * 400);
	of.fill(1, 0, cut * 160);
	of.fill(2, cut * 160);
	const low = { alpine: 1, treeline: 1, below: 1 };
	const g = await make(grid, [zone(), zone({ danger: low })], of);
	expect(g.cls[row(g, cut - 2)]).toBe(2);
	expect(g.cls[row(g, cut + 2)]).toBe(0);
	expect(g.reach[row(g, cut + 6)]).toBeGreaterThan(0);
	// Low danger sets nothing off by itself.
	const quiet = await make(grid, [zone({ danger: low })]);
	expect(quiet.reach.some((v) => v > 0)).toBe(false);
	expect(quiet.slides).toEqual([]);
});

it('stops when called off', async () => {
	const g = face(26.06, 11);
	const all = new Uint8Array(g.data.length).fill(1);
	expect(await avyGrid(g, all, [zone()], params, async () => false)).toBeNull();
});
