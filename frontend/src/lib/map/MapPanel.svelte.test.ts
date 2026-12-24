import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import MapPanel from './MapPanel.svelte';
import Inspector from './Inspector.svelte';
import FeatureCard from './FeatureCard.svelte';
import type { PointOut } from '../types.gen';

afterEach(cleanup);

const body = createRawSnippet(() => ({ render: () => '<p>Body</p>' }));

describe('MapPanel', () => {
	it('names what it shows, switches chips in place and closes', async () => {
		const onchip = vi.fn();
		const onclose = vi.fn();
		const { getByRole, getAllByRole } = render(MapPanel, {
			kind: 'Glacier',
			title: 'Snow Glacier',
			chips: ['Glacier', 'Zone', 'This spot'],
			active: 0,
			onchip,
			onclose,
			children: body
		});
		const panel = getByRole('dialog', { name: 'Snow Glacier' });
		expect(panel.textContent).toContain('Body');
		const chips = getAllByRole('button', { pressed: false });
		expect(chips.map((c) => c.textContent)).toEqual(['Zone', 'This spot']);
		expect(getByRole('button', { name: 'Glacier', pressed: true })).toBeTruthy();
		await fireEvent.click(getByRole('button', { name: 'This spot' }));
		expect(onchip).toHaveBeenCalledWith(2);
		await fireEvent.click(getByRole('button', { name: 'Close' }));
		expect(onclose).toHaveBeenCalled();
	});

	it('has no chip row for a single target', () => {
		const { queryByRole } = render(MapPanel, {
			kind: 'Snow station',
			title: 'Olallie Meadows',
			chips: ['Station'],
			onclose: vi.fn(),
			children: body
		});
		expect(queryByRole('group', { name: 'Here' })).toBeNull();
	});
});

describe('Inspector', () => {
	const facts = {
		elevation: 1800,
		slope: 34,
		aspect: 40,
		sea: false,
		srcZ: 14,
		metresPerPixel: 10,
		fallback: false
	};

	it('holds its rows while loading', () => {
		const { container, getByRole } = render(Inspector, {
			lat: 47.4,
			facts: null,
			error: null,
			units: 'metric',
			pointState: 'loading'
		});
		for (const name of ['Terrain', 'Snow and weather'])
			expect(getByRole('region', { name })).toBeTruthy();
		expect(container.querySelectorAll('.mp-skel').length).toBeGreaterThan(6);
		expect(container.querySelector('[aria-label="Loading the weather here"]')).toBeTruthy();
	});

	it('shows terrain, a snow table and one disclosure for the caveats', () => {
		const now = Math.floor(Date.now() / 1000);
		const point = {
			inside: true,
			lat: 47.4,
			lon: -121.4,
			generated: null,
			min_snow_cm: 0,
			min_wind_kmh: 0,
			depth: { cm: 80, src: {}, t: now },
			gust: [{ t: now, value: 40 }],
			observed: [],
			rates: [],
			ridge: [{ t: now, kmh: 50, dir: 225 }],
			roses: [],
			snow_level: [{ t: now, value: 1200 }],
			totals: [
				{ window: 24, cm: 10 },
				{ window: 72, cm: 25 },
				{ window: 168, cm: 40 }
			]
		} as unknown as PointOut;
		const { getByText, container } = render(Inspector, {
			lat: 47.4,
			facts,
			error: null,
			units: 'metric',
			sunState: 'none',
			point,
			pointState: 'ready'
		});
		expect(getByText('1,800 m')).toBeTruthy();
		expect(getByText('NE')).toBeTruthy();
		// Three big numbers: 24 hours, 3 days, 7 days (for the area: not adjusted here).
		const snow = container.querySelector('[aria-label="Forecast snow"]')!;
		expect(snow.textContent).toMatch(/Next 24 h\s*10 cm[\s\S]*3 days\s*25 cm[\s\S]*7 days\s*40 cm/);
		expect(getByText('SW 50 km/h')).toBeTruthy();
		expect(container.querySelectorAll('details')).toHaveLength(1);
		expect(getByText('About these numbers')).toBeTruthy();
		expect(container.querySelector('.mp-skel')).toBeNull();
	});

	it("gives the sea's temperature on the water, in and beyond the map's box", () => {
		const empty = { depth: null, gust: [], observed: [], rates: [], ridge: [], roses: [] };
		const at = (inside: boolean, water: boolean, anom_c: number | null = 1.5) =>
			({
				...empty,
				inside,
				lat: 45,
				lon: -126,
				generated: null,
				min_snow_cm: 0,
				min_wind_kmh: 0,
				snow_level: [],
				totals: [],
				sea: {
					t: Date.UTC(2026, 11, 21, 12) / 1000,
					c: 12,
					water,
					anom_t: Date.UTC(2026, 11, 19, 12) / 1000,
					anom_c
				}
			}) as unknown as PointOut;
		const text = (point: PointOut, spot: typeof facts | null) => {
			const { container, unmount } = render(Inspector, {
				lat: 45,
				facts: spot,
				error: null,
				units: 'metric',
				sunState: 'none',
				point,
				pointState: 'ready'
			});
			const out = container.textContent!;
			unmount();
			return out;
		};
		const water = { ...facts, elevation: 0, sea: true };
		const row = /Sea temperature\s*12\s*°C?\s*· Dec 21/;
		expect(text(at(true, true), water)).toMatch(row);
		expect(text(at(false, true), water)).toMatch(row);
		expect(text(at(true, true), water)).toMatch(/Sea vs average\s*\+1\.5°C\s*· Dec 19/);
		expect(text(at(true, true, null), water)).not.toContain('Sea vs average');
		// The ground's height decides; with none, the coast's outline.
		expect(text(at(true, false), water)).toMatch(row);
		expect(text(at(true, true), facts)).not.toContain('Sea temperature');
		expect(text(at(true, true), null)).toMatch(row);
		expect(text(at(true, false), null)).not.toContain('Sea temperature');
	});

	it("gives the air's temperature beyond the map's box, at the spot's height", () => {
		const now = Math.floor(Date.now() / 1000);
		const at = (h: number, sea_c: number) => ({ t: now + h * 3600, c: 3, sea_c });
		const point = {
			inside: false,
			lat: 46,
			lon: 8,
			generated: null,
			min_snow_cm: 0,
			min_wind_kmh: 0,
			depth: null,
			gust: [],
			observed: [],
			rates: [],
			ridge: [],
			roses: [],
			snow_level: [],
			totals: [],
			temp: [at(1, 13), at(24, 9), at(100, 40)],
			temp_lapse_c_per_km: 6.5
		} as unknown as PointOut;
		const { getByText } = render(Inspector, {
			lat: 46,
			facts: { ...facts, elevation: 2000 },
			error: null,
			units: 'metric',
			sunState: 'none',
			point,
			pointState: 'ready'
		});
		expect(getByText('Temperature').nextElementSibling?.textContent).toMatch(
			/^\s*0\s*°C?\s*· [-−]4\s*°C? to 0\s*°C? in 3 days/
		);
	});
});

