// The Observed tab: what happened (the storm's big number, its tiles and the last seven
// days beside the forecast), the storm timeline, the snow now, how the forecast did, the
// station's charts and the measured-vs-forecast bars inside their plots, and what the
// server found nearby.
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import crystal from '../fixtures/crystal.json';
import whistler from '../fixtures/whistler.json';
import type {
	BandOut,
	MountainStation,
	NearbyOut,
	Snapshot,
	Snotel,
	VerificationOut
} from '../types.gen';
import { expectMarksInside } from '../charts/__tests__/marks';
import { stationRead, stormOf, stormSteps } from './read';
import WhatHappened from './WhatHappened.svelte';
import StormTimeline from './StormTimeline.svelte';
import SnowNow from './SnowNow.svelte';
import ForecastCheck from './ForecastCheck.svelte';
import SnowpackDetail from './SnowpackDetail.svelte';
import MeasuredVsForecast from './MeasuredVsForecast.svelte';
import NearbyStations from './NearbyStations.svelte';
import FieldReports from './FieldReports.svelte';
import ObservedTab from './ObservedTab.svelte';
import OnMountain from './OnMountain.svelte';
import { day, roundhouse } from '../fixtures/mountain';
import { stationFit } from './mountain';

afterEach(cleanup);

const us = crystal as unknown as Snapshot;
const bc = whistler as unknown as Snapshot;

/** A station with a storm: Sat 21 … Sat 28 Nov, wet at first, then colder. */
const stormy = (): Snotel => {
	const rows: [number, number, number, number, number][] = [
		// depth cm, swe mm, gauge total mm, low, high
		[30, 80, 200, -6, -2],
		[30, 80, 200, -5, -1],
		[35, 90, 211, 0, 3],
		[38, 105, 228, 0, 3],
		[46, 145, 270, -3, 0],
		[54, 150, 276, -6, -1],
		[54, 150, 276, -7, -2],
		[54, 150, 276, -7, -2]
	];
	return {
		triplet: '642:WA:SNTL',
		name: 'Morse Lake',
		network: 'NRCS SNOTEL',
		elev_m: 1646,
		obs_time: null,
		depth_cm: 54,
		swe_mm: 150,
		change24_cm: 0,
		change72_cm: 8,
		daily: rows.map(([depth, swe, precip, lo, hi], i) => ({
			date: `2026-11-${21 + i}`,
			depth_cm: depth,
			swe_mm: swe,
			precip_mm: precip,
			temp_c: (lo + hi) / 2,
			tmin_c: lo,
			tmax_c: hi
		}))
	};
};
const TODAY = '2026-11-28';

describe('what happened', () => {
	it('leads with the storm’s new snow in one big number and its big idea in a few words', () => {
		const station = stormy();
		const { container, getByRole } = render(WhatHappened, {
			station,
			read: stationRead(station, 'imperial'),
			forecasts: new Map(),
			today: TODAY,
			units: 'imperial'
		});
		expect(getByRole('heading', { level: 2 }).textContent).toBe('What happened · since Sunday');
		expect(container.querySelector('.big')?.textContent?.replace(/\s+/g, '')).toBe('9in');
		expect(container.querySelector('.idea')?.textContent).toBe('Wet storm, then colder');
		const tiles = [...container.querySelectorAll('.tile')].map((t) =>
			t.textContent?.replace(/\s+/g, ' ').trim()
		);
		expect(tiles).toEqual([
			'21 in on the ground +9 this week',
			'3.0 in of water snow and rain',
			'Wed last snow below freezing since'
		]);
		expect(container.textContent).toMatch(/Measured at Morse Lake · 5,400 ft/);
	});

	it('shows the last seven days, each beside what was forecast the evening before', () => {
		const station = stormy();
		const forecasts = new Map([
			['2026-11-24', 20],
			['2026-11-25', 6]
		]);
		const { container } = render(WhatHappened, {
			station,
			read: stationRead(station, 'imperial'),
			forecasts,
			today: TODAY,
			units: 'imperial'
		});
		const days = [...container.querySelectorAll('.strip li')];
		expect(days.length).toBe(7);
		expect(days.at(-1)!.querySelector('.wd')?.textContent).toBe('Today');
		expect(container.querySelector('.legend')?.textContent).toMatch(/Fell\s*Forecast/);
		// A forecast bar beside each day, hidden where the day wasn't checked.
		expect(container.querySelectorAll('.bar.fc').length).toBe(7);
		expect(container.querySelectorAll('.bar.fc:not(.none)').length).toBe(2);
		expect(days[2].querySelector('.sr-only')?.textContent).toBe(
			'Tue: 3.1 in new snow, forecast 7.9 in, rain and snow, high 37°F, low 32°F'
		);
		expect(days[2].querySelector('.temps .warm')?.textContent).toBe('37°');
	});

	it('says when its station is off the mountain, and where it is', () => {
		const { container, getByRole } = render(WhatHappened, {
			station: bc.snotel!,
			read: stationRead(bc.snotel!, 'metric'),
			forecasts: new Map(),
			today: bc.snotel!.daily.at(-1)!.date,
			units: 'metric',
			fit: stationFit(bc.snotel!, bc.bands, 'metric')
		});
		expect(getByRole('heading', { name: /^At the nearest snow station · / })).toBeTruthy();
		expect(container.querySelector('.away')?.textContent).toBe(
			'Callaghan Creek is 14 km from the resort, 830 m below Roundhouse. It can rain there while it snows higher up.'
		);
	});

	it('shows a BC snow pillow', () => {
		const { container } = render(WhatHappened, {
			station: bc.snotel!,
			read: stationRead(bc.snotel!, 'metric'),
			forecasts: new Map(),
			today: bc.snotel!.daily.at(-1)!.date,
			units: 'metric'
		});
		expect(container.textContent).toMatch(/Callaghan Creek/);
		expect(container.querySelectorAll('.strip li').length).toBe(7);
	});
});

