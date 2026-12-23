// How the forecast did against the snow station (the Confidence tab's): the storm, and the
// measured-vs-forecast bars inside their plots.
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import type { VerificationOut } from '../types.gen';
import { expectMarksInside } from '../charts/__tests__/marks';
import ForecastCheck from './ForecastCheck.svelte';
import MeasuredVsForecast from './MeasuredVsForecast.svelte';

afterEach(cleanup);

const storm = (): VerificationOut => ({
	location_id: 'crystal',
	station: '642:WA:SNTL',
	station_name: 'Morse Lake',
	station_elev_m: 1650,
	band_elev_m: 1800,
	since: '2026-11-23',
	n_days: 2,
	ready: false,
	needs_days: 5,
	headline: 'cons_slr',
	rows: [],
	pairs: [
		{
			date: '2026-11-25',
			observed_cm: 8,
			from_swe: false,
			cons_cm: 0,
			cons_slr_cm: 0,
			cons_settled_cm: 14,
			observed_water_mm: 40,
			cons_water_mm: 24,
			models_water_mm: { ecmwf_ifs025: 33, gfs_seamless: 22 }
		},
		{
			date: '2026-11-26',
			observed_cm: 8,
			from_swe: false,
			cons_cm: 0,
			cons_slr_cm: 0,
			cons_settled_cm: 6,
			observed_water_mm: 6,
			cons_water_mm: 7,
			models_water_mm: { ecmwf_ifs025: 8, gfs_seamless: 6 }
		}
	]
});

describe('how the forecast did', () => {
	it('gives the verdict, what fell against the forecast, and each model against the gauge', () => {
		const { container, getByText } = render(ForecastCheck, {
			data: storm(),
			dates: ['2026-11-25', '2026-11-26'],
			when: 'since Tuesday',
			units: 'imperial'
		});
		expect(container.querySelector('h2')?.textContent).toBe('How the forecast did · since Tuesday');
		expect(getByText('Wetter than forecast')).toBeTruthy();
		const tiles = [...container.querySelectorAll('.tile')].map((t) =>
			t.textContent?.replace(/\s+/g, ' ').trim()
		);
		expect(tiles).toEqual([
			'Snow fell 6.3 in forecast 7.9 in',
			'Water caught 1.8 in forecast 1.2 in'
		]);
		const models = [...container.querySelectorAll('.models li')].map((li) =>
			li.textContent?.replace(/\s+/g, ' ').trim()
		);
		expect(models).toEqual(['ECMWF 1.6 in', 'GFS 1.1 in']);
		expect(container.querySelector('.models li')?.classList.contains('best')).toBe(true);
	});

	it('says so while loading, after an error, without a station and before any check', () => {
		const a = render(ForecastCheck, {
			data: null,
			dates: [],
			when: 'x',
			units: 'metric',
			load: 'loading'
		});
		expect(a.container.textContent).toMatch(/Loading/);
		cleanup();
		const b = render(ForecastCheck, {
			data: null,
			dates: [],
			when: 'x',
			units: 'metric',
			load: 'error'
		});
		expect(b.getByRole('alert')).toBeTruthy();
		cleanup();
		const c = render(ForecastCheck, { data: null, dates: [], when: 'x', units: 'metric' });
		expect(c.container.textContent).toMatch(/Needs a snow station/);
		cleanup();
		const d = render(ForecastCheck, {
			data: storm(),
			dates: ['2026-11-20'],
			when: 'x',
			units: 'metric'
		});
		expect(d.container.textContent).toMatch(/Starts after a day of forecasts/);
	});
});

