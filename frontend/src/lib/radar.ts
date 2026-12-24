// Precipitation for the map: one timeline from three hours ago to 16 days ahead, in one
// set of colours for rain, mix/ice and snow by rate.
//
// The server draws every frame (backend/snowwatch/maps/) over western North America and
// lists them in /api/precip, each as numbers the map colours itself (./map/precip/).
// Sources: Environment Canada's North American radar composite (past 3 h, typed) and its
// nowcast (next 72 min, handing over to the forecast as it goes). Then the forecast, with
// NOAA's models in the US and Canada's in Canada at every lead time, blended across the
// border: hourly to ~48 h (HRRR, then NBM's hourly fields; HRDPS), 3-hourly to ~84 h (NBM;
// RDPS), 6-hourly to 10 days (NBM; GDPS) and on to 16 days (NOAA's GFS, with NBM over it
// in the US to day 11: milestone 4B). The server blends the sources as numbers, so there
// are no joins to see.
import type { UnitSystem } from './units';

const HOUR = 3600;

// ---- Colours (the backend draws with the same ones: keep them in step) ------------------

export type PrecipKind = 'snow' | 'mix' | 'rain';

export interface RampStep {
	/** Lower bound, mm of water per hour (cm of snow per hour for snow). */
	from: number;
	color: string;
}

export interface Ramp {
	kind: PrecipKind;
	label: string;
	steps: RampStep[];
}

/**
 * Snow amounts are per hour: at a typical 10:1 ratio, 1 mm of water is about 1 cm of
 * snow, so the model's water equivalent and the radar's snow rate share one ramp.
 */
export const RAMPS: Record<PrecipKind, Ramp> = {
	snow: {
		kind: 'snow',
		label: 'Snow',
		steps: [
			{ from: 0.1, color: '#c6dbef' },
			{ from: 0.5, color: '#8fbfe6' },
			{ from: 1, color: '#4a90d9' },
			{ from: 2, color: '#2c5fb8' },
			{ from: 3, color: '#173f8a' }
		]
	},
	mix: {
		kind: 'mix',
		label: 'Mix / ice',
		steps: [
			{ from: 0.1, color: '#b893ea' },
			{ from: 1, color: '#9b6be0' }
		]
	},
	rain: {
		kind: 'rain',
		label: 'Rain',
		steps: [
			{ from: 0.1, color: '#a6dba0' },
			{ from: 0.5, color: '#5aae61' },
			{ from: 1, color: '#1b7837' },
			{ from: 2.5, color: '#f4d03f' },
			{ from: 5, color: '#ee8a2a' },
			{ from: 10, color: '#d7301f' }
		]
	}
};

// ---- The frame list ------------------------------------------------------------------

/** Observed radar, the radar nowcast (echoes moved forward), or a model forecast. */
export type FrameKind = 'radar' | 'nowcast' | 'forecast';

export interface Frame {
	/** Unix seconds: a radar scan's time, a nowcast's time, or the end of a forecast span. */
	t: number;
	/** True for observed radar. */
	past: boolean;
	/** Picture file under /api/precip/. */
	file: string;
	/** Where the US forecast came from: "hrrr", "nbm", or "" (none, or radar). */
	south: string;
	kind: FrameKind;
	/**
	 * Hours the amount covers: 1 for hourly forecast frames, 3 and 6 beyond two days (shown
	 * as the average hourly rate), 0 for a rate at an instant (radar, nowcast).
	 */
	span_h: number;
	/**
	 * The sources blended into the frame: the main one for Canada (`north`) and for the US
	 * (`south`), e.g. "hrdps", "nbm", and one filling in where neither reaches (`fill`).
	 */
	src: {
		north?: string;
		south?: string;
		fill?: string;
		check?: string;
		with?: string;
		beyond?: string;
	};
	/**
	 * The instant the frame stands for (Unix seconds): a scan's or a nowcast's time, the
	 * middle of a forecast frame's span. Frames are ordered and blended by it.
	 */
	valid: number;
	/**
	 * The frame as numbers (backend/snowwatch/maps/dataframe.py), which the map colours
	 * itself: the file under /api/precip/, and how many of the box's pixels one of its
	 * pixels spans (1 for radar, 2 for hourly models, 4 beyond). Absent from an older server.
	 */
	data?: string;
	ds?: number;
	/** The pressure layer's isobars and highs and lows for the map to draw (under
	 *  /api/precip/; ../map/layers/isobars.ts). */
	lines?: string;
	/** The wind aloft's vectors for the map's moving lines (under /api/precip/;
	 *  ../map/layers/windflow.ts). */
	vectors?: string;
	/** The wind aloft: the region's fine picture at this time, laid over the frame's
	 *  coarse one (which covers the world), and its vectors. */
	fine?: string;
	/** The long range: the run of ECMWF's EC46 the week is from (Unix seconds). */
	run?: number;
	/** The long range: a month's other seasonal models beside SEAS5, by key ("nmme-cfsv2";
	 *  ../map/longrange.ts names them). */
	systems?: string[];
	fineVectors?: string;
}

