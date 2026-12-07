// The wind aloft's vectors files, and its flow as still streaks over its colours where
// motion is turned down (./windflow.ts draws it moving otherwise). Each frame has a small
// vectors file (backend snowwatch/maps/layers.py, `vectors_doc`): the wind's east and
// north parts in km/h on a latitude/longitude grid, every 2° round the world (GFS) and
// every 0.25° over the region (RDPS). The map lays the streaks out itself on a grid of
// whole degrees that halves as you zoom in, so they stay where they are while the map pans
// and keep about the same distance apart on screen; each reads the region's fine vectors
// where it has them, else the world's. Each streak follows the flow from its seed, curving
// with it: a fading tail and a bright head where the wind is going, longer, wider and
// brighter the stronger it blows.
import type { ExpressionSpecification, GeoJSONSource, Map as MlMap } from 'maplibre-gl';

/** A vectors file as the server writes it. */
export interface VectorsDoc {
	lat0: number;
	lon0: number;
	dlat: number;
	dlon: number;
	rows: number;
	cols: number;
	u: (number | null)[];
	v: (number | null)[];
}

/** A vectors file ready to read: NaN where it has no wind. */
export interface VectorGrid {
	lat0: number;
	lon0: number;
	dlat: number;
	dlon: number;
	rows: number;
	cols: number;
	u: Float32Array;
	v: Float32Array;
	/** It runs all the way round the world, so longitudes wrap. */
	round: boolean;
}

/** A vectors file as a grid, or null if it's malformed. */
export function toGrid(doc: VectorsDoc | null | undefined): VectorGrid | null {
	if (!doc) return null;
	const { lat0, lon0, dlat, dlon, rows, cols } = doc;
	const nums = [lat0, lon0, dlat, dlon, rows, cols];
	if (!nums.every((x) => typeof x === 'number' && Number.isFinite(x))) return null;
	const n = rows * cols;
	if (rows < 1 || cols < 1 || dlat === 0 || dlon <= 0) return null;
	if (!Array.isArray(doc.u) || !Array.isArray(doc.v) || doc.u.length !== n || doc.v.length !== n)
		return null;
	const f32 = (a: (number | null)[]) =>
		Float32Array.from(a, (x) => (typeof x === 'number' ? x : NaN));
	return {
		lat0,
		lon0,
		dlat,
		dlon,
		rows,
		cols,
		u: f32(doc.u),
		v: f32(doc.v),
		round: Math.abs(cols * dlon - 360) < 1e-6
	};
}

/**
 * The wind `t` of the way from one grid to the next (frames either side of the slider),
 * point by point: one or the other, the nearer, where they aren't laid out alike.
 */
export function lerpGrid(a: VectorGrid, b: VectorGrid, t: number): VectorGrid {
	if (t <= 0) return a;
	if (t >= 1) return b;
	const alike =
		a.rows === b.rows &&
		a.cols === b.cols &&
		a.lat0 === b.lat0 &&
		a.lon0 === b.lon0 &&
		a.dlat === b.dlat &&
		a.dlon === b.dlon;
	if (!alike) return t < 0.5 ? a : b;
	const u = new Float32Array(a.u.length);
	const v = new Float32Array(a.v.length);
	for (let i = 0; i < u.length; i++) {
		u[i] = a.u[i] + (b.u[i] - a.u[i]) * t;
		v[i] = a.v[i] + (b.v[i] - a.v[i]) * t;
	}
	return { ...a, u, v };
}

/**
 * The wind (km/h, east and north) at a point, between the grid's four nearest points;
 * null outside the grid or where any of them has none.
 */
export function sample(g: VectorGrid, lon: number, lat: number): [number, number] | null {
	const fi = (lat - g.lat0) / g.dlat;
	if (fi < 0 || fi > g.rows - 1) return null;
	let fj = (lon - g.lon0) / g.dlon;
	if (g.round) fj = ((fj % g.cols) + g.cols) % g.cols;
	else if (fj < 0 || fj > g.cols - 1) return null;
	const i0 = Math.min(Math.floor(fi), Math.max(0, g.rows - 2));
	const i1 = Math.min(i0 + 1, g.rows - 1);
	const j0 = Math.floor(fj) % g.cols;
	const j1 = g.round ? (j0 + 1) % g.cols : Math.min(j0 + 1, g.cols - 1);
	const wi = fi - i0;
	const wj = fj - Math.floor(fj);
	// A point that counts for nothing (on a grid line) doesn't spoil the rest with its NaN.
	const corners: [number, number][] = [
		[i0 * g.cols + j0, (1 - wi) * (1 - wj)],
		[i0 * g.cols + j1, (1 - wi) * wj],
		[i1 * g.cols + j0, wi * (1 - wj)],
		[i1 * g.cols + j1, wi * wj]
	];
	const at = (a: Float32Array) => {
		let sum = 0;
		for (const [k, w] of corners) if (w > 0) sum += a[k] * w;
		return sum;
	};
	const u = at(g.u);
	const v = at(g.v);
	return Number.isFinite(u) && Number.isFinite(v) ? [u, v] : null;
}

