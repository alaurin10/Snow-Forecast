// The Avalanche layer's start zones (docs/MAP-PLAN.md, B7.3): the app's own experimental
// estimate, never a forecast. For each spot:
//
//   score = (base + wind + sun) × slope × match
//
//   base   the published danger (1–5) for the spot's elevation band, on the day shown
//   slope  0 below 25°, rising to 1 at 35–42°, less again on the steepest ground
//   match  where the spot's aspect and band are in a listed avalanche problem, the factor
//          for its published likelihood × that for its largest size; lower elsewhere
//   wind   more where the wind-effect layer says loaded (in a wind or storm slab problem,
//          or everywhere after a lot of snow), less where it says scoured
//   sun    more on sunny east-to-west slopes (in a wet-snow problem, or everywhere on a
//          warming day)
//
// and where several problems match, the one that scores highest. Smoothed to the size of a
// slope that slides (avygrid.ts) and drawn in three steps of one colour that is not the
// danger scale's; the lowest scores aren't drawn. The numbers come from the server (config
// `terrain:`), which also decides whether it's offered at all. Where a slide from here
// could run is in runout.ts.
import { SECTORS, sectorOf, type Sector } from './analysis';
import { smooth } from './grid';

export type Band = 'alpine' | 'treeline' | 'below';
export const BANDS: readonly Band[] = ['alpine', 'treeline', 'below'] as const;

/** Lowest and highest elevations the map deals in, metres. */
const LOW = -500;
const HIGH = 9000;

/** The band a height is in, from the treeline band [bottom, top] in metres. */
export function bandOf(elev: number, treeline: readonly [number, number]): Band {
	if (elev < treeline[0]) return 'below';
	return elev < treeline[1] ? 'treeline' : 'alpine';
}

/** The elevations a band covers, metres. */
export function bandRange(band: Band, treeline: readonly [number, number]): [number, number] {
	if (band === 'below') return [LOW, treeline[0]];
	if (band === 'treeline') return [treeline[0], treeline[1]];
	return [treeline[1], HIGH];
}

/** Bands as elevation ranges, neighbours merged (alpine + treeline is one range). */
export function bandRanges(bands: readonly Band[], treeline: readonly [number, number]) {
	const order: Band[] = ['below', 'treeline', 'alpine'];
	const out: [number, number][] = [];
	for (const b of order) {
		if (!bands.includes(b)) continue;
		const [lo, hi] = bandRange(b, treeline);
		const last = out[out.length - 1];
		if (last && last[1] === lo) last[1] = hi;
		else out.push([lo, hi]);
	}
	return out;
}

/** A table of [at, value] pairs, rising: straight lines between them, flat beyond them. */
export type Table = readonly (readonly [number, number])[];

export function lookup(table: Table, at: number): number {
	const last = table.length - 1;
	if (at <= table[0][0]) return table[0][1];
	for (let i = 1; i <= last; i++) {
		const [x1, y1] = table[i];
		if (at < x1) {
			const [x0, y0] = table[i - 1];
			return y0 + ((y1 - y0) * (at - x0)) / (x1 - x0);
		}
	}
	return table[last][1];
}

/** The server's settings (config `terrain:`), as `GET /api/map/concern` sends them. */
export interface ConcernParams {
	/** [degrees, factor], rising; 0 below the first. */
	slope: [number, number][];
	/** Factor by likelihood, in the centers' words ("very likely"). */
	likelihood: Record<string, number>;
	/** [size, factor], rising. */
	size: [number, number][];
	matchOther: number;
	matchNone: number;
	windLoaded: number;
	windScoured: number;
	/** Wind effect (−1 to 1, after scaling by the transport) beyond which it counts. */
	windEffect: number;
	sun: number;
	sunHours: number;
	/** Scores at which elevated, high and very high start. */
	classes: [number, number, number];
	runout: RunoutParams;
}

export interface RunoutParams {
	/** The lowest class a slide starts from. */
	minClass: number;
	/** The slopes it starts on, degrees. */
	slope: [number, number];
	/** Start zones smaller than this are left out, square metres. */
	minArea: number;
	/** [size, degrees], rising sizes: the angle a slide of that size stops at. */
	angle: [number, number][];
	/** The most height a slide's speed can be worth, metres. */
	maxHead: number;
}