/** Forecast snow over a window: Canada's models north of 49°N, NOAA's blend south of it. */
export interface Total {
	/** The window's actual length in hours (shorter than `window` if the models stop sooner). */
	hours: number;
	/** The window asked for, in hours: 12, 24, 48, 72, 120, 168, 240, and since milestone
	 *  4B 336 and 384 (to the end, from GFS past 10 days). */
	window: number;
	/** Unix seconds. */
	start: number;
	end: number;
	file: string;
	/** The models used, joined by "+" ("hrdps+rdps+gdps+nbm"). */
	source?: string;
	/** Each model used → when its run began (Unix seconds). */
	runs?: Record<string, number>;
	/**
	 * The terrain-adjusted tiles' URL template (`…/{z}/{x}/{y}.png`): the same total
	 * painted on the terrain by elevation, for zoomed-in views. Absent or null without them.
	 */
	tiles?: string | null;
}

/** The snow total as numbers to one moment from `TotalSteps.start` (backend
 *  snowwatch/maps/totaldata.py), for the Snow total's slider. */
export interface TotalStep {
	/** Unix seconds. */
	end: number;
	/** Hours from the start. */
	hours: number;
	/** The numbers file (under /api/precip/). */
	data: string;
}

export interface TotalSteps {
	/** Unix seconds. */
	start: number;
	steps: TotalStep[];
}

/**
 * A picture of one of the other weather layers (snow level, gusts, ridge wind, snow on the
 * ground, observed snowfall, clouds), drawn by the server like the frames.
 */
export interface LayerFrame {
	/** Unix seconds: the valid time; for observed snowfall the window's end. */
	t: number;
	file: string;
	kind: 'forecast' | 'observed';
	/** Observed snowfall: the window's length in hours. */
	hours: number;
	/** The sources used: Canada's (`north`) and the US's (`south`); for a long range
	 *  month drawn with NMME's models beside SEAS5, `with: "nmme"`. */
	src: { north?: string; south?: string; with?: string; beyond?: string };
	/** Each source → its run start or analysis time (Unix seconds). */
	runs: Record<string, number>;
	/** The frame as numbers, for the map to draw itself (temperature; forecast clouds with
	 *  their heights: ../map/precip/clouds.ts), the file under /api/precip/. */
	data?: string;
	/** Lines and labels for the map to draw over the picture (pressure: its isobars and
	 *  highs and lows, ../map/layers/isobars.ts), the file under /api/precip/. */
	lines?: string;
	/** A picture drawn over a box of its own rather than the index's (pressure and the
	 *  coarse wind aloft, over the world): [[south, west], [north, east]], and its size in
	 *  pixels. */
	bounds?: [[number, number], [number, number]];
	size?: [number, number];
	/** The wind aloft's vectors (east and north parts on a lat/lon grid) for the map's
	 *  arrows, the file under /api/precip/. */
	vectors?: string;
}

/** The index as the server writes it. Version 1 frames lack `kind`, `span_h` and `src`;
 *  before version 3 they lack `valid` and `data`. */
