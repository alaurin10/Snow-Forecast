// Ski areas' and avalanche centers' weather stations: their dots on the map, and the card
// that reads any of the last 48 hours in the same four figures.
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import ResortStationCard from './ResortStationCard.svelte';
import {
	hourAt,
	linePath,
	midnights,
	nearest,
	readings,
	resortGeojson,
	stationTempColor
} from './resort';
import { targetKey, tapTargets } from './here';
import type { ResortStation } from '../types.gen';

afterEach(cleanup);

const FROM = '2026-12-18T22:00+00:00'; // 2 PM on Friday in Washington
const N = 49;
const all = (v: number | null) => Array<number | null>(N).fill(v);

const station = (over: Partial<ResortStation> = {}): ResortStation => ({
	id: 'CMT69',
	name: 'Crystal Summit',
	network: 'Northwest Avalanche Center',
	lat: 46.935,
	lon: -121.5,
	elev_m: 2082,
	tz: 'America/Los_Angeles',
	obs_time: '2026-12-20T22:00+00:00',
	temp_c: -5.6,
	humidity: 96,
	wind_kmh: 40,
	gust_kmh: 73,
	wind_dir: 230,
	hourly: {
		temp_c: Array.from({ length: N }, (_, i) => (i === 10 ? null : -12 + i / 4)),
		humidity: all(90),
		wind_kmh: all(20),
		gust_kmh: all(45),
		wind_dir: all(270)
	},
	url: 'https://www.weather.gov/wrh/timeseries?site=CMT69',
	...over
});

describe('resort stations on the map', () => {
	it('are dots in their temperature’s colour, labelled with it', () => {
		const d = {
			generated_at: 'x',
			hours_from: FROM,
			stations: [station(), station({ temp_c: null }), station({ temp_c: 0 })]
		};
		const f = resortGeojson(d, 'imperial').features;
		expect(f.map((x) => x.properties!.label)).toEqual(['22°', '', '32°']);
		expect(resortGeojson(d, 'metric').features[0].properties!.label).toBe('-6°');
		expect(f[0].geometry).toEqual({ type: 'Point', coordinates: [-121.5, 46.935] });
		expect(f[1].properties!.color).toBe('#8a8f98');
		expect(stationTempColor(-10)).not.toBe(stationTempColor(5));
	});

	it('come first under a tap, with the spot a chip after', () => {
		const t = tapTargets({ resort: station(), spot: true });
		expect(t.map((x) => x.chip)).toEqual(['Weather', 'This spot']);
		expect(targetKey(t[0])).toBe('w:CMT69');
	});

	it('read any hour, on the station’s own clock', () => {
		const s = station();
		expect(readings(s, null).temp_c).toBe(-5.6);
		expect(readings(s, 0)).toMatchObject({ temp_c: -12, wind_kmh: 20, wind_dir: 270 });
		expect(readings(s, 10).temp_c).toBeNull();
		expect(hourAt(FROM, 0, s.tz)).toBe('Fri 2 PM');
		expect(midnights(FROM, N, s.tz)).toEqual([
			{ i: 10, day: 'Sat' },
			{ i: 34, day: 'Sun' }
		]);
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

describe('the resort station card', () => {
	const figures = (c: HTMLElement) =>
		[...c.querySelectorAll('dd.v')].map((e) => e.textContent!.replace(/\s+/g, ' ').trim());

	it('shows now, and another hour in the same places', async () => {
		const { container, getByRole, getByText } = render(ResortStationCard, {
			station: station(),
			from: FROM,
			units: 'metric' as const
		});
		expect(figures(container)).toEqual(['-6°C', '96%', '40 km/h SW', '73 km/h']);
		expect(getByText(/Northwest Avalanche Center · 2,080 m/)).toBeTruthy();
		const s = getByRole('slider', { name: 'Last 48 hours' });
		await fireEvent.keyDown(s, { key: 'Home' });
		expect(figures(container)).toEqual(['-12°C', '90%', '20 km/h W', '45 km/h']);
		expect(getByText('Fri 2 PM')).toBeTruthy();
		await fireEvent.keyDown(s, { key: 'Escape' });
		expect(figures(container)[0]).toBe('-6°C');
		expect(getByRole('link').getAttribute('href')).toContain('site=CMT69');
	});

	it('says – for what the station doesn’t measure, in the same slots', () => {
		const full = render(ResortStationCard, {
			station: station(),
			from: FROM,
			units: 'imperial' as const
		});
		const shape = (c: HTMLElement) =>
			[...c.querySelectorAll('.mp-stat, svg, .head')].map((e) => e.getAttribute('height') ?? '');
		const a = shape(full.container);
		full.unmount();
		const { container } = render(ResortStationCard, {
			station: station({
				humidity: null,
				wind_kmh: null,
				gust_kmh: null,
				wind_dir: null,
				hourly: {
					...station().hourly,
					wind_kmh: all(null),
					gust_kmh: all(null),
					wind_dir: all(null)
				}
			}),
			from: FROM,
			units: 'imperial' as const
		});
		expect(figures(container)).toEqual(['22°F', '–', '–', '–']);
		expect(shape(container)).toEqual(a);
		expect(container.innerHTML).not.toMatch(/NaN|Infinity/);
	});
});