/** About how far apart the streaks start on screen (CSS pixels). */
export const ARROW_PX = 30;
/** No streak where the wind is lighter than this (km/h): it would point anywhere. */
export const CALM_KMH = 5;
/** At most this many streaks (a very wide or tall screen zoomed out). */
const MAX_STREAKS = 2500;
/** Each streak's steps, tail to head, and the share of them upwind of its seed. */
const STEPS = 10;
const TAIL = 0.3;
const round4 = (x: number) => Math.round(x * 1e4) / 1e4;

/** The streaks' grid spacing (degrees) at a zoom: a power of two about ARROW_PX apart. */
export function spacingDeg(zoom: number): number {
	const deg = (ARROW_PX * 360) / (512 * 2 ** zoom);
	return 2 ** Math.round(Math.log2(deg));
}

/** The direction (degrees clockwise from north) a wind with these parts blows towards. */
export const towards = (u: number, v: number) => ((Math.atan2(u, v) * 180) / Math.PI + 360) % 360;

/** A streak's length (in grid spacings) at a speed against the top (0–1): a short dash
 *  in a breeze, a sweep across nearly three in the strongest. */
export const streakLength = (k: number) => 0.6 + 2 * k;

/** A steady jitter (-0.5–0.5) for a grid point, so the streaks don't stand in rows and
 *  each stays where it is while the map pans. */
function jitter(i: number, j: number, salt: number): number {
	let h = Math.imul(i, 374761393) ^ Math.imul(j, 668265263) ^ Math.imul(salt, 2246822519);
	h = Math.imul(h ^ (h >>> 13), 1274126177);
	h ^= h >>> 16;
	return (h >>> 0) / 4294967296 - 0.5;
}

/** The wind at a point from the first grid that has it. */
function windAt(grids: VectorGrid[], lon: number, lat: number): [number, number] | null {
	const wrapped = ((((lon + 180) % 360) + 360) % 360) - 180;
	for (const g of grids) {
		const got = sample(g, wrapped, lat);
		if (got) return got;
	}
	return null;
}

/**
 * Follow the flow from a point, `dist` degrees (as the map draws them, so a degree
 * north is as long on screen as one east) one way (`dir` 1 downwind, -1 upwind), in
 * `steps` steps: the points after the first, stopping where the wind gives out.
 */
function trace(
	grids: VectorGrid[],
	lon: number,
	lat: number,
	dist: number,
	steps: number,
	dir: 1 | -1,
	calm: number
): [number, number][] {
	const out: [number, number][] = [];
	const h = dist / steps;
	let x = lon;
	let y = lat;
	for (let n = 0; n < steps; n++) {
		// The midpoint rule: a half step to read the wind there, then the whole step.
		const w0 = windAt(grids, x, y);
		if (!w0) break;
		const s0 = Math.hypot(w0[0], w0[1]);
		if (s0 < calm / 2) break;
		const c0 = Math.cos((y * Math.PI) / 180);
		const mx = x + ((dir * h) / 2) * (w0[0] / s0);
		const my = y + ((dir * h) / 2) * (w0[1] / s0) * c0;
		const w1 = windAt(grids, mx, my) ?? w0;
		const s1 = Math.hypot(w1[0], w1[1]) || s0;
		const c1 = Math.cos((my * Math.PI) / 180);
		x += dir * h * (w1[0] / s1);
		y += dir * h * (w1[1] / s1) * c1;
		if (y > 85 || y < -85) break;
		out.push([round4(x), round4(y)]);
	}
	return out;
}

/**
 * The streaks for a view (west, south, east, north in degrees; west may be below -180 or
 * east above 180 where the map shows the world more than once): one from each point of
 * the grid of `spacingDeg(zoom)` (nudged a little off it), reading `fine` first then
 * `coarse`. Each runs tail to head along the flow, a little upwind of its seed and the
 * rest down, with `k` its speed against `top` (0–1, for its length, width and
 * brightness) and `r` the way it blows at the seed (degrees).
 */
