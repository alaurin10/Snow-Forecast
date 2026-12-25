import type {
	AtesOut,
	AvalancheView,
	BudgetOut,
	ConcernOut,
	CatalogAddOut,
	CatalogItem,
	CompareOut,
	JobOut,
	Location,
	LocationSummary,
	LookupStatus,
	MapCloudsOut,
	MapWindOut,
	Me,
	MetaOut,
	NearbyOut,
	ObsOut,
	OverlayFile,
	OverviewRow,
	PointOut,
	StationDaysOut,
	StationsNowOut,
	StatusOut,
	VerificationOut,
	ZonesOut,
	SatOut,
	ResolveIn,
	ResolveOut,
	RunOut,
	SaveOut,
	Snapshot,
	TrendOut
} from './types.gen';

export class ApiError extends Error {
	constructor(
		public status: number,
		message: string,
		/** Seconds the server asked to wait before trying again (Retry-After), if it did. */
		public retryAfter: number | null = null
	) {
		super(message);
	}
}

/** How long a GET may go unanswered before it's given up (the service worker shows a
 *  saved copy well before, if it has one). A spot is made on request, so it gets longer. */
const GET_TIMEOUT_MS = 30_000;
const SPOT_TIMEOUT_MS = 90_000;

function timeout(path: string): AbortSignal | undefined {
	if (typeof AbortSignal === 'undefined' || typeof AbortSignal.timeout !== 'function') return;
	return AbortSignal.timeout(path.startsWith('/api/spot') ? SPOT_TIMEOUT_MS : GET_TIMEOUT_MS);
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
	const opts = { ...init, headers: { Accept: 'application/json', ...(init.headers ?? {}) } };
	if (init.method && init.method !== 'GET') return fetch(path, opts);
	for (let attempt = 0; ; attempt++) {
		try {
			return await fetch(path, { ...opts, signal: init.signal ?? timeout(path) });
		} catch (e) {
			// A dropped connection (not a timeout or an abort): once more, after a moment.
			if (attempt || !(e instanceof TypeError) || init.signal?.aborted) throw e;
			await new Promise((done) => setTimeout(done, 800));
		}
	}
}

/** The answer, or an ApiError with what the server said. */
async function answer(path: string, init: RequestInit = {}): Promise<Response> {
	const r = await request(path, init);
	if (!r.ok) {
		let detail = r.statusText;
		try {
			detail = ((await r.json()) as { detail?: string }).detail ?? detail;
		} catch {
			// not JSON
		}
		const wait = Number(r.headers.get('Retry-After'));
		throw new ApiError(r.status, detail, Number.isFinite(wait) && wait > 0 ? wait : null);
	}
	return r;
}

async function get<T>(path: string, init: RequestInit = {}): Promise<T> {
	return (await answer(path, init).then((r) => r.json())) as T;
}

/** Asked of the server even when the browser holds a copy that would still do: one that
 *  hasn't changed comes back as a short "not modified". */
const ASK: RequestInit = { cache: 'no-cache' };
const newest = (fresh: boolean): RequestInit => (fresh ? ASK : {});

const KEPT = 8;
const KEPT_MS = 5 * 60_000;
/** Forecasts asked for this session: each is used for KEPT_MS, then asked for again (a 304
 *  when nothing changed), and only the newest KEPT are kept (each is a few hundred kB in
 *  memory). */
class Kept {
	private all = new Map<string, { at: number; done: boolean; p: Promise<Snapshot> }>();

	/** The one on hand. One on its way serves every ask, fresh ones included. */
	get(key: string, fresh = false): Promise<Snapshot> | undefined {
		const hit = this.all.get(key);
		if (!hit || (hit.done && (fresh || Date.now() - hit.at >= KEPT_MS))) return;
		this.all.delete(key);
		this.all.set(key, hit); // the newest last
		return hit.p;
	}

