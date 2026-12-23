// Every weather and snow station on the map (/api/map/weather-stations): GeoJSON for their
// dots, coloured and labelled with one thing they measure, and what the station card needs
// to read and draw their hours. Pure functions.
import type { StationNow, StationsNowOut, WeatherStation } from '../types.gen';
import type { UnitSystem } from '../units';
import { converters } from '../units';
import { TOTAL, type RampStep } from '../radar';
import { depthColor } from './features';
import { tempColor } from './precip/totalgl';
import { WIND } from './weather';

/** What the map's stations show: one at a time. */
export type StationMetric = 'temp' | 'wind' | 'depth' | 'new';
export const STATION_METRICS: { id: StationMetric; label: string }[] = [
	{ id: 'temp', label: 'Temp' },
	{ id: 'wind', label: 'Wind' },
	{ id: 'depth', label: 'Depth' },
	{ id: 'new', label: 'New snow' }
];

const FIELD = {
	temp: 'temp_c',
	wind: 'wind_kmh',
	depth: 'depth_cm',
	new: 'new24_cm'
} as const;

/** From which zoom each kind is drawn: a mountain's own from far out, someone's garden only
 *  close up. And the order they win a place in: a crowd of dots shows the mountain's. */
const FROM_ZOOM = { mountain: 5, snow: 5, weather: 7, road: 8, home: 9 } as const;
const RANK = { mountain: 0, snow: 1, weather: 2, road: 3, home: 4 } as const;

const step = (steps: readonly { from: number; color: string }[], v: number, below: string) =>
	steps.reduce((c, s) => (v >= s.from - 1e-6 ? s.color : c), below);

/** A dot's colour: the same as the map's own layer for it. */
export function metricColor(metric: StationMetric, v: number): string {
	if (metric === 'temp') return `rgb(${tempColor(v).join(',')})`;
	if (metric === 'wind') return step(WIND as RampStep[], v, '#eef2f0');
	if (metric === 'depth') return depthColor(v);
	return step(TOTAL as RampStep[], v, '#c9d1d9');
}

function metricLabel(metric: StationMetric, v: number, units: UnitSystem): string {
	const c = converters(units);
	const whole = (q: number | null) => String(Math.round(q ?? 0) || 0);
	if (metric === 'temp') return `${whole(c.temp(v))}°`;
	if (metric === 'wind') return whole(c.speed(v));
	const s = whole(c.snow(v));
	if (metric === 'depth') return `${s}${units === 'imperial' ? '″' : ''}`;
	return Number(s) > 0 ? `+${s}${units === 'imperial' ? '″' : ''}` : '0';
}

/** The stations that measure `metric`, each a dot in its colour labelled with it; wind that
 *  blows is an arrow the way it goes. */
export function stationsGeojson(
	d: StationsNowOut,
	metric: StationMetric,
	units: UnitSystem
): GeoJSON.FeatureCollection {
	return {
		type: 'FeatureCollection',
		features: d.stations.flatMap((s, i) => {
			const v = s[FIELD[metric]];
			if (v == null) return [];
			const arrow = metric === 'wind' && v >= 1 && s.wind_dir != null;
			return {
				type: 'Feature',
				id: i,
				properties: {
					i,
					color: metricColor(metric, v),
					label: metricLabel(metric, v, units),
					rank: RANK[s.kind],
					zoom: FROM_ZOOM[s.kind],
					arrow,
					to: arrow ? (s.wind_dir! + 180) % 360 : 0
				},
				geometry: { type: 'Point', coordinates: [s.lon, s.lat] }
			};
		})
	};
}

/** The stations under a tap, by their index: the nearest first, and few enough to choose
 *  from. */
export function tappedStations(
	hits: { i: number; x: number; y: number }[],
	at: { x: number; y: number },
	max = 4
): number[] {
	const far = (h: { x: number; y: number }) => Math.hypot(h.x - at.x, h.y - at.y);
	return [...new Set([...hits].sort((a, b) => far(a) - far(b)).map((h) => h.i))].slice(0, max);
}

