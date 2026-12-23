// Weather and snow stations: their dots on the map, and the card whose tiles pick what its
// one chart draws and read any of its hours.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, waitFor } from '@testing-library/svelte';
import type { StationDaysOut, StationNow } from '../types.gen';

const getStationDays = vi.hoisted(() => vi.fn());
vi.mock('../api', () => ({ getStationDays }));

import StationCard from './StationCard.svelte';
import { prefs } from '../prefs.svelte';
import {
	dayBefore,
	extremes,
	hourAt,
	hourTicks,
	linePath,
	metricColor,
	midnights,
	nearest,
	STATION_TILES,
	stationsGeojson,
	sums,
	tappedStations
} from './stations';
import { targetKey, tapTargets } from './here';

beforeEach(() => {
	prefs.setMapStation('temp');
	getStationDays.mockReset();
});
afterEach(cleanup);

const TZ = 'America/Los_Angeles';
const FROM = '2026-12-15T22:00+00:00'; // 2 PM on Tuesday in Washington
const N = 121;
const all = (v: number | null) => Array<number | null>(N).fill(v);

const station = (over: Partial<StationNow> = {}): StationNow => ({
	id: 'CMT69',
	name: 'Crystal Summit',
	network: 'Northwest Avalanche Center',
	kind: 'mountain',
	lat: 46.935,
	lon: -121.5,
	elev_m: 2082,
	obs_time: '2026-12-20T22:00+00:00',
	temp_c: -5.6,
	humidity: 96,
	wind_kmh: 40,
	gust_kmh: 73,
	wind_dir: 230,
	...over
});

const out = (stations: StationNow[]) => ({ generated_at: 'x', stations });

describe('stations on the map', () => {
	it('show the one thing picked, where it is measured', () => {
		const pillow = station({
			kind: 'snow',
			temp_c: null,
			wind_kmh: null,
			depth_cm: 101.6,
			new24_cm: 15.2
		});
		const d = out([station(), pillow, station({ kind: 'home', temp_c: 0, wind_kmh: 0 })]);
		const labels = (m: 'temp' | 'wind' | 'depth' | 'new', u: 'imperial' | 'metric') =>
			stationsGeojson(d, m, u).features.map((f) => f.properties!.label);
		expect(labels('temp', 'imperial')).toEqual(['22°', '32°']);
		expect(labels('temp', 'metric')).toEqual(['-6°', '0°']);
		expect(labels('wind', 'metric')).toEqual(['40', '0']);
		expect(labels('depth', 'imperial')).toEqual(['40″']);
		expect(labels('new', 'imperial')).toEqual(['+6″']);
		expect(labels('new', 'metric')).toEqual(['+15']);
		// The index is the station's own, however many are left out.
		expect(stationsGeojson(d, 'depth', 'metric').features[0].properties!.i).toBe(1);
	});

	it('turn wind into an arrow the way it blows, and a calm into a dot', () => {
		const f = stationsGeojson(
			out([station(), station({ wind_kmh: 0 }), station({ wind_dir: null })]),
			'wind',
			'metric'
		).features.map((x) => x.properties!);
		expect(f.map((p) => p.arrow)).toEqual([true, false, false]);
		expect(f[0].to).toBe(50);
	});

	it('bring a mountain’s own in first and people’s last', () => {
		const kinds = ['mountain', 'snow', 'weather', 'road', 'home'] as const;
		const f = stationsGeojson(out(kinds.map((kind) => station({ kind }))), 'temp', 'metric');
		const by = (k: string) => f.features.map((x) => x.properties![k] as number);
		expect(by('zoom')).toEqual([...by('zoom')].sort((a, b) => a - b));
		expect(by('rank')).toEqual([0, 1, 2, 3, 4]);
	});

	it('are coloured by what they read', () => {
		expect(metricColor('temp', -10)).not.toBe(metricColor('temp', 5));
		expect(metricColor('wind', 5)).not.toBe(metricColor('wind', 65));
		expect(metricColor('new', 0)).not.toBe(metricColor('new', 20));
	});

	it('under one tap: the nearest first, each once, a chip by name', () => {
		const hits = [
			{ i: 7, x: 10, y: 0 },
			{ i: 3, x: 1, y: 1 },
			{ i: 3, x: 1, y: 1 },
			{ i: 9, x: 4, y: 0 }
		];
		expect(tappedStations(hits, { x: 0, y: 0 })).toEqual([3, 9, 7]);
		expect(tappedStations(hits, { x: 0, y: 0 }, 1)).toEqual([3]);
		const t = tapTargets({
			stations: [station(), station({ id: 'B', name: 'Base' })],
			spot: true
		});
		expect(t.map((x) => x.chip)).toEqual(['Crystal Summit', 'Base', 'This spot']);
		expect(targetKey(t[1])).toBe('s:B');
		expect(tapTargets({ stations: [station()], spot: true })[0].chip).toBe('Station');
	});
});