	/** Keep this one, unless it fails. */
	set(key: string, p: Promise<Snapshot>): Promise<Snapshot> {
		const entry = { at: Date.now(), done: false, p };
		p.then(
			() => (entry.done = true),
			() => this.all.get(key) === entry && this.all.delete(key)
		);
		this.all.delete(key);
		this.all.set(key, entry);
		while (this.all.size > KEPT) this.all.delete(this.all.keys().next().value!);
		return p;
	}
}
const snapshots = new Kept();

export const getLocations = () => get<LocationSummary[]>('/api/locations');
/** Every location's totals, and whether they are the copy the service worker saved (the
 *  network failed, or was slow). lib/forecasts.svelte.ts asks, for every page. */
export async function getOverview(): Promise<{ rows: OverviewRow[]; saved: boolean }> {
	const r = await answer('/api/overview', ASK);
	return { rows: (await r.json()) as OverviewRow[], saved: r.headers.has('x-sw-cached-at') };
}
// Every location's days at each band, for ranking them on Compare (cached a minute).
let compareDays: { at: number; p: Promise<CompareOut> } | null = null;
export function getCompareDays(fresh = false): Promise<CompareOut> {
	if (fresh || !compareDays || Date.now() - compareDays.at > 60_000) {
		const p = get<CompareOut>('/api/compare', newest(fresh));
		p.catch(() => (compareDays = null));
		compareDays = { at: Date.now(), p };
	}
	return compareDays.p;
}
/** Every location's loading roses, for the map's wind-effect layer. */
export const getMapWind = () => get<MapWindOut>('/api/map/wind');
/** Every location's cloud layers, for the map's 3D clouds. */
export const getMapClouds = () => get<MapCloudsOut>('/api/map/clouds');
export const getRuns = (limit = 20) => get<RunOut[]>(`/api/runs?limit=${limit}`);

export interface Health {
	status: 'ok' | 'stale' | 'no_data' | string;
	age_s: number | null;
	last_run: {
		id: number;
		status: string;
		finished_at: string;
		errors: number;
		api_weight: number;
	} | null;
}

/** /api/health answers 503 when data is stale or missing; that's still a valid answer. */
export async function getHealth(): Promise<Health> {
	const r = await request('/api/health');
	return (await r.json()) as Health;
}

/** A location's forecast. `fresh`: the newest the server has, whatever copy is on hand. */
export const getSnapshot = (id: string, { fresh = false } = {}): Promise<Snapshot> =>
	snapshots.get(id, fresh) ??
	snapshots.set(id, get(`/api/locations/${encodeURIComponent(id)}`, newest(fresh)));

export const getTrend = (id: string) =>
	get<TrendOut>(`/api/locations/${encodeURIComponent(id)}/trend`, ASK);

// Avalanche forecasts expire on the clock, so a cached copy lives one minute.
let avalanche: { at: number; p: Promise<Record<string, AvalancheView>> } | null = null;
export function getAvalanche(): Promise<Record<string, AvalancheView>> {
	if (!avalanche || Date.now() - avalanche.at > 60_000) {
		const p = get<Record<string, AvalancheView>>('/api/avalanche');
		p.catch(() => (avalanche = null));
		avalanche = { at: Date.now(), p };
	}
	return avalanche.p;
}

/** Every avalanche forecast zone in the map's box, with expiry applied (cache: a minute). */
export const getAvalancheZones = () => get<ZonesOut>('/api/avalanche/zones.geojson');
/** Recent satellite: daily VIIRS and HLS days, and clear Sentinel-2 scenes per location. */
export const getSat = () => get<SatOut>('/api/sat');
/** What the map's weather says at a point (totals, the timeline, snow level, wind …). */
export const getMapPoint = (lat: number, lon: number) =>
	get<PointOut>(`/api/map/point?lat=${lat.toFixed(4)}&lon=${lon.toFixed(4)}`);

