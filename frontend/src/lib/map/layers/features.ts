// Weather and snow stations, field reports and ATES ratings on the map: one GeoJSON source each,
// added when first switched on and shown or hidden after that.
import type {
	ExpressionSpecification,
	GeoJSONSource,
	LayerSpecification,
	Map as MlMap
} from 'maplibre-gl';
import { ATES } from '../features';
import { GEOJSON_ZOOM } from '../style';

export const STATION_LAYERS = ['stations', 'station-arrows', 'station-labels'];
export const REPORT_LAYERS = ['reports'];
export const ATES_LAYERS = ['ates-fill', 'ates-line'];
/** Layers a tap opens something for: a station's or a report's sheet. */
export const TAP_LAYERS = ['stations', 'station-arrows', 'reports'];

const vis = (on: boolean) => (on ? 'visible' : 'none') as 'visible' | 'none';

/** The data each source was last given, so the same data isn't sent to the map again. */
const sent = new WeakMap<MlMap, Map<string, GeoJSON.FeatureCollection>>();

function source(map: MlMap, id: string, data: GeoJSON.FeatureCollection): boolean {
	let had = sent.get(map);
	if (!had) sent.set(map, (had = new Map()));
	const src = map.getSource(id) as GeoJSONSource | undefined;
	if (src) {
		if (had.get(id) !== data) src.setData(data);
		had.set(id, data);
		return false;
	}
	map.addSource(id, { type: 'geojson', data, maxzoom: GEOJSON_ZOOM });
	had.set(id, data);
	return true;
}

function show(map: MlMap, ids: string[], on: boolean) {
	for (const id of ids) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', vis(on));
}

/** Wind as an arrow (the style has no sprite: made here, asked for by the map when it first
 *  needs it), pointing up, to be turned the way the wind goes. */
export const WIND_ARROW = 'sw-wind-arrow';
export function windArrow(): { width: number; height: number; data: Uint8Array } {
	const size = 48;
	// Point, right barb, notch, left barb.
	const p = [
		[24, 7],
		[37, 39],
		[24, 32],
		[11, 39]
	];
	const data = new Uint8Array(size * size * 4);
	for (let y = 0; y < size; y++) {
		for (let x = 0; x < size; x++) {
			let inside = false;
			let near = Infinity;
			for (let i = 0, j = p.length - 1; i < p.length; j = i++) {
				const [ax, ay] = p[i];
				const [bx, by] = p[j];
				const [px, py] = [x + 0.5, y + 0.5];
				if (ay > py !== by > py && px < ((bx - ax) * (py - ay)) / (by - ay) + ax) inside = !inside;
				const [dx, dy] = [bx - ax, by - ay];
				const f = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)));
				near = Math.min(near, Math.hypot(px - ax - f * dx, py - ay - f * dy));
			}
			// MapLibre's SDF edge is at 192; outward it fades for the halo.
			const v = 192 + (inside ? near : -near) * 24;
			data[(y * size + x) * 4 + 3] = Math.max(0, Math.min(255, Math.round(v)));
		}
	}
	return { width: size, height: size, data };
}

/** Weather and snow stations: dots (arrows for wind) in the colour of what they read, with
 *  the number beside them. A mountain's own come in from far out and win their place. */