describe('storm timeline', () => {
	it('steps through the storm day by day, then what came after', () => {
		const station = stormy();
		const read = stationRead(station, 'imperial');
		const steps = stormSteps(read.days, stormOf(read.days, TODAY), TODAY, 'imperial');
		const { container } = render(StormTimeline, { steps });
		const rows = [...container.querySelectorAll('li')].map((li) => [
			li.querySelector('.when')?.textContent,
			li.querySelector('strong')?.textContent
		]);
		expect(rows).toEqual([
			['Sun', 'Snow'],
			['Mon', 'Rain and snow'],
			['Tue', 'Storm peak'],
			['Wed', 'Snow'],
			['Since', 'Dry and cold']
		]);
		expect(container.querySelectorAll('li')[2].classList.contains('mix')).toBe(true);
		expect(
			[...container.querySelectorAll('li')[2].querySelectorAll('.chip')].map((c) => c.textContent)
		).toEqual(['3 in', '1.7 in water', 'High 37°']);
	});
});

/** A band whose past hours are `hours` of [snow cm, rain mm, °C, gust km/h, snow ratio]. */
const pastBand = (base: BandOut, hours: [number, number, number, number, number][]): BandOut => ({
	...base,
	past: {
		...base.hourly,
		t: hours.map(
			(_, i) =>
				`2026-11-${String(26 + Math.floor(i / 24)).padStart(2, '0')}T${String(i % 24).padStart(2, '0')}:00`
		),
		snow_cm: hours.map((h) => h[0]),
		rain_mm: hours.map((h) => h[1]),
		temp_c: hours.map((h) => h[2]),
		gust_kmh: hours.map((h) => h[3]),
		slr: hours.map((h) => h[4])
	}
});
const hours = (n: number, h: [number, number, number, number, number]) =>
	Array.from({ length: n }, () => h);

