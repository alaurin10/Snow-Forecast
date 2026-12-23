// The Observed tab: the table of stations, the large chart and what it reads, the wind, the
// layers, and what shows where nobody measures.
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import crystal from '../fixtures/crystal.json';
import type { BoardOut, NearbyOut, Snapshot } from '../types.gen';
import ObservedTab from './ObservedTab.svelte';
import { board, NOW, row, upTo } from './board.fixture';

afterEach(cleanup);

const snap = crystal as unknown as Snapshot;
const nearby = (b: BoardOut | null): NearbyOut => ({
	location_id: 'crystal',
	radius_km: 60,
	stations_at: null,
	stations: [],
	board: b,
	reports_at: null,
	reports_days: null,
	reports: []
});
const props = (b: BoardOut | null, over: object = {}) => ({
	snap,
	band: snap.bands[1],
	nearby: nearby(b),
	units: 'imperial' as const,
	...over
});
const show = (b: BoardOut | null, over: object = {}) =>
	render(ObservedTab, { props: props(b, over) });
const text = (els: Iterable<Element>) =>
	[...els].map((e) => e.textContent?.replace(/\s+/g, ' ').trim());
type Page = ReturnType<typeof show>;
const table = (p: Page) =>
	[...p.container.querySelectorAll('.board tbody tr:not(.group)')].map((r) =>
		text(r.querySelectorAll('td'))
	);
/** What the chart's readouts say, those shown. */
const reads = (p: Page) => text(p.container.querySelectorAll('.reads > :not(.gone)'));
const when = (p: Page) => p.container.querySelector('.board .when')!.textContent;
const chart = (p: Page) => p.getByRole('slider', { name: 'Hour' });
const inChart = (p: Page, sel: string) => p.container.querySelectorAll(`.board .chart ${sel}`);

describe('the table', () => {
	it('has a row a station, the highest first, then those nearby with their distance', () => {
		const p = show(board());
		expect(text(p.container.querySelectorAll('.board tbody b'))).toEqual([
			'Green Valley',
			'Campbell Basin',
			'Base',
			'Morse Lake'
		]);
		expect(text(p.container.querySelectorAll('.group'))).toEqual(['Nearby']);
		const where = text(p.container.querySelectorAll('.board tbody button span'));
		expect([where[0], where.at(-1)]).toEqual(['6,250 ft', '5,400 ft · 2.1 mi']);
		expect(text(p.container.querySelectorAll('thead th'))).toEqual([
			'Station',
			'24 h',
			'5 days',
			'Depth',
			'Temp'
		]);
		// Every number with its unit; the gauge's rain, where there's a gauge.
		expect(table(p)[1]).toEqual(['0″', '10″', '60″', '14°']);
		expect(table(p)[3]).toEqual(['0″', '10″ 0.5″ rain', '60″', '14°']);
	});

	it('shows a dash for what nobody measured, and "+" on what’s at least that', () => {
		const dark = row({
			new_cm: upTo((k) => (k >= 48 && k < 72 ? null : k === 30 ? 12.7 : 0), NOW - 1),
			temp_c: null,
			depth_cm: upTo((k) => (k < 48 ? 100 : null))
		});
		const none = row({
			id: 'X',
			new_cm: upTo(() => null),
			depth_cm: upTo(() => null),
			old_cm: null
		});
		const p = show(board({ rows: [dark, none], wind: null, forecast: null }));
		expect(table(p)).toEqual([
			['0″', '5″+', '–', '–'],
			['–', '–', '–', '14°']
		]);
		expect(p.container.querySelector('.wind, .group')).toBeNull();
	});

	it('has the unit in its headings in metric', () => {
		const p = show(board(), { units: 'metric' });
		expect(table(p)[1]).toEqual(['0', '25', '152', '-10°']);
		expect(text(p.container.querySelectorAll('thead th')).slice(1)).toEqual([
			'24 h cm',
			'5 days cm',
			'Depth cm',
			'Temp'
		]);
	});
});