describe('its hours', () => {
	it('are told on the station’s own clock', () => {
		expect(hourAt(FROM, 0, TZ)).toBe('Tue 2 PM');
		expect(midnights(FROM, 49, TZ)).toEqual([
			{ i: 10, day: 'Wed' },
			{ i: 34, day: 'Thu' }
		]);
		expect(hourTicks(FROM, 25, TZ, 6)).toEqual([
			{ i: 4, label: '6p' },
			{ i: 16, label: '6a' },
			{ i: 22, label: '12p' }
		]);
	});

	it('add up to bars that end on the last hour', () => {
		expect(sums([1, 2, null, 4, 5], 2)).toEqual([
			{ from: 0, to: 0, v: 1 },
			{ from: 1, to: 2, v: 2 },
			{ from: 3, to: 4, v: 9 }
		]);
		expect(sums([null, null], 2)[0].v).toBeNull();
	});

	it('say the change over a day, and the highest and lowest', () => {
		const v = all(null);
		v[96] = 50;
		v[120] = 62;
		expect(dayBefore(v, 120)).toBe(12);
		expect(dayBefore(v, 96)).toBeNull();
		expect(extremes([null, 3, 1, 3])).toEqual({ hi: [1, 3], lo: [2, 1] });
		expect(extremes([null])).toBeNull();
	});
});

describe('the plots', () => {
	const line = (v: (number | null)[]) =>
		linePath(
			v,
			(i) => i,
			(q) => q
		);

	it('run over a missed hour or two, and break for a longer silence', () => {
		expect(line([1, null, null, 2])).toBe('M0.0,1.0L3.0,2.0');
		expect(line([1, 1, null, null, null, 2])).toBe('M0.0,1.0L1.0,1.0M5.0,2.0h0.01');
		expect(line([null, null])).toBe('');
	});

	it('are read at the nearest hour that has a reading', () => {
		expect(nearest([2, 9], 4.2)).toBe(2);
		expect(nearest([2, 9], 48)).toBe(9);
		expect(nearest([], 4)).toBeNull();
	});
});