describe('Inspector on a glacier', () => {
	it('names the glacier and its ATES rating, a tap from their own cards', async () => {
		const onglacier = vi.fn();
		const { getByRole, getByText } = render(Inspector, {
			lat: 48.5,
			facts: {
				elevation: 2100,
				slope: 20,
				aspect: 0,
				sea: false,
				srcZ: 14,
				metresPerPixel: 10,
				fallback: false
			},
			error: null,
			units: 'metric',
			sunState: 'none',
			pointState: 'failed',
			glacier: { name: 'Tacoma Glacier', area: 4_200_000 },
			onglacier,
			ates: { name: 'Complex', color: '#1b1b1f' }
		});
		await fireEvent.click(getByRole('button', { name: /Tacoma Glacier · 4\.2 km²/ }));
		expect(onglacier).toHaveBeenCalled();
		expect(getByRole('region', { name: 'Avalanche' })).toBeTruthy();
		expect(getByText('Complex')).toBeTruthy();
	});
});

describe('FeatureCard', () => {
	it('describes a glacier: its size, top and toe, flow, slope and snow at both ends', () => {
		const now = Math.floor(Date.now() / 1000);
		const point = {
			inside: true,
			elevations: [1000, 2000, 3000],
			snow_level: [{ t: now, value: 2100 }],
			totals: [
				{ window: 24, cm: 5, by_elevation: [0, 10, 20] },
				{ window: 72, cm: 15, by_elevation: [0, 20, 40] },
				{ window: 168, cm: 30, by_elevation: [0, 30, 60] }
			]
		} as unknown as PointOut;
		const { getByText, getByRole, container } = render(FeatureCard, {
			item: {
				type: 'glacier',
				kind: 'Glacier',
				name: 'Snow Glacier',
				glacierType: 'valley',
				wiki: 'https://en.wikipedia.org/wiki/Snow_Glacier'
			},
			units: 'metric',
			glacier: {
				area: 2_340_000,
				stats: {
					top: 2600,
					toe: 2000,
					topAt: [-121, 48.01],
					toeAt: [-121, 48],
					length: 1500,
					slope: 22,
					steep: 0.12,
					flows: 180
				},
				point,
				pointState: 'ready'
			}
		});
		expect(getByText('Valley glacier')).toBeTruthy();
		expect(getByText('2.3 km²')).toBeTruthy();
		expect(getByText('2,600 m')).toBeTruthy();
		expect(getByText('2,000 m')).toBeTruthy();
		expect(getByText('south')).toBeTruthy();
		expect(getByText(/600 m drop/)).toBeTruthy();
		expect(getByText(/12% over 30°/)).toBeTruthy();
		// At the top, big; at the toe, under it.
		const snow = container.querySelector('[aria-label="Forecast snow"]')!;
		expect(snow.textContent).toMatch(/Next 24 h\s*16 cm\s*toe 10 cm/);
		expect(snow.textContent).toMatch(/7 days\s*48 cm\s*toe 30 cm/);
		expect(getByText(/rain possible low down/)).toBeTruthy();
		expect(getByRole('link', { name: /Wikipedia/ }).getAttribute('href')).toBe(
			'https://en.wikipedia.org/wiki/Snow_Glacier'
		);
		cleanup();
		const hut = render(FeatureCard, {
			item: {
				type: 'place',
				kind: 'Hut',
				name: 'Hut',
				ele: 1880,
				link: 'https://www.openstreetmap.org/node/1'
			},
			units: 'metric'
		});
		expect(hut.getByText('1,880 m')).toBeTruthy();
		expect(hut.getByRole('link', { name: /OpenStreetMap/ }).getAttribute('href')).toBe(
			'https://www.openstreetmap.org/node/1'
		);
	});

	it('offers a run its profile', async () => {
		const onprofile = vi.fn();
		const { getByRole } = render(FeatureCard, {
			item: {
				type: 'route',
				kind: 'Run',
				name: 'Chute',
				detail: 'advanced',
				line: [
					[-121, 47],
					[-121.01, 47.01]
				],
				link: 'https://www.openstreetmap.org/way/4'
			},
			units: 'metric',
			onprofile
		});
		await fireEvent.click(getByRole('button', { name: /Profile/ }));
		expect(onprofile).toHaveBeenCalled();
		expect(getByRole('link', { name: /OpenStreetMap/ }).getAttribute('href')).toBe(
			'https://www.openstreetmap.org/way/4'
		);
	});
});