describe('the chart', () => {
	it('has a bar a station each day, numbered, with the forecast', () => {
		const p = show(board());
		expect(when(p)).toBe('5 days');
		expect(reads(p)).toEqual(['Green Valley 10″', 'Campbell Basin 10″', 'Base 10″', 'Forecast 8″']);
		// Sunday's three; the dry days say so once.
		expect(text(inChart(p, '.cap'))).toEqual(['0″', '10', '10', '10', '0″', '0″', '0″']);
		expect(text(inChart(p, '.under'))).toEqual(['Fcst 0″', 'Fcst 8″', 'Fcst 0.2″']);
		expect(inChart(p, '.guess')).toHaveLength(2);
		expect(text(inChart(p, '.dayname'))).toEqual(['Sat', 'Sun', 'Mon', 'Tue', 'Today']);
	});

	it('switches to depth and temperature, a line a station', async () => {
		const p = show(board());
		await fireEvent.click(p.getByRole('button', { name: 'Depth' }));
		expect([when(p), ...reads(p)]).toEqual([
			'Now',
			'Green Valley 60″',
			'Campbell Basin 60″',
			'Base 60″'
		]);
		expect(inChart(p, '.line')).toHaveLength(3);
		await fireEvent.click(p.getByRole('button', { name: 'Temp' }));
		expect(reads(p)[0]).toBe('Green Valley 14°');
		expect(text(inChart(p, '.frzt'))).toEqual(['32°']);
	});

	it('shows one station alone when it’s tapped, and all of them again', async () => {
		const p = show(board());
		const lake = p.getByRole('button', { name: /^Morse Lake/ });
		await fireEvent.click(lake);
		expect(lake.getAttribute('aria-pressed')).toBe('true');
		expect(reads(p)).toEqual(['Morse Lake 10″', 'Forecast 8″']);
		// Its snow by the hour, each day's sum over it, and Saturday's rain.
		expect(text(inChart(p, '.sum'))).toEqual(['0″', '10″', '0″', '0″', '0″']);
		expect(text(inChart(p, '.under'))).toEqual(['0.5″ rain', 'Fcst 8″', 'Fcst 0.2″', '', '']);
		await fireEvent.click(p.getByRole('button', { name: 'Temp' }));
		expect(inChart(p, '.line')).toHaveLength(1);
		expect(text(inChart(p, '.cap'))).toEqual(['36°', '14°']);
		await fireEvent.click(p.getAllByRole('button', { name: /^Morse Lake/ })[1]);
		expect(inChart(p, '.line')).toHaveLength(3);
		// One of the mountain's own keeps its place over the chart; the others step back.
		await fireEvent.click(p.getAllByRole('button', { name: /^Base/ })[0]);
		expect(reads(p)).toHaveLength(3);
		expect(p.container.querySelectorAll('.reads .dim')).toHaveLength(2);
	});

	it('shows the station nearest the elevation picked on the page', async () => {
		const p = show(board());
		expect(p.container.querySelector('.picked')).toBeNull();
		await p.rerender(props(board(), { band: snap.bands[0] }));
		expect(text(p.container.querySelectorAll('.picked b'))).toEqual(['Base']);
	});

	it('reads the hour pointed at, on the wind too, and now again', async () => {
		const p = show(board());
		const windy = () => p.container.querySelector('.wind .when')!.textContent;
		await fireEvent.keyDown(chart(p), { key: 'Home' });
		expect([when(p), windy()]).toEqual(['Sat', 'Sat Midnight']);
		expect(reads(p)).toEqual(['Green Valley 0″', 'Campbell Basin 0″', 'Base 0″', 'Forecast 0″']);
		await fireEvent.keyDown(chart(p), { key: 'ArrowRight' });
		expect([when(p), reads(p)[0]]).toEqual(['Sun', 'Green Valley 10″']);
		await fireEvent.click(p.getByRole('button', { name: 'Depth' }));
		await fireEvent.keyDown(chart(p), { key: 'ArrowLeft' });
		expect([when(p), reads(p)[1]]).toEqual(['Sat 11 PM', 'Campbell Basin 50″']);
		expect(chart(p).getAttribute('aria-valuetext')).toContain('Campbell Basin 50″');
		expect(p.container.querySelectorAll('.cursor')).toHaveLength(2);
		await fireEvent.keyDown(chart(p), { key: 'Escape' });
		expect([when(p), windy()]).toEqual(['Now', 'Now']);
		// Leaving puts away what the keys read, not what a tap reads.
		await fireEvent.keyDown(chart(p), { key: 'End' });
		await fireEvent.blur(chart(p));
		expect(when(p)).toBe('Now');
		await fireEvent.pointerDown(chart(p), { clientX: 60 });
		await fireEvent.blur(chart(p));
		expect(when(p)).not.toBe('Now');
		await fireEvent.pointerDown(document.body);
		expect(when(p)).toBe('Now');
		await fireEvent.keyDown(chart(p), { key: 'a' });
		expect(when(p)).toBe('Now');
	});

	it('goes alone where there’s one station', () => {
		const p = show(board({ rows: [board().rows![3]], wind: null }));
		expect(text(inChart(p, '.sum'))[1]).toBe('10″');
		expect(reads(p)).toEqual(['Morse Lake 10″', 'Forecast 8″']);
	});
});

