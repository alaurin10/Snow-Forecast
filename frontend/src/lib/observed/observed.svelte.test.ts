// The Observed tab: what happened (the storm's big number, its tiles and the last seven
// days beside the forecast), the storm timeline, the snow now, how the forecast did, the
// station's charts and the measured-vs-forecast bars inside their plots, and what the
// server found nearby.
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import crystal from '../fixtures/crystal.json';
import whistler from '../fixtures/whistler.json';
import type { NearbyOut, Snapshot, VerificationOut } from '../types.gen';
import { expectMarksInside } from '../charts/__tests__/marks';
import { stationRead } from './read';
import ForecastCheck from './ForecastCheck.svelte';
import SnowpackDetail from './SnowpackDetail.svelte';
import MeasuredVsForecast from './MeasuredVsForecast.svelte';
import NearbyStations from './NearbyStations.svelte';
import FieldReports from './FieldReports.svelte';
import ObservedTab from './ObservedTab.svelte';

afterEach(cleanup);

const us = crystal as unknown as Snapshot;
const bc = whistler as unknown as Snapshot;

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

describe('the last 30 days', () => {
	it('charts depth, new snow and temperature on one time axis, and switches to snow water', async () => {
		const station = structuredClone(us.snotel!);
		station.daily = station.daily.map((d) => ({ ...d, tmin_c: -6, tmax_c: 1 }));
		const { container, getByText, getByRole } = render(SnowpackDetail, {
			read: stationRead(station, 'imperial'),
			units: 'imperial',
			width: 380
		});
		expect(getByText('Snow depth')).toBeTruthy();
		expect(getByText('New snow each day')).toBeTruthy();
		expect(getByText('Low and high temperature')).toBeTruthy();
		expect(container.querySelectorAll('rect.day').length).toBe(30);
		expectMarksInside(container);
		await fireEvent.click(getByRole('button', { name: 'Snow water' }));
		expect(getByText('Snow water', { selector: '.title' })).toBeTruthy();
		expect(container.textContent).not.toMatch(/Snow depth/);
	});

	it('counts new snow as each day’s depth gain, never a loss', () => {
		const station = structuredClone(us.snotel!);
		const depths = [10, 25, 20, 20, 32];
		station.daily = depths.map((d, i) => ({
			date: `2026-11-0${i + 1}`,
			depth_cm: d,
			swe_mm: d * 3,
			temp_c: -2,
			precip_mm: 0
		}));
		station.depth_cm = 30; // settled a little since this morning
		const { container } = render(SnowpackDetail, {
			read: stationRead(station, 'metric'),
			units: 'metric',
			width: 380
		});
		// 15 cm, then two days of settling, then 12 cm: two bars, 27 cm in all.
		expect(container.querySelectorAll('path.bar').length).toBe(2);
		expect(container.textContent).toMatch(/27 cm total/);
		// No temperatures reported: no temperature chart.
		expect(container.textContent).not.toMatch(/Low and high temperature/);
		expectMarksInside(container);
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

const station = (id: string, name: string, elev: number | null, depth: number, km: number) => ({
	distance_km: km,
	station: {
		id,
		name,
		network: 'snotel' as const,
		lat: 47,
		lon: -121,
		elev_m: elev,
		obs_time: '2026-11-04T20:00+00:00',
		depth_cm: depth,
		change24_cm: depth > 50 ? 8 : -2,
		daily: [],
		url: `https://example.org/${id}`
	}
});

const nearby = (over: Partial<NearbyOut> = {}): NearbyOut => ({
	location_id: 'crystal',
	radius_km: 60,
	stations_at: '2026-11-04T20:00:00+00:00',
	stations: [
		station('642:WA:SNTL', 'Morse Lake', 1650, 80, 3),
		station('1:WA:SNTL', 'High Camp', 2000, 120, 12),
		station('2:WA:SNTL', 'Low Flat', 1000, 20, 30),
		station('3:WA:SNTL', 'Unsurveyed', null, 40, 8)
	],
	reports_at: '2026-11-04T20:00:00+00:00',
	reports_days: 14,
	reports: [],
	...over
});

describe('snow by elevation', () => {
	it('plots each station by its height and depth, with the location’s elevations across', () => {
		const { container, getByText } = render(NearbyStations, {
			data: nearby(),
			bands: us.bands,
			own: '642:WA:SNTL',
			units: 'metric',
			width: 380
		});
		// Three stations with a height; the unsurveyed one is only in the table.
		expect(container.querySelectorAll('circle.dot').length).toBe(3);
		expect(container.querySelectorAll('circle.dot.own').length).toBe(1);
		expect(container.querySelectorAll('line.band').length).toBe(3);
		expect(container.textContent).toMatch(/Morse Lake: 80 cm at 1,650 m/);
		expectMarksInside(container);
		// Every station in the table, highest first.
		const names = [...container.querySelectorAll('tbody th')].map((th) =>
			th.textContent?.replace(/\s+/g, ' ').trim()
		);
		expect(names).toEqual(['High Camp', 'Morse Lake this location’s', 'Low Flat', 'Unsurveyed']);
		expect(getByText('All 4 stations')).toBeTruthy();
		expect(container.querySelector('details.list')?.hasAttribute('open')).toBe(false);
		expect(getByText('Morse Lake', { selector: 'a' }).getAttribute('href')).toBe(
			'https://example.org/642:WA:SNTL'
		);
	});

	it('says when none is near, and when the list has not arrived', () => {
		const a = render(NearbyStations, {
			data: nearby({ stations: [] }),
			bands: us.bands,
			units: 'imperial'
		});
		expect(a.container.textContent).toMatch(/No snow station is reporting within 37 mi/);
		cleanup();
		const b = render(NearbyStations, {
			data: nearby({ stations: [], stations_at: null }),
			bands: us.bands,
			units: 'imperial'
		});
		expect(b.container.textContent).toMatch(/next hourly check/);
		cleanup();
		const c = render(NearbyStations, {
			data: null,
			load: 'error',
			bands: us.bands,
			units: 'metric'
		});
		expect(c.getByRole('alert')).toBeTruthy();
	});
});

const report = {
	distance_km: 5,
	report: {
		id: 'a1',
		title: 'Whumpfing at treeline',
		time: '2026-11-03T19:00+00:00',
		region: 'Sea to Sky',
		kinds: ['snowpack', 'quick'],
		images: 2,
		url: 'https://avalanche.ca/mountain-information-network/submissions/a1'
	}
};

describe('field reports', () => {
	it('links each report and names what it holds', () => {
		const { getByText, container } = render(FieldReports, {
			data: nearby({ reports: [report] }),
			units: 'metric'
		});
		expect(getByText('Whumpfing at treeline').getAttribute('href')).toBe(report.report.url);
		expect(container.textContent).toMatch(/5 km away · Sea to Sky · 2 photos/);
		expect(getByText('Snowpack')).toBeTruthy();
		expect(container.textContent).toMatch(/not\s+checked/);
	});

	it('never links anything but http(s)', () => {
		const bad = { ...report, report: { ...report.report, url: 'javascript:alert(1)' } };
		const { container } = render(FieldReports, {
			data: nearby({ reports: [bad] }),
			units: 'metric'
		});
		expect(container.querySelectorAll('a').length).toBe(0);
	});
});

describe('observed tab', () => {
	it('leads with the snow station on the mountain, and shows no card with nothing in it', () => {
		const { container } = render(ObservedTab, {
			snap: us,
			scores: scores(true),
			nearby: nearby(),
			units: 'metric',
			width: 380
		});
		const headings = [...container.querySelectorAll('h2')].map((h) => h.textContent?.trim());
		// No past in this snapshot: no chart and no table, only the station's cards.
		expect(headings).toEqual([
			expect.stringMatching(/^How the forecast did/),
			'The last 30 days',
			'Forecast check, day by day',
			'Snow by elevation'
		]);
		// Morse Lake is on the mountain: nothing is folded away.
		expect(container.querySelector('details.nearest')).toBeNull();
		// Without a forecast check yet, its cards wait.
		cleanup();
		const early = render(ObservedTab, {
			snap: us,
			scores: null,
			nearby: nearby({ stations: [] }),
			units: 'metric',
			width: 380
		});
		expect(early.queryByRole('heading', { name: /How the forecast did/ })).toBeNull();
		expect(early.queryByRole('heading', { name: 'Snow by elevation' })).toBeNull();
	});

	it('shows field reports in Canada even when there are none, elsewhere only when one is near', () => {
		const canada = render(ObservedTab, {
			snap: bc,
			scores: null,
			nearby: nearby(),
			units: 'metric',
			width: 380
		});
		expect(canada.getByRole('heading', { name: 'Field reports nearby' })).toBeTruthy();
		expect(canada.container.textContent).toMatch(/No reports within 60 km in the last 14 days/);
		cleanup();
		const states = render(ObservedTab, {
			snap: us,
			scores: null,
			nearby: nearby(),
			units: 'metric',
			width: 380
		});
		expect(states.queryByRole('heading', { name: 'Field reports nearby' })).toBeNull();
		cleanup();
		const near = render(ObservedTab, {
			snap: us,
			scores: null,
			nearby: nearby({ reports: [report] }),
			units: 'metric',
			width: 380
		});
		expect(near.getByRole('heading', { name: 'Field reports nearby' })).toBeTruthy();
	});
});

describe('observed tab, by elevation', () => {
	const DAYS = ['2026-11-27', '2026-11-28', '2026-11-29', '2026-11-30', '2026-12-01', '2026-12-02'];
	const withPast = (): Snapshot => ({
		...bc,
		now: '2026-12-03T12:00-08:00',
		bands: bc.bands.map((b, i) => {
			const t = [...DAYS, '2026-12-03']
				.flatMap((d) =>
					Array.from({ length: 24 }, (_, h) => `${d}T${String(h).padStart(2, '0')}:00-08:00`)
				)
				.filter((x) => x < '2026-12-03T12:00');
			const n = t.length;
			return {
				...b,
				past: {
					...b.hourly,
					t,
					// 1 cm an hour on 29 Nov at every band; rain at the base on 1 Dec.
					snow_cm: t.map((x) => (x.startsWith('2026-11-29') ? 1 : 0)),
					rain_mm: t.map((x) => (i === 0 && x.startsWith('2026-12-01') ? 0.5 : 0)),
					temp_c: t.map((x) => (i === 0 && x.startsWith('2026-12-01') ? 2 : -4)),
					wind_kmh: Array(n).fill(10),
					gust_kmh: Array(n).fill(20),
					wdir: Array(n).fill(200),
					cloud: Array(n).fill(50),
					is_day: Array(n).fill(1),
					snow_level_m: Array(n).fill(null)
				},
				past_depth: [
					{ date: '2026-11-26', depth_cm: 40 + 30 * i, src: 'caldas' },
					{ date: '2026-12-03', depth_cm: 60 + 30 * i, src: 'caldas' }
				]
			};
		})
	});

	it('shows every elevation, highest first, by day, with the ground at the end', () => {
		const { container } = render(ObservedTab, {
			snap: withPast(),
			scores: null,
			nearby: nearby(),
			units: 'metric',
			width: 380
		});
		const headings = [...container.querySelectorAll('h2')].map((h) => h.textContent?.trim());
		expect(headings.slice(0, 2)).toEqual(['Last 7 days', 'By elevation']);
		const table = container.querySelector('section.be')!;
		const heads = [...table.querySelectorAll('.dh')].map((d) => d.textContent?.trim());
		expect(heads).toEqual(['Fri', 'Sat', 'Sun', 'Mon', 'Tue', 'Wed', 'Today', 'Ground']);
		const rows = [...table.querySelectorAll('.row')];
		expect(rows.map((r) => r.querySelector('.lab b')?.textContent)).toEqual([
			'Peak',
			'Roundhouse',
			'Village'
		]);
		const base = rows[2];
		expect([...base.querySelectorAll('.cell .amt')].map((c) => c.textContent)).toEqual([
			'0',
			'0',
			'24',
			'0',
			'0',
			'0',
			'0'
		]);
		const cells = base.querySelectorAll('.cell');
		expect(cells[4].classList.contains('wet')).toBe(true);
		expect(cells[4].querySelector('.dot')).toBeTruthy();
		expect(cells[6].classList.contains('today')).toBe(true);
		expect(base.querySelector('.ground .amt')?.textContent).toBe('60');
		expect(base.querySelector('.ground .rn')?.textContent).toBe('+20');
		// Every cell keeps the same rows (amount and rain), wet or not.
		expect([...table.querySelectorAll('.cell')].every((c) => c.querySelector('.rn'))).toBe(true);
	});

	it('picks a band and reads its day on the chart when a cell is tapped', async () => {
		const picked: string[] = [];
		const { container } = render(ObservedTab, {
			snap: withPast(),
			scores: null,
			nearby: nearby(),
			units: 'metric',
			onband: (b: string) => picked.push(b),
			width: 380
		});
		const summit = container.querySelectorAll('section.be .row')[0];
		await fireEvent.click(summit.querySelectorAll('.cell')[2]);
		expect(picked).toEqual(['summit']);
		expect(container.querySelector('.rwhen')?.textContent).toMatch(/^Sun .* · Noon$/);
	});
});

describe('observed tab for a spot', () => {
	it('shows no sentence where there is nothing yet', () => {
		const { container } = render(ObservedTab, {
			snap: { ...us, snotel: null },
			scores: null,
			nearby: null,
			nearbyLoad: 'ready',
			units: 'metric',
			spot: true,
			width: 380
		});
		expect(container.textContent).not.toContain('has no station of its own');
		expect(container.querySelector('section.be')).toBeNull();
		expect(container.textContent).not.toContain('Manage page');
	});
});