export interface PrecipIndex {
	version?: number;
	generated: string;
	/** [[south, west], [north, east]] the pictures cover. */
	bounds: [[number, number], [number, number]];
	width: number;
	height: number;
	frames: (Pick<Frame, 't' | 'past' | 'file' | 'south'> & Partial<Frame> & { hidden?: boolean })[];
	/** `window` arrived with the 10-day totals; older indexes have only `hours`. */
	totals?: (Omit<Total, 'window'> & { window?: number })[];
	/** Credit lines for the sources in use. */
	attribution?: string[];
	/** The other weather layers by name (from milestone 7 of the map). */
	layers?: Record<string, { frames?: Partial<LayerFrame>[] }>;
	/** The snow total as numbers at each step of its slider (newer servers). */
	steps?: Partial<TotalSteps> | null;
	/** Unix seconds: where the forecast becomes less certain, 10 days from the hour the
	 *  index was written (milestone 4B; absent from older servers). */
	less_certain_from?: number;
	/** El Niño / La Niña, for the Long range layer's info panel (newer servers). */
	enso?: Enso | null;
}

/** NOAA's El Niño / La Niña status, as its Climate Prediction Center words it (backend
 *  snowwatch/cpc.py). */
export interface Enso {
	/** "El Niño Advisory", "La Niña Watch", "Not Active", … */
	status: string;
	synopsis: string;
	/** The discussion's date, ISO. */
	issued: string | null;
	/** Set while an El Niño or La Niña is on or expected. */
	phase: 'el_nino' | 'la_nina' | null;
}

export interface Timeline {
	frames: Frame[];
	bounds: PrecipIndex['bounds'];
	/** Picture size in pixels. */
	width: number;
	height: number;
	/** Index of the latest radar frame ("now"), or -1. */
	now: number;
	/** Index of the last nowcast frame, or -1. */
	nowcastEnd: number;
	/** Index of the first 3- or 6-hour frame (beyond ~48 h, loaded on demand), or -1. */
	extendedFrom: number;
	/** Unix seconds where the forecast becomes less certain (10 days out), or null. */
	lessCertainAt: number | null;
	/** Where that falls on the slider (a frame's index, or between two), or -1 if the
	 *  frames don't reach past it. Days 11–16 lie beyond it: loaded when the slider gets
	 *  there, and the player stops at it. */
	lessCertain: number;
	totals: Total[];
	/** The snow total as numbers, step by step; null from an older server. */
	steps: TotalSteps | null;
	attribution: string[];
	/** The other weather layers by name, each in time order (snowfall by window). */
	layers: Record<string, LayerFrame[]>;
	/** El Niño / La Niña, or null. */
	enso: Enso | null;
}

const ORDER: Record<FrameKind, number> = { radar: 0, nowcast: 1, forecast: 2 };

/**
 * Turn the server's list into a timeline: radar, then the nowcast, then the forecast, each
 * after the last by the instants they stand for. A forecast frame standing for a time the
 * nowcast has already reached is left out (an older server lists them: the model would
 * show in the middle of the nowcast).
 */