describe('the wind', () => {
	it('says the gust, the wind and where it’s from, now and at an hour', async () => {
		const p = show(board());
		const says = () => text(p.container.querySelectorAll('.wind dl > div'));
		expect(text(p.container.querySelectorAll('.where'))).toEqual(['Summit 6,850 ft']);
		expect(says()).toEqual(['Gust 31mph', 'Wind 19mph', 'From W']);
		expect(text(p.container.querySelectorAll('.wind .cap'))).toEqual([
			'31',
			'31',
			'62',
			'31',
			'31'
		]);
		expect(p.container.querySelectorAll('.arrow').length).toBeGreaterThan(15);
		const slider = p.getByRole('slider', { name: 'Hour of wind' });
		await fireEvent.keyDown(slider, { key: 'Home' });
		for (let i = 0; i < 51; i++) await fireEvent.keyDown(slider, { key: 'ArrowRight' });
		expect(p.container.querySelector('.wind .when')!.textContent).toBe('Mon 3 AM');
		expect(says()).toEqual(['Gust 62mph', 'Wind 19mph', 'From S']);
		expect(when(p)).toBe('Mon');
		await fireEvent.keyDown(slider, { key: 'Escape' });
		expect(when(p)).toBe('5 days');
	});
});

describe('the layers', () => {
	it('stacks what’s left of each day on the older snow', () => {
		const layers = [
			{ crust: false, day: 3, cm: 7.6, temp_c: -12 },
			{ crust: true, day: 2, cm: 0, temp_c: null },
			{ crust: false, day: 1, cm: 20.3, temp_c: null }
		];
		const { container } = show(board({ rows: [row({ layers, old_cm: 124.5 })] }));
		expect(text(container.querySelectorAll('.pit .name b'))).toEqual(['Campbell Basin']);
		expect(text(container.querySelectorAll('.lb'))).toEqual(['3″ Tue 10°', 'Crust Mon', '8″ Sun']);
		expect(text(container.querySelectorAll('.old span'))).toEqual(['49″ Older']);
		const [top, below] = [...container.querySelectorAll<HTMLElement>('.hole .snow')];
		expect(parseFloat(top.style.top)).toBeGreaterThanOrEqual(0);
		const crust = container.querySelector<HTMLElement>('.hole .crust')!;
		expect(parseFloat(crust.style.top)).toBeCloseTo(parseFloat(below.style.top));
	});
});

describe('the tab', () => {
	it('has the stations, the wind, the layers and the season, and no estimate', () => {
		const season = { start: '2026-10-01', swe_mm: [1, 2], median_mm: [1, 1] };
		const { container } = show(board(), {
			snap: { ...snap, snotel: { ...snap.snotel!, season } }
		});
		expect(text(container.querySelectorAll('h2'))).toEqual([
			'Last 5 days',
			'Wind',
			'Layers',
			'Snowpack'
		]);
	});

	it('waits for the stations, and says when there are none', () => {
		const { container } = show(null, { waiting: true });
		expect(container.querySelector('[aria-busy=true] h2')?.textContent).toBe('Last 5 days');
		expect(container.querySelectorAll('.card')).toHaveLength(1);
		cleanup();
		const none = show(null, { spot: true });
		expect(none.getByText('No stations nearby')).toBeTruthy();
		expect(none.container.querySelector('.board, .lay, .wind')).toBeNull();
	});
});
