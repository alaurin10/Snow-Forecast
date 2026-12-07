// The Pressure layer's isobars and its highs and lows, drawn by the map over the coloured
// picture so they stay sharp at any zoom and the labels upright: each frame has a small
// lines file (backend snowwatch/maps/isobars.py) with the isobars every 4 hPa, each
// labelled along its length, and the highs (H) and lows (L) with their central pressure,
// as weather maps show them. The lines are every 4 hPa (millibars); the labels in the unit
// chosen (hPa or mb by default, as weather maps label them).
//
// One isobar is the divider between high and low pressure: the one nearest the standard
// 1013 hPa (1012), or the usual itself (0) on the long range's lines against it. It is
// drawn bold and dark on a white edge, the lines above it a deep red and below it a deep
// blue, so the highs and lows read apart at a glance, over the pressure's own colours and
// the wind's streaks alike.
import type { ExpressionSpecification, GeoJSONSource, Map as MlMap } from 'maplibre-gl';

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
/** A pale edge under every line, so they read over the wind's colours and streaks. */
const CASE = 'isobars-case';
const LINE = 'isobars-line';
/** Lines below 0: the long range's, below the usual, dashed. */
const DASH = 'isobars-dash';
/** The divider between high and low pressure: a broad white edge and a bold dark line. */
const DIVIDER_CASE = 'isobars-divider-case';
const DIVIDER = 'isobars-divider';
const LABEL = 'isobars-label';
const DIVIDER_LABEL = 'isobars-divider-label';
const CENTRE = 'isobars-centre';
// The world's coasts over the colours (and under the isobars), so land and sea show
// through them: Natural Earth's 1:50m coastline, from the server, fetched with the layer.
// A bright line on a dark edge: it reads over any colour, and apart from the dark isobars.
export const COAST_SOURCE = 'coast';
export const COAST_DATA = '/api/map/coastline.geojson';
const COAST_HALO = 'coast-halo';
const COAST = 'coast-line';
/** The coasts fade out by this zoom, where the 1:50m line is a few pixels off and the
 *  map's own coasts show through the fading colours. */
export const COAST_GONE = 9;
export const ISOBARS_LAYERS = [
	COAST_HALO,
	COAST,
	CASE,
	LINE,
	DASH,
	DIVIDER_CASE,
	DIVIDER,
	LABEL,
	DIVIDER_LABEL,
	CENTRE
] as const;

/** The isobar dividing high pressure from low on the sea-level pressure's lines: the one
 *  nearest the standard 1013.25 hPa, as they're every 4 hPa. */
export const DIVIDER_HPA = 1012;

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

/** How the labels show a pressure: how many to a hectopascal, and the digits; `signed`
 *  for lines against the usual (the long range's): "+4", "−2". */
export interface IsobarLabel {
	per: number;
	digits: number;
	signed?: boolean;
}
const HPA: IsobarLabel = { per: 1, digits: 0 };

/** A pressure label as a map expression: the feature's hPa in the label's unit. Whole
 *  hPa (mb) as they are ("1012": number-format would group it, "1,012"); other units are
 *  under 1,000, so formatting them to their digits never groups. */
export function labelValue(label: IsobarLabel): ExpressionSpecification {
	const p: ExpressionSpecification = label.signed ? ['abs', ['get', 'p']] : ['get', 'p'];
	const value: ExpressionSpecification =
		label.per === 1 && label.digits === 0
			? ['to-string', p]
			: [
					'number-format',
					['*', p, label.per],
					{ 'min-fraction-digits': label.digits, 'max-fraction-digits': label.digits }
				];
	if (!label.signed) return value;
	return ['concat', ['case', ['>', ['get', 'p'], 0], '+', ['<', ['get', 'p'], 0], '−', ''], value];
}

function centreText(label: IsobarLabel): ExpressionSpecification {
	return [
		'format',
		['get', 'k'],
		{ 'font-scale': 1 },
		'\n',
		{},
		labelValue(label),
		{ 'font-scale': 0.55 }
	];
}
const HALO = 'rgba(255, 255, 255, 0.9)';
/** The lines in the highs and in the lows, and the divider between them. */
export const HIGH_INK = '#8b1e2b';
export const LOW_INK = '#1a2c6b';
export const DIVIDER_INK = '#0f172a';

