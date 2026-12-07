// The map's budget of device pixels.
import { describe, expect, it } from 'vitest';
import { budgetRatio, MAP_PIXELS } from './pixels';

describe('pixel budget', () => {
	it("leaves a phone and an ordinary screen at the screen's own ratio", () => {
		expect(budgetRatio(390, 844, 3, MAP_PIXELS)).toBe(2);
		expect(budgetRatio(1920, 1080, 1, MAP_PIXELS)).toBe(1);
		expect(budgetRatio(1512, 982, 2, MAP_PIXELS)).toBe(2);
	});

	it('holds a big high-density window to the budget', () => {
		const r = budgetRatio(2560, 1400, 1.5, MAP_PIXELS);
		expect(r).toBeLessThan(1.5);
		expect(2560 * 1400 * r * r).toBeCloseTo(MAP_PIXELS, -3);
	});

	it('never goes below one device pixel per CSS pixel (or the screen, if less)', () => {
		expect(budgetRatio(3840, 2160, 1, MAP_PIXELS)).toBe(1);
		expect(budgetRatio(3840, 2160, 2, MAP_PIXELS)).toBe(1);
		expect(budgetRatio(3840, 2160, 0.8, MAP_PIXELS)).toBe(0.8);
	});

	it("keeps the screen's own before the map has a size", () => {
		expect(budgetRatio(0, 0, 1.5, MAP_PIXELS)).toBe(1.5);
	});
});
