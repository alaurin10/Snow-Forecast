// The weather controls: every layer to choose from, a loop or a window picker, and its key.
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import { prefs } from '../prefs.svelte';
import { toTimeline } from '../radar';
import Timeline from './Timeline.svelte';
import { longRangeLegend } from './legend';
import { layerLabel, weatherView } from './weather';

const H = 3600;
const T = 1_800_000_000;
const tl = toTimeline({
	generated: '',
	bounds: [
		[31, -134],
		[57, -102]
	],
	width: 10,
	height: 10,
	frames: [],
	layers: {
		snowlevel: {
			frames: [3, 6, 9].map((h) => ({
				t: T + h * H,
				file: `sl${h}.png`,
				kind: 'forecast' as const
			}))
		},
		snowfall: {
			frames: [24, 48].map((hours) => ({
				t: T,
				file: `o${hours}.png`,
				kind: 'observed' as const,
				hours
			}))
		}
	}
});

const base = {
	units: 'metric' as const,
	frame: 0,
	playing: false,
	pickId: 24,
	pick: undefined,
	label: null,
	current: undefined,
	waiting: false,
	ready: new Set<string>(),
	loadError: null
};

describe('Timeline (weather controls)', () => {
	afterEach(cleanup);

	it('leaves the choice of layer to the row of types above it', () => {
		render(Timeline, { ...base, weather: 'snowfall', view: weatherView(tl, 'snowfall', 'gust') });
		expect(screen.queryByRole('group', { name: 'Show' })).toBeNull();
		expect(screen.queryByRole('button', { name: 'Clouds' })).toBeNull();
	});

	it('picks observed snowfall by window, with its key in cm', () => {
		const view = weatherView(tl, 'snowfall', 'gust');
		render(Timeline, { ...base, weather: 'snowfall', view, pick: view.picks[0] });
		expect(screen.getByRole('button', { name: 'Last 24 hours' }).getAttribute('aria-pressed')).toBe(
			'true'
		);
		expect(screen.getByLabelText('Key, cm')).toBeTruthy();
	});

	it('says when the snow total is adjusted to terrain', () => {
		const withTotals = toTimeline({
			generated: '',
			bounds: tl.bounds,
			width: 10,
			height: 10,
			frames: [],
			totals: [
				{
					hours: 24,
					window: 24,
					start: T,
					end: T + 24 * H,
					file: 't24.png',
					tiles: '/api/snowtiles/0123456789abcdef/{z}/{x}/{y}.png'
				}
			]
		});
		const view = weatherView(withTotals, 'totals', 'gust');
		expect(view.picks[0].tiles).toContain('/api/snowtiles/');
		render(Timeline, { ...base, weather: 'totals', view, pick: view.picks[0] });
		expect(screen.queryByText(/adjusted to terrain/)).toBeNull();
		cleanup();
		render(Timeline, { ...base, weather: 'totals', view, pick: view.picks[0], adjusted: true });
		const note = screen.getByText(/adjusted to terrain/);
		expect(note.parentElement?.getAttribute('title')).toMatch(/snow above the model's snow level/);
	});

	it('picks the snow total on a slider that stops at each window', () => {
		const total = (window: number) => ({
			hours: window,
			window,
			start: T,
			end: T + window * H,
			file: `t${window}.png`
		});
		const view = weatherView(
			toTimeline({
				generated: '',
				bounds: tl.bounds,
				width: 10,
				height: 10,
				frames: [],
				totals: [12, 72, 240].map(total)
			}),
			'totals',
			'gust'
		);
		expect(view.picks.map((p) => p.tick)).toEqual(['12h', '3d', '10d']);
		render(Timeline, { ...base, weather: 'totals', view, pickId: 72, pick: view.picks[1] });
		// A slider, not a row of buttons.
		expect(screen.queryByRole('group', { name: 'Window' })).toBeNull();
		const slider = screen.getByRole('slider', { name: 'Snow total window' }) as HTMLInputElement;
		expect([slider.min, slider.max, slider.value]).toEqual(['0', '2', '1']);
		expect(slider.getAttribute('aria-valuetext')).toMatch(/^Next 3 days, /);
		expect(screen.getByText('Next 3 days')).toBeTruthy();
		expect(screen.getByText(/^to /)).toBeTruthy();
	});

	it('plays the snow level as rain, mix or snow, with where snow starts when zoomed in', () => {
		const view = weatherView(tl, 'snowlevel', 'gust');
		const current = view.frames[0];
		const label = { when: 'Fri 5 AM', rel: 'forecast · in 3 h' };
		render(Timeline, { ...base, weather: 'snowlevel', view, current, label });
		expect(screen.getByRole('slider', { name: 'Time' })).toBeTruthy();
		const key = screen.getByLabelText('Key');
		expect(key.textContent?.replace(/\s+/g, ' ').trim()).toBe('Snow Mix Rain Snow line –');
		cleanup();
		render(Timeline, { ...base, weather: 'snowlevel', view, current, label, snowLine: 1200 });
		expect(screen.getByText('Snow line 1,350 m')).toBeTruthy();
	});

	it('slides the snow level smoothly when it is drawn from numbers', () => {
		const view = weatherView(tl, 'snowlevel', 'gust');
		const field = { t0: T, hours: [0, 3, 6], marks: [0, 6], ticks: ['Now', '6h'] };
		render(Timeline, { ...base, weather: 'snowlevel', view, field, fieldHours: 3 });
		const slider = screen.getByRole('slider', { name: 'Time' }) as HTMLInputElement;
		expect(slider.step).toBe('0.01');
	});

	it("gives the temperature's 32 °F height at the map's centre in the key's row", () => {
		const view = weatherView(tl, 'temp', 'gust');
		const frz = () => screen.getByTitle("At the map's centre").textContent?.replace(/\s+/g, ' ');
		// Zoomed out, a dash holds its place.
		render(Timeline, { ...base, weather: 'temp', view });
		expect(frz()).toBe('0°C –');
		cleanup();
		render(Timeline, { ...base, weather: 'temp', view, freezeLine: 2700, units: 'imperial' });
		expect(frz()).toBe('32°F 8,850 ft');
		cleanup();
		render(Timeline, { ...base, weather: 'temp', view, freezeLine: -200 });
		expect(frz()).toBe('0°C 0 m');
		// One row of key, as every layer.
		expect(document.querySelectorAll('.foot')).toHaveLength(1);
	});

	it('switches the wind between gusts and low, mid and high aloft', async () => {
		render(Timeline, { ...base, weather: 'wind', view: weatherView(tl, 'wind', 'gust') });
		expect(screen.getByText("This layer isn't drawn yet.")).toBeTruthy();
		expect(
			screen.getAllByRole('button', { name: /^(Gusts|Low|Mid|High)$/ }).map((b) => b.textContent)
		).toEqual(['Gusts', 'Low', 'Mid', 'High']);
		expect(screen.getByRole('button', { name: 'High' }).title).toContain('250 hPa');
		await fireEvent.click(screen.getByRole('button', { name: 'Mid' }));
		expect(prefs.mapWind).toBe('ridge');
		expect(screen.getByLabelText('Key, km/h')).toBeTruthy();
		expect(screen.queryByText('300')).toBeNull();
		// The jet stream's own key, two or three times faster.
		await fireEvent.click(screen.getByRole('button', { name: 'High' }));
		expect(prefs.mapWind).toBe('high');
		expect(screen.getByText('300')).toBeTruthy();
		prefs.setMapWind('gust');
	});

	it('switches the long range between Snow and Pattern, each with its own key', async () => {
		const MON = Date.UTC(2026, 11, 7) / 1000;
		const weeks = toTimeline({
			generated: '',
			bounds: [
				[31, -134],
				[57, -102]
			],
			width: 10,
			height: 10,
			frames: [],
			layers: Object.fromEntries(
				['longsnow', 'longpattern'].map((name) => [
					name,
					{
						frames: [0, 1, 2, 3, 4, 5].map((i) => ({
							t: MON + i * 7 * 86400,
							file: `${name[4]}${i}.webp`,
							kind: 'forecast' as const,
							src: { north: 'ec46', south: 'ec46' },
							runs: { ec46: MON - 2 * 86400 },
							span_h: 168
						}))
					}
				])
			)
		});
		const view = weatherView(weeks, 'longrange', 'gust');
		const current = view.frames[2];
		render(Timeline, {
			...base,
			frame: 2,
			weather: 'longrange',
			view,
			current,
			label: layerLabel(current, (MON - 86400) * 1000)
		});
		expect(screen.getByRole('group', { name: 'Long range view' }).textContent).toContain('Snow');
		// Its ticks are Mondays' dates (as many as fit: the first, with no width to lay them
		// out here), and the week shown is labelled by its dates.
		expect(screen.getByText('Dec 7')).toBeTruthy();
		expect(screen.getByText('Dec 21–27')).toBeTruthy();
		expect(screen.getByText('ECMWF · in 3 weeks')).toBeTruthy();
		// Six views, and the view's key beside them: a bar with its ends, or the pattern's grid.
		const views = screen.getByRole('group', { name: 'Long range view' });
		expect(views.querySelectorAll('button')).toHaveLength(6);
		const snow = screen.getByLabelText('Key, Snowfall vs usual');
		expect(snow.querySelector('.lramp')).toBeTruthy();
		expect(snow.textContent).toMatch(/%.*%/);
		await fireEvent.click(screen.getByRole('button', { name: 'Pattern' }));
		expect(prefs.mapLongRange).toBe('pattern');
		const pattern = screen.getByLabelText('Key, Storm pattern vs usual');
		expect(pattern.querySelectorAll('.pgrid i')).toHaveLength(9);
		expect(pattern.textContent).toContain('Cold');
		prefs.setMapLongRange('snow');
	});

	it("makes the key a button only when it pops up a full key, shown while it's open", async () => {
		const view = weatherView(tl, 'totals', 'gust');
		render(Timeline, { ...base, weather: 'totals', view, pick: view.picks[0] });
		expect(document.querySelector('.keybtn')).toBeNull();
		cleanup();
		let open = false;
		const props = {
			...base,
			weather: 'totals' as const,
			view,
			pick: view.picks[0],
			fullKey: longRangeLegend('pattern', 'imperial'),
			onkey: () => (open = !open)
		};
		const { rerender } = render(Timeline, { ...props, keyOpen: false });
		const key = screen.getByRole('button', { name: /Key/ });
		expect(key.getAttribute('aria-expanded')).toBe('false');
		expect(screen.queryByRole('region', { name: /^Legend, / })).toBeNull();
		await fireEvent.click(key);
		expect(open).toBe(true);
		await rerender({ ...props, keyOpen: true });
		expect(key.getAttribute('aria-expanded')).toBe('true');
		expect(screen.getByRole('region', { name: 'Legend, Storm pattern vs usual' })).toBeTruthy();
	});
});