// ---- The card -------------------------------------------------------------------------

/** What the card shows, a tile each; the one picked fills the chart. */
export type StationTile = 'temp' | 'wind' | 'humidity' | 'depth' | 'precip' | 'swe';
export const STATION_TILES: { id: StationTile; label: string }[] = [
	{ id: 'temp', label: 'Temp' },
	{ id: 'wind', label: 'Wind' },
	{ id: 'humidity', label: 'Humidity' },
	{ id: 'depth', label: 'Snow depth' },
	{ id: 'precip', label: 'Precip' },
	{ id: 'swe', label: 'Snow water' }
];

type Key = keyof WeatherStation['hourly'];
type Values = (number | null)[];
const KEYS: Record<StationTile, Key> = {
	temp: 'temp_c',
	wind: 'wind_kmh',
	humidity: 'humidity',
	depth: 'depth_cm',
	precip: 'precip_mm',
	swe: 'swe_mm'
};

/** One of the station's series, metric, as long as the file's; all null when it doesn't
 *  measure it. */
export function series(s: WeatherStation | null, k: Key, n: number): Values {
	const v = s?.hourly[k];
	return v?.length ? v : Array<number | null>(n).fill(null);
}

/** Which tiles have anything to show: from what it reads now until its hours are in. */
export function measured(s: StationNow, days: WeatherStation | null): Set<StationTile> {
	const now: Record<StationTile, number | null | undefined> = {
		temp: s.temp_c,
		wind: s.wind_kmh ?? s.gust_kmh,
		humidity: s.humidity,
		depth: s.depth_cm,
		precip: s.precip24_mm,
		swe: s.swe_mm
	};
	const any = (k: Key) => !!days?.hourly[k]?.some((v) => v !== null);
	return new Set(
		STATION_TILES.map((t) => t.id).filter(
			(t) => now[t] != null || any(KEYS[t]) || (t === 'wind' && any('gust_kmh'))
		)
	);
}

/** Sums of `size` hours each, ending on the last hour; null where none came in. */
export function sums(v: Values, size: number): { from: number; to: number; v: number | null }[] {
	const out = [];
	for (let to = v.length - 1; to >= 0; to -= size) {
		const from = Math.max(0, to - size + 1);
		const got = v.slice(from, to + 1).filter((q): q is number => q !== null);
		out.unshift({ from, to, v: got.length ? got.reduce((a, b) => a + b, 0) : null });
	}
	return out;
}

/** How much a series rose over the 24 hours to `i`: its last reading by then (within 6 hours)
 *  less the one a day before that (within 3). */
export function dayBefore(v: Values, i: number): number | null {
	const last = (from: number, back: number) => {
		for (let k = from; k >= Math.max(0, from - back); k--) if (v[k] != null) return k;
		return null;
	};
	const a = last(i, 6);
	const b = a === null ? null : last(a - 24, 3);
	return a === null || b === null ? null : v[a]! - v[b]!;
}

/** The highest and lowest of a series, as [hour, value]; null without readings. */
export function extremes(v: Values): { hi: [number, number]; lo: [number, number] } | null {
	let hi: [number, number] | null = null;
	let lo: [number, number] | null = null;
	v.forEach((q, i) => {
		if (q === null) return;
		if (!hi || q > hi[1]) hi = [i, q];
		if (!lo || q < lo[1]) lo = [i, q];
	});
	return hi && lo ? { hi, lo } : null;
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

/** The local clock's ticks: every `every` hours from midnight, "6a", "12p". */
export function hourTicks(
	from: string,
	n: number,
	tz: string,
	every: number
): { i: number; label: string }[] {
	const out = [];
	for (let i = 0; i < n; i++) {
		const h = Number(local(from, i, tz, { hour: 'numeric', hourCycle: 'h23' })) % 24;
		if (h % every === 0 && h !== 0) out.push({ i, label: `${h % 12 || 12}${h < 12 ? 'a' : 'p'}` });
	}
	return out;
}