/** Every weather and snow station in the map's box and what it reads now (hourly). */
export const getStations = () => get<StationsNowOut>('/api/map/weather-stations');
/** One station's last five days, a value an hour. */
export const getStationDays = (id: string) =>
	get<StationDaysOut>(`/api/map/weather-stations/${encodeURIComponent(id)}`);
/** Avalanche Canada's field reports in the map's box, the last two weeks. */
export const getReports = () => get<ObsOut>('/api/avalanche/observations.geojson');

/** The ATES ratings the owner supplied, or null when there are none on this server. */
export async function getAtes(): Promise<AtesOut | null> {
	try {
		return await get<AtesOut>('/api/overlays/ates.geojson');
	} catch (e) {
		if (e instanceof ApiError && e.status === 404) return null;
		throw e;
	}
}

/** The Avalanche layer's settings, or null when the server has its estimates off
 *  (HAZARD_INDEX). */
export async function getConcern(): Promise<ConcernOut | null> {
	try {
		return await get<ConcernOut>('/api/map/concern');
	} catch (e) {
		if (e instanceof ApiError && e.status === 404) return null;
		throw e;
	}
}

export const getVerification = (id: string) =>
	get<VerificationOut>(`/api/locations/${encodeURIComponent(id)}/verification`, ASK);

/** The closest snow stations and recent field reports around a location. */
export const getNearby = (id: string, fresh = false) =>
	get<NearbyOut>(`/api/locations/${encodeURIComponent(id)}/nearby`, newest(fresh));

/** Where a spot is asked for: rounded to ~100 m, as the server keys it, so the browser's
 *  and the service worker's copies match a nearby tap. */
export const spotQuery = (lat: number, lon: number) =>
	`lat=${lat.toFixed(3)}&lon=${lon.toFixed(3)}`;

const spots = new Kept();
/** Spots started early (startSpot): the snapshot, or null if the server skipped it. */
const early = new Map<string, Promise<Snapshot | null>>();

/** Start a spot's forecast before it's asked for (the map's spot panel opened on it),
 *  so "Full forecast here" finds it made or on its way. The server makes it only when
 *  that costs nothing (its own small allowance, a free build slot); otherwise nothing. */
export function startSpot(lat: number, lon: number): void {
	const q = spotQuery(lat, lon);
	if (spots.get(q) || early.has(q)) return;
	const p = request(`/api/spot?${q}&early=1`)
		.then((r) => (r.status === 200 ? (r.json() as Promise<Snapshot>) : null))
		.catch(() => null);
	early.set(q, p);
	// Forgotten once settled: a skipped one may be asked for properly later.
	void p.then((s) => {
		early.delete(q);
		if (s) void spots.set(q, Promise.resolve(s));
	});
}

/** A full forecast for any point in the US or Canada, made on request (with a
 *  self-hosted forecast server; `/api/meta` says `local_forecasts`). 422 outside the US
 *  and Canada, 503 while the server can't make one, 429 when asked too often. One the
 *  map started early is waited for instead of asked for again. */
export function getSpot(lat: number, lon: number, { fresh = false } = {}): Promise<Snapshot> {
	const q = spotQuery(lat, lon);
	const ask = () => {
		const started = fresh ? undefined : early.get(q);
		return started ? started.then((s) => s ?? askSpot(q)) : askSpot(q, fresh);
	};
	return spots.get(q, fresh) ?? spots.set(q, ask());
}

/** The longest Retry-After a spot request waits out before trying once more. */
const SPOT_RETRY_MAX_S = 30;

/** A spot, asked again once after a short wait when the server is busy or its forecast
 *  server is briefly down (503 with Retry-After). */
async function askSpot(q: string, fresh = false): Promise<Snapshot> {
	try {
		return await get<Snapshot>(`/api/spot?${q}`, newest(fresh));
	} catch (e) {
		const wait = e instanceof ApiError && e.status === 503 ? e.retryAfter : null;
		if (wait === null || wait > SPOT_RETRY_MAX_S) throw e;
		await new Promise((done) => setTimeout(done, wait * 1000));
		return get<Snapshot>(`/api/spot?${q}`, newest(fresh));
	}
}

