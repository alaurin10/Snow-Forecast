// The long range's full key, popped up from the panel's key.
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import LegendCard from './LegendCard.svelte';
import { longRangeLegend } from './legend';

afterEach(cleanup);

describe('LegendCard', () => {
	it('names every colour, and its head closes it', async () => {
		const onclose = vi.fn();
		const legend = longRangeLegend('snow', 'imperial');
		render(LegendCard, { legend, onclose });
		screen.getByRole('region', { name: `Legend, ${legend.title}` });
		expect(screen.getAllByRole('listitem').length).toBeGreaterThanOrEqual(legend.rows.length);
		await fireEvent.click(screen.getByRole('button', { name: 'Close the key' }));
		expect(onclose).toHaveBeenCalledOnce();
	});

	it('draws the storm pattern as a grid with its axes', () => {
		render(LegendCard, { legend: longRangeLegend('pattern', 'imperial'), onclose: () => {} });
		const grid = screen.getByRole('list', { name: 'Storm pattern' });
		expect(grid.textContent).toContain('Colder');
		expect(grid.textContent).toContain('Drier');
		expect(screen.getByRole('listitem', { name: 'Cold and wet: snowy' })).toBeTruthy();
		expect(screen.getAllByRole('listitem')).toHaveLength(9);
	});

	it('draws a compact card for phones, every cell still there', () => {
		const { container } = render(LegendCard, {
			legend: longRangeLegend('pattern', 'imperial'),
			onclose: () => {},
			compact: true
		});
		expect(container.querySelector('.lcard.compact')).toBeTruthy();
		expect(screen.getAllByRole('listitem')).toHaveLength(9);
	});
});