export function setStations(
	map: MlMap,
	data: GeoJSON.FeatureCollection | null,
	on: boolean,
	dark: boolean,
	halo: string
) {
	if (data && !map.hasImage(WIND_ARROW))
		map.addImage(WIND_ARROW, windArrow(), { sdf: true, pixelRatio: 2 });
	if (data && source(map, 'stations', data)) {
		const close: ExpressionSpecification = ['>=', ['zoom'], ['get', 'zoom']];
		map.addLayer({
			id: 'stations',
			type: 'circle',
			source: 'stations',
			minzoom: 5,
			filter: ['all', close, ['!', ['get', 'arrow']]],
			layout: { 'circle-sort-key': ['-', ['get', 'rank']] },
			paint: {
				'circle-radius': ['interpolate', ['linear'], ['zoom'], 5, 3.5, 10, 6.5],
				'circle-color': ['get', 'color'],
				'circle-stroke-color': '#1b2433',
				'circle-stroke-width': ['interpolate', ['linear'], ['zoom'], 5, 1, 10, 1.8]
			}
		});
		map.addLayer({
			id: 'station-arrows',
			type: 'symbol',
			source: 'stations',
			minzoom: 5,
			filter: ['all', close, ['get', 'arrow']],
			layout: {
				'icon-image': WIND_ARROW,
				'icon-size': ['interpolate', ['linear'], ['zoom'], 5, 0.62, 10, 1.05],
				'icon-rotate': ['get', 'to'],
				'icon-rotation-alignment': 'map',
				'icon-allow-overlap': true,
				'icon-ignore-placement': true,
				'symbol-sort-key': ['-', ['get', 'rank']]
			},
			paint: {
				'icon-color': ['get', 'color'],
				'icon-halo-color': '#1b2433',
				'icon-halo-width': 1.5
			}
		});
		map.addLayer({
			id: 'station-labels',
			type: 'symbol',
			source: 'stations',
			minzoom: 7,
			filter: close,
			layout: {
				'text-field': ['get', 'label'],
				'text-font': ['Open Sans Semibold'],
				'text-size': ['interpolate', ['linear'], ['zoom'], 7, 11.5, 11, 13.5],
				'text-variable-anchor': ['left', 'right', 'bottom', 'top'],
				'text-radial-offset': 0.8,
				'symbol-sort-key': ['get', 'rank']
			},
			paint: { 'text-halo-width': 1.8 }
		});
	}
	if (map.getLayer('station-labels')) {
		map.setPaintProperty('station-labels', 'text-color', dark ? '#f2f5fa' : '#1b2433');
		map.setPaintProperty('station-labels', 'text-halo-color', halo);
	}
	show(map, STATION_LAYERS, on);
}

/** Field reports as rings in the colour of their most telling kind. */
export function setReports(map: MlMap, data: GeoJSON.FeatureCollection | null, on: boolean) {
	if (data && source(map, 'reports', data)) {
		map.addLayer({
			id: 'reports',
			type: 'circle',
			source: 'reports',
			minzoom: 5,
			paint: {
				// Rings, so they don't read as stations.
				'circle-radius': ['interpolate', ['linear'], ['zoom'], 5, 3, 10, 5],
				'circle-color': '#ffffff',
				'circle-stroke-color': ['get', 'color'],
				'circle-stroke-width': ['interpolate', ['linear'], ['zoom'], 5, 2, 10, 3]
			}
		});
	}
	show(map, REPORT_LAYERS, on);
}

const atesColor = [
	'match',
	['get', 'rating'],
	...Object.entries(ATES).flatMap(([k, v]) => [k, v.color]),
	ATES.unrated.color
] as unknown as ExpressionSpecification;

/** ATES polygons and lines, as the owner's files rate them, under the labels. */
export function setAtes(
	map: MlMap,
	data: GeoJSON.FeatureCollection | null,
	on: boolean,
	beforeId?: string
) {
	if (data && source(map, 'ates', data)) {
		const layers: LayerSpecification[] = [
			{
				id: 'ates-fill',
				type: 'fill',
				source: 'ates',
				filter: ['==', ['geometry-type'], 'Polygon'],
				paint: {
					'fill-color': atesColor,
					'fill-opacity': ['interpolate', ['linear'], ['zoom'], 8, 0.45, 14, 0.28],
					'fill-outline-color': atesColor
				}
			},
			{
				id: 'ates-line',
				type: 'line',
				source: 'ates',
				layout: { 'line-cap': 'round', 'line-join': 'round' },
				paint: {
					'line-color': atesColor,
					// Zoom may only feed a top-level interpolate: the shape decides inside it.
					'line-width': [
						'interpolate',
						['linear'],
						['zoom'],
						9,
						['case', ['==', ['geometry-type'], 'LineString'], 2, 0.8],
						15,
						['case', ['==', ['geometry-type'], 'LineString'], 4, 0.8]
					],
					'line-dasharray': [
						'case',
						['==', ['get', 'rating'], 'unrated'],
						['literal', [2, 1.5]],
						['literal', [1, 0]]
					] as unknown as number[]
				}
			}
		];
		for (const l of layers)
			map.addLayer(l, beforeId && map.getLayer(beforeId) ? beforeId : undefined);
	}
	show(map, ATES_LAYERS, on);
}
