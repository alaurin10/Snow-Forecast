// The full map is a globe or flat, never stuck part way (./style.ts, PROJECTION).
//
// MapLibre eases a globe into the flat map by zoom, mixing the two pictures point by point
// on the graphics chip. A view at a zoom in between was neither: the globe drawn squashed
// into an egg, and everything MapLibre places on the main thread (town names that move
// beside their place, names along lines, which names collide) placed as if on the round
// globe, so they slid off the map under them. Whole views between about zoom 2.5 and 4
// were unusable.
//
// So the map is always one or the other. Out to GLOBE_AT it's a round globe, in from
// FLAT_AT flat, and in between it stays whichever it was (so a pinch that wavers round
// one zoom doesn't flip it back and forth). Crossing over, it changes in one short
// animation (MORPH_MS) whatever the zoom does meanwhile, and it's held flat in 3D and
// once in close enough for anything drawn only flat. While it changes, the names follow
// the mix (./globeblend.ts).
//
// The zoom that decides is the zoom the globe's size would have centred on the equator
// (globeZoom). On the globe MapLibre's zoom keeps the scale at the map's centre the same
// as the flat map's there, so the same zoom draws a bigger globe the further the centre
// is from the equator, and MapLibre changes the zoom as the globe is panned north or
// south to keep it the size it was (about +0.8 from 60° to 30°). Read from that, a pan at
// one size would cross from globe to flat on its way.
import type { Map as MlMap } from 'maplibre-gl';
import { FLAT_FROM, GLOBE_UNTIL, MIN_3D_ZOOM } from './style';
import { blendSymbols } from './globeblend';

/** Past this latitude the centre is taken to be at it (MapLibre keeps the globe's centre
 *  inside about 85° too). */
const MAX_LAT = 85;

/** The zoom a globe of this size would have centred on the equator. */
export function globeZoom(zoom: number, lat: number): number {
	const a = (Math.min(MAX_LAT, Math.abs(lat)) * Math.PI) / 180;
	return zoom - Math.log2(Math.cos(a));
}

/** In from this globe zoom the map goes flat (the globe is then far wider than any
 *  window, so little more than its curve goes)... */
export const FLAT_AT = FLAT_FROM;
/** ...and out to this one it goes back to the globe. */
export const GLOBE_AT = FLAT_FROM - 0.4;
/** How long it takes to change between the two. */
export const MORPH_MS = 320;

/** Whether the map should be flat, from the globe zoom and whether it is now. `held`: in
 *  3D, or the person chose the flat map. */
export function wantFlat(gz: number, flat: boolean, held = false): boolean {
	if (held) return true;
	return flat ? gz > GLOBE_AT : gz >= FLAT_AT;
}

/** The zoom the style's projection and sky are worked out from for `flat` of the way
 *  from the globe (0) to the flat map (1): their expressions go from one to the other
 *  between GLOBE_UNTIL and FLAT_FROM. */
export function projectionZoom(flat: number): number {
	return GLOBE_UNTIL + Math.min(1, Math.max(0, flat)) * (FLAT_FROM - GLOBE_UNTIL);
}

/** Eased in and out, so the change starts and lands softly. */
export function ease(t: number): number {
	const x = Math.min(1, Math.max(0, t));
	return x < 0.5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2;
}

/** The style evaluation MapLibre hands to the projection and the sky each time it works
 *  them out (an EvaluationParameters, of which only `zoom` matters here). */
interface Evaluation {
	zoom: number;
}
interface Recalculating {
	recalculate(parameters: Evaluation): void;
}

/** Has `target` work its zoom-dependent values out from `zoom()` instead of the map's. */
function patch(target: unknown, zoom: () => number, patched: WeakSet<object>) {
	const t = target as Recalculating | null | undefined;
	if (!t || typeof t.recalculate !== 'function' || patched.has(t)) return;
	patched.add(t);
	const original = t.recalculate.bind(t);
	t.recalculate = (p: Evaluation) => {
		// The same evaluation (its methods too), but for that zoom.
		const q = Object.assign(Object.create(Object.getPrototypeOf(p)), p) as Evaluation;
		q.zoom = zoom();
		original(q);
	};
}

export interface GlobeSwitch {
	/** Fully flat now (not the globe, nor on the way between). */
	readonly flat: boolean;
	/** Called as the map becomes fully flat (true) or starts to leave it (false), before
	 *  that frame is drawn. Returns a function that stops calling it. */
	onChange(fn: (flat: boolean) => void): () => void;
	/** Keep the map flat at every zoom (the person's choice), or let it be a globe zoomed
	 *  out again. */
	holdFlat(on: boolean): void;
	remove(): void;
}