export function streakFeatures(
	view: [number, number, number, number],
	zoom: number,
	grids: (VectorGrid | null | undefined)[],
	top: number,
	calm = CALM_KMH
): GeoJSON.FeatureCollection {
	const features: GeoJSON.Feature[] = [];
	const use = grids.filter((g): g is VectorGrid => !!g);
	if (!use.length) return { type: 'FeatureCollection', features };
	const [west, south, east, north] = view;
	const s = spacingDeg(zoom);
	// A row and a column beyond the view, so streaks reach in from just off screen.
	const lat0 = Math.max(-84, (Math.ceil(south / s) - 1) * s);
	const lat1 = Math.min(84, north + s);
	// Longitudes once each round the world, however many copies the screen shows.
	const lonFrom = (Math.ceil(west / s) - 1) * s;
	const lonTo = Math.min(east + s, lonFrom + 360 - s);
	const seen = new Set<number>();
	for (let lat = lat0; lat <= lat1; lat += s) {
		for (let lon = lonFrom; lon <= lonTo; lon += s) {
			const wrapped = ((((lon + 180) % 360) + 360) % 360) - 180;
			const i = Math.round(lat / s);
			const j = Math.round(wrapped / s);
			const key = Math.round(wrapped * 1e4) * 1e6 + Math.round(lat * 1e4);
			if (seen.has(key)) continue;
			seen.add(key);
			const x = round4(wrapped + jitter(i, j, 1) * s * 0.8);
			const y = round4(Math.max(-84, Math.min(84, lat + jitter(i, j, 2) * s * 0.8)));
			const got = windAt(use, x, y);
			if (!got) continue;
			const speed = Math.hypot(got[0], got[1]);
			if (speed < calm) continue;
			const k = Math.min(1, speed / top);
			const dist = streakLength(k) * s;
			const back = Math.round(STEPS * TAIL);
			const tail = trace(use, x, y, (dist * back) / STEPS, back, -1, calm).reverse();
			const head = trace(use, x, y, (dist * (STEPS - back)) / STEPS, STEPS - back, 1, calm);
			const coordinates: [number, number][] = [...tail, [x, y], ...head];
			if (coordinates.length < 3) continue;
			features.push({
				type: 'Feature',
				properties: {
					r: Math.round(towards(got[0], got[1])),
					k: Math.round(k * 100) / 100
				},
				geometry: { type: 'LineString', coordinates }
			});
			if (features.length >= MAX_STREAKS) return { type: 'FeatureCollection', features };
		}
	}
	return { type: 'FeatureCollection', features };
}

export const STREAKS_SOURCE = 'wind-streaks';
const SHADOW = 'wind-streaks-shadow';
const STREAKS = 'wind-streaks';
export const STREAKS_LAYERS = [SHADOW, STREAKS] as const;

/** A streak's width (px) by its speed, wider as you zoom in. */
const width = (add: number): ExpressionSpecification => [
	'interpolate',
	['linear'],
	['zoom'],
	2,
	['+', add, ['interpolate', ['linear'], ['get', 'k'], 0, 0.9, 1, 2.4]],
	8,
	['+', add, ['interpolate', ['linear'], ['get', 'k'], 0, 1.3, 1, 3.4]]
];

/**
 * Show these streaks (null: take them away), placed under `beforeId` like the picture
 * and hidden from `maxzoom` in.
 */
export function setStreaks(
	map: MlMap,
	data: GeoJSON.FeatureCollection | null,
	beforeId?: string,
	maxzoom = 24
): void {
	const src = map.getSource(STREAKS_SOURCE) as GeoJSONSource | undefined;
	if (!data) {
		for (const id of STREAKS_LAYERS) if (map.getLayer(id)) map.removeLayer(id);
		if (src) map.removeSource(STREAKS_SOURCE);
		return;
	}
	if (src) {
		src.setData(data);
		for (const id of STREAKS_LAYERS) if (map.getLayer(id)) map.setLayerZoomRange(id, 0, maxzoom);
		return;
	}
	const before = beforeId && map.getLayer(beforeId) ? beforeId : undefined;
	// Line metrics, so each streak can fade along its length, tail to head.
	map.addSource(STREAKS_SOURCE, { type: 'geojson', data, lineMetrics: true, tolerance: 0.2 });
	// A soft dark edge under each, so the white reads over the palest colours too.
	map.addLayer(
		{
			id: SHADOW,
			type: 'line',
			source: STREAKS_SOURCE,
			maxzoom,
			layout: { 'line-join': 'round', 'line-cap': 'round' },
			paint: {
				'line-width': width(1.6),
				'line-blur': 1.2,
				'line-opacity': ['interpolate', ['linear'], ['get', 'k'], 0, 0.5, 1, 0.8],
				'line-gradient': [
					'interpolate',
					['linear'],
					['line-progress'],
					0,
					'rgba(10, 20, 40, 0)',
					0.6,
					'rgba(10, 20, 40, 0.18)',
					1,
					'rgba(10, 20, 40, 0.35)'
				]
			}
		},
		before
	);
	map.addLayer(
		{
			id: STREAKS,
			type: 'line',
			source: STREAKS_SOURCE,
			maxzoom,
			layout: { 'line-join': 'round', 'line-cap': 'round' },
			paint: {
				'line-width': width(0),
				'line-opacity': ['interpolate', ['linear'], ['get', 'k'], 0, 0.6, 1, 1],
				'line-gradient': [
					'interpolate',
					['linear'],
					['line-progress'],
					0,
					'rgba(255, 255, 255, 0)',
					0.45,
					'rgba(240, 248, 255, 0.45)',
					0.85,
					'rgba(255, 255, 255, 0.9)',
					1,
					'rgba(255, 255, 255, 1)'
				]
			}
		},
		before
	);
}
