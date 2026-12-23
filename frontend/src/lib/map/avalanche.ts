// The map's Avalanche layer, page side: which forecast zones are in view, the treeline
// band used in each, a day's published ratings, and what the start zones take from the
// bulletin, the wind and the sun. Ratings are only ever used as published; the API has already applied expiry.
import type {
	AvalancheView,
	AvyProblem,
	ConcernOut,
	MapWindOut,
	ZoneFeature,
	ZonesOut
} from '../types.gen';
import type { MatchRule } from './terrain/analysis';
import { SECTORS } from './terrain/analysis';
import {
	bandOf,
	bandRanges,
	BANDS,
	problemKind,
	sectors,
	sizeRange,
	type Band,
	type ConcernParams,
	type ConcernProblem
} from './terrain/concern';
import type { Bounds } from './terrain/grid';
import type { ZoneJob } from './terrain/messages';
import { distanceKm, windSource, type WindSource } from './windsource';

/** The official North American danger colours (as `--d1`…`--d5` in theme.css). */
export const DANGER_COLORS: Record<number, string> = {
	1: '#50b848',
	2: '#fff200',
	3: '#f7941e',
	4: '#ed1c24',
	5: '#231f20'
};
/** Expired, not rated, or no rating for today. */
export const NO_RATING_COLOR = '#9aa0a6';

export const BAND_WORDS: Record<Band, string> = {
	alpine: 'Alpine',
	treeline: 'Treeline',
	below: 'Below treeline'
};

type Ring = number[][];

function inRing(lon: number, lat: number, ring: Ring): boolean {
	let inside = false;
	for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
		const [x1, y1] = ring[i];
		const [x2, y2] = ring[j];
		if (y1 > lat !== y2 > lat && lon < ((x2 - x1) * (lat - y1)) / (y2 - y1) + x1) inside = !inside;
	}
	return inside;
}

/** The zone's (multi)polygon as a list of polygons, each a list of rings. */
export function polygons(geometry: ZoneFeature['geometry']): Ring[][] {
	const coords = geometry.coordinates as unknown;
	if (geometry.type === 'Polygon') return [coords as Ring[]];
	if (geometry.type === 'MultiPolygon') return coords as Ring[][];
	return [];
}

export function contains(geometry: ZoneFeature['geometry'], lat: number, lon: number): boolean {
	return polygons(geometry).some(
		(poly) =>
			poly.length > 0 &&
			inRing(lon, lat, poly[0]) &&
			!poly.slice(1).some((h) => inRing(lon, lat, h))
	);
}

const boxes = new WeakMap<ZoneFeature, [number, number, number, number]>();
function boxOf(z: ZoneFeature): [number, number, number, number] {
	let b = boxes.get(z);
	if (!b) {
		b = [Infinity, Infinity, -Infinity, -Infinity];
		for (const poly of polygons(z.geometry))
			for (const [x, y] of poly[0] ?? []) {
				b[0] = Math.min(b[0], x);
				b[1] = Math.min(b[1], y);
				b[2] = Math.max(b[2], x);
				b[3] = Math.max(b[3], y);
			}
		boxes.set(z, b);
	}
	return b;
}

/**
 * The forecast zone a spot is in. Where zones overlap (it happens along borders), one
 * with a current rating wins over one without.
 */
export function zoneAt(
	zones: readonly ZoneFeature[],
	lat: number,
	lon: number
): ZoneFeature | null {
	let found: ZoneFeature | null = null;
	for (const z of zones) {
		const [w, s, e, n] = boxOf(z);
		if (lon < w || lon > e || lat < s || lat > n || !contains(z.geometry, lat, lon)) continue;
		if (z.properties.view.status === 'current') return z;
		found ??= z;
	}
	return found;
}

export interface Treeline {
	/** Bottom and top of the treeline band, metres. */
	band: [number, number];
	/** Where the numbers come from: a rule's name or the owner's location. */
	name: string;
	/** The owner set these numbers for a nearby location. */
	own: boolean;
}

/** The treeline band at a spot: the owner's numbers near a location, else the first rule that matches. */
export function treelineAt(
	data: Pick<ZonesOut, 'treeline' | 'treeline_spots' | 'spot_km'>,
	zone: ZoneFeature | null,
	lat: number,
	lon: number
): Treeline {
	let best: { km: number; band: [number, number]; name: string } | null = null;
	for (const s of data.treeline_spots) {
		const km = distanceKm(lat, lon, s.lat, s.lon);
		if (km <= (data.spot_km ?? 40) && (!best || km < best.km))
			best = { km, band: s.band, name: s.name };
	}
	if (best) return { band: best.band, name: best.name, own: true };
	const doc = zone?.properties.view.doc;
	const center = doc?.center_id?.toLowerCase() ?? null;
	const zname = doc?.zone?.toLowerCase() ?? null;
	for (const r of data.treeline) {
		if (r.center && r.center.toLowerCase() !== center) continue;
		if (r.zone && r.zone.toLowerCase() !== zname) continue;
		if (r.box) {
			const [s, w, n, e] = r.box;
			if (lat < s || lat > n || lon < w || lon > e) continue;
		}
		return { band: r.band, name: r.name, own: false };
	}
	return { band: [1500, 2000], name: 'Default', own: false };
}

