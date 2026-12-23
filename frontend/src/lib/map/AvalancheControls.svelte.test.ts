// The Avalanche layer's controls: ratings as published, the day, the problems and their
// sizes, the runouts' switch, and a word or two when there's nothing to show.
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import type { AvalancheView, ZoneFeature } from '../types.gen';
import AvalancheControls from './AvalancheControls.svelte';

const TODAY = { date: '2026-12-10', alpine: 3, treeline: 2, below: 1 };
const TOMORROW = { date: '2026-12-11', alpine: 4, treeline: 3, below: 2 };

function zone(
	view: Partial<AvalancheView> = {},
	problems = true,
	days = [TODAY, TOMORROW]
): ZoneFeature {
	return {
		id: 'nac:3023',
		geometry: { type: 'MultiPolygon', coordinates: [] },
		properties: {
			id: 'nac:3023',
			tz: 'America/Los_Angeles',
			today: '2026-12-10',
			view: {
				location_id: 'nac:3023',
				status: 'current',
				today_max: 3,
				doc: {
					provider: 'nac',
					center: 'Northwest Avalanche Center',
					center_id: 'NWAC',
					zone: 'West Slopes South',
					link: null,
					issued_at: null,
					expires_at: null,
					days,
					problems: problems
						? [
								{
									name: 'Wind Slab',
									size: '1.0–2.5',
									aspects: ['N', 'NE'],
									elevations: ['alpine']
								},
								{ name: 'Wet Loose', aspects: ['S'], elevations: ['below'] }
							]
						: []
				},
				...view
			}
		}
	};
}
const base = {
	zonesState: 'ready' as const,
	tooFar: false,
	state: 'idle' as const,
	estimate: true,
	day: 'today' as const,
	pick: null,
	runouts: true
};
const button = (name: string | RegExp) => screen.getByRole('button', { name });
const runs = () => screen.getByRole('switch', { name: 'Runouts' });
/** The sizes behind the key's two runout shades, the lighter (furthest) first. */
const reaches = () =>
	[...runs().querySelectorAll('.steps i')].map((r) => r.getAttribute('title')?.split(', ')[1]);
const pressed = (name: string | RegExp) => button(name).getAttribute('aria-pressed');

afterEach(cleanup);

describe('avalanche controls', () => {
	it("shows the day's ratings, and the problems with their sizes", async () => {
		render(AvalancheControls, { ...base, zone: zone() });
		expect(screen.getByTitle('NWAC · West Slopes South')).toBeTruthy();
		expect(screen.getByTitle('Alpine: 3 Considerable')).toBeTruthy();
		expect(button('Wind Slab').title).toContain('size 1–2.5');
		expect(pressed('All')).toBe('true');
		// Nothing given for its size: the usual 1 to 2; so 2.5 is the largest shown.
		expect(reaches()).toEqual(['2.5', '1']);
		await fireEvent.click(button(/^Wet Loose/));
		expect(pressed(/^Wet Loose/)).toBe('true');
		expect(reaches()).toEqual(['2', '1']);
		await fireEvent.click(button('Tomorrow'));
		expect(screen.getByTitle('Alpine: 4 High')).toBeTruthy();
		await fireEvent.click(runs());
		expect(runs().getAttribute('aria-checked')).toBe('false');
	});

	it('gives a lone problem in full, with nothing to choose', () => {
		const one = zone();
		one.properties.view.doc!.problems = [
			{ name: 'Wind Slab', size: '1.0–2.0', likelihood: 'likely' }
		];
		render(AvalancheControls, { ...base, zone: one });
		expect(screen.getByText('Wind Slab')).toBeTruthy();
		expect(screen.getByText('likely · size 1–2')).toBeTruthy();
		expect(screen.queryByRole('group', { name: 'Problem' })).toBeNull();
	});

	it("doesn't offer a tomorrow that isn't rated", () => {
		render(AvalancheControls, { ...base, zone: zone({}, true, [TODAY]) });
		expect(button('Tomorrow').hasAttribute('disabled')).toBe(true);
	});

	it.each([
		['No zone', null, 'ready'],
		['Expired', zone({ status: 'expired' }), 'ready'],
		['No rating', zone({}, true, []), 'ready'],
		['Not available', null, 'failed'],
		['Loading', null, 'loading']
	] as const)('says "%s" and keeps its rows', (word, z, zonesState) => {
		const { container } = render(AvalancheControls, { ...base, zonesState, zone: z });
		expect(screen.getByText(word)).toBeTruthy();
		expect(container.querySelectorAll('.row')).toHaveLength(4);
		expect(screen.queryByRole('group', { name: 'Problem' })).toBeNull();
	});

	it("without the app's own estimate, only what the bulletin describes", () => {
		render(AvalancheControls, { ...base, estimate: false, zone: zone() });
		expect(screen.queryByText('beta')).toBeNull();
		expect(screen.queryByRole('switch')).toBeNull();
		expect(screen.getByText('Matches')).toBeTruthy();
		cleanup();
		render(AvalancheControls, { ...base, estimate: false, zone: zone({}, false) });
		expect(screen.getByText('No problems')).toBeTruthy();
	});
});
