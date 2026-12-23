// The mountain's weather stations on the Observed tab: their hours on the tab's five days,
// each day in a few numbers, and the chart with its rows.
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import MountainWeather from './MountainWeather.svelte';
import {
	datesTo,
	dayCells,
	readAt,
	shortName,
	SLOTS,
	slotsOf,
	spread,
	viewsOf,
	weatherLines
} from './weather';
import type { NearbyResort } from '../types.gen';

afterEach(cleanup);

const NOW = '2026-11-04T10:00-08:00';
const FROM = '2026-10-31T07:00+00:00'; // midnight on Saturday in Washington, still on PDT
const N = 107; // to 10 AM on Wednesday: 4 days, the extra hour and 10 hours
const TZ = 'America/Los_Angeles';
const all = (v: number | null) => Array<number | null>(N).fill(v);

function near(name: string, elev_m: number, over: object = {}, hourly: object = {}): NearbyResort {
	return {
		distance_km: 1,
		station: {
			id: name,
			name,
			network: 'Northwest Avalanche Center',
			kind: 'mountain',
			lat: 46.9,
			lon: -121.5,
			elev_m,
			tz: TZ,
			obs_time: '2026-11-04T17:00+00:00',
			temp_c: -5,
			humidity: null,
			wind_kmh: null,
			gust_kmh: null,
			wind_dir: null,
			hourly: {
				temp_c: Array.from({ length: N }, (_, i) => -10 + i / 10),
				humidity: all(null),
				wind_kmh: all(null),
				gust_kmh: all(null),
				wind_dir: all(null),
				...hourly
			},
			url: 'https://www.weather.gov/wrh/timeseries?site=X',
			...over
		}
	};
}

describe('hours on the days', () => {
	it('sit on the local clock, over the end of daylight time', () => {
		const dates = datesTo(NOW);
		expect(dates).toEqual(['2026-10-31', '2026-11-01', '2026-11-02', '2026-11-03', '2026-11-04']);
		const s = slotsOf(FROM, N, TZ, dates);
		expect(s[0]).toBe(0);
		// 1 AM comes twice on 1 Nov; from then on every hour is where the clock says.
		expect(s.slice(24, 28)).toEqual([24, 25, 25, 26]);
		expect(s[N - 1]).toBe(4 * 24 + 9);
		expect(slotsOf('2026-10-30T07:00+00:00', 2, TZ, dates)).toEqual([null, null]);
	});

	it('leave the resort’s name out of its stations’', () => {
		expect(shortName('Crystal - Campbell Basin', 'Crystal Mountain')).toBe('Campbell Basin');
		expect(shortName('Crystal Summit', 'Crystal Mountain')).toBe('Summit');
		expect(shortName('Snoqualmie Pass', 'Snoqualmie Pass')).toBe('Snoqualmie Pass');
		expect(shortName('Alpental Base', 'Snoqualmie Pass')).toBe('Alpental Base');
		expect(shortName('Crystal Summit', '')).toBe('Crystal Summit');
	});

	it('make a day’s high and low, or its strongest wind and where from', () => {
		const wind = all(10);
		wind[5] = 42;
		const dir = all(270);
		dir[5] = 225;
		const gust = all(20);
		gust[24] = 90; // the hour up to midnight: Saturday's
		const [l] = weatherLines(
			[near('A', 2000, {}, { wind_kmh: wind, gust_kmh: gust, wind_dir: dir })],
			FROM,
			datesTo(NOW),
			''
		);
		expect(l.v.temp).toHaveLength(SLOTS);
		expect(dayCells(l, 'temp')[0]).toEqual({ top: -7.7, low: -10, from: null });
		expect(dayCells(l, 'wind')[0]).toEqual({ top: 42, low: null, from: 'SW' });
		expect(dayCells(l, 'gust').map((d) => d.top)).toEqual([90, 20, 20, 20, 20]);
		expect(dayCells(l, 'humidity')[0]).toEqual({ top: null, low: null, from: null });
		expect(viewsOf([l]).map((v) => v.id)).toEqual(['temp', 'wind', 'gust']);
	});

	it('are read at the hour or the one beside it', () => {
		expect(readAt([1, null, null, 4], 0)).toBe(0);
		expect(readAt([1, null, null, 4], 1)).toBe(0);
		expect(readAt([1, null, null, 4], 2)).toBe(3);
		expect(readAt([1, null, null, null], 2)).toBeNull();
	});

	it('names beside the lines never sit on each other', () => {
		expect(spread([50, 52, 100], 16, 8, 182)).toEqual([50, 66, 100]);
		expect(spread([180, 181, 182], 16, 8, 182)).toEqual([150, 166, 182]);
	});
});

describe('Mountain weather', () => {
	const props = {
		stations: [
			near(
				'Crystal Summit',
				2082,
				{ wind_kmh: 40, wind_dir: 230 },
				{ wind_kmh: all(30), wind_dir: all(270) }
			),
			near('Crystal Base', 1384, { temp_c: null })
		],
		from: FROM,
		now: NOW,
		place: 'Crystal Mountain',
		units: 'metric' as const
	};
	const vals = (c: HTMLElement) =>
		[...c.querySelectorAll('.tr:not(.th) .val')].map((e) =>
			e.textContent!.replace(/\s+/g, ' ').trim()
		);

	it('has a line and a row for each station, and reads any hour at all of them', async () => {
		const { container, getByRole } = render(MountainWeather, props);
		expect(container.querySelectorAll('g path')).toHaveLength(2);
		expect(vals(container)).toEqual(['-5 °C', '–']);
		const hour = getByRole('slider', { name: 'Hour' });
		await fireEvent.keyDown(hour, { key: 'Home' });
		expect(vals(container)).toEqual(['-10 °C', '-10 °C']);
		expect(hour.getAttribute('aria-valuetext')).toMatch(/^Sat Midnight: Summit -10 °C, Base/);
		await fireEvent.keyDown(hour, { key: 'Escape' });
		expect(vals(container)).toEqual(['-5 °C', '–']);
	});

	it('switches measure in place, with only the ones somebody measures', async () => {
		const { container, getByRole, queryByRole } = render(MountainWeather, props);
		expect(queryByRole('button', { name: 'Humidity' })).toBeNull();
		await fireEvent.click(getByRole('button', { name: 'Wind' }));
		expect(vals(container)).toEqual(['40 SW', '–']);
		expect(container.querySelectorAll('.tr:not(.th)')).toHaveLength(2);
		expect(container.innerHTML).not.toMatch(/NaN|Infinity/);
	});

	it('picks out a station’s line from its row', async () => {
		const { container, getByRole } = render(MountainWeather, props);
		const row = getByRole('button', { name: /^Summit/ });
		await fireEvent.click(row);
		expect(row.getAttribute('aria-pressed')).toBe('true');
		expect(container.querySelectorAll('g.dim')).toHaveLength(1);
		await fireEvent.click(row);
		expect(container.querySelectorAll('g.dim')).toHaveLength(0);
	});
});