const scores = (ready: boolean): VerificationOut => ({
	location_id: 'crystal',
	station: '642:WA:SNTL',
	station_name: 'Morse Lake',
	station_elev_m: 1650,
	band_elev_m: 1800,
	since: '2026-12-01',
	n_days: ready ? 8 : 3,
	ready,
	needs_days: ready ? 0 : 4,
	headline: 'cons_slr',
	rows: [
		{ source: 'cons', n: 8, bias_cm: -2.5, mae_cm: 3.5, hits: 2, misses: 1, false_alarms: 0 },
		{ source: 'cons_slr', n: 8, bias_cm: 2.4, mae_cm: 2.1, hits: 3, misses: 0, false_alarms: 1 },
		{ source: 'gfs_seamless', n: 8, bias_cm: 4, mae_cm: 5, hits: 1, misses: 2, false_alarms: 2 }
	],
	pairs: Array.from({ length: 8 }, (_, i) => ({
		date: `2026-12-0${i + 1}`,
		observed_cm: i % 3 ? 4 : 12,
		from_swe: false,
		cons_cm: i % 2 ? 6 : 9,
		cons_slr_cm: 8
	}))
});

const stat = (container: HTMLElement, label: string) =>
	[...container.querySelectorAll('.stats > div')]
		.find((d) => d.querySelector('.eyebrow')?.textContent === label)
		?.querySelector('.stat')
		?.textContent?.replace(/\s+/g, ' ');

