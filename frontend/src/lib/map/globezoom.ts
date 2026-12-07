// The globe keeps its shape while it's panned (./style.ts, PROJECTION: round zoomed out,
// flat zoomed in, by zoom).
//
// On the globe MapLibre's zoom isn't the globe's size: it keeps the scale at the map's
// centre the same as the flat map's there, so the same zoom draws a bigger globe the
// further the centre is from the equator. Panning the globe north or south, MapLibre
// changes the zoom to keep the globe the size it was (about +0.8 from 60° to 30°). The
// projection read that zoom, so a pan at one size bent the globe towards flat or round
// on its way, and it pulled against the drag, worst up and down.
//
// So the projection (and the glow round the globe) is worked out from the zoom the globe's
// size would have centred on the equator: one number for one size, wherever it's turned.
// That is never less than the zoom itself, so the map is still flat from FLAT_FROM in (at
// any centre), which the layers drawn only flat rely on.
import type { Map as MlMap } from 'maplibre-gl';

/** Past this latitude the centre is taken to be at it (MapLibre keeps the globe's centre
 *  inside about 85° too). */
const MAX_LAT = 85;

/** The zoom a globe of this size would have centred on the equator. */
export function globeZoom(zoom: number, lat: number): number {
	const a = (Math.min(MAX_LAT, Math.abs(lat)) * Math.PI) / 180;
	return zoom - Math.log2(Math.cos(a));
}

/** The style evaluation MapLibre hands to the projection and the sky each time it works
 *  them out (an EvaluationParameters, of which only `zoom` matters here). */
interface Evaluation {
	zoom: number;
}
interface Recalculating {
	recalculate(parameters: Evaluation): void;
}

const patched = new WeakSet<object>();

/** Has `target` work its zoom-dependent values out from the globe's zoom. */
function patch(target: unknown, lat: () => number) {
	const t = target as Recalculating | null | undefined;
	if (!t || typeof t.recalculate !== 'function' || patched.has(t)) return;
	patched.add(t);
	const original = t.recalculate.bind(t);
	t.recalculate = (p: Evaluation) => {
		// The same evaluation (its methods too), but for the globe's zoom.
		const q = Object.assign(Object.create(Object.getPrototypeOf(p)), p) as Evaluation;
		q.zoom = globeZoom(p.zoom, lat());
		original(q);
	};
}

/**
 * Keeps `map`'s projection and sky worked out from the globe's zoom (globeZoom), however
 * often its style or projection is replaced. Returns a function that stops watching.
 */
export function steadyGlobe(map: MlMap): () => void {
	const lat = () => map.getCenter().lat;
	const apply = () => {
		const style = (map as unknown as { style?: { projection?: unknown; sky?: unknown } }).style;
		patch(style?.projection, lat);
		patch(style?.sky, lat);
	};
	apply();
	// A new style, or a new projection in it (setProjection), brings new objects.
	map.on('styledata', apply);
	map.on('projectiontransition', apply);
	return () => {
		map.off('styledata', apply);
		map.off('projectiontransition', apply);
	};
}