const isLine: ExpressionSpecification = ['==', ['geometry-type'], 'LineString'];

/** The layers' filters and colours for a divider: which lines are which. */
export function dividerStyle(divider: number) {
	const p: ExpressionSpecification = ['to-number', ['get', 'p']];
	return {
		/** Every line but the divider, solid (the dashed are the long range's below 0). */
		line: ['all', isLine, ['>=', p, 0], ['!=', p, divider]] as ExpressionSpecification,
		dash: ['all', isLine, ['<', p, 0], ['!=', p, divider]] as ExpressionSpecification,
		divider: ['all', isLine, ['==', p, divider]] as ExpressionSpecification,
		/** The labels on every line but the divider (which has its own, bolder). */
		label: ['all', isLine, ['!=', p, divider]] as ExpressionSpecification,
		/** Red in the highs, blue in the lows. */
		color: ['case', ['>', p, divider], HIGH_INK, LOW_INK] as ExpressionSpecification
	};
}

/**
 * Show these isobars (null: take them away), placed under `beforeId` like the picture
 * and hidden from `maxzoom` in, where the picture has faded out, labelled in `label`'s
 * unit, with the line at `divider` (hPa, or hPa against the usual) drawn bold between
 * the highs and the lows.
 */
export function setIsobars(
	map: MlMap,
	data: GeoJSON.FeatureCollection | null,
	beforeId?: string,
	maxzoom = 24,
	label: IsobarLabel = HPA,
	divider = DIVIDER_HPA
): void {
	const style = dividerStyle(divider);
	const src = map.getSource(ISOBARS_SOURCE) as GeoJSONSource | undefined;
	if (!data) {
		for (const id of ISOBARS_LAYERS) if (map.getLayer(id)) map.removeLayer(id);
		if (src) map.removeSource(ISOBARS_SOURCE);
		if (map.getSource(COAST_SOURCE)) map.removeSource(COAST_SOURCE);
		return;
	}
	const coastTo = Math.min(maxzoom, COAST_GONE);
	if (src) {
		src.setData(data);
		for (const id of ISOBARS_LAYERS)
			if (map.getLayer(id))
				map.setLayerZoomRange(id, 0, id === COAST || id === COAST_HALO ? coastTo : maxzoom);
		if (map.getLayer(LABEL)) map.setLayoutProperty(LABEL, 'text-field', labelValue(label));
		if (map.getLayer(DIVIDER_LABEL))
			map.setLayoutProperty(DIVIDER_LABEL, 'text-field', labelValue(label));
		if (map.getLayer(CENTRE)) map.setLayoutProperty(CENTRE, 'text-field', centreText(label));
		const filters: [string, ExpressionSpecification][] = [
			[CASE, style.label],
			[LINE, style.line],
			[DASH, style.dash],
			[DIVIDER_CASE, style.divider],
			[DIVIDER, style.divider],
			[LABEL, style.label],
			[DIVIDER_LABEL, style.divider]
		];
		for (const [id, f] of filters) if (map.getLayer(id)) map.setFilter(id, f);
		for (const id of [LINE, DASH, LABEL])
			if (map.getLayer(id))
				map.setPaintProperty(id, id === LABEL ? 'text-color' : 'line-color', style.color);
		return;
	}
	const before = beforeId && map.getLayer(beforeId) ? beforeId : undefined;
	if (!map.getSource(COAST_SOURCE))
		map.addSource(COAST_SOURCE, { type: 'geojson', data: COAST_DATA, tolerance: 0.6 });
	const fade = (a: number): ExpressionSpecification => [
		'interpolate',
		['linear'],
		['zoom'],
		coastTo - 1.5,
		a,
		coastTo,
		0
	];
	map.addLayer(
		{
			id: COAST_HALO,
			type: 'line',
			source: COAST_SOURCE,
			maxzoom: coastTo,
			layout: { 'line-join': 'round' },
			paint: {
				'line-color': '#0a0f19',
				'line-opacity': fade(0.5),
				'line-width': ['interpolate', ['linear'], ['zoom'], 2, 2.6, 8, 4]
			}
		},
		before
	);
	map.addLayer(
		{
			id: COAST,
			type: 'line',
			source: COAST_SOURCE,
			maxzoom: coastTo,
			layout: { 'line-join': 'round' },
			paint: {
				'line-color': '#ffffff',
				'line-opacity': fade(0.9),
				'line-width': ['interpolate', ['linear'], ['zoom'], 2, 1, 8, 1.6]
			}
		},
		before
	);
	map.addSource(ISOBARS_SOURCE, { type: 'geojson', data });
	const lineWidth: ExpressionSpecification = ['interpolate', ['linear'], ['zoom'], 3, 1.2, 8, 2];
	const dividerWidth: ExpressionSpecification = [
		'interpolate',
		['linear'],
		['zoom'],
		3,
		3.2,
		8,
		4.6
	];
	map.addLayer(
		{
			id: CASE,
			type: 'line',
			source: ISOBARS_SOURCE,
			maxzoom,
			filter: style.label,
			layout: { 'line-join': 'round', 'line-cap': 'round' },
			paint: {
				'line-color': '#ffffff',
				'line-opacity': 0.6,
				'line-width': ['interpolate', ['linear'], ['zoom'], 3, 3, 8, 4.2]
			}
		},
		before
	);
	map.addLayer(
		{
			id: LINE,
			type: 'line',
			source: ISOBARS_SOURCE,
			maxzoom,
			filter: style.line,
			layout: { 'line-join': 'round', 'line-cap': 'round' },
			paint: { 'line-color': style.color, 'line-opacity': 0.85, 'line-width': lineWidth }
		},
		before
	);
	map.addLayer(
		{
			id: DASH,
			type: 'line',
			source: ISOBARS_SOURCE,
			maxzoom,
			filter: style.dash,
			layout: { 'line-join': 'round' },
			paint: {
				'line-color': style.color,
				'line-opacity': 0.85,
				'line-width': lineWidth,
				'line-dasharray': [3, 2]
			}
		},
		before
	);
	map.addLayer(
		{
			id: DIVIDER_CASE,
			type: 'line',
			source: ISOBARS_SOURCE,
			maxzoom,
			filter: style.divider,
			layout: { 'line-join': 'round', 'line-cap': 'round' },
			paint: {
				'line-color': '#ffffff',
				'line-opacity': 0.85,
				'line-width': ['interpolate', ['linear'], ['zoom'], 3, 6.4, 8, 8.6]
			}
		},
		before
	);
	map.addLayer(
		{
			id: DIVIDER,
			type: 'line',
			source: ISOBARS_SOURCE,
			maxzoom,
			filter: style.divider,
			layout: { 'line-join': 'round', 'line-cap': 'round' },
			paint: { 'line-color': DIVIDER_INK, 'line-opacity': 0.92, 'line-width': dividerWidth }
		},
		before
	);
	map.addLayer(
		{
			id: LABEL,
			type: 'symbol',
			source: ISOBARS_SOURCE,
			maxzoom,
			filter: style.label,
			layout: {
				'symbol-placement': 'line',
				'symbol-spacing': 320,
				'text-field': labelValue(label),
				'text-font': FONT,
				'text-size': 11,
				'text-max-angle': 35,
				'text-keep-upright': true,
				'text-padding': 4
			},
			paint: { 'text-color': style.color, 'text-halo-color': HALO, 'text-halo-width': 1.5 }
		},
		before
	);
	map.addLayer(
		{
			id: DIVIDER_LABEL,
			type: 'symbol',
			source: ISOBARS_SOURCE,
			maxzoom,
			filter: style.divider,
			layout: {
				'symbol-placement': 'line',
				'symbol-spacing': 360,
				'text-field': labelValue(label),
				'text-font': FONT,
				'text-size': 13,
				'text-max-angle': 35,
				'text-keep-upright': true,
				'text-padding': 4
			},
			paint: { 'text-color': DIVIDER_INK, 'text-halo-color': HALO, 'text-halo-width': 2 }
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
				'text-field': centreText(label),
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