describe('Inspector with the long range on', () => {
	const now = Math.floor(Date.now() / 1000);
	const week = (i: number) => ({
		start: now + (14 + 7 * i) * 86400,
		snow_mm: 30,
		snow_usual_mm: 20,
		t_anom_c: -1.2,
		t_warmer_pct: 30,
		precip_mm: 60,
		precip_usual_mm: 50,
		precip_wetter_pct: 60,
		msl_anom_hpa: -2
	});
	const point = {
		inside: false,
		lat: 47.4,
		lon: -121.4,
		generated: null,
		min_snow_cm: 0,
		min_wind_kmh: 0,
		depth: null,
		gust: [],
		observed: [],
		rates: [],
		ridge: [],
		roses: [],
		snow_level: [],
		totals: [],
		long_range: { run: now, weeks: [week(0), week(1), week(2)] },
		cpc: {
			outlooks: [
				{
					kind: '814',
					label: '8–14 days',
					issued: '2026-12-07',
					start: '2026-12-15',
					end: '2026-12-21',
					temp: { cat: 'below', prob: 60 },
					precip: { cat: 'above', prob: 40 }
				}
			],
			heavy_snow: []
		}
	} as unknown as PointOut;
	const base = { lat: 47.4, facts: null, error: null, units: 'metric' as const, point };

	it('puts the weeks first, in the view chosen, as values without sentences', () => {
		const { container } = render(Inspector, { ...base, longView: 'temp' });
		const first = container.querySelector('.insp > section');
		expect(first?.getAttribute('aria-label')).toBe('Long range');
		expect(first?.querySelector('[aria-label="Weeks ahead"]')).toBeTruthy();
		expect(first?.textContent).toMatch(/Temp vs usual/);
		// NOAA's outlooks (how many varies) close the weather, so nothing below them moves.
		const wx = container.querySelector('[aria-label="Snow and weather"]');
		expect(wx?.textContent).toMatch(/8–14 days\s*Colder 60% · Wetter 40%/);
		// Only one copy of the strips, and no info sentences anywhere.
		expect(container.querySelectorAll('[aria-label="Weeks ahead"]')).toHaveLength(1);
		expect(container.textContent).not.toMatch(/Beyond|Outside the area|against the usual/);
	});

	it('keeps them under the weather while the layer is off', () => {
		const { container } = render(Inspector, { ...base, longView: null });
		expect(container.querySelector('[aria-label="Long range"]')).toBeNull();
		const wx = container.querySelector('[aria-label="Snow and weather"]');
		expect(wx?.querySelector('[aria-label="Weeks ahead"]')).toBeTruthy();
	});
});