describe('the snow now', () => {
	it('gives each elevation a label and its facts, highest first, then the latest report', () => {
		const [base, mid, top] = us.bands;
		const bands = [
			pastBand(base, [...hours(12, [0, 1.5, 3, 20, 8]), ...hours(36, [0, 0, -2, 20, 8])]),
			pastBand(mid, [...hours(24, [1, 0, -3, 30, 9]), ...hours(24, [0, 0, -4, 20, 9])]),
			pastBand(top, [...hours(24, [1.2, 0, -6, 70, 15]), ...hours(24, [0, 0, -7, 40, 15])])
		];
		const { container, getByText } = render(SnowNow, { bands, report, units: 'imperial' });
		const rows = [...container.querySelectorAll('li')].map((li) => [
			li.querySelector('strong')?.textContent,
			[...li.querySelectorAll('.chip')].map((c) => c.textContent)
		]);
		expect(rows).toEqual([
			['Wind-affected', ['11 in new', 'Gusts 43 mph', 'Below freezing']],
			['Dense new snow', ['9 in new', 'Below freezing']],
			['Crust likely', ['Rain Thu', 'Then a freeze']]
		]);
		expect(container.querySelector('.tag')?.textContent).toBe('Estimate');
		expect(getByText('Whumpfing at treeline').getAttribute('href')).toBe(report.report.url);
		expect(container.textContent).toMatch(/Seen Tue · 3 mi away/);
	});

	it('shows nothing without past hours', () => {
		const { container } = render(SnowNow, { bands: us.bands, units: 'imperial' });
		expect(container.querySelector('section')).toBeNull();
	});
});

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
	it('is one page: the answers first, then the detail, nothing folded away', () => {
		const { container } = render(ObservedTab, {
			snap: us,
			scores: scores(true),
			nearby: nearby(),
			units: 'metric',
			width: 380
		});
		const headings = [...container.querySelectorAll('h2')].map((h) => h.textContent?.trim());
		expect(headings[0]).toMatch(/^What happened · /);
		expect(headings.slice(1)).toEqual([
			'Storm timeline',
			// With no verdict yet the card is its plain title (the "since …" comes with one).
			expect.stringMatching(/^How the forecast did/),
			'The last 30 days',
			'Forecast check, day by day',
			'Snow by elevation'
		]);
		// Fine print may fold away inside a card; no card does.
		expect([...container.querySelectorAll('h2')].every((h) => !h.closest('details'))).toBe(true);
	});

	it('estimates the last two days where the location has no station', () => {
		const { container, getByRole, queryByRole } = render(ObservedTab, {
			snap: { ...us, snotel: null },
			scores: null,
			nearby: nearby(),
			units: 'metric',
			width: 380
		});
		expect(container.textContent).toMatch(/No snow station is set/);
		expect(getByRole('heading', { name: 'What happened · last 2 days' })).toBeTruthy();
		expect(getByRole('heading', { name: 'Snow by elevation' })).toBeTruthy();
		expect(queryByRole('heading', { name: /How the forecast did/ })).toBeNull();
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

describe('on the mountain', () => {
	it('shows each station’s week by its elevation, highest first, measured', () => {
		const { container, getByRole } = render(OnMountain, {
			stations: [roundhouse()],
			bands: bc.bands,
			today: '2026-12-03',
			units: 'metric'
		});
		expect(getByRole('heading', { name: 'On the mountain · last 7 days' })).toBeTruthy();
		expect(container.querySelector('.tag')?.textContent).toBe('Measured');
		expect(container.querySelector('.where')?.textContent?.trim()).toBe(
			'Roundhouse · Whistler Roundhouse · 1,840 m'
		);
		expect(container.querySelector('strong')?.textContent).toBe('56 cm of snow, no rain');
		expect(container.querySelector('.chip')?.textContent?.trim()).toBe('101 cm on the ground');
		const cells = [...container.querySelectorAll('.week li')];
		expect(cells.map((c) => c.querySelector('.amt')?.textContent)).toEqual([
			'31',
			'8',
			'2',
			'0',
			'4',
			'9',
			'2'
		]);
		expect(cells[0].querySelector('.sr-only')?.textContent).toBe('Wed: 31 cm of snow');
		expect(container.querySelector('.note')?.textContent).toMatch(
			/Recorded once a day by Environment Canada\. Wed at Whistler Roundhouse not published yet\./
		);
		expect(container.querySelector('a.src')?.getAttribute('href')).toMatch(/StationID=924$/);
	});
});

describe('on the mountain, by depth sensor and between bands', () => {
	const sensor = (): MountainStation => ({
		band: 'mid',
		id: '1085:WA:SNTL',
		name: 'Corral Pass',
		network: 'NRCS SNOTEL',
		elev_m: 1820,
		snow_method: 'sensor',
		distance_km: 4,
		url: null,
		daily: [
			day('2026-11-01', { new_snow_cm: 12, precip_mm: 15, depth_cm: 30, tmax_c: -1 }),
			day('2026-11-02', { new_snow_cm: 0, depth_cm: 40, tmax_c: 2 })
		]
	});
	const hyak = (): MountainStation => ({
		band: null,
		id: 'USC00453859',
		name: 'Hyak',
		network: 'NOAA cooperative observers',
		elev_m: 1100,
		snow_method: 'observer',
		distance_km: 4.5,
		url: null,
		daily: [day('2026-11-02', { new_snow_cm: 5, precip_mm: 6, depth_cm: 10 })]
	});

	it('says how a sensor measures new snow, and names a station between bands by its height', () => {
		const { container } = render(OnMountain, {
			stations: [hyak(), sensor()],
			bands: us.bands,
			today: '2026-11-03',
			units: 'metric'
		});
		const where = [...container.querySelectorAll('.where')].map((w) => w.textContent?.trim());
		expect(where).toEqual(['Mid-mountain · Corral Pass · 1,820 m', 'Hyak · 1,100 m']);
		const cells = [...container.querySelectorAll('.stations > li')][0].querySelectorAll('.week li');
		// A sensor's day with no gain and no gauge: no new snow, not "dry".
		expect(cells[6].querySelector('.sr-only')?.textContent).toBe('Mon: no new snow');
		const note = container.querySelector('.note')?.textContent ?? '';
		expect(note).toMatch(
			/^Recorded once a day by NOAA cooperative observers\. NRCS SNOTEL measure/
		);
		expect(note).toContain('settling makes read low');
	});

	it('leads with the snow station’s card when it is on the mountain, then the others', () => {
		const own: MountainStation = { ...sensor(), id: us.snotel!.triplet, name: 'Morse Lake' };
		const { container } = render(ObservedTab, {
			snap: { ...us, on_mountain: [own, hyak()] },
			scores: null,
			nearby: nearby(),
			units: 'metric',
			width: 380
		});
		const headings = [...container.querySelectorAll('h2')].map((h) => h.textContent?.trim());
		expect(headings[0]).toMatch(/^What happened/);
		expect(headings).toContain('More stations on the mountain · last 7 days');
		const more = container.querySelector('[aria-labelledby="mtn-h"]')!;
		expect(more.textContent).toContain('Hyak');
		expect(more.textContent).not.toContain('Morse Lake');
		// The timeline follows the mid station, the snow station itself: from its own days.
		expect(container.querySelector('[aria-labelledby="storm-h"] .where')?.textContent).toBe(
			'At Morse Lake · 1,650 m'
		);
	});
});

describe('observed tab at a resort with stations of its own', () => {
	const snap = (): Snapshot => ({
		...bc,
		now: '2026-12-03T12:00-08:00',
		on_mountain: [roundhouse()]
	});

	it('leads with the mountain, follows its station through the storm, then the snow station', () => {
		const { container } = render(ObservedTab, {
			snap: snap(),
			scores: null,
			nearby: nearby(),
			units: 'metric',
			width: 380
		});
		const headings = [...container.querySelectorAll('h2')].map((h) => h.textContent?.trim());
		expect(headings[0]).toBe('On the mountain · last 7 days');
		expect(headings[1]).toBe('Storm timeline');
		expect(headings.findIndex((h) => h?.startsWith('At the nearest snow station'))).toBeGreaterThan(
			1
		);
		const timeline = container.querySelector('[aria-labelledby="storm-h"]')!;
		expect(timeline.querySelector('.where')?.textContent).toBe('At Whistler Roundhouse · 1,840 m');
		const titles = [...timeline.querySelectorAll('strong')].map((t) => t.textContent);
		expect(titles).not.toContain('Rain');
		expect(titles).not.toContain('Rain and snow');
	});

	it('names the snow station and how far it is when it is all there is', () => {
		const { container, getByRole } = render(ObservedTab, {
			snap: { ...bc, on_mountain: [] },
			scores: null,
			nearby: nearby(),
			units: 'metric',
			width: 380
		});
		expect(getByRole('heading', { name: /^At the nearest snow station · / })).toBeTruthy();
		const where = container.querySelector('[aria-labelledby="storm-h"] .where');
		expect(where?.textContent).toBe('At Callaghan Creek · 1,020 m · 14 km from the resort');
	});
});

describe('observed tab for a spot', () => {
	it('says a spot has no station of its own, then lists the nearby ones', () => {
		const { container } = render(ObservedTab, {
			snap: { ...us, snotel: null },
			scores: null,
			nearby: null,
			nearbyLoad: 'ready',
			units: 'metric',
			spot: true,
			width: 380
		});
		expect(container.textContent).toContain('has no snow station of its own');
		expect(container.textContent).not.toContain('Manage page');
	});
});