export function toTimeline(ix: PrecipIndex): Timeline {
	const all: Frame[] = [...(ix.frames ?? [])]
		.filter((f) => typeof f?.t === 'number' && typeof f?.file === 'string' && !f.hidden)
		.map((f) => {
			const kind: FrameKind =
				f.kind === 'radar' || f.kind === 'nowcast' || f.kind === 'forecast'
					? f.kind
					: f.past
						? 'radar'
						: 'forecast';
			const span_h = typeof f.span_h === 'number' ? f.span_h : kind === 'forecast' ? 1 : 0;
			return {
				...f,
				kind,
				past: kind === 'radar',
				span_h,
				src: f.src ?? {},
				valid: f.valid || (kind === 'forecast' ? f.t - (span_h * HOUR) / 2 : f.t)
			};
		})
		.sort((a, b) => a.valid - b.valid || ORDER[a.kind] - ORDER[b.kind]);
	const reached = Math.max(-Infinity, ...all.filter((f) => f.kind !== 'forecast').map((f) => f.t));
	const frames = all.filter((f) => f.kind !== 'forecast' || f.valid > reached);
	let now = -1;
	let nowcastEnd = -1;
	let extendedFrom = -1;
	frames.forEach((f, i) => {
		if (f.kind === 'radar') now = i;
		if (f.kind === 'nowcast') nowcastEnd = i;
		if (f.kind === 'forecast' && f.span_h > 1 && extendedFrom < 0) extendedFrom = i;
	});
	const totals: Total[] = (ix.totals ?? [])
		.filter((t) => typeof t?.hours === 'number' && typeof t?.file === 'string')
		.map((t) => ({
			...t,
			window: typeof t.window === 'number' && t.window > 0 ? t.window : t.hours
		}))
		.sort((a, b) => a.window - b.window);
	const layers: Record<string, LayerFrame[]> = {};
	for (const [name, layer] of Object.entries(ix.layers ?? {})) {
		layers[name] = (layer?.frames ?? [])
			.filter((f) => typeof f?.t === 'number' && typeof f?.file === 'string')
			.map((f) => ({
				t: f.t!,
				file: f.file!,
				kind: f.kind === 'observed' ? ('observed' as const) : ('forecast' as const),
				hours: typeof f.hours === 'number' ? f.hours : 0,
				src: f.src ?? {},
				runs: f.runs ?? {},
				...(typeof f.data === 'string' && f.data ? { data: f.data } : {}),
				...(typeof f.lines === 'string' && f.lines ? { lines: f.lines } : {}),
				...(typeof f.vectors === 'string' && f.vectors ? { vectors: f.vectors } : {}),
				...(isBox(f.bounds, f.size) ? { bounds: f.bounds, size: f.size } : {})
			}))
			.sort((a, b) => a.hours - b.hours || a.t - b.t);
	}
	const stepList = (ix.steps?.steps ?? [])
		.filter(
			(x) =>
				typeof x?.end === 'number' && typeof x?.hours === 'number' && typeof x?.data === 'string'
		)
		.sort((a, b) => a.end - b.end);
	const steps: TotalSteps | null =
		typeof ix.steps?.start === 'number' && stepList.length
			? { start: ix.steps.start, steps: stepList }
			: null;
	const lessCertainAt =
		typeof ix.less_certain_from === 'number' && ix.less_certain_from > 0
			? ix.less_certain_from
			: null;
	return {
		steps,
		frames,
		bounds: ix.bounds,
		width: ix.width,
		height: ix.height,
		now,
		nowcastEnd,
		extendedFrom,
		lessCertainAt,
		lessCertain: lessCertainPos(frames, lessCertainAt),
		totals,
		attribution: Array.isArray(ix.attribution) ? ix.attribution : [],
		layers,
		enso: isEnso(ix.enso) ? ix.enso : null
	};
}

function isEnso(v: unknown): v is Enso {
	if (!v || typeof v !== 'object') return false;
	const e = v as Record<string, unknown>;
	return (
		typeof e.status === 'string' &&
		typeof e.synopsis === 'string' &&
		(e.phase === 'el_nino' || e.phase === 'la_nina' || e.phase === null)
	);
}

/** A frame's own box, as the server writes it: two corners and a size. */
function isBox(bounds: unknown, size: unknown): boolean {
	const num = (v: unknown) => typeof v === 'number' && Number.isFinite(v);
	const pair = (v: unknown) => Array.isArray(v) && v.length === 2 && v.every(num);
	return (
		Array.isArray(bounds) &&
		bounds.length === 2 &&
		bounds.every(pair) &&
		pair(size) &&
		(size as number[]).every((v) => v > 0)
	);
}

/** Why the timeline isn't available, in words for the map. */
export class PrecipError extends Error {
	constructor(
		readonly kind: 'building' | 'offline' | 'server',
		message: string
	) {
		super(message);
	}
}

