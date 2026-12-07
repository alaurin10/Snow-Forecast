// The wind's moving lines: the field on screen, and the lines moving along it.
import { describe, expect, it } from 'vitest';
import {
	CELL,
	cellFor,
	envelope,
	FieldBuild,
	fieldAt,
	moved,
	similarity,
	undo,
	linesFor,
	Pace,
	pxPerSec,
	screenField,
	Swarm,
	TAIL,
	type ScreenField
} from './windflow';

/** A flat map: 10 px a degree, north up, the top-left corner at 0°, 0°. */
const unproject = (x: number, y: number): [number, number] => [x / 10, -y / 10];
const project = (lon: number, lat: number): [number, number] => [lon * 10, -lat * 10];

/** A seeded random, so the lines are the same every run. */
function seeded(seed = 1) {
	let s = seed;
	return () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
}

describe('wind flow: the field on screen', () => {
	it('runs the way the wind blows, faster the stronger', () => {
		// From the west at 50 km/h, against a top of 100: east on screen at half speed.
		const f = screenField(100, 50, CELL, unproject, project, () => [50, 0], 100, 5);
		const [vx, vy, k] = fieldAt(f, 33, 17)!;
		expect(vx).toBeCloseTo(pxPerSec(0.5), 4);
		expect(vy).toBeCloseTo(0, 6);
		expect(k).toBeCloseTo(0.5, 6);
		// From the south: up the screen (y falls).
		const n = screenField(100, 50, CELL, unproject, project, () => [0, 200], 100, 5);
		const [nx, ny, nk] = fieldAt(n, 33, 17)!;
		expect(nx).toBeCloseTo(0, 6);
		expect(ny).toBeCloseTo(-pxPerSec(1), 4); // the top and beyond: full speed
		expect(nk).toBe(1);
		expect(pxPerSec(1)).toBeGreaterThan(pxPerSec(0.2));
	});

	it('turns with the map', () => {
		// Turned a quarter: north points right on screen.
		const un = (x: number, y: number): [number, number] => [y / 10, x / 10];
		const pr = (lon: number, lat: number): [number, number] => [lat * 10, lon * 10];
		const f = screenField(60, 60, CELL, un, pr, () => [0, 50], 100, 5);
		const [vx, vy] = fieldAt(f, 25, 25)!;
		expect(vx).toBeGreaterThan(0);
		expect(vy).toBeCloseTo(0, 6);
	});

	it('has none off a round world, where the wind gives out, and stands still in a calm', () => {
		const off = screenField(
			40,
			40,
			CELL,
			(x, y) => (x > 20 ? [0, 0] : unproject(x, y)), // past x 20, the sky
			project,
			() => [50, 0],
			100,
			5
		);
		expect(fieldAt(off, 5, 5)).not.toBeNull();
		expect(fieldAt(off, 35, 5)).toBeNull();
		const none = screenField(40, 40, CELL, unproject, project, () => null, 100, 5);
		expect(fieldAt(none, 5, 5)).toBeNull();
		const calm = screenField(40, 40, CELL, unproject, project, () => [2, 0], 100, 5);
		expect(fieldAt(calm, 5, 5)!.slice(0, 2)).toEqual([0, 0]);
		expect(fieldAt(calm, -1, 5)).toBeNull(); // off the screen
	});
});

