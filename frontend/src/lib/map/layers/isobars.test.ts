// The isobars' divider between high and low pressure: which lines are which, and their colours.
import { describe, expect, it } from 'vitest';
import { createExpression, featureFilter } from '@maplibre/maplibre-gl-style-spec';
import { DIVIDER_HPA, dividerStyle, HIGH_INK, isobarLook, LOW_INK } from './isobars';

const line = (p: number) => ({ type: 2 as const, properties: { p } });
const point = { type: 1 as const, properties: { k: 'H', p: 1012 } };

describe('isobars: the divider', () => {
	it('is the line nearest the standard pressure, every 4 hPa', () => {
		expect(DIVIDER_HPA % 4).toBe(0);
		expect(Math.abs(DIVIDER_HPA - 1013.25)).toBeLessThan(2);
	});

	it('draws the divider alone, bold, and every other line as before', () => {
		const s = dividerStyle(1012);
		const test = (f: unknown) => featureFilter(f as never, 'layers.isobars.filter');
		const is = (f: unknown, feature: ReturnType<typeof line> | typeof point) =>
			test(f).filter({ zoom: 5 }, feature as never);
		expect(is(s.divider, line(1012))).toBe(true);
		expect(is(s.divider, line(1016))).toBe(false);
		expect(is(s.divider, point)).toBe(false); // a high's label isn't a line
		expect(is(s.line, line(1012))).toBe(false);
		expect(is(s.line, line(1008))).toBe(true);
		expect(is(s.label, line(1012))).toBe(false); // the divider has its own, bolder
		expect(is(s.label, line(1020))).toBe(true);
		expect(is(s.dash, line(1008))).toBe(false); // only below the usual is dashed
	});

	it("on the long range's lines against the usual, the usual itself, dashed below it", () => {
		const s = dividerStyle(0);
		const is = (f: unknown, p: number) =>
			featureFilter(f as never, 'layers.isobars.filter').filter({ zoom: 5 }, line(p) as never);
		expect(is(s.divider, 0)).toBe(true);
		expect(is(s.line, 0)).toBe(false);
		expect(is(s.line, 2)).toBe(true);
		expect(is(s.dash, -2)).toBe(true);
		expect(is(s.dash, 0)).toBe(false);
	});

	it('colours the highs red and the lows blue', () => {
		const e = createExpression(dividerStyle(1012).color, 'layers.isobars-line.paint.line-color');
		if (e.result !== 'success') throw new Error('bad expression');
		const colour = (p: number) =>
			(e.value.evaluate({ zoom: 5 }, line(p) as never) as { toString(): string }).toString();
		expect(colour(1016)).toBe(colour(1040));
		expect(colour(1008)).toBe(colour(980));
		expect(colour(1016)).not.toBe(colour(1008));
		expect(colour(1016)).toBe(HIGH_INK);
		expect(colour(1008)).toBe(LOW_INK);
	});

	it('steps back over the wind: every 8 hPa, faint, unlabelled, no edges or coasts', () => {
		const full = isobarLook(1012, false);
		const light = isobarLook(1012, true);
		for (const id of ['isobars-case', 'isobars-label', 'isobars-divider-case', 'coast-line']) {
			expect(full[id].show).toBe(true);
			expect(light[id].show).toBe(false);
		}
		const lines = featureFilter(light['isobars-line'].filter as never, 'layers.isobars.filter');
		const is = (p: number) => lines.filter({ zoom: 5 }, line(p) as never);
		expect(is(1020)).toBe(true);
		expect(is(1004)).toBe(true);
		expect(is(1016)).toBe(false); // 4 from the divider: left out
		expect(is(1012)).toBe(false); // the divider draws itself
		expect(light['isobars-line'].paint!['line-opacity']).toBeLessThan(0.5);
		expect(light['isobars-divider'].show).toBe(true);
		expect(light['isobars-centre'].show).toBe(true);
		// The full look keeps every line.
		const all = featureFilter(full['isobars-line'].filter as never, 'layers.isobars.filter');
		expect(all.filter({ zoom: 5 }, line(1016) as never)).toBe(true);
	});
});
