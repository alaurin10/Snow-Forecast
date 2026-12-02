// Where the "3D view" button looks from: a heading worked out for each location, so a
// resort opens facing its runs (like its trail map) rather than its back side.
//
// With downhill runs near the location, the camera stands below them and looks up the
// way they come down: every stretch of run votes for looking along it uphill, as much as
// it climbs. Without runs (backcountry, touring), the slopes round the location vote the
// same way, the nearer the more. Each candidate heading counts only the slopes rising in
// front of it, so a summit with one big face looks at that face, and a resort with two
// sides picks the bigger one instead of an average that faces neither.
//
// Plain code: the elevations come in from the terrain worker (MapView asks it), so the
// sums are tested here without a map.

export type LngLat = [number, number];

/** How far round a location its runs count (a resort's pin is often at its base). */
export const RUN_RADIUS_M = 3000;
/** Run lines resampled to about this spacing before their elevations are asked for. */
const RUN_STEP_M = 80;
/** At most this many points along the runs (big resorts are thinned evenly). */
const MAX_RUN_POINTS = 900;
/** The slopes round a location without runs: a grid this wide, this many points a side… */
const GRID_SPAN_M = 6000;
const GRID_N = 25;
/** …each weighted by its distance from the location (a Gaussian this wide). */
const GRID_SIGMA_M = 1500;
/** Candidate headings: every 5°. */
const STEPS = 72;
/** Faces within this share of the best tie, and the one looked at most northward wins:
 *  sunlit south faces read best on the imagery. */
const TIE = 0.1;
/** Below this contrast between the best and worst heading, the terrain has no front. */
const MIN_CONTRAST = 0.12;

/** The heading used when the terrain can't say (a little west of north, as before). */
export const DEFAULT_BEARING = -20;

const M_PER_DEG = 111_320;

/** Metres east and north of `o`, near it. */
function local(o: LngLat, p: LngLat): [number, number] {
	const k = Math.cos((o[1] * Math.PI) / 180);
	return [(p[0] - o[0]) * M_PER_DEG * k, (p[1] - o[1]) * M_PER_DEG];
}
function unlocal(o: LngLat, x: number, y: number): LngLat {
	const k = Math.cos((o[1] * Math.PI) / 180);
	return [o[0] + x / (M_PER_DEG * k), o[1] + y / M_PER_DEG];
}

/** The downhill runs with a point within RUN_RADIUS_M of `at`, whole. */
export function nearbyRuns(fc: GeoJSON.FeatureCollection | null, at: LngLat): LngLat[][] {
	if (!fc) return [];
	const out: LngLat[][] = [];
	const r2 = RUN_RADIUS_M ** 2;
	for (const f of fc.features) {
		const p = f.properties;
		if (p?.kind !== 'run' || p.type !== 'downhill') continue;
		const lines =
			f.geometry.type === 'LineString'
				? [f.geometry.coordinates]
				: f.geometry.type === 'MultiLineString'
					? f.geometry.coordinates
					: [];
		for (const line of lines) {
			if (line.length < 2) continue;
			const near = line.some((c) => {
				const [x, y] = local(at, c as LngLat);
				return x * x + y * y <= r2;
			});
			if (near) out.push(line.map((c) => [c[0], c[1]] as LngLat));
		}
	}
	return out;
}

/** Each run resampled to about RUN_STEP_M, thinned evenly to MAX_RUN_POINTS in all. */
export function resampleRuns(runs: LngLat[][], at: LngLat): LngLat[][] {
	const dense = runs.map((line) => {
		const pts: LngLat[] = [line[0]];
		for (let i = 1; i < line.length; i++) {
			const [x0, y0] = local(at, line[i - 1]);
			const [x1, y1] = local(at, line[i]);
			const n = Math.max(1, Math.round(Math.hypot(x1 - x0, y1 - y0) / RUN_STEP_M));
			for (let j = 1; j <= n; j++)
				pts.push(unlocal(at, x0 + ((x1 - x0) * j) / n, y0 + ((y1 - y0) * j) / n));
		}
		return pts;
	});
	const total = dense.reduce((s, l) => s + l.length, 0);
	if (total <= MAX_RUN_POINTS) return dense;
	const every = Math.ceil(total / MAX_RUN_POINTS);
	return dense
		.map((l) => l.filter((_, i) => i % every === 0 || i === l.length - 1))
		.filter((l) => l.length >= 2);
}

/** The grid of points round a location whose elevations the slope method needs. */
export function gridPoints(at: LngLat): LngLat[] {
	const pts: LngLat[] = [];
	const step = GRID_SPAN_M / (GRID_N - 1);
	for (let r = 0; r < GRID_N; r++)
		for (let c = 0; c < GRID_N; c++)
			pts.push(unlocal(at, -GRID_SPAN_M / 2 + c * step, GRID_SPAN_M / 2 - r * step));
	return pts;
}

/** Uphill pieces: a direction (metres east, north) and how much it counts. */
type Votes = { e: number; n: number; w: number }[];

function runVotes(runs: LngLat[][], elev: number[][], at: LngLat): Votes {
	const v: Votes = [];
	runs.forEach((line, k) => {
		const h = elev[k];
		for (let i = 1; i < line.length; i++) {
			const [x0, y0] = local(at, line[i - 1]);
			const [x1, y1] = local(at, line[i]);
			const len = Math.hypot(x1 - x0, y1 - y0);
			const dh = h[i] - h[i - 1];
			if (!len || !Number.isFinite(dh) || !dh) continue;
			// Pointing uphill, counting the climb.
			const s = dh > 0 ? 1 : -1;
			v.push({ e: (s * (x1 - x0)) / len, n: (s * (y1 - y0)) / len, w: Math.abs(dh) });
		}
	});
	return v;
}

