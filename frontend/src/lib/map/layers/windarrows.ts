// The wind aloft's direction as arrows over its colours. Each frame has a small vectors
// file (backend snowwatch/maps/layers.py, `vectors_doc`): the wind's east and north parts
// in km/h on a latitude/longitude grid, every 2° round the world (GFS) and every 0.25°
// over the region (RDPS). The map lays the arrows out itself on a grid of whole degrees
// that halves as you zoom in, so they stay where they are while the map pans and keep
// about the same distance apart on screen; each reads the region's fine vectors where it
// has them, else the world's. An arrow points the way the wind blows and grows with it.
import type { GeoJSONSource, Map as MlMap } from 'maplibre-gl';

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

/** About how far apart the arrows stand on screen (CSS pixels). */
export const ARROW_PX = 64;
/** No arrow where the wind is lighter than this (km/h): it would point anywhere. */
export const CALM_KMH = 5;
/** At most this many arrows (a very wide or tall screen zoomed out). */
const MAX_ARROWS = 2500;

/** The arrows' grid spacing (degrees) at a zoom: a power of two about ARROW_PX apart. */
export function spacingDeg(zoom: number): number {
	const deg = (ARROW_PX * 360) / (512 * 2 ** zoom);
	return 2 ** Math.round(Math.log2(deg));
}

/** The direction (degrees clockwise from north) a wind with these parts blows towards. */
export const towards = (u: number, v: number) => ((Math.atan2(u, v) * 180) / Math.PI + 360) % 360;

/**
 * The arrows for a view (west, south, east, north in degrees; west may be below -180 or
 * east above 180 where the map shows the world more than once): a point each on the
 * grid of `spacingDeg(zoom)`, reading `fine` first then `coarse`, with `r` the way it
 * blows (degrees) and `k` its speed against `top` (0–1, for its size).
 */
export function arrowFeatures(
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
	const lat0 = Math.max(-85, Math.ceil(south / s) * s);
	const lat1 = Math.min(85, north);
	// Longitudes once each round the world, however many copies the screen shows.
	const lonFrom = Math.ceil(west / s) * s;
	const lonTo = Math.min(east, lonFrom + 360 - s);
	const seen = new Set<number>();
	for (let lat = lat0; lat <= lat1; lat += s) {
		for (let lon = lonFrom; lon <= lonTo; lon += s) {
			const wrapped = ((((lon + 180) % 360) + 360) % 360) - 180;
			const key = Math.round(wrapped * 1e4) * 1e6 + Math.round(lat * 1e4);
			if (seen.has(key)) continue;
			seen.add(key);
			let got: [number, number] | null = null;
			for (const g of use) if ((got = sample(g, wrapped, lat))) break;
			if (!got) continue;
			const speed = Math.hypot(got[0], got[1]);
			if (speed < calm) continue;
			features.push({
				type: 'Feature',
				properties: {
					r: Math.round(towards(got[0], got[1])),
					k: Math.round(Math.min(1, speed / top) * 100) / 100
				},
				geometry: { type: 'Point', coordinates: [wrapped, lat] }
			});
			if (features.length >= MAX_ARROWS) return { type: 'FeatureCollection', features };
		}
	}
	return { type: 'FeatureCollection', features };
}

export const ARROWS_SOURCE = 'wind-arrows';
const ARROWS = 'wind-arrows';
const ICON = 'wind-arrow';

/** An arrow pointing up, white with a dark edge so it reads over every colour. */
function arrowIcon(ratio: number): { width: number; height: number; data: Uint8ClampedArray } {
	const size = Math.round(28 * ratio);
	const c = document.createElement('canvas');
	c.width = c.height = size;
	const ctx = c.getContext('2d')!;
	ctx.scale(size / 28, size / 28);
	ctx.beginPath();
	// A shaft and a head, pointing up, centred.
	ctx.moveTo(14, 2);
	ctx.lineTo(21, 11);
	ctx.lineTo(16.5, 11);
	ctx.lineTo(16.5, 26);
	ctx.lineTo(11.5, 26);
	ctx.lineTo(11.5, 11);
	ctx.lineTo(7, 11);
	ctx.closePath();
	ctx.lineJoin = 'round';
	ctx.lineWidth = 2.2;
	ctx.strokeStyle = 'rgba(17, 24, 39, 0.85)';
	ctx.stroke();
	ctx.fillStyle = '#ffffff';
	ctx.fill();
	const img = ctx.getImageData(0, 0, size, size);
	return { width: size, height: size, data: img.data };
}

/**
 * Show these arrows (null: take them away), placed under `beforeId` like the picture
 * and hidden from `maxzoom` in.
 */
export function setArrows(
	map: MlMap,
	data: GeoJSON.FeatureCollection | null,
	beforeId?: string,
	maxzoom = 24
): void {
	const src = map.getSource(ARROWS_SOURCE) as GeoJSONSource | undefined;
	if (!data) {
		if (map.getLayer(ARROWS)) map.removeLayer(ARROWS);
		if (src) map.removeSource(ARROWS_SOURCE);
		return;
	}
	if (src) {
		src.setData(data);
		if (map.getLayer(ARROWS)) map.setLayerZoomRange(ARROWS, 0, maxzoom);
		return;
	}
	if (!map.hasImage(ICON)) {
		const ratio = Math.min(3, Math.max(1, Math.round(globalThis.devicePixelRatio || 1)));
		map.addImage(ICON, arrowIcon(ratio), { pixelRatio: ratio });
	}
	map.addSource(ARROWS_SOURCE, { type: 'geojson', data });
	map.addLayer(
		{
			id: ARROWS,
			type: 'symbol',
			source: ARROWS_SOURCE,
			maxzoom,
			layout: {
				'icon-image': ICON,
				'icon-rotate': ['get', 'r'],
				'icon-rotation-alignment': 'map',
				'icon-pitch-alignment': 'map',
				'icon-size': ['interpolate', ['linear'], ['get', 'k'], 0, 0.45, 1, 1],
				'icon-allow-overlap': true,
				'icon-ignore-placement': true
			},
			paint: { 'icon-opacity': 0.85 }
		},
		beforeId && map.getLayer(beforeId) ? beforeId : undefined
	);
}
