// Ski areas' and avalanche centers' weather stations on the map (/api/map/resort-stations):
// GeoJSON for their dots, and their hourly readings by the hour. Pure functions.
import type { ResortStation, ResortStationsOut } from '../types.gen';
import type { UnitSystem } from '../units';
import { cToF } from '../units';
import { tempColor } from './precip/totalgl';

/** A dot's colour: the Temperature layer's, or grey when it hasn't said lately. */
export function stationTempColor(c: number | null): string {
	return c === null ? '#8a8f98' : `rgb(${tempColor(c).join(',')})`;
}

/** Each station as a dot in its temperature's colour, labelled with it ("24°"). */
export function resortGeojson(d: ResortStationsOut, units: UnitSystem): GeoJSON.FeatureCollection {
	return {
		type: 'FeatureCollection',
		features: d.stations.map((s, i) => ({
			type: 'Feature',
			id: i,
			properties: {
				i,
				color: stationTempColor(s.temp_c),
				label:
					s.temp_c === null
						? ''
						: `${Math.round(units === 'imperial' ? cToF(s.temp_c) : s.temp_c)}°`
			},
			geometry: { type: 'Point', coordinates: [s.lon, s.lat] }
		}))
	};
}

type Values = Pick<ResortStation, 'temp_c' | 'humidity' | 'wind_kmh' | 'gust_kmh' | 'wind_dir'>;

/** What the station read in the i-th of its hours, or now (null). */
export function readings(s: ResortStation, i: number | null): Values {
	if (i === null) return s;
	const h = s.hourly;
	return {
		temp_c: h.temp_c[i] ?? null,
		humidity: h.humidity[i] ?? null,
		wind_kmh: h.wind_kmh[i] ?? null,
		gust_kmh: h.gust_kmh[i] ?? null,
		wind_dir: h.wind_dir[i] ?? null
	};
}

const GAP_H = 3;

/** A line through hourly readings, over gaps of up to a couple of hours (these stations
 *  often miss one); a longer silence breaks it, and a reading alone is a dot. */
export function linePath(
	v: (number | null)[],
	x: (i: number) => number,
	y: (v: number) => number
): string {
	let d = '';
	let last = -Infinity;
	const at = v.flatMap((q, i) => (q === null ? [] : [i]));
	at.forEach((i, k) => {
		const joined = i - last <= GAP_H;
		const alone = !joined && !(at[k + 1] - i <= GAP_H);
		d += `${joined ? 'L' : 'M'}${x(i).toFixed(1)},${y(v[i]!).toFixed(1)}${alone ? 'h0.01' : ''}`;
		last = i;
	});
	return d;
}

/** The one of `hours` nearest `i`, or null when there are none. */
export function nearest(hours: number[], i: number): number | null {
	return hours.length ? hours.reduce((a, b) => (Math.abs(b - i) < Math.abs(a - i) ? b : a)) : null;
}

const HOUR_MS = 3600_000;
const local = (from: string, i: number, tz: string, o: Intl.DateTimeFormatOptions) =>
	new Date(Date.parse(from) + i * HOUR_MS).toLocaleString('en-US', { timeZone: tz, ...o });

/** "Sun 3 PM": the i-th hour from `from`, on the station's clock. */
export function hourAt(from: string, i: number, tz: string): string {
	return local(from, i, tz, { weekday: 'short', hour: 'numeric' }).replace(',', '');
}

/** The hours that are midnight there, each with the day it starts. */
export function midnights(from: string, n: number, tz: string): { i: number; day: string }[] {
	const out = [];
	for (let i = 0; i < n; i++)
		if (Number(local(from, i, tz, { hour: 'numeric', hourCycle: 'h23' })) === 0)
			out.push({ i, day: local(from, i, tz, { weekday: 'short' }) });
	return out;
}