describe('forecast check, day by day', () => {
	it('waits for a week of forecasts', () => {
		const { getByText } = render(MeasuredVsForecast, { data: scores(false), units: 'imperial' });
		expect(getByText(/fills in after about a week/)).toBeTruthy();
	});

	it('draws each day’s pair and sums it up in three numbers', () => {
		const { container } = render(MeasuredVsForecast, {
			data: scores(true),
			units: 'metric',
			width: 380
		});
		expect(container.querySelectorAll('path.obs').length).toBe(8);
		expect(container.querySelectorAll('path.fc').length).toBe(8);
		expect(stat(container, 'Typical miss')).toBe('2cm/day');
		expect(stat(container, 'Lean')).toBe('+2cm/day');
		expect(stat(container, 'Days scored')).toBe('8');
		expectMarksInside(container);
	});

	it('shades the days the depth can’t measure and checks the gauge on the other view', async () => {
		const data = scores(true);
		data.rows.push({
			source: 'cons_settled',
			n: 6,
			bias_cm: -1,
			mae_cm: 2,
			hits: 1,
			misses: 0,
			false_alarms: 0
		});
		data.water_rows = [
			{ source: 'cons', n: 8, bias_mm: 3, mae_mm: 4, hits: 1, misses: 0, false_alarms: 1 }
		];
		data.n_days = 6;
		data.n_water_days = 8;
		data.skipped_bare = 2;
		data.pairs = data.pairs.map((p, i) => ({
			...p,
			skip: i < 2 ? ('bare' as const) : null,
			cons_settled_cm: 7,
			observed_water_mm: 10,
			cons_water_mm: 12
		}));
		const { container, getByRole } = render(MeasuredVsForecast, {
			data,
			units: 'metric',
			width: 380
		});
		expect(container.querySelectorAll('rect.skip').length).toBe(2);
		// New snow: 6 measured days drawn, 8 forecast.
		expect(container.querySelectorAll('path.obs').length).toBe(6);
		expect(container.querySelectorAll('path.fc').length).toBe(8);
		let text = container.textContent?.replace(/\s+/g, ' ');
		expect(text).toMatch(/as settled snow \(8:1\)/);
		expect(stat(container, 'Lean')).toBe('−1cm/day');
		expect(stat(container, 'Days scored')).toBe('6');
		expect(text).toMatch(/2 days \(2 with no snowpack on the ground\) can't be measured/);
		expectMarksInside(container);
		await fireEvent.click(getByRole('button', { name: 'Precipitation' }));
		expect(container.querySelectorAll('path.obs').length).toBe(8);
		expect(stat(container, 'Typical miss')).toBe('4.0mm/day');
		expect(stat(container, 'Lean')).toBe('+3.0mm/day');
		text = container.textContent?.replace(/\s+/g, ' ');
		expect(text).toMatch(/Rain and melted snow in the station’s gauge/);
	});

	it('checks the gauge alone while there is no snowpack', () => {
		const data = {
			...scores(true),
			n_days: 0,
			n_water_days: 8,
			skipped_bare: 8,
			rows: [],
			water_rows: [
				{ source: 'cons', n: 8, bias_mm: 20, mae_mm: 21, hits: 0, misses: 0, false_alarms: 3 }
			]
		};
		data.pairs = data.pairs.map((p) => ({ ...p, skip: 'bare' as const, observed_water_mm: 5 }));
		const { container, queryByRole } = render(MeasuredVsForecast, {
			data,
			units: 'imperial',
			width: 380
		});
		expect(queryByRole('button', { name: 'New snow' })).toBeNull();
		expect(stat(container, 'Typical miss')).toBe('0.83in/day');
		expect(stat(container, 'Lean')).toBe('+0.79in/day');
		expect(container.querySelectorAll('rect.skip').length).toBe(0); // no depth chart
	});

	it('leads with the forecast at the station once it has a week of days', () => {
		const withStation = (n: number) => {
			const data = scores(true);
			data.rows.push(
				{
					source: 'cons_settled',
					n: 8,
					bias_cm: 5,
					mae_cm: 6,
					hits: 0,
					misses: 0,
					false_alarms: 0
				},
				{ source: 'stn_settled', n, bias_cm: 0, mae_cm: 1, hits: 0, misses: 0, false_alarms: 0 }
			);
			data.water_rows = [
				{ source: 'cons', n: 8, bias_mm: 6, mae_mm: 7, hits: 0, misses: 0, false_alarms: 0 },
				{ source: 'stn_cons', n, bias_mm: 0.2, mae_mm: 2, hits: 0, misses: 0, false_alarms: 0 }
			];
			data.pairs = data.pairs.map((p) => ({
				...p,
				cons_settled_cm: 20,
				stn_settled_cm: 5,
				observed_water_mm: 10,
				cons_water_mm: 30,
				stn_water_mm: 12
			}));
			return data;
		};
		const tallest = (container: HTMLElement) =>
			Math.max(...[...container.querySelectorAll('.tick')].map((t) => Number(t.textContent) || 0));
		// Six days at the station: not yet; the mid band's 20 cm sets the scale.
		const a = render(MeasuredVsForecast, { data: withStation(6), units: 'metric', width: 380 });
		let text = a.container.textContent?.replace(/\s+/g, ' ');
		expect(text).toMatch(/forecast for mid-mountain, as settled snow \(8:1\)/);
		expect(stat(a.container, 'Typical miss')).toBe('6cm/day');
		expect(tallest(a.container)).toBeGreaterThanOrEqual(20);
		cleanup();
		// A week: the forecast for the station's own elevation.
		const b = render(MeasuredVsForecast, { data: withStation(7), units: 'metric', width: 380 });
		text = b.container.textContent?.replace(/\s+/g, ' ');
		expect(text).toMatch(
			/forecast for the station’s own elevation \(1,650 m\), as settled snow \(8:1\)/
		);
		expect(stat(b.container, 'Typical miss')).toBe('1cm/day');
		expect(stat(b.container, 'Lean')).toBe('None');
		expect(tallest(b.container)).toBeLessThan(20);
		expectMarksInside(b.container);
	});

	it('says so while loading, after an error, and without a station', () => {
		const a = render(MeasuredVsForecast, { data: null, units: 'metric', load: 'loading' });
		expect(a.container.textContent).toMatch(/Loading/);
		cleanup();
		const b = render(MeasuredVsForecast, { data: null, units: 'metric', load: 'error' });
		expect(b.getByRole('alert')).toBeTruthy();
		cleanup();
		const c = render(MeasuredVsForecast, { data: null, units: 'metric' });
		expect(c.container.textContent).toMatch(/needs a snow station/);
	});
});