export type ProblemKind = 'wind' | 'storm' | 'wet' | 'other';

/** What kind of problem a center's name describes (both providers' wording). */
export function problemKind(name: string): ProblemKind {
	const n = name.toLowerCase();
	if (n.includes('wind')) return 'wind';
	if (n.includes('storm') || n.includes('new snow')) return 'storm';
	if (n.includes('wet') || n.includes('glide')) return 'wet';
	return 'other';
}

const LIKELY = ['unlikely', 'possible', 'likely', 'very likely', 'almost certain'];

/** The likelihoods in a center's words: "likely–very likely" is two. Unknown words: none. */
export function likelihoods(text: string | null | undefined): string[] {
	return (text ?? '')
		.toLowerCase()
		.split(/\s*(?:–|-|_|\bto\b|\/)\s*/)
		.filter((w) => LIKELY.includes(w));
}

/** The smallest and largest size a center gives ("1–2.5"), or null. */
export function sizeRange(text: string | null | undefined): [number, number] | null {
	const n = (text ?? '')
		.match(/\d+(?:\.\d+)?/g)
		?.map(Number)
		.filter((x) => x > 0 && x <= 5);
	return n?.length ? [Math.min(...n), Math.max(...n)] : null;
}

/** One listed problem, as the index uses it. Empty lists mean "all". */
export interface ConcernProblem {
	name: string;
	aspects: Sector[];
	bands: Band[];
	/** As published, e.g. "likely"; null when not. */
	likelihood: string | null;
	/** Smallest and largest published size; null when not. */
	sizes: [number, number] | null;
}

export interface ConcernInputs {
	/** The published danger for the day by band (null: no rating for that band). */
	danger: Record<Band, number | null>;
	/** Bottom and top of the treeline band, metres. */
	treeline: [number, number];
	problems: ConcernProblem[];
	/** Only terrain in these problems (one is picked), not the rest. */
	only: boolean;
	/** Wind effect is known here (a location's wind is near enough and moved snow). */
	wind: boolean;
	/** So much new snow that loading counts whatever the problem. */
	deepSnow: boolean;
	/** Warming or rain on snow is flagged: sunny slopes count whatever the problem. */
	warmDay: boolean;
}

export interface Spot {
	elev: number;
	slope: number;
	aspect: number;
	/** Wind effect after scaling by the transport, −1 to 1; null when not worked out. */
	wind: number | null;
	/** Hours of direct sun that day; null when not worked out. */
	sunHours: number | null;
}

export interface ConcernFactors {
	band: Band;
	/** Published danger for the band; null means the index has nothing to say here. */
	base: number | null;
	slope: number;
	match: number;
	/** The listed problem behind the score, or null. */
	problem: ConcernProblem | null;
	wind: number;
	sun: number;
	score: number;
	/** 0 lower, 1 elevated, 2 high, 3 very high; −1 not drawn (gentle ground, no rating). */
	cls: number;
}

/** E, SE, S, SW and W, as indexes into SECTORS. */
const sunny = (sector: number) => sector >= 2 && sector <= 6;

/** The slope factor: the table's, 0 below its first angle. */
export function slopeFactor(deg: number, table: Table): number {
	return deg < table[0][0] ? 0 : lookup(table, deg);
}

export function concernClass(score: number, classes: readonly [number, number, number]): number {
	if (score <= 0) return -1;
	if (score < classes[0]) return 0;
	if (score < classes[1]) return 1;
	return score < classes[2] ? 2 : 3;
}

/** A problem's part in the match: its likelihood's factor × its largest size's. */
export function problemWeight(pr: ConcernProblem, p: ConcernParams): number {
	const l = likelihoods(pr.likelihood)
		.map((w) => p.likelihood[w])
		.filter((f) => f != null);
	const likely = l.length ? l.reduce((a, b) => a + b, 0) / l.length : 1;
	return likely * (pr.sizes ? lookup(p.size, pr.sizes[1]) : 1);
}

/** The sizes taken for a problem that doesn't give any, and where none is listed. */
export const DEFAULT_SIZES: [number, number] = [1, 2];

/**
 * The index for a zone's inputs, one spot at a time without making anything (the painting
 * loop calls it for every pixel): `at` leaves its answer in the fields.
 */