const switches = new WeakMap<MlMap, GlobeSwitch>();

/** The map's switch, if it has one (the full map). */
export function globeSwitchOf(map: MlMap): GlobeSwitch | undefined {
	return switches.get(map);
}

/** Whether `map` is fully flat now: a map without a switch has no globe. */
export function isFlat(map: MlMap): boolean {
	return switches.get(map)?.flat ?? true;
}

/**
 * Makes `map` (whose style has PROJECTION) a round globe or flat, never part way, and
 * changes between them in one short animation (see the top of this file).
 */
export function globeSwitch(map: MlMap, opts: { holdFlat?: boolean } = {}): GlobeSwitch {
	/** How far from globe (0) to flat (1) it is drawn now. */
	let f = 0;
	/** Where it's heading. */
	let target = false;
	let held = !!opts.holdFlat;
	let anim: { from: number; to: number; start: number } | null = null;
	let frame = 0;
	const listeners = new Set<(flat: boolean) => void>();
	let wasFlat = false;
	const reduced =
		typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;

	const patched = new WeakSet<object>();
	const zoomNow = () => projectionZoom(f);
	const apply = () => {
		const style = (map as unknown as { style?: { projection?: unknown; sky?: unknown } }).style;
		patch(style?.projection, zoomNow, patched);
		patch(style?.sky, zoomNow, patched);
		blendSymbols(map);
	};

	/** f changed: the projection and sky worked out again before the next frame. */
	const redraw = () => {
		const flat = f >= 1;
		if (flat !== wasFlat) {
			wasFlat = flat;
			for (const fn of listeners) fn(flat);
		}
		// The style evaluated again on the next frame (as a zoom does), which hands the
		// projection and sky the zoom for f.
		const m = map as unknown as { _update?: (style: boolean) => void };
		if (typeof m._update === 'function') m._update(true);
		else map.triggerRepaint();
	};

	const step = () => {
		frame = 0;
		if (!anim) return;
		const t = (performance.now() - anim.start) / MORPH_MS;
		f = anim.from + (anim.to - anim.from) * ease(t);
		if (t >= 1) {
			f = anim.to;
			anim = null;
		} else frame = requestAnimationFrame(step);
		redraw();
	};

	const go = (to: boolean, now: boolean) => {
		target = to;
		const end = to ? 1 : 0;
		if (now || reduced) {
			if (frame) cancelAnimationFrame(frame);
			frame = 0;
			anim = null;
			if (f !== end) {
				f = end;
				redraw();
			}
			return;
		}
		// From wherever it is now, so turning back part way doesn't jump.
		anim = { from: f, to: end, start: performance.now() };
		if (!frame) frame = requestAnimationFrame(step);
	};

	const decide = (now = false) => {
		const c = map.getCenter();
		const zoom = map.getZoom();
		const want = wantFlat(globeZoom(zoom, c.lat), target, held || !!map.getTerrain());
		// In close enough for 3D and what's drawn only flat, it is flat already.
		const snap = now || (want && zoom >= MIN_3D_ZOOM);
		if (want !== target) go(want, snap);
		else if (snap && want && f < 1) go(true, true);
	};
	const onMove = () => decide();
	const onTerrain = () => decide();

	// Where it starts: at once, no animation.
	target = wantFlat(globeZoom(map.getZoom(), map.getCenter().lat), false, held);
	f = target ? 1 : 0;
	wasFlat = target;
	apply();
	map.on('styledata', apply);
	map.on('projectiontransition', apply);
	map.on('move', onMove);
	map.on('terrain', onTerrain);

	const sw: GlobeSwitch = {
		get flat() {
			return f >= 1;
		},
		onChange(fn) {
			listeners.add(fn);
			return () => listeners.delete(fn);
		},
		holdFlat(on) {
			if (on === held) return;
			held = on;
			decide();
		},
		remove() {
			if (frame) cancelAnimationFrame(frame);
			frame = 0;
			anim = null;
			listeners.clear();
			map.off('styledata', apply);
			map.off('projectiontransition', apply);
			map.off('move', onMove);
			map.off('terrain', onTerrain);
			switches.delete(map);
		}
	};
	switches.set(map, sw);
	return sw;
}
