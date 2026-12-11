import { render } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import SeasonChart from './SeasonChart.svelte';

describe('the snowpack against its median', () => {
	it('shows now, the median and the share of it, with both lines', () => {
		const median = Array.from({ length: 304 }, (_, i) => (i < 30 ? 0 : 2 * (i - 30)));
		const swe = Array.from({ length: 71 }, (_, i) => (i < 30 ? null : 3 * (i - 30)));
		const { container } = render(SeasonChart, {
			season: { start: '2026-10-01', swe_mm: swe, median_mm: median },
			name: 'Morse Lake',
			units: 'metric'
		});
		const figs = [...container.querySelectorAll('.fig strong')].map((f) => f.textContent);
		// 10 Dec: 120 mm against a median of 80.
		expect(figs).toEqual(['120 mm', '80 mm', '150%']);
		expect(container.textContent).toContain('Morse Lake');
	});
});