export class Scorer {
	cls = -1;
	score = 0;
	slope = 0;
	match = 0;
	wind = 0;
	sun = 0;
	/** Index of the problem behind the score, −1 for none. */
	problem = -1;
	/** Bits of the problems a slide could start in here (their own class is high enough). */
	starts = 0;

	private readonly weights: number[];
	private readonly takesWind: boolean[];
	private readonly takesSun: boolean[];
	/** Bits of the problems listed for each band and sector (band × 8 + sector). */
	private readonly listed = new Uint32Array(24);
	private readonly bases: (number | null)[];
	/** The slope factor by tenth of a degree. */
	private readonly slopes = new Float64Array(901);

	constructor(
		private readonly inp: ConcernInputs,
		private readonly p: ConcernParams
	) {
		this.weights = inp.problems.map((pr) => problemWeight(pr, p));
		const kinds = inp.problems.map((pr) => problemKind(pr.name));
		this.takesWind = kinds.map((k) => inp.deepSnow || k === 'wind' || k === 'storm');
		this.takesSun = kinds.map((k) => inp.warmDay || k === 'wet');
		this.bases = BANDS.map((b) => inp.danger[b]);
		BANDS.forEach((band, b) =>
			SECTORS.forEach((s, k) => {
				inp.problems.forEach((pr, i) => {
					if (
						(!pr.aspects.length || pr.aspects.includes(s)) &&
						(!pr.bands.length || pr.bands.includes(band))
					)
						this.listed[b * 8 + k] |= 1 << i;
				});
			})
		);
		for (let i = 0; i < this.slopes.length; i++) this.slopes[i] = slopeFactor(i / 10, p.slope);
	}

	/** `sector` is the aspect's index into SECTORS. */
	at(
		elev: number,
		slope: number,
		sector: number,
		wind: number | null,
		sunHours: number | null
	): number {
		const { inp, p } = this;
		const b = elev < inp.treeline[0] ? 2 : elev < inp.treeline[1] ? 1 : 0;
		const base = this.bases[b];
		this.slope = this.slopes[Math.min(900, Math.floor(slope * 10 + 1e-6))];
		this.score = this.match = this.wind = this.sun = 0;
		this.cls = this.problem = -1;
		this.starts = 0;
		const bits = this.listed[b * 8 + sector];
		const effect = inp.wind && wind != null ? wind : 0;
		const loaded = effect >= p.windEffect ? p.windLoaded : 0;
		const scoured = effect <= -p.windEffect ? p.windScoured : 0;
		const sun = sunHours != null && sunHours >= p.sunHours && sunny(sector) ? p.sun : 0;
		let best = -1;
		for (let i = 0; i < this.weights.length; i++) {
			if (!(bits & (1 << i))) continue;
			const w = scoured + (this.takesWind[i] ? loaded : 0);
			const s = this.takesSun[i] ? sun : 0;
			const score = ((base ?? 0) + w + s) * this.slope * this.weights[i];
			if (
				base != null &&
				slope >= p.runout.slope[0] &&
				slope <= p.runout.slope[1] &&
				concernClass(score, p.classes) >= p.runout.minClass
			)
				this.starts |= 1 << i;
			if (score > best) {
				best = score;
				this.problem = i;
				this.match = this.weights[i];
				this.wind = w;
				this.sun = s;
			}
		}
		if (this.problem < 0) {
			if (inp.only) return -1;
			this.match = this.weights.length ? p.matchOther : p.matchNone;
			this.wind = scoured + (inp.deepSnow ? loaded : 0);
			this.sun = inp.warmDay ? sun : 0;
			best = ((base ?? 0) + this.wind + this.sun) * this.slope * this.match;
			// No problems listed: a slide can start wherever the class says.
			if (
				!this.weights.length &&
				base != null &&
				slope >= p.runout.slope[0] &&
				slope <= p.runout.slope[1] &&
				concernClass(best, p.classes) >= p.runout.minClass
			)
				this.starts = 1;
		}
		if (base == null) return -1;
		this.score = best;
		return (this.cls = concernClass(best, p.classes));
	}

	/** The sizes for a bit of `starts`. */
	sizes(i: number): [number, number] {
		return this.inp.problems[i]?.sizes ?? DEFAULT_SIZES;
	}

