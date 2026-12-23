// The Observed tab: the board's rows and what they read, the layers, and what shows where
// nobody measures.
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
const show = (b: BoardOut | null, over: object = {}) =>
	render(ObservedTab, {
		props: { snap, band: snap.bands[1], nearby: nearby(b), units: 'imperial' as const, ...over }
	});
const text = (els: Iterable<Element>) =>
	[...els].map((e) => e.textContent?.replace(/\s+/g, ' ').trim());
const said = (r: Element) => text(r.querySelectorAll('.say > span'));

describe('the board', () => {
	it('has a row a station, the highest first, then those nearby with their distance', () => {
		const { container } = show(board());
		expect(text(container.querySelectorAll('.board .who b'))).toEqual([
			'Summit',
			'Green Valley',
			'Campbell Basin',
			'Base',
			'Forecast',
			'Morse Lake'
		]);
		expect(text(container.querySelectorAll('.board h3'))).toEqual(['Nearby']);
		const where = text(container.querySelectorAll('.board .who span'));
		expect(where[1]).toBe('6,250 ft');
		expect(where.at(-1)).toBe('5,400 ft · 2.1 mi');
		// The page's elevation (mid-mountain) lights the row nearest it.
		expect(text(container.querySelectorAll('.lit .who b'))).toEqual(['Campbell Basin']);
	});

	it('gives each day’s snow, its low and high, and what it reads now', () => {
		const { container } = show(board());
		const r = container.querySelector('.lit')!;
		expect(text(r.querySelectorAll('.sums > span'))).toEqual(['0', '10', '0', '0', '0']);
		expect(text(r.querySelectorAll('.spans > span'))).toEqual([
			'36° 36°',
			'14° 14°',
			'14° 14°',
			'14° 14°',
			'14° 14°'
		]);
		expect(r.querySelectorAll('.thaw')).toHaveLength(1);
		expect(said(r)).toEqual(['0', '10', '60', '14°']);
		expect(r.querySelectorAll('rect.snow')).toHaveLength(4);
		// The gauge's rain, where there's a gauge.
		const near = [...container.querySelectorAll('.r')].at(-1)!;
		expect(text(near.querySelectorAll('.sums em'))).toEqual(['0.5']);
		expect(container.querySelectorAll('em')).toHaveLength(1);
		const w = container.querySelector('.windy')!;
		expect(said(w)).toEqual(['Wind19', 'Gust31', 'FromW', 'mph']);
		expect(text(w.querySelectorAll('.sums > span'))[2]).toBe('62 S');
		expect(text(container.querySelectorAll('.fc .sums > span'))).toEqual([
			'0',
			'8',
			'0.2',
			'–',
			'–'
		]);
	});

	it('reads every row at the hour pointed at, and now again', async () => {
		const { container, getByRole } = show(board());
		const slider = getByRole('slider');
		const when = () => container.querySelector('.when')!.textContent;
		expect(when()).toBe('Now');
		await fireEvent.keyDown(slider, { key: 'Home' });
		expect(when()).toBe('Sat Midnight');
		const r = container.querySelector('.lit')!;
		expect(said(r)).toEqual(['–', '–', '50', '36°']);
		for (let i = 0; i < 30; i++) await fireEvent.keyDown(slider, { key: 'ArrowRight' });
		expect(when()).toBe('Sun 6 AM');
		expect(said(r)).toEqual(['6', '6', '60', '14°']);
		expect(slider.getAttribute('aria-valuetext')).toContain('Campbell Basin 60 in deep, 14°');
		expect(container.querySelectorAll('.cur').length).toBeGreaterThan(3);
		await fireEvent.keyDown(slider, { key: 'Escape' });
		expect(when()).toBe('Now');
		await fireEvent.keyDown(slider, { key: 'ArrowLeft' });
		expect(when()).toBe('Wed 10 AM');
		await fireEvent.pointerDown(document.body);
		expect(when()).toBe('Now');
		await fireEvent.keyDown(slider, { key: 'a' });
		expect(when()).toBe('Now');
		// Leaving it puts away what the keys read, not what a tap on a row reads.
		await fireEvent.keyDown(slider, { key: 'End' });
		await fireEvent.blur(slider);
		expect(when()).toBe('Now');
		await fireEvent.pointerDown(r.querySelector('.plot')!, { clientX: 0 });
		await fireEvent.blur(slider);
		expect(when()).not.toBe('Now');
	});

	it('shows a dash for what nobody measured, and "+" on what’s at least that', () => {
		const dark = row({
			new_cm: upTo((k) => (k >= 48 && k < 72 ? null : k === 30 ? 12.7 : 0), NOW - 1),
			temp_c: null,
			depth_cm: upTo((k) => (k < 48 ? 100 : null))
		});
		const { container } = show(board({ rows: [dark], wind: null, forecast: null }));
		const r = container.querySelector('.lit')!;
		expect(text(r.querySelectorAll('.sums > span'))).toEqual(['0', '5', '–', '0', '0']);
		expect(text(r.querySelectorAll('.spans > span'))[0]).toBe('–');
		expect(said(r)).toEqual(['0', '5+', '–', '–']);
		expect(container.querySelector('.windy, .fc, .board h3')).toBeNull();
	});

	it('reads in metric', () => {
		const { container } = show(board(), { units: 'metric' });
		expect(said(container.querySelector('.lit')!)).toEqual(['0', '25', '152', '-10°']);
		expect(text(container.querySelectorAll('.head .say > span'))).toEqual([
			'24 hcm',
			'Totalcm',
			'Depthcm',
			'Temp°C'
		]);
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
		expect(text(container.querySelectorAll('.lb'))).toEqual(['3 Tue 10°', 'Crust Mon', '8 Sun']);
		expect(text(container.querySelectorAll('.old span'))).toEqual(['49 Older']);
		const [top, below] = [...container.querySelectorAll<HTMLElement>('.hole .snow')];
		expect(parseFloat(top.style.top)).toBe(0);
		const crust = container.querySelector<HTMLElement>('.hole .crust')!;
		expect(parseFloat(crust.style.top)).toBeCloseTo(parseFloat(below.style.top));
	});
});

describe('the tab', () => {
	it('has the board, the layers and the season, and no estimate', () => {
		const season = { start: '2026-10-01', swe_mm: [1, 2], median_mm: [1, 1] };
		const { container } = show(board(), {
			snap: { ...snap, snotel: { ...snap.snotel!, season } }
		});
		expect(text(container.querySelectorAll('h2'))).toEqual(['Last 5 days', 'Layers', 'Snowpack']);
	});

	it('waits for the stations, and says when there are none', () => {
		const { container } = show(null, { waiting: true });
		expect(container.querySelector('[aria-busy=true] h2')?.textContent).toBe('Last 5 days');
		expect(container.querySelectorAll('.card')).toHaveLength(1);
		cleanup();
		const none = show(null, { spot: true });
		expect(none.getByText('No stations nearby')).toBeTruthy();
		expect(none.container.querySelector('.board, .lay')).toBeNull();
	});
});