describe('wind flow: the lines', () => {
	const east = (): ScreenField =>
		screenField(200, 100, CELL, unproject, project, () => [50, 0], 100, 5);

	it('as many as the screen holds, to a limit', () => {
		expect(linesFor(390, 844)).toBeGreaterThan(400);
		expect(linesFor(390, 844)).toBeLessThan(900);
		expect(linesFor(1440, 900)).toBe(2400);
		expect(linesFor(5000, 3000)).toBe(2400);
		expect(linesFor(0, 500)).toBe(0);
	});

	it('only the first `count` move', () => {
		const s = new Swarm(10, 200, 100, seeded(3));
		for (let p = 0; p < s.n; p++) {
			s.age[p] = 0;
			s.life[p] = 100;
			s.x[p] = 20 + p;
		}
		const x0 = Array.from(s.x);
		s.step(east(), 0.1, 4);
		for (let p = 0; p < 4; p++) expect(s.x[p]).toBeGreaterThan(x0[p]);
		for (let p = 4; p < s.n; p++) expect(s.x[p]).toBe(x0[p]);
	});

	it('fade in, and out at the end of their lives', () => {
		expect(envelope(0, 4)).toBe(0);
		expect(envelope(2, 4)).toBe(1);
		expect(envelope(4, 4)).toBe(0);
		expect(envelope(3.8, 4)).toBeCloseTo(0.25, 6);
	});

	it('move along the field, keeping a tail of where they have been', () => {
		const s = new Swarm(50, 200, 100, seeded());
		for (let p = 0; p < s.n; p++) {
			s.age[p] = 0;
			s.life[p] = 100;
			s.x[p] = 20 + p;
		}
		const x0 = Array.from(s.x);
		const y0 = Array.from(s.y);
		for (let i = 0; i < 20; i++) s.step(east(), 1 / 60);
		const moved = (pxPerSec(0.5) * 20) / 60;
		for (let p = 0; p < s.n; p++) {
			expect(s.x[p]).toBeCloseTo(x0[p] + moved, 3);
			expect(s.y[p]).toBeCloseTo(y0[p], 5);
			expect(s.kept[p]).toBeGreaterThan(3);
			expect(s.k[p]).toBeCloseTo(0.5, 5);
			// The tail runs west of it, oldest first.
			const base = p * TAIL * 2;
			for (let t = 1; t < s.kept[p]; t++)
				expect(s.tail[base + t * 2]).toBeGreaterThan(s.tail[base + (t - 1) * 2]);
			expect(s.tail[base + (s.kept[p] - 1) * 2]).toBeLessThan(s.x[p]);
		}
	});

	it('start again elsewhere off the screen, where there is no wind or at the end of their lives', () => {
		const s = new Swarm(3, 200, 100, seeded(7));
		s.x[0] = 199.9; // about to leave east
		s.age[0] = 0;
		s.life[0] = 100;
		s.age[1] = 9.99;
		s.life[1] = 10; // at its end
		s.kept[1] = 5;
		s.step(east(), 0.5);
		expect(s.x[0]).toBeLessThan(200);
		expect(s.age[0]).toBe(0);
		expect(s.age[1]).toBe(0);
		expect(s.kept[1]).toBe(0);
		const none = screenField(200, 100, CELL, unproject, project, () => null, 100, 5);
		s.age[2] = 1;
		s.life[2] = 10;
		s.step(none, 0.01);
		expect(s.age[2]).toBe(0);
	});
});

describe('wind flow: on a big screen', () => {
	it('spaces the grid out past a size', () => {
		expect(cellFor(390, 844)).toBe(CELL);
		expect(cellFor(1280, 800)).toBe(CELL);
		const big = cellFor(3840, 2000);
		expect(big).toBeGreaterThan(CELL);
		expect(Math.ceil(3840 / big) * Math.ceil(2000 / big)).toBeLessThanOrEqual(12_000);
	});
});

describe('wind flow: the pace', () => {
	/** `ms` apart for `seconds`. */
	const run = (p: Pace, ms: number, seconds: number) => {
		for (let t = 0; t < seconds * 1000; t += ms) p.frame(ms);
	};

	it('keeps every line while frames come on time', () => {
		const p = new Pace(2000);
		run(p, 16.7, 10);
		expect(p.active).toBe(2000);
	});

	it('draws fewer while frames come slowly, soon, down to a floor', () => {
		const p = new Pace(2000);
		run(p, 40, 0.5);
		expect(p.active).toBe(1400);
		// Even at 10 frames a second it's at the floor within a few seconds.
		run(p, 100, 4);
		expect(p.active).toBe(Pace.FLOOR);
		// A screen with fewer lines than the floor keeps them all.
		const few = new Pace(100);
		run(few, 40, 3);
		expect(few.active).toBe(100);
	});

	it('comes back up when they are quick again, but not to a number that was too many', () => {
		const p = new Pace(2000);
		run(p, 40, 1.1);
		expect(p.active).toBe(980);
		run(p, 10, 30);
		// Just under the 1400 that was too slow.
		expect(p.active).toBe(1330);
	});

	it('ignores a stall (a hidden tab, the first frame after a pause)', () => {
		const p = new Pace(2000);
		for (let i = 0; i < 20; i++) p.frame(5000);
		expect(p.active).toBe(2000);
	});
});

