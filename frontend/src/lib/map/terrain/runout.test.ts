// Runouts: they stop where the angle says, follow the ground, and what's above a spot is
// what runs onto it.
import { describe, expect, it } from 'vitest';
import { above, DC, DR, dropSmall, runout, type Flow, type Ground } from './runout';

const M = 12;
function ground(W: number, H: number, f: (r: number, c: number) => number): Ground {
	const data = new Float32Array(W * H);
	for (let r = 0; r < H; r++) for (let c = 0; c < W; c++) data[r * W + c] = f(r, c);
	return { data, width: W, height: H, m: M };
}
const tan = (d: number) => Math.tan((d * Math.PI) / 180);
/** A 35° slope down to the south for `n` rows, then flat. */
const ramp = (n: number, W = 81, H = 200) =>
	ground(W, H, (r) => 1000 + Math.max(0, n - r) * M * tan(35));
const cells = (g: Ground, list: [number, number][]) => {
	const s = new Uint8Array(g.width * g.height);
	for (const [r, c] of list) s[r * g.width + c] = 1;
	return s;
};
const lowest = (g: Ground, f: Flow) => {
	let r = -1;
	f.energy.forEach((e, i) => e >= 0 && (r = Math.max(r, Math.floor(i / g.width))));
	return r;
};

describe('how far a slide runs', () => {
	it.each([25, 28, 32])('stops where the line to the start is %i°', async (angle) => {
		const g = ramp(50);
		const f = (await runout(g, cells(g, [[10, 40]]), angle, 1000))!;
		const r = lowest(g, f);
		// 40 rows of fall at 35°, then flat until height ÷ distance is tan(angle).
		const want = 10 + (40 * tan(35)) / tan(angle);
		expect(Math.abs(r - want)).toBeLessThanOrEqual(1.5);
	});

	it('does not start to move on ground flatter than its angle', async () => {
		const g = ground(41, 60, (r) => 2000 - r * M * tan(28));
		const start = cells(g, [[10, 20]]);
		const f = (await runout(g, start, 32, 1000))!;
		expect([...f.energy].filter((e) => e >= 0)).toHaveLength(1);
	});

	it('a larger size reaches where a smaller one does, and further', async () => {
		const g = ground(
			121,
			160,
			(r, c) =>
				1000 + Math.max(0, 70 - r) * M * tan(36) + 40 * Math.sin(c / 9) + 25 * Math.sin((r + c) / 7)
		);
		const s = cells(g, [
			[8, 40],
			[8, 41],
			[20, 90]
		]);
		const small = (await runout(g, s, 32, 270))!;
		const big = (await runout(g, s, 24, 270))!;
		// All but a stray cell at the edges, where the flow has thinned out differently.
		const both = [...small.energy.keys()].filter((i) => small.energy[i] >= 0);
		const missed = both.filter((i) => big.energy[i] < 0).length;
		expect(missed / both.length).toBeLessThan(0.02);
		expect(lowest(g, big)).toBeGreaterThan(lowest(g, small));
	});

	it('speed is capped', async () => {
		const g = ramp(120, 81, 400);
		const s = cells(g, [[5, 40]]);
		const free = (await runout(g, s, 24, 5000))!;
		const capped = (await runout(g, s, 24, 60))!;
		expect(Math.max(...capped.energy)).toBeLessThanOrEqual(60);
		expect(lowest(g, capped)).toBeLessThan(lowest(g, free));
	});
});