export async function loadTimeline(): Promise<Timeline> {
	let res: Response;
	try {
		res = await fetch('/api/precip', { cache: 'no-cache' });
	} catch {
		throw new PrecipError('offline', "Can't reach Snow Watch right now.");
	}
	if (res.status === 503) {
		// The server says the frames aren't drawn yet; the offline cache says "offline".
		const detail = await res
			.json()
			.then((j: { detail?: string }) => j.detail ?? '')
			.catch(() => '');
		if (detail === 'offline') throw new PrecipError('offline', "Can't reach Snow Watch right now.");
		throw new PrecipError(
			'building',
			'The server is still drawing the precipitation frames (about a minute and a half after an update).'
		);
	}
	if (!res.ok) {
		throw new PrecipError(
			'server',
			`Precipitation is unavailable (server answered ${res.status}).`
		);
	}
	const tl = toTimeline((await res.json()) as PrecipIndex);
	if (!tl.frames.length) {
		throw new PrecipError(
			'building',
			"The server hasn't drawn any precipitation frames yet: it may not reach the weather sources."
		);
	}
	return tl;
}

export const frameUrl = (f: { file: string }) => `/api/precip/${f.file}`;

export const dataUrl = (f: { data?: string }, base = '/api/precip') => `${base}/${f.data}`;

/** The radar beyond the box (docs/RADAR-PLAN.md M6): radar and nowcast over most of North
 *  America, coarser; null if the server has none. */
export const loadWide = () => loadFar('/api/precip/wide');

/** The radar round the world, with GFS where there's none and as its forecast (M8); null if
 *  the server has none. */
export const loadWorld = () => loadFar('/api/precip/world');

async function loadFar(url: string): Promise<Timeline | null> {
	try {
		const res = await fetch(url, { cache: 'no-cache' });
		if (!res.ok) return null;
		const tl = toTimeline((await res.json()) as PrecipIndex);
		return tl.frames.some((f) => f.data) ? tl : null;
	} catch {
		return null;
	}
}

/** The instant (Unix seconds) at a slider position: a frame's index, or between two. */
export function timeAt(frames: Pick<Frame, 'valid'>[], pos: number): number | null {
	if (!frames.length) return null;
	const p = Math.min(Math.max(pos, 0), frames.length - 1);
	const i = Math.floor(p);
	const a = frames[i].valid;
	const b = frames[Math.min(i + 1, frames.length - 1)].valid;
	return a + (b - a) * (p - i);
}

/** Where an instant falls among frames (an index, or between two); null if more than
 *  `slack` seconds outside them. */
export function posAt(frames: Pick<Frame, 'valid'>[], t: number, slack = 600): number | null {
	const n = frames.length;
	if (!n || t < frames[0].valid - slack || t > frames[n - 1].valid + slack) return null;
	if (t <= frames[0].valid) return 0;
	for (let i = 0; i < n - 1; i++) {
		const a = frames[i].valid;
		const b = frames[i + 1].valid;
		if (t <= b) return b > a ? i + (t - a) / (b - a) : i + 1;
	}
	return n - 1;
}

/** Where `at` (Unix seconds, from the index's `less_certain_from`) falls among frames, by
 *  their valid times: a frame's index or between two; -1 when there's no mark, or the
 *  frames don't run past it (an older server's loop ends at 10 days). */
export function lessCertainPos(frames: Pick<Frame, 'valid'>[], at: number | null): number {
	if (at === null || frames.length < 2 || frames[frames.length - 1].valid <= at) return -1;
	return posAt(frames, at, 0) ?? -1;
}

/** How long a frame stays on screen while playing, by the time to the next one: quick
 *  through 6- and 12-minute radar, slower through hourly and 3- and 6-hourly forecast,
 *  so the weather moves at a steadier pace. */
export function frameMs(stepS: number): number {
	const min = stepS / 60;
	if (min <= 12) return 300;
	if (min <= 60) return 450;
	if (min <= 180) return 550;
	return 650;
}

// ---- Labels ------------------------------------------------------------------

const clock = (d: Date) =>
	d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }).replace(':00', '');

/** "in 4 h" up to two days ahead, then "in 3 days". */
function aheadText(hours: number): string {
	if (hours < 48) return `in ${hours} h`;
	return `in ${Math.round(hours / 24)} days`;
}

/**
 * "2:40 PM" and "radar · 20 min ago" for a radar frame, "3:04 PM" and "nowcast · in 24 min"
 * for a nowcast, "Sat 5–6 AM" and "forecast · in 4 h" ahead, and beyond two days
 * "Fri 4–10 AM" and "6-hour avg · in 3 days" (short, so the label keeps one width).
 */
