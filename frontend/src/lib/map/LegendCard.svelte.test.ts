// The weather layer's full key on the map.
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import LegendCard from './LegendCard.svelte';
import { weatherLegend } from './legend';

afterEach(cleanup);

const ctx = { units: 'imperial', wind: 'gust', longRange: 'pattern' } as const;

describe('LegendCard', () => {
	it('shows every step with its value, and folds to its title', async () => {
		const ontoggle = vi.fn();
		const legend = weatherLegend('totals', ctx)!;
		const { rerender } = render(LegendCard, { legend, open: true, ontoggle });
		const card = screen.getByRole('region', { name: 'Legend, Snow total' });
		expect(card.textContent).toContain('48');
		expect(screen.getAllByRole('listitem')).toHaveLength(9);
		const head = screen.getByRole('button', { expanded: true });
		await fireEvent.click(head);
		expect(ontoggle).toHaveBeenCalledOnce();
		await rerender({ legend, open: false, ontoggle });
		expect(screen.queryAllByRole('listitem')).toHaveLength(0);
		expect(screen.getByRole('button', { expanded: false }).textContent).toContain('Snow total');
	});

	it('draws the storm pattern as a grid with its axes', () => {
		render(LegendCard, {
			legend: weatherLegend('longrange', ctx)!,
			open: true,
			ontoggle: () => {}
		});
		const grid = screen.getByRole('list', { name: 'Storm pattern' });
		expect(grid.textContent).toContain('Colder');
		expect(grid.textContent).toContain('Drier');
		expect(screen.getByRole('listitem', { name: 'Cold and wet: snowy' })).toBeTruthy();
		expect(screen.getAllByRole('listitem')).toHaveLength(9);
	});

	it('draws a compact card for phones, every step still there', () => {
		const { container } = render(LegendCard, {
			legend: weatherLegend('longrange', ctx)!,
			open: true,
			ontoggle: () => {},
			compact: true
		});
		expect(container.querySelector('.lcard.compact')).toBeTruthy();
		expect(screen.getAllByRole('listitem')).toHaveLength(9);
	});
});
