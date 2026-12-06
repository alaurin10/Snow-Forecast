// The Pressure layer's isobars and its highs and lows, drawn by the map over the coloured
// picture so they stay sharp at any zoom and the labels upright: each frame has a small
// lines file (backend snowwatch/maps/isobars.py) with the isobars every 4 hPa, each
// labelled along its length, and the highs (H) and lows (L) with their central pressure,
// as weather maps show them. Always in hPa (millibars), as weather maps label them.
import type { GeoJSONSource, Map as MlMap } from 'maplibre-gl';

/** A lines file as the server writes it: degrees in hundredths, each line's points
 *  after its first as steps from the one before. */
export interface IsobarsDoc {
	every: number;
	/** [hPa, lon, lat, dlon, dlat, …] */
	lines: number[][];
	/** ["H" or "L", hPa, lon, lat] */
	centres: [string, number, number, number][];
}

export const ISOBARS_SOURCE = 'isobars';
const LINE = 'isobars-line';
const LABEL = 'isobars-label';
const CENTRE = 'isobars-centre';
export const ISOBARS_LAYERS = [LINE, LABEL, CENTRE] as const;

/** A lines file to GeoJSON: each isobar a line with its pressure (`p`), each high and
 *  low a point with its kind (`k`) and pressure. Anything malformed is skipped. */
export function isobarFeatures(doc: IsobarsDoc | null | undefined): GeoJSON.FeatureCollection {
	const features: GeoJSON.Feature[] = [];
	for (const line of doc?.lines ?? []) {
		if (!Array.isArray(line) || line.length < 5 || line.length % 2 === 0) continue;
		const coordinates: [number, number][] = [];
		let x = 0;
		let y = 0;
		for (let i = 1; i < line.length; i += 2) {
			x += line[i];
			y += line[i + 1];
			coordinates.push([x / 100, y / 100]);
		}
		features.push({
			type: 'Feature',
			properties: { p: line[0] },
			geometry: { type: 'LineString', coordinates }
		});
	}
	for (const c of doc?.centres ?? []) {
		if (!Array.isArray(c) || (c[0] !== 'H' && c[0] !== 'L')) continue;
		features.push({
			type: 'Feature',
			properties: { k: c[0], p: c[1] },
			geometry: { type: 'Point', coordinates: [c[2] / 100, c[3] / 100] }
		});
	}
	return { type: 'FeatureCollection', features };
}

const FONT = ['Open Sans Semibold'];
const INK = '#1f2937';
const HALO = 'rgba(255, 255, 255, 0.9)';

/**
 * Show these isobars (null: take them away), placed under `beforeId` like the picture
 * and hidden from `maxzoom` in, where the picture has faded out.
 */
export function setIsobars(
	map: MlMap,
	data: GeoJSON.FeatureCollection | null,
	beforeId?: string,
	maxzoom = 24
): void {
	const src = map.getSource(ISOBARS_SOURCE) as GeoJSONSource | undefined;
	if (!data) {
		for (const id of ISOBARS_LAYERS) if (map.getLayer(id)) map.removeLayer(id);
		if (src) map.removeSource(ISOBARS_SOURCE);
		return;
	}
	if (src) {
		src.setData(data);
		for (const id of ISOBARS_LAYERS) if (map.getLayer(id)) map.setLayerZoomRange(id, 0, maxzoom);
		return;
	}
	const before = beforeId && map.getLayer(beforeId) ? beforeId : undefined;
	map.addSource(ISOBARS_SOURCE, { type: 'geojson', data });
	map.addLayer(
		{
			id: LINE,
			type: 'line',
			source: ISOBARS_SOURCE,
			maxzoom,
			filter: ['==', ['geometry-type'], 'LineString'],
			layout: { 'line-join': 'round', 'line-cap': 'round' },
			paint: {
				'line-color': INK,
				'line-opacity': 0.55,
				'line-width': ['interpolate', ['linear'], ['zoom'], 3, 0.8, 8, 1.5]
			}
		},
		before
	);
	map.addLayer(
		{
			id: LABEL,
			type: 'symbol',
			source: ISOBARS_SOURCE,
			maxzoom,
			filter: ['==', ['geometry-type'], 'LineString'],
			layout: {
				'symbol-placement': 'line',
				'symbol-spacing': 320,
				'text-field': ['to-string', ['get', 'p']],
				'text-font': FONT,
				'text-size': 11,
				'text-max-angle': 35,
				'text-keep-upright': true,
				'text-padding': 4
			},
			paint: { 'text-color': INK, 'text-halo-color': HALO, 'text-halo-width': 1.5 }
		},
		before
	);
	map.addLayer(
		{
			id: CENTRE,
			type: 'symbol',
			source: ISOBARS_SOURCE,
			maxzoom,
			filter: ['==', ['geometry-type'], 'Point'],
			layout: {
				'text-field': [
					'format',
					['get', 'k'],
					{ 'font-scale': 1 },
					'\n',
					{},
					['to-string', ['get', 'p']],
					{ 'font-scale': 0.55 }
				],
				'text-font': FONT,
				'text-size': ['interpolate', ['linear'], ['zoom'], 3, 20, 8, 28],
				'text-line-height': 1,
				'text-allow-overlap': true
			},
			paint: {
				'text-color': ['match', ['get', 'k'], 'H', '#9b1c1c', '#1d3f8a'],
				'text-halo-color': HALO,
				'text-halo-width': 2
			}
		},
		before
	);
}
