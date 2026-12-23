// Wiring the terrain layers into a map: the worker's protocols, contours, and the
// changes that follow the viewer's choices (overlay, shading, contours, units).
import type { Map as MlMap, RasterTileSource, VectorTileSource } from 'maplibre-gl';
import type { UnitSystem } from '../../units';
import type { MapOverlay, MapShade, MapBase } from '../../prefs.svelte';
import { registerProtocols } from '../terrain/client';
import { BASE_ZOOM, MAPTERHORN } from '../terrain/dem';
import {
	CONTOUR_LAYERS,
	contourColor,
	contourLayers,
	contourThresholds,
	elevationBands,
	overlayTiles,
	SAT_LABEL_LAYERS,
	shadePaint,
	sunPaint
} from '../style';

type MapLibre = typeof import('maplibre-gl');

type DemSource = InstanceType<(typeof import('maplibre-contour'))['default']['DemSource']>;
let contourSource: DemSource | null = null;
let contourLoading: Promise<void> | null = null;

/**
 * Get the page ready for terrain: the dem:// and terrain:// protocols (false on
 * browsers without the worker), and maplibre-contour, loaded on demand. The map doesn't
 * wait for contours: `contours` settles once they can be added (see `addContours`).
 */
export function setupTerrain(ml: MapLibre): { worker: boolean; contours: Promise<void> } {
	const worker = registerProtocols(ml);
	if (!contourLoading) {
		contourLoading = import('maplibre-contour')
			.then((mod) => {
				const mlcontour = mod.default;
				const src = new mlcontour.DemSource({
					url: `${MAPTERHORN}/{z}/{x}/{y}.webp`,
					encoding: 'terrarium',
					// Everywhere has zoom 12; finer contours would mostly trace lidar noise.
					maxzoom: BASE_ZOOM,
					worker: true,
					cacheSize: 60
				});
				src.setupMaplibre(ml as never);
				contourSource = src;
			})
			.catch((e) => console.error('contours', e));
	}
	return { worker, contours: contourLoading };
}

/**
 * Contours added to a map made before maplibre-contour arrived, where the style puts them
 * (just above the satellite labels). False if they can't be (yet).
 */
export function addContours(
	map: MlMap,
	o: { units: UnitSystem; dark: boolean; on: boolean }
): boolean {
	if (map.getSource('contours')) return true;
	const tiles = contourTiles(o.units);
	if (!tiles) return false;
	const order = map.getLayersOrder();
	// Over the names and borders, as in the style (style.ts).
	const before = order[order.indexOf(SAT_LABEL_LAYERS[SAT_LABEL_LAYERS.length - 1]) + 1];
	map.addSource('contours', { type: 'vector', tiles: [tiles], maxzoom: 15 });
	for (const layer of contourLayers(o.dark, o.units, o.on)) map.addLayer(layer, before);
	return true;
}

export function contourTiles(units: UnitSystem): string | undefined {
	return contourSource?.contourProtocolUrl({
		multiplier: units === 'imperial' ? 3.28084 : 1,
		thresholds: contourThresholds(units),
		contourLayer: 'contours',
		elevationKey: 'ele',
		levelKey: 'level',
		// Half the 512 px tiles' work, and smoother lines.
		overzoom: 1
	});
}

const vis = (on: boolean) => (on ? 'visible' : 'none');

/**
 * The tile overlay for the chosen layer. `match` is the terrain:// query for the
 * Avalanche layer where the server has the app's own estimate off (see client.ts
 * `matchQuery`); null leaves it clear.
 */
export function setOverlay(map: MlMap, overlay: MapOverlay, match: string | null = null) {
	if (map.getLayer('bands')) map.setLayoutProperty('bands', 'visibility', vis(overlay === 'bands'));
	const src = map.getSource('overlay') as RasterTileSource | undefined;
	if (!src || !map.getLayer('overlay')) return;
	const tiles =
		overlay === 'slope' || overlay === 'aspect'
			? overlayTiles(overlay)
			: overlay === 'avalanche' && match
				? overlayTiles('match', match)
				: null;
	if (tiles && JSON.stringify(src.tiles) !== JSON.stringify(tiles)) src.setTiles(tiles);
	map.setLayoutProperty('overlay', 'visibility', vis(!!tiles));
}

/**
 * Hill shading as chosen, or, with `sun`, lit from where the sun is (whatever the
 * shading setting: the Sun & shade layer needs it to read).
 */
export function setShade(
	map: MlMap,
	shade: MapShade,
	dark: boolean,
	base: MapBase,
	sun?: { azimuth: number; altitude: number } | null
) {
	if (!map.getLayer('shade')) return;
	map.setLayoutProperty('shade', 'visibility', vis(shade !== 'off' || !!sun));
	if (shade === 'off' && !sun) return;
	const paint = sun
		? sunPaint(sun.azimuth, sun.altitude, dark)
		: shadePaint(shade === 'off' ? 'light' : shade, dark, base);
	for (const [k, v] of Object.entries(paint)) map.setPaintProperty('shade', k as never, v as never);
}

export function setContours(map: MlMap, on: boolean, dark: boolean) {
	for (const id of CONTOUR_LAYERS)
		if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', vis(on));
	if (map.getLayer('contour-lines'))
		map.setPaintProperty('contour-lines', 'line-color', contourColor(dark));
}

/** Contour spacing, contour labels and elevation bands in the viewer's units. */
export function setTerrainUnits(map: MlMap, units: UnitSystem) {
	const src = map.getSource('contours') as VectorTileSource | undefined;
	const t = contourTiles(units);
	if (src && t && src.tiles?.[0] !== t) src.setTiles([t]);
	if (map.getLayer('contour-labels'))
		map.setLayoutProperty('contour-labels', 'text-field', [
			'concat',
			['number-format', ['get', 'ele'], {}],
			units === 'imperial' ? ' ft' : ' m'
		]);
	if (map.getLayer('bands'))
		map.setPaintProperty('bands', 'color-relief-color', elevationBands(units).expr);
}
