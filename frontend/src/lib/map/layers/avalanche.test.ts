// The Extreme zones' stripes: black and red in equal parts, meeting where the tile repeats.
import { describe, expect, it } from 'vitest';
import { extremeStripes } from './avalanche';

describe('extremeStripes', () => {
	const { width: w, height: h, data } = extremeStripes();
	const red = (x: number, y: number) => data[(((y + h) % h) * w + ((x + w) % w)) * 4];

	it('is as much red as black, and opaque', () => {
		let reds = 0;
		for (let i = 0; i < w * h; i++) {
			expect(data[i * 4 + 3]).toBe(255);
			if (data[i * 4] > 136) reds++;
		}
		expect(reds / (w * h)).toBeGreaterThan(0.4);
		expect(reds / (w * h)).toBeLessThan(0.6);
	});

	it('repeats without a seam', () => {
		// Along a stripe the colour never changes, over the tile's edges too.
		for (let x = 0; x < w; x++)
			for (let y = 0; y < h; y++) expect(red(x + 1, y - 1)).toBe(red(x, y));
	});
});