export type AvyDayPick = 'today' | 'tomorrow';

/** The zone's date for a day (its own date, not the viewer's). */
export function zoneDate(z: ZoneFeature, day: AvyDayPick): string {
	const { today } = z.properties;
	if (day === 'today') return today;
	const [y, m, d] = ymd(today);
	return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10);
}

/** A date's published ratings by band, if the zone has a current rating for it. */
export function ratingsOn(view: AvalancheView, date: string): Record<Band, number | null> | null {
	if (view.status !== 'current' || !view.doc) return null;
	const day = (view.doc.days ?? []).find((d) => d.date === date);
	if (!day) return null;
	const out = {
		alpine: day.alpine ?? null,
		treeline: day.treeline ?? null,
		below: day.below ?? null
	};
	return BANDS.some((b) => out[b] != null) ? out : null;
}

/** The day's highest rating, 0 when there is none: what colours the zone. */
export function zoneLevel(z: ZoneFeature, day: AvyDayPick = 'today'): number {
	const r = ratingsOn(z.properties.view, zoneDate(z, day));
	return r ? Math.max(0, ...BANDS.map((b) => r[b] ?? 0)) : 0;
}

/** A listed problem in the terms the terrain layers use (empty lists: all). */
export function concernProblem(p: AvyProblem): ConcernProblem {
	return {
		name: p.name,
		aspects: sectors(p.aspects ?? []),
		bands: (p.elevations ?? []).filter((e): e is Band => (BANDS as readonly string[]).includes(e)),
		likelihood: p.likelihood ?? null,
		sizes: sizeRange(p.size)
	};
}

/** A problem as a terrain-match rule: its aspects (all if none listed) in its bands. */
export function problemRule(p: AvyProblem, treeline: [number, number]): MatchRule {
	const c = concernProblem(p);
	return {
		aspects: c.aspects.length ? c.aspects : [...SECTORS],
		ranges: c.bands.length ? bandRanges(c.bands, treeline) : []
	};
}

export { problemKind };

/** The zones for MapLibre: flat properties only (it can't style nested ones). */
export function zonesGeojson(
	zones: readonly ZoneFeature[],
	day: AvyDayPick = 'today'
): GeoJSON.FeatureCollection {
	return {
		type: 'FeatureCollection',
		features: zones.map((z) => ({
			type: 'Feature',
			id: undefined,
			geometry: z.geometry as unknown as GeoJSON.Geometry,
			properties: { id: z.id, level: zoneLevel(z, day), status: z.properties.view.status }
		}))
	};
}

/** "NWAC · West Slopes South", or the center alone. */
export function zoneName(z: ZoneFeature): string {
	const d = z.properties.view.doc;
	if (!d) return 'Avalanche zone';
	return [d.center_id && d.center_id !== 'avcan' ? d.center_id : d.center, d.zone]
		.filter(Boolean)
		.join(' · ');
}

/** A spot's avalanche zone, band and today's published rating for it (the Inspector). */
export interface AvyHere {
	zone: string;
	band: Band;
	/** The day's rating for the band, as published; null when there is none. */
	level: number | null;
	day: AvyDayPick;
	/** Why there is no rating: expired, not rated, none for today. */
	status: string | null;
	treeline: Treeline;
}

/** What the Inspector says about avalanche danger at a spot of known elevation. */
export function avyHere(
	data: Pick<ZonesOut, 'treeline' | 'treeline_spots' | 'spot_km'>,
	zone: ZoneFeature,
	lat: number,
	lon: number,
	elev: number,
	day: AvyDayPick = 'today'
): AvyHere {
	const treeline = treelineAt(data, zone, lat, lon);
	const band = bandOf(elev, treeline.band);
	const v = zone.properties.view;
	const r = ratingsOn(v, zoneDate(zone, day));
	const status =
		v.status === 'expired'
			? 'forecast expired'
			: !r
				? `no rating ${day}`
				: r[band] == null
					? 'no rating for this band'
					: null;
	return { zone: zoneName(zone), band, level: r?.[band] ?? null, day, status, treeline };
}

/** Zones worked out for one view at most: the ones that cover most of it. */
export const VIEW_ZONES = 4;

/**
 * The zones in a box, most of it first, each with the spot nearest the box's middle that
 * is in it (where its treeline and wind are taken). The zone in the very middle always
 * comes first. Looked for at `n` × `n` spots, so a sliver between them is left out.
 */
