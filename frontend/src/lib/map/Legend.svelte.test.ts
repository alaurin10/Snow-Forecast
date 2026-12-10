// The key at the map's top right: the terrain overlay's only (every weather layer's key,
// Long range included, is in the bottom panel).
import { cleanup, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import Legend from './Legend.svelte';

afterEach(cleanup);

describe('the terrain key', () => {
	it('shows only with a terrain overlay', () => {
		const { unmount } = render(Legend, { overlay: 'none', units: 'metric', zoom: 6 });
		expect(screen.queryByRole('note')).toBeNull();
		unmount();
		render(Legend, { overlay: 'slope', units: 'metric', zoom: 10 });
		expect(screen.getByRole('note', { name: 'Terrain key' }).textContent).toContain('Slope');
	});

	it('has no long range box', () => {
		render(Legend, { overlay: 'aspect', units: 'metric', zoom: 10 });
		expect(screen.getAllByRole('note')).toHaveLength(1);
		expect(screen.queryByRole('note', { name: 'Long range key' })).toBeNull();
	});
});
