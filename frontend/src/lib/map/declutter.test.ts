import { describe, expect, it } from 'vitest';
import { declutter } from './declutter';

describe('the pins zoomed out', () => {
	it('keeps pins apart as they are', () => {
		expect(
			declutter(
				[
					{ x: 0, y: 0, rank: 1 },
					{ x: 100, y: 0, rank: 2 }
				],
				36
			)
		).toEqual([1, 1]);
	});

	it('shows the snowiest of a pile, counting the rest', () => {
		expect(
			declutter(
				[
					{ x: 0, y: 0, rank: 3 },
					{ x: 10, y: 5, rank: 9 },
					{ x: 20, y: 0, rank: 1 },
					{ x: 300, y: 0, rank: 0 }
				],
				36
			)
		).toEqual([0, 3, 0, 1]);
	});

	it('joins a pin to the nearest shown one, ties to the first given', () => {
		const c = declutter(
			[
				{ x: 0, y: 0, rank: 5 },
				{ x: 60, y: 0, rank: 5 },
				{ x: 45, y: 0, rank: 1 }
			],
			36
		);
		expect(c).toEqual([1, 2, 0]);
		expect(
			declutter(
				[
					{ x: 0, y: 0, rank: 0 },
					{ x: 0, y: 0, rank: 0 }
				],
				36
			)
		).toEqual([2, 0]);
	});
});
