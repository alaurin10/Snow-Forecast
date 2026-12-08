// The keys at the map's top right: the Long range layer's legend box, which folds away to
// its title and remembers it.
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import Legend from './Legend.svelte';

afterEach(() => {
	cleanup();
	localStorage.clear();
});

describe('the long range legend box', () => {
	it('shows only with the layer, every colour in words', () => {
		const { unmount } = render(Legend, { overlay: 'none', units: 'metric', zoom: 6 });
		expect(screen.queryByRole('note', { name: 'Long range key' })).toBeNull();
		unmount();
		render(Legend, { overlay: 'none', units: 'metric', zoom: 6, long: 'pattern' });
		const box = screen.getByRole('note', { name: 'Long range key' });
		expect(box.textContent).toContain('Storm pattern vs usual');
		expect(box.textContent).toContain('Cold and wet: snowy');
		// Nine colours under three headings by temperature.
		expect(screen.getAllByRole('listitem')).toHaveLength(12);
		expect(box.querySelectorAll('.group')).toHaveLength(3);
		expect(box.textContent).toContain('Milder than usual');
		// Just the colours: no sentences below them.
		expect(box.textContent).not.toContain('Tap the map');
		expect(box.querySelector('.hint')).toBeNull();
	});

	it('folds to its title and remembers it', async () => {
		render(Legend, { overlay: 'none', units: 'metric', zoom: 6, long: 'snow' });
		const head = screen.getByRole('button', { name: /Snowfall vs usual/ });
		expect(head.getAttribute('aria-expanded')).toBe('true');
		await fireEvent.click(head);
		expect(head.getAttribute('aria-expanded')).toBe('false');
		expect(screen.queryAllByRole('listitem')).toHaveLength(0);
		expect(localStorage.getItem('sw.longKeyFolded')).toBe('1');
	});

	it('stacks with the terrain key', () => {
		render(Legend, { overlay: 'slope', units: 'metric', zoom: 10, long: 'pressure' });
		expect(screen.getByRole('note', { name: 'Long range key' })).toBeTruthy();
		expect(screen.getByRole('note', { name: 'Terrain key' })).toBeTruthy();
	});
});