describe('wind flow: between two frames', () => {
	const west = () => [50, 0] as [number, number];
	const south = () => [0, 50] as [number, number];

	it("blends the two frames by the slider's place", () => {
		const f = screenField(100, 50, CELL, unproject, project, west, 100, 5, south);
		const [ax, ay] = fieldAt(f, 33, 17, 0)!;
		expect(ax).toBeCloseTo(pxPerSec(0.5), 4);
		expect(ay).toBeCloseTo(0, 6);
		const [bx, by] = fieldAt(f, 33, 17, 1)!;
		expect(bx).toBeCloseTo(0, 6);
		expect(by).toBeCloseTo(-pxPerSec(0.5), 4);
		// Halfway: half of each, so the lines turn smoothly as the slider moves.
		const [hx, hy] = fieldAt(f, 33, 17, 0.5)!;
		expect(hx).toBeCloseTo(pxPerSec(0.5) / 2, 4);
		expect(hy).toBeCloseTo(-pxPerSec(0.5) / 2, 4);
	});

	it('uses whichever frame has wind where only one does', () => {
		const f = screenField(100, 50, CELL, unproject, project, () => null, 100, 5, south);
		expect(fieldAt(f, 33, 17, 0)).toBeNull();
		const [, y] = fieldAt(f, 33, 17, 0.2)!;
		expect(y).toBeCloseTo(-pxPerSec(0.5), 4);
	});

	it('is worked out a few rows at a time, the same in the end', () => {
		let now = 0;
		// Each row takes 1 ms on this clock.
		const slow = (x: number, y: number) => {
			if (x === 0) now += 1;
			return unproject(x, y);
		};
		const b = new FieldBuild(100, 50, CELL, slow, project, [west, south], 100, 5);
		expect(b.step(2.5, () => now)).toBe(false);
		expect(b.done).toBe(false);
		while (!b.step(2.5, () => now));
		const whole = screenField(100, 50, CELL, unproject, project, west, 100, 5, south);
		expect(Array.from(b.field.vx)).toEqual(Array.from(whole.vx));
		expect(Array.from(b.field.next!.vy)).toEqual(Array.from(whole.next!.vy));
	});
});

describe('wind flow: going along with the map', () => {
	it('finds how the map moved from where two points went', () => {
		// Panned 30 px right and 10 down.
		const pan = similarity([0, 0], [10, 0], [30, 10], [40, 10])!;
		expect(moved(pan, 5, 5)).toEqual([35, 15]);
		// Zoomed in 2× about (50, 50), and turned a quarter.
		const zoom = similarity([50, 50], [60, 50], [50, 50], [50, 70])!;
		const [x, y] = moved(zoom, 60, 50);
		expect(x).toBeCloseTo(50, 9);
		expect(y).toBeCloseTo(70, 9);
		const [ux, uy] = moved(undo(zoom), 50, 70);
		expect(ux).toBeCloseTo(60, 9);
		expect(uy).toBeCloseTo(50, 9);
		expect(similarity([1, 1], [1, 1], [0, 0], [3, 3])).toBeNull();
	});

	it('carries the lines and their tails with it', () => {
		const s = new Swarm(5, 200, 100, seeded(2));
		for (let p = 0; p < s.n; p++) {
			s.age[p] = 0;
			s.life[p] = 100;
		}
		const east = screenField(200, 100, CELL, unproject, project, () => [50, 0], 100, 5);
		for (let i = 0; i < 10; i++) s.step(east, 1 / 60);
		const x0 = Array.from(s.x);
		const t0 = Array.from(s.tail);
		s.carry(similarity([0, 0], [10, 0], [-20, 5], [-10, 5])!);
		for (let p = 0; p < s.n; p++) expect(s.x[p]).toBeCloseTo(x0[p] - 20, 4);
		for (let i = 0; i < t0.length; i += 2) {
			expect(s.tail[i]).toBeCloseTo(t0[i] - 20, 4);
			expect(s.tail[i + 1]).toBeCloseTo(t0[i + 1] + 5, 4);
		}
	});

	it('moves along a field given as a function too', () => {
		const s = new Swarm(1, 200, 100, seeded(4));
		s.x[0] = 50;
		s.y[0] = 50;
		s.age[0] = 0;
		s.life[0] = 100;
		s.step(() => [60, 0, 0.5], 0.5);
		expect(s.x[0]).toBeCloseTo(80, 6);
	});
});