export function frameLabel(f: Frame, now = Date.now()): { when: string; rel: string } {
	if (f.kind === 'nowcast') {
		const when = new Date(f.t * 1000).toLocaleTimeString('en-US', {
			hour: 'numeric',
			minute: '2-digit'
		});
		const ahead = Math.round((f.t - now / 1000) / 60);
		return { when, rel: ahead <= 0 ? 'nowcast · now' : `nowcast · in ${ahead} min` };
	}
	if (f.kind === 'radar') {
		const d = new Date(f.t * 1000);
		const when = d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
		const ago = Math.round((now / 1000 - f.t) / 60);
		if (ago <= 10) return { when, rel: 'radar · now' };
		if (ago < 60) return { when, rel: `radar · ${ago} min ago` };
		const h = Math.floor(ago / 60);
		const m = ago % 60;
		return { when, rel: `radar · ${h} h${m ? ` ${m} min` : ''} ago` };
	}
	const span = (f.span_h || 1) * HOUR;
	const start = new Date((f.t - span) * 1000);
	const end = new Date(f.t * 1000);
	const day = start.toLocaleDateString('en-US', { weekday: 'short' });
	const a = clock(start);
	const b = clock(end);
	// "5–6 AM" when both ends share AM/PM, else "11 AM–12 PM".
	const [aNum, aMer] = a.split(' ');
	const [bNum, bMer] = b.split(' ');
	const range = aMer === bMer ? `${aNum}–${bNum} ${bMer}` : `${a}–${b}`;
	const ahead = Math.round((f.t - span - now / 1000) / HOUR);
	if (f.span_h > 1) {
		return {
			when: `${day} ${range}`,
			rel: `${f.span_h}-hour avg${ahead > 0 ? ` · ${aheadText(ahead)}` : ''}`
		};
	}
	return {
		when: `${day} ${range}`,
		rel: ahead <= 0 ? 'forecast · this hour' : `forecast · ${aheadText(ahead)}`
	};
}

/** Model names for the sources the server lists. */
const MODEL_NAMES: Record<string, string> = {
	hrdps: 'Canadian HRDPS',
	rdps: 'Canadian RDPS',
	gdps: 'Canadian GDPS',
	hrrr: 'NOAA HRRR',
	nbm: "NOAA's National Blend of Models",
	gfs: "NOAA's GFS"
};

const modelName = (s: string | undefined) => (s && MODEL_NAMES[s]) || s || '';

/** Where a frame came from, in a sentence for the map's info panel. */
export function frameSource(f: Frame): string {
	if (f.kind === 'radar') {
		if (f.src.north === 'rainviewer') return 'Observed by radar (RainViewer).';
		const base =
			"Observed by radar: Environment Canada's North American composite, which includes the US radars.";
		return f.src.check === 'mrms'
			? `${base} In the US, checked against NOAA's MRMS: echoes it finds false (ground clutter, the beam hitting a mountain) are left out, and it says rain or snow.`
			: base;
	}
	if (f.kind === 'nowcast') {
		return 'Nowcast: the latest radar echoes moved forward by Environment Canada, without growth or decay.';
	}
	const north = f.src.north || 'hrdps';
	const south = f.src.south ?? f.south;
	if (f.span_h > 1) {
		const avg = `Forecast, ${f.span_h}-hour average`;
		if (!south || south === north) return `${avg}: ${modelName(north)} model.`;
		return `${avg}: ${modelName(north)} model in Canada, ${modelName(south)} in the US, blended across the border.`;
	}
	if (!south) return `Forecast: ${modelName(north)} model where it reaches.`;
	if (south === north || south === f.src.fill || south === 'rdps')
		return `Forecast: ${modelName(north)} model where it reaches, ${modelName(south)} beyond.`;
	const fill = f.src.fill ? ` ${modelName(f.src.fill)} fills in where neither reaches.` : '';
	return `Forecast: ${modelName(north)} model in Canada, ${modelName(south)} in the US, blended across the border.${fill}`;
}

/** Shown with radar and nowcast frames. */
export const RADAR_GAPS = "Radar can't see into many mountain valleys.";