export function zonesIn(
	zones: readonly ZoneFeature[],
	[w, s, e, n]: Bounds,
	most = VIEW_ZONES,
	grid = 13
): { zone: ZoneFeature; lat: number; lon: number }[] {
	const near = zones.filter((z) => {
		const b = boxOf(z);
		return b[0] <= e && b[2] >= w && b[1] <= n && b[3] >= s;
	});
	const found = new Map<
		string,
		{ zone: ZoneFeature; lat: number; lon: number; far: number; count: number }
	>();
	// An odd number of spots: one is the middle.
	const mid = (grid - 1) / 2;
	for (let r = 0; r < grid; r++)
		for (let c = 0; c < grid; c++) {
			const lat = s + ((n - s) * (r + 0.5)) / grid;
			const lon = w + ((e - w) * (c + 0.5)) / grid;
			const zone = zoneAt(near, lat, lon);
			if (!zone) continue;
			const far = Math.hypot(r - mid, c - mid);
			const have = found.get(zone.id);
			if (!have) found.set(zone.id, { zone, lat, lon, far, count: 1 });
			else {
				have.count++;
				if (far < have.far) Object.assign(have, { lat, lon, far });
			}
		}
	const count = (z: { far: number; count: number }) => (z.far === 0 ? Infinity : z.count);
	return [...found.values()]
		.sort((a, b) => count(b) - count(a) || (a.zone.id < b.zone.id ? -1 : 1))
		.slice(0, most)
		.map(({ zone, lat, lon }) => ({ zone, lat, lon }));
}

/** Why there is nothing to draw for a zone on a day, in a word or two; null when there is. */
export function zoneWhy(z: ZoneFeature | null, day: AvyDayPick): string | null {
	if (!z) return 'No zone';
	if (z.properties.view.status === 'expired') return 'Expired';
	return ratingsOn(z.properties.view, zoneDate(z, day)) ? null : 'No rating';
}

/**
 * What the start zones take for a forecast zone on a day: its published ratings, its
 * problems (or the one picked, by name), and the nearest location's wind (the last 48
 * hours', or for tomorrow the next 24's) and wet-snow flags. Null when it has no rating.
 */
export function zoneJob(
	zone: ZoneFeature,
	treeline: Treeline,
	wind: WindSource | null,
	windSnowCm: number,
	day: AvyDayPick,
	pick: string | null = null
): ZoneJob | null {
	const v = zone.properties.view;
	const date = zoneDate(zone, day);
	const danger = ratingsOn(v, date);
	if (!danger) return null;
	const all = (v.doc?.problems ?? []).map(concernProblem);
	const problems = pick ? all.filter((p) => p.name === pick) : all;
	// Another zone's problem was picked: nothing of this one's.
	if (pick && !problems.length) return null;
	const rose = wind?.rose ?? null;
	const blew = !!rose && (wind?.scale ?? 0) > 0;
	const warmDay = (wind?.location.flags ?? []).some((f) => f.date === date);
	const wet = problems.some((p) => problemKind(p.name) === 'wet');
	return {
		id: zone.id,
		inputs: {
			danger,
			treeline: treeline.band,
			problems,
			only: !!pick,
			wind: blew,
			deepSnow: !!rose && rose.snow_cm >= windSnowCm,
			warmDay
		},
		windSectors: blew ? [...rose!.sectors] : null,
		windScale: blew ? wind!.scale : 0,
		sunDate: warmDay || wet ? ymd(date) : null
	};
}

/** The jobs for every rated zone in a box (see `zonesIn`). */
export function zoneJobs(
	data: ZonesOut,
	wind: MapWindOut | null,
	bounds: Bounds,
	o: { windSnowCm: number; day: AvyDayPick; pick?: string | null; most?: number }
): { zone: ZoneFeature; job: ZoneJob }[] {
	return zonesIn(data.features, bounds, o.most).flatMap(({ zone, lat, lon }) => {
		const job = zoneJob(
			zone,
			treelineAt(data, zone, lat, lon),
			windSource(wind, lat, lon, o.day === 'today' ? 'past48' : 'next24'),
			o.windSnowCm,
			o.day,
			o.pick
		);
		return job ? [{ zone, job }] : [];
	});
}

/** The server's settings in the shape the scoring code takes. */
export function concernParams(c: ConcernOut): ConcernParams {
	return {
		slope: c.slope.map(([a, f]) => [a, f] as [number, number]),
		likelihood: c.likelihood,
		size: c.size,
		matchOther: c.match_other,
		matchNone: c.match_none,
		windLoaded: c.wind_loaded,
		windScoured: c.wind_scoured,
		windEffect: c.wind_effect,
		sun: c.sun,
		sunHours: c.sun_hours,
		classes: [c.classes[0], c.classes[1], c.classes[2]],
		runout: {
			minClass: c.runout_min_class,
			slope: c.runout_slope,
			minArea: c.runout_min_area_m2,
			angle: c.runout_angle,
			maxHead: c.runout_max_head_m
		}
	};
}

/** "2026-12-10" as [2026, 12, 10]. */
export function ymd(date: string): [number, number, number] {
	const [y, m, d] = date.split('-').map(Number);
	return [y, m, d];
}