describe('the station card', () => {
	const days = (s: StationNow, hourly: object): StationDaysOut => ({
		hours_from: FROM,
		station: { ...s, tz: TZ, url: 'https://www.weather.gov/wrh/timeseries?site=CMT69', hourly }
	});
	const full = {
		temp_c: Array.from({ length: N }, (_, i) => (i === 100 ? null : -12 + i / 20)),
		humidity: all(90),
		wind_kmh: all(20),
		gust_kmh: all(45),
		wind_dir: all(270)
	};
	const figures = (c: HTMLElement) =>
		[...c.querySelectorAll('.mp-stat .v')].map((e) => e.textContent!.replace(/\s+/g, ' ').trim());
	const subs = (c: HTMLElement) =>
		[...c.querySelectorAll('.mp-stat .sub')].map((e) => e.textContent!.trim());

	it('shows now, and another hour in the same places', async () => {
		const s = station();
		getStationDays.mockResolvedValue(days(s, full));
		const { container, getByRole, getByText, findByRole } = render(StationCard, {
			station: s,
			units: 'metric' as const
		});
		// What it reads now is there at once; its hours come after.
		expect(figures(container)).toEqual(['-6°C', '40km/h', '96%', '–', '–', '–']);
		expect((await findByRole('link')).getAttribute('href')).toContain('site=CMT69');
		expect(getByText(/2,080 m/)).toBeTruthy();
		expect(subs(container).slice(0, 2)).toEqual(['-6° / -7°', 'SW, gusts 73']);
		const hours = getByRole('slider', { name: 'Hour' });
		await fireEvent.keyDown(hours, { key: 'Home' });
		// Two days at first: the chart starts 48 hours back.
		expect(getByText('Fri 2 PM')).toBeTruthy();
		expect(figures(container).slice(0, 3)).toEqual(['-8°C', '20km/h', '90%']);
		expect(subs(container)[1]).toBe('W, gusts 45');
		await fireEvent.keyDown(hours, { key: 'Escape' });
		expect(figures(container)[0]).toBe('-6°C');
		await fireEvent.click(getByRole('button', { name: '5 days' }));
		await fireEvent.keyDown(hours, { key: 'Home' });
		expect(getByText('Tue 2 PM')).toBeTruthy();
		await fireEvent.click(getByRole('button', { name: '2 days' }));
	});

	it('draws the tile picked, and the map follows', async () => {
		const s = station({ id: 'ALL', depth_cm: 120, swe_mm: 400, new24_cm: 12, precip24_mm: 24 });
		const more = {
			...full,
			depth_cm: Array.from({ length: N }, (_, i) => 60 + i / 2),
			swe_mm: all(400),
			precip_mm: all(1)
		};
		getStationDays.mockResolvedValue(days(s, more));
		const { container, getByRole, findByRole } = render(StationCard, {
			station: s,
			units: 'metric' as const
		});
		await findByRole('link');
		expect(subs(container).slice(3)).toEqual(['+12 cm, 24 h', '24 h', '±0 mm, 24 h']);
		const shape = () =>
			[...container.querySelectorAll('.mp-stat, svg, .head')].map((e) => [
				e.tagName,
				e.getAttribute('height')
			]);
		const first = shape();
		for (const t of STATION_TILES) {
			await fireEvent.click(getByRole('button', { name: new RegExp(`^${t.label}`) }));
			expect(shape()).toEqual(first);
			expect(container.innerHTML).not.toMatch(/NaN|Infinity/);
			if (t.id === 'precip') expect(container.querySelectorAll('.bar')).toHaveLength(48);
			else expect(container.querySelector(`.line.${t.id}`)?.getAttribute('d')).toMatch(/^M/);
		}
		await fireEvent.click(getByRole('button', { name: /^Wind/ }));
		expect(prefs.mapStation).toBe('wind');
		expect(container.querySelectorAll('.arrow').length).toBeGreaterThan(10);
		// Humidity isn't on the map: it keeps what it showed.
		await fireEvent.click(getByRole('button', { name: /^Humidity/ }));
		expect(prefs.mapStation).toBe('wind');
	});

	it('has the same tiles with dashes for a station with little to say, or none loaded', async () => {
		prefs.setMapStation('wind');
		getStationDays.mockRejectedValue(new Error('down'));
		const s = station({ id: 'X', humidity: null, wind_kmh: null, gust_kmh: null, wind_dir: null });
		const { container, getByText, getByRole } = render(StationCard, {
			station: s,
			units: 'imperial' as const
		});
		expect(figures(container)).toEqual(['22°F', '–', '–', '–', '–', '–']);
		expect((getByRole('button', { name: /^Wind/ }) as HTMLButtonElement).disabled).toBe(true);
		expect(getByRole('button', { name: /^Temp/ }).getAttribute('aria-pressed')).toBe('true');
		await waitFor(() => expect(getByText('Couldn’t load')).toBeTruthy());
		expect(container.innerHTML).not.toMatch(/NaN|Infinity/);
	});
});