// ---- Legend ------------------------------------------------------------------

/** "0.4", "3" or "0.04": short, for the legend. */
const tidy = (n: number) => String(Number(n.toFixed(n < 0.1 ? 2 : 1)));

/** The amount at the top step of a ramp, as "3+ cm/h" or "1.2+ in/h". */
export function rampTop(ramp: Ramp, units: UnitSystem): string {
	const mm = ramp.steps[ramp.steps.length - 1].from;
	if (ramp.kind === 'snow') {
		return units === 'imperial' ? `${tidy(mm / 2.54)}+ in/h` : `${tidy(mm)}+ cm/h`;
	}
	return units === 'imperial' ? `${tidy(mm / 25.4)}+ in/h` : `${tidy(mm)}+ mm/h`;
}

// ---- Snowfall totals ------------------------------------------------------------------

/** Lower bound in cm of snow; on whole inches (1, 3, 6, 9, 12, 18, 24, 36, 48). Blues for
 *  a dusting to a good storm, then violet, magenta and pink for the big ones and deep wine
 *  for the deepest, as snowfall maps draw them; each step stands apart from the next,
 *  colour-blind readers included. */
export const TOTAL: RampStep[] = [
	{ from: 2.54, color: '#d6edfb' },
	{ from: 7.62, color: '#86c0f1' },
	{ from: 15.24, color: '#3a89df' },
	{ from: 22.86, color: '#1f4aa8' },
	{ from: 30.48, color: '#a48ce8' },
	{ from: 45.72, color: '#9b1d7e' },
	{ from: 60.96, color: '#e0507f' },
	{ from: 91.44, color: '#f7a8b8' },
	{ from: 121.92, color: '#6e0f3f' }
];

/** Legend tick for a TOTAL step: "6" (inches) or "15" (cm). */
export function totalTick(cm: number, units: UnitSystem): string {
	return units === 'imperial' ? String(Math.round(cm / 2.54)) : String(Math.round(cm));
}

/** A window's button: "12 h", "48 h", "3 days", "10 days". */
export function totalLabel(t: Pick<Total, 'window'>): string {
	return t.window <= 48 ? `${t.window} h` : `${Math.round(t.window / 24)} days`;
}

/** "Next 12 hours", "Next 3 days": the button's accessible name. */
export function totalName(t: Pick<Total, 'window'>): string {
	return t.window <= 48 ? `Next ${t.window} hours` : `Next ${Math.round(t.window / 24)} days`;
}

const runClock = (s: number) =>
	new Date(s * 1000)
		.toLocaleString('en-US', { weekday: 'short', hour: 'numeric' })
		.replace(',', '');

/**
 * The models behind a total and when each run began:
 * "Canada: HRDPS (Tue 4 AM), RDPS (Tue 4 AM), GDPS (Mon 4 PM). US: NOAA National Blend (Tue 4 AM)."
 */
export function totalSources(t: Total): string {
	const runs = t.runs ?? {};
	const names = Object.keys(runs).length
		? Object.keys(runs)
		: (t.source ?? 'hrdps').split('+').filter(Boolean);
	const at = (m: string) => (runs[m] ? ` (${runClock(runs[m])})` : '');
	const north = names.filter((m) => m !== 'nbm' && m !== 'gfs');
	const parts: string[] = [];
	if (north.length)
		parts.push(`Canada: ${north.map((m) => `${m.toUpperCase()}${at(m)}`).join(', ')}.`);
	if (names.includes('nbm')) parts.push(`US: NOAA National Blend${at('nbm')}.`);
	// Past 10 days (milestone 4B): the 10-day total plus GFS's snow from there.
	if (names.includes('gfs')) parts.push(`Then both: NOAA GFS${at('gfs')}.`);
	return parts.join(' ');
}

/** "Sun 10 AM → Tue 4 AM". */
export function totalSpan(t: Total): string {
	const f = (s: number) =>
		new Date(s * 1000)
			.toLocaleString('en-US', { weekday: 'short', hour: 'numeric' })
			.replace(',', '');
	return `${f(t.start)} → ${f(t.end)}`;
}