describe('which way it goes', () => {
	it('a ridge higher than its speed keeps it out; a low bank does not', async () => {
		const wall = (h: number) =>
			ground(
				81,
				140,
				(r) =>
					1000 +
					Math.max(0, 50 - r) * M * tan(35) +
					(r > 54 && r < 66 ? h * Math.sin(((r - 54) / 12) * Math.PI) : 0)
			);
		const s = (g: Ground) => cells(g, [[10, 40]]);
		const high = wall(400);
		const low = wall(5);
		expect(lowest(high, (await runout(high, s(high), 25, 1000))!)).toBeLessThan(60);
		expect(lowest(low, (await runout(low, s(low), 25, 1000))!)).toBeGreaterThan(66);
	});

	it('keeps to a gully, and spreads on an open slope', async () => {
		const width = (g: Ground, f: Flow, r: number) => {
			let n = 0;
			for (let c = 0; c < g.width; c++) if (f.energy[r * g.width + c] >= 0) n++;
			return n;
		};
		const open = ramp(70);
		const gully = ground(
			81,
			200,
			(r, c) => 1000 + Math.max(0, 70 - r) * M * tan(35) + Math.abs(c - 40) * M * tan(35)
		);
		const o = width(open, (await runout(open, cells(open, [[5, 40]]), 27, 270))!, 60);
		const n = width(gully, (await runout(gully, cells(gully, [[5, 40]]), 27, 270))!, 60);
		expect(n).toBeLessThan(o);
		// Open slopes: a tongue, not a fan half the hill wide.
		expect(o).toBeLessThan(40);
		expect(o).toBeGreaterThan(4);
	});

	it('is called off between pauses', async () => {
		const g = ground(500, 500, (r) => 9000 - r * 9);
		const s = new Uint8Array(500 * 500).fill(1);
		expect(await runout(g, s, 25, 270, async () => false)).toBeNull();
	});
});

describe("what's above", () => {
	/** Whether a slide from one start gets to a cell along the ways the flow took. */
	function gets(g: Ground, f: Flow, from: number, to: number): boolean {
		const W = g.width;
		const best = new Map([[from, 0]]);
		const todo = [from];
		while (todo.length) {
			const i = todo.pop()!;
			const e = best.get(i)!;
			for (let k = 0; k < 8; k++) {
				if (!(f.edges[i] & (1 << k))) continue;
				const j = i + DR[k] * W + DC[k];
				const e2 = Math.min(
					f.maxHead,
					e + g.data[i] - g.data[j] - Math.hypot(DR[k], DC[k]) * g.m * f.tan
				);
				if (e2 < -0.0005 || e2 <= (best.get(j) ?? -1)) continue;
				best.set(j, Math.max(0, e2));
				todo.push(j);
			}
		}
		return best.has(to);
	}

	it('finds the starts that run onto a spot, and only those', async () => {
		const g = ground(
			61,
			70,
			(r, c) =>
				1500 + Math.max(0, 38 - r) * M * tan(36) + 30 * Math.sin(c / 5) + 18 * Math.sin((r - c) / 6)
		);
		const list: [number, number][] = [];
		for (let r = 3; r < 26; r += 3) for (let c = 6; c < 56; c += 5) list.push([r, c]);
		const s = cells(g, list);
		const f = (await runout(g, s, 28, 60))!;
		let some = 0;
		for (const [r, c] of [
			[45, 30],
			[40, 12],
			[30, 45],
			[48, 50],
			[66, 30]
		]) {
			const spot = r * g.width + c;
			const want = list
				.map(([a, b]) => a * g.width + b)
				.filter((i) => i !== spot && gets(g, f, i, spot));
			expect(above(g, s, f, spot).sort((a, b) => a - b)).toEqual(want.sort((a, b) => a - b));
			some += want.length;
			// Something above exactly where the runout is drawn.
			expect(want.length > 0).toBe(f.energy[spot] >= 0 && !s[spot] ? true : want.length > 0);
		}
		expect(some).toBeGreaterThan(5);
	});
});

it('leaves out small patches', () => {
	const W = 10;
	const s = new Uint8Array(100);
	for (const i of [11, 12, 22, 57]) s[i] = 1; // three joined (one at a corner), one alone
	expect([...dropSmall(s, W, 10, 3)].reduce((a, b) => a + b)).toBe(3);
	expect(dropSmall(s, W, 10, 3)[57]).toBe(0);
	expect(dropSmall(s, W, 10, 1)).toBe(s);
});