/** A spot's nearest snow stations, field reports, and its avalanche zone and rating. */
export const getSpotNearby = (lat: number, lon: number, fresh = false) =>
	get<NearbyOut>(`/api/spot/nearby?${spotQuery(lat, lon)}`, newest(fresh));

export const getStatus = () => get<StatusOut>('/api/status');

// Version and server numbers; they don't change while the page is open.
let meta: Promise<MetaOut> | null = null;
export function getMeta(): Promise<MetaOut> {
	if (!meta) {
		meta = get<MetaOut>('/api/meta');
		meta.catch(() => (meta = null));
	}
	return meta;
}

// --- Owner sign-in and the Manage page ---

const send = <T>(method: string, path: string, body?: unknown) =>
	get<T>(path, {
		method,
		headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
		body: body === undefined ? undefined : JSON.stringify(body)
	});

export const getMe = () => get<Me>('/api/me');
export const login = (password: string) => send<Me>('POST', '/api/auth/login', { password });
export const logout = () => send<Me>('POST', '/api/auth/logout');
export const adminLocations = () => get<Location[]>('/api/admin/locations');
export const adminLookups = () => get<LookupStatus>('/api/admin/lookups');
export const refreshLookups = () => send<JobOut>('POST', '/api/admin/lookups/refresh');
export const searchCatalog = (q: string) =>
	get<CatalogItem[]>(`/api/admin/catalog/search?q=${encodeURIComponent(q)}`);
/** Queue several catalog ski areas; the worker resolves, saves and fetches each. */
export const addFromCatalog = (ids: string[]) =>
	send<CatalogAddOut>('POST', '/api/admin/locations/catalog', { ids });
export const resolveLocation = (body: ResolveIn) =>
	send<ResolveOut>('POST', '/api/admin/locations/resolve', body);
export const createLocation = (loc: Location) => send<SaveOut>('POST', '/api/admin/locations', loc);
export const updateLocation = (loc: Location) =>
	send<SaveOut>('PUT', `/api/admin/locations/${encodeURIComponent(loc.id)}`, loc);
export const archiveLocation = (id: string) =>
	send<{ ok: boolean }>('DELETE', `/api/admin/locations/${encodeURIComponent(id)}`);
export const reorderLocations = (ids: string[]) =>
	send<{ ok: boolean }>('PUT', '/api/admin/locations/order', ids);
export const refreshLocation = (id: string) =>
	send<JobOut>('POST', `/api/admin/locations/${encodeURIComponent(id)}/refresh`);
export const getJob = (id: number) => get<JobOut>(`/api/admin/jobs/${id}`);
export const getBudget = () => get<BudgetOut>('/api/admin/budget');
export const adminOverlays = () => get<OverlayFile[]>('/api/admin/overlays');
/** Add or replace an ATES file: the request's body is the file itself. */
export const putOverlay = (file: File) =>
	get<OverlayFile>(`/api/admin/overlays/${encodeURIComponent(file.name)}`, {
		method: 'PUT',
		headers: { 'Content-Type': 'application/octet-stream' },
		body: file
	});
export const deleteOverlay = (name: string) =>
	send<{ ok: boolean }>('DELETE', `/api/admin/overlays/${encodeURIComponent(name)}`);

/** Poll a job until it's done or failed, ~3 minutes pass, or `signal` aborts (the page
 * was left). Returns the job as last seen, which may still be queued or running. */
export async function waitForJob(
	id: number,
	onUpdate?: (j: JobOut) => void,
	signal?: AbortSignal
): Promise<JobOut> {
	let j = await getJob(id);
	for (let i = 0; i < 90; i++) {
		if (signal?.aborted) break;
		onUpdate?.(j);
		if (j.status === 'done' || j.status === 'failed') return j;
		await new Promise((r) => setTimeout(r, 2000));
		if (signal?.aborted) break;
		j = await getJob(id);
	}
	return j;
}