	/** The last spot's answer as an object, for the map panel. */
	factors(elev: number): ConcernFactors {
		const band = bandOf(elev, this.inp.treeline);
		return {
			band,
			base: this.inp.danger[band],
			slope: this.slope,
			match: this.match,
			problem: this.inp.problems[this.problem] ?? null,
			wind: this.wind,
			sun: this.sun,
			score: this.score,
			cls: this.cls
		};
	}
}

/** Every factor for one spot. */
export function concernAt(s: Spot, inp: ConcernInputs, p: ConcernParams): ConcernFactors {
	const k = new Scorer(inp, p);
	k.at(s.elev, s.slope, SECTORS.indexOf(sectorOf(s.aspect)), s.wind, s.sunHours);
	return k.factors(s.elev);
}

/** The classes, pale to dark in one colour that isn't on the danger scale: the darker, the
 *  more to look out for. "Lower" is only ever named at a tap, never drawn. */
export const CONCERN_CLASSES = [
	{ label: 'Lower', color: '#d9b9c8', alpha: 0 },
	{ label: 'Elevated', color: '#f06aa8', alpha: 0.72 },
	{ label: 'High', color: '#cf1268', alpha: 0.95 },
	{ label: 'Very high', color: '#7d0a45', alpha: 1 }
] as const;

function rgb(hex: string): [number, number, number] {
	const n = parseInt(hex.slice(1), 16);
	return [n >> 16, (n >> 8) & 255, n & 255];
}

/** Runouts as drawn: how far the largest listed size could run, and the smallest. Cold
 *  against the start zones' hot, but no map's blue for water, nor on the danger scale. */
export const RUNOUT_COLOR = '#5f45e6';
export const RUNOUT_ALPHA = { outer: 0.42, inner: 0.75 } as const;

/** Half the width of a class's edge, in score: soft enough to draw as a line, not steps. */
const EDGE = 0.1;

/**
 * The layer as RGBA: runouts underneath (`reach`: 0 none, 1 the largest size's alone, 2 the
 * smallest's too; left out when they're off), and the start zones by score over them.
 */
export function paintAvalanche(
	score: Float32Array,
	classes: readonly [number, number, number],
	W: number,
	H: number,
	reach?: Uint8Array
): Uint8ClampedArray<ArrayBuffer> {
	const n = score.length;
	const out = new Uint8ClampedArray(n * 4);
	let run: Float32Array | null = null;
	if (reach) {
		// Under the start zones too, so the two meet with no gap between them.
		run = new Float32Array(n);
		for (let i = 0; i < n; i++) run[i] = score[i] >= classes[0] ? 2 : reach[i];
		run = smooth(run, W, H, 1.3);
	}
	const step = (v: number, at: number, w: number) =>
		v <= at - w ? 0 : v >= at + w ? 1 : (v - at + w) / (2 * w);
	const cold = rgb(RUNOUT_COLOR);
	const cols = CONCERN_CLASSES.slice(1).map((c) => [...rgb(c.color), c.alpha]);
	for (let i = 0, j = 0; i < n; i++, j += 4) {
		const s = score[i];
		const u = run ? run[i] : 0;
		if (s <= classes[0] - EDGE && u < 0.3) continue;
		// Colours here are multiplied by their alpha, so mixing them is a plain average.
		let a =
			RUNOUT_ALPHA.outer * step(u, 0.5, 0.2) +
			(RUNOUT_ALPHA.inner - RUNOUT_ALPHA.outer) * step(u, 1.5, 0.2);
		let r = cold[0] * a;
		let g = cold[1] * a;
		let b = cold[2] * a;
		for (let k = 0; k < 3; k++) {
			const t = step(s, classes[k], EDGE);
			if (!t) break;
			const [cr, cg, cb, ca] = cols[k];
			r += (cr * ca - r) * t;
			g += (cg * ca - g) * t;
			b += (cb * ca - b) * t;
			a += (ca - a) * t;
		}
		if (a <= 0) continue;
		out[j] = r / a;
		out[j + 1] = g / a;
		out[j + 2] = b / a;
		out[j + 3] = a * 255;
	}
	return out;
}

/** Sectors in their compass order, for validating what a center sent. */
export function sectors(list: readonly string[]): Sector[] {
	return SECTORS.filter((s) => list.includes(s));
}
