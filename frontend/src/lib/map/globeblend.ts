// Names stay on the map while it changes between the globe and the flat map
// (./globezoom.ts).
//
// Part way between the two, MapLibre draws the map on the graphics chip as a mix of both
// pictures: each point's place in clip space, x, y and w, `globeness` of the way from where
// the flat map puts it to where the globe does (_projection_globe.vertex.glsl,
// interpolateProjection). But what it places on the main thread, through the transform's
// `projectTileCoordinates` (town names that move beside their place, names along lines,
// and which names collide), it places as if on the round globe whenever it's any bit of a
// globe. So those names slid off the map under them, by hundreds of pixels half way.
//
// So `projectTileCoordinates` mixes the two the same way here. Both of MapLibre's own
// answers come back as a point in clip space divided by its w, and that w; mixing x·w, y·w
// and w and dividing again is exactly the chip's mix.

/** What `projectTileCoordinates` answers: the point in clip space (divided by w), w, and
 *  whether it's hidden behind the globe. */
export interface PointProjection {
	point: { x: number; y: number };
	signedDistanceFromCamera: number;
	isOccluded: boolean;
}

/** Below this much globe the chip doesn't hide the far side yet (its z follows the
 *  globe's only from here, z_globeness_threshold), so nothing is taken to be behind it. */
const OCCLUDE_FROM = 0.2;

/**
 * Where the chip draws a point `globeness` of the way from the flat map (`flat`) to the
 * globe (`globe`): clip-space x·w, y·w and w mixed, then divided again.
 */
export function mixProjection(
	flat: PointProjection,
	globe: PointProjection,
	globeness: number,
	make: (x: number, y: number) => { x: number; y: number }
): PointProjection {
	const t = Math.min(1, Math.max(0, globeness));
	const wf = flat.signedDistanceFromCamera;
	const wg = globe.signedDistanceFromCamera;
	const w = wf + (wg - wf) * t;
	const x = (flat.point.x * wf * (1 - t) + globe.point.x * wg * t) / w;
	const y = (flat.point.y * wf * (1 - t) + globe.point.y * wg * t) / w;
	return {
		point: make(x, y),
		signedDistanceFromCamera: w,
		isOccluded: t >= OCCLUDE_FROM && globe.isOccluded
	};
}

/** The parts of MapLibre's GlobeTransform this reads (internal: checked before use). */
interface GlobeTransformLike {
	_globeness: number;
	_mercatorTransform: { projectTileCoordinates: Project };
	_verticalPerspectiveTransform: { projectTileCoordinates: Project };
	projectTileCoordinates: Project;
}
type Project = (x: number, y: number, tile: unknown, elevation?: number) => PointProjection;

const done = new WeakSet<object>();

function isGlobeTransform(t: unknown): t is GlobeTransformLike {
	const g = t as Partial<GlobeTransformLike> | null;
	return (
		!!g &&
		typeof g._globeness === 'number' &&
		typeof g._mercatorTransform?.projectTileCoordinates === 'function' &&
		typeof g._verticalPerspectiveTransform?.projectTileCoordinates === 'function' &&
		typeof g.projectTileCoordinates === 'function'
	);
}

/**
 * Has the globe's transform place names on the main thread as the chip draws the map part
 * way between globe and flat (see the top of this file). Once per kind of transform (the
 * copies MapLibre makes for placing names are the same kind); a transform of another
 * shape, as a later MapLibre might have, is left as it is.
 */
export function blendSymbols(map: unknown): void {
	// MapLibre 6 keeps it on the map's camera; earlier ones on the map.
	const m = map as { _camera?: { transform?: unknown }; transform?: unknown };
	const transform = m._camera?.transform ?? m.transform;
	if (!isGlobeTransform(transform)) return;
	const proto = Object.getPrototypeOf(transform) as GlobeTransformLike;
	if (done.has(proto)) return;
	done.add(proto);
	const original = proto.projectTileCoordinates;
	proto.projectTileCoordinates = function (this: GlobeTransformLike, x, y, tile, elevation) {
		const g = this._globeness;
		if (!(g > 0 && g < 1)) return original.call(this, x, y, tile, elevation);
		const globe = this._verticalPerspectiveTransform.projectTileCoordinates(x, y, tile, elevation);
		const flat = this._mercatorTransform.projectTileCoordinates(x, y, tile, elevation);
		const P = globe.point.constructor as new (x: number, y: number) => { x: number; y: number };
		return mixProjection(flat, globe, g, (px, py) => new P(px, py));
	};
}