function gridVotes(elev: number[]): Votes {
	const v: Votes = [];
	const step = GRID_SPAN_M / (GRID_N - 1);
	const at = (r: number, c: number) => elev[r * GRID_N + c];
	for (let r = 1; r < GRID_N - 1; r++)
		for (let c = 1; c < GRID_N - 1; c++) {
			// Row 0 is the north edge: north is up the rows.
			const ge = (at(r, c + 1) - at(r, c - 1)) / (2 * step);
			const gn = (at(r - 1, c) - at(r + 1, c)) / (2 * step);
			const g = Math.hypot(ge, gn);
			if (!g || !Number.isFinite(g)) continue;
			const x = -GRID_SPAN_M / 2 + c * step;
			const y = GRID_SPAN_M / 2 - r * step;
			const w = Math.exp(-(x * x + y * y) / (2 * GRID_SIGMA_M ** 2));
			v.push({ e: ge / g, n: gn / g, w: g * w });
		}
	return v;
}

/**
 * The heading (degrees clockwise from north, as MapLibre's bearing) that faces the most
 * climb in front of it, or null when no heading stands out (flat ground, a lone cone).
 */
export function bestHeading(votes: Votes): number | null {
	if (!votes.length) return null;
	const score = new Float64Array(STEPS);
	for (let i = 0; i < STEPS; i++) {
		const t = (i * 2 * Math.PI) / STEPS;
		const ue = Math.sin(t);
		const un = Math.cos(t);
		let s = 0;
		for (const v of votes) {
			const d = v.e * ue + v.n * un;
			if (d > 0) s += v.w * d;
		}
		score[i] = s;
	}
	// Smoothed over ±10°, so one long run doesn't pull to a spike.
	const smooth = Array.from(
		{ length: STEPS },
		(_, i) =>
			(score[(i - 2 + STEPS) % STEPS] +
				2 * score[(i - 1 + STEPS) % STEPS] +
				3 * score[i] +
				2 * score[(i + 1) % STEPS] +
				score[(i + 2) % STEPS]) /
			9
	);
	const hi = Math.max(...smooth);
	const lo = Math.min(...smooth);
	if (!(hi > 0) || (hi - lo) / hi < MIN_CONTRAST) return null;
	// The peaks (each face's best heading) close to the best one; the most northward.
	let best = -1;
	for (let i = 0; i < STEPS; i++) {
		const v = smooth[i];
		const peak = v >= smooth[(i + 1) % STEPS] && v > smooth[(i - 1 + STEPS) % STEPS];
		if (!peak || v < hi * (1 - TIE)) continue;
		if (best < 0 || Math.cos((i * 2 * Math.PI) / STEPS) > Math.cos((best * 2 * Math.PI) / STEPS))
			best = i;
	}
	if (best < 0) best = smooth.indexOf(hi);
	const deg = (best * 360) / STEPS;
	return deg > 180 ? deg - 360 : deg;
}

/** Where to look from, and at. */
export interface Viewpoint {
	center: LngLat;
	bearing: number;
	zoom: number;
}

/** The middle of the runs (by their points), and how far out most of them reach. */
function runsFrame(runs: LngLat[][], at: LngLat): { center: LngLat; reach: number } {
	const pts = runs.flat().map((p) => local(at, p));
	const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length;
	const cy = pts.reduce((s, p) => s + p[1], 0) / pts.length;
	const d = pts.map((p) => Math.hypot(p[0] - cx, p[1] - cy)).sort((a, b) => a - b);
	return { center: unlocal(at, cx, cy), reach: d[Math.floor(d.length * 0.85)] ?? 0 };
}

/** The zoom the button has always used: about 4 km across a phone, close in. */
export const VIEW_ZOOM = 13.5;

/**
 * The view for a location. `elevations` answers for a list of points (the terrain
 * worker's profile); `runs` are its nearby downhill runs (nearbyRuns). Falls back to the
 * location itself at DEFAULT_BEARING when the terrain has no front.
 */
export async function viewpoint(
	at: LngLat,
	runs: LngLat[][],
	elevations: (pts: LngLat[]) => Promise<number[]>
): Promise<Viewpoint> {
	const plain = { center: at, bearing: DEFAULT_BEARING, zoom: VIEW_ZOOM };
	if (runs.length) {
		const lines = resampleRuns(runs, at);
		const flat = await elevations(lines.flat());
		const elev: number[][] = [];
		let k = 0;
		for (const l of lines) {
			elev.push(flat.slice(k, k + l.length));
			k += l.length;
		}
		const heading = bestHeading(runVotes(lines, elev, at));
		if (heading != null) {
			const { center, reach } = runsFrame(lines, at);
			// Zoomed out a little for a resort that's spread wide, never far.
			const zoom = Math.min(14, Math.max(12.5, VIEW_ZOOM - Math.log2(Math.max(reach, 1) / 1500)));
			return { center, bearing: heading, zoom };
		}
	}
	const heading = bestHeading(gridVotes(await elevations(gridPoints(at))));
	return heading == null ? plain : { ...plain, bearing: heading };
}
