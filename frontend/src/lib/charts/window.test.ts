// The window of days a chart shows (the strip's hours), pinched, snapped to midnights, and
// a stretch of it totalled.
import { describe, expect, it } from 'vitest';
import whistler from '../fixtures/whistler.json';
import type { Snapshot } from '../types.gen';
import { buildSteps, clampWindow, nearest, pinchWindow, stretch, windowStarts } from './forecast';

const lim: [number, number] = [14, 384];
const mids = Array.from({ length: 16 }, (_, i) => i * 24);

describe('the window', () => {
	it('starts at its first bar, a midnight or its last place', () => {
		const s = windowStarts(lim, mids, 120);
		expect(s[0]).toBe(14);
		expect(s.at(-1)).toBe(264);
		expect(s.slice(1, -1).every((h) => h % 24 === 0)).toBe(true);
	});
	it('settles on the nearest, within what the data fills', () => {
		expect(nearest(50, windowStarts(lim, mids, 72))).toBe(48);
		expect(clampWindow(-30, 72, lim)).toBe(14);
		expect(clampWindow(999, 72, lim)).toBe(312);
	});
});

describe('a pinch', () => {
	it('keeps the hour under the fingers', () => {
		const from = { a: 24, s: 120 };
		for (const f of [0, 0.3, 0.5, 1]) {
			const w = pinchWindow(from, 2, f, f, 360);
			expect(w.s).toBe(60);
			expect(w.a + f * w.s).toBeCloseTo(from.a + f * from.s);
		}
	});
	it('slides the days as the fingers move together', () => {
		// The same spread, moved a tenth of the plot to the right: earlier days.
		expect(pinchWindow({ a: 48, s: 100 }, 1, 0.5, 0.6, 360).a).toBeCloseTo(38);
	});
	it('stays between a day and the longest range', () => {
		expect(pinchWindow({ a: 0, s: 72 }, 50, 0.5, 0.5, 360).s).toBe(24);
		expect(pinchWindow({ a: 0, s: 72 }, 0.01, 0.5, 0.5, 360).s).toBe(360);
		expect(pinchWindow({ a: 0, s: 72 }, 0, 0.5, 0.5, 360).s).toBe(360);
	});
});

describe('a stretch', () => {
	const steps = buildSteps((whistler as unknown as Snapshot).bands[1].hourly, 5);
	it('totals its steps, dragged either way', () => {
		const a = stretch(steps, 2, 5)!;
		expect(a.snow).toBeCloseTo(steps[5].cum - steps[1].cum);
		expect(a.hours).toBe(24);
		expect(stretch(steps, 5, 2)).toEqual(a);
	});
	it('is one step where it began, and keeps within the plot', () => {
		expect(stretch(steps, 3, 3)!.hours).toBe(6);
		expect(stretch(steps, -4, 999)!.hours).toBe(steps.length * 6);
		expect(stretch([], 0, 0)).toBeNull();
	});
});
