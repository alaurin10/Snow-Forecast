// Which way the service worker answers a GET (src/service-worker.ts), kept here as a pure
// function so it can be tested.

/** The ski map's features (runs, routes, huts …), as the server serves them. `v`: a new
 *  address, so no browser draws a copy it kept from when it was sent to be kept an hour. */
export const SKI_DATA = '/api/osm/ski.geojson?v=2';

/** Owner endpoints: they depend on who is signed in, so never cached. */
export const PRIVATE = ['/api/me', '/api/auth/', '/api/admin/', '/api/push/'];
/** The health check says how the server is now: an old answer is worse than none.
 *  A tap on the map asks for its own spot each time: not worth keeping for offline use.
 *  Snow-total and satellite tiles are many, and named by content: the browser's own
 *  cache keeps them a year, so copying them here only filled the API cache. */
export const UNCACHED = ['/api/health', '/api/map/point', '/api/snowtiles/', '/api/sat/tiles/'];
/** The map's frames (`/api/precip/<file>`, `/api/precip/wide/<file>`, `/api/precip/world/<file>`):
 *  named by content and kept a year by the browser's own cache, as above. The indexes themselves are kept. */
const FRAME = /^\/api\/precip\/((wide|world)\/)?[^/]+\.[a-z]+$/;
/** Elevation tiles: Mapterhorn, and AWS (older saved areas, and the fallback). */
export const DEM_HOSTS: Record<string, string> = {
	'tiles.mapterhorn.com': '/',
	's3.amazonaws.com': '/elevation-tiles-prod/terrarium/'
};

export type Route =
	/** Not answered by the service worker: straight to the network. */
	| 'network'
	/** Saved for offline use first, then the network. */
	| 'saved'
	/** The network first, the saved copy when offline. */
	| 'network-then-saved'
	/** The network first, the last good answer when offline. */
	| 'api'
	/** A spot's forecast (a point on the map): like 'api', keeping only the last few. */
	| 'spot'
	| 'page'
	| 'shell';

/**
 * @param saved whether any map area is saved for offline use: false lets map tiles skip
 *   the service worker altogether (most visitors save none); null when not known yet.
 */
export function route(
	url: URL,
	origin: string,
	opts: { navigate: boolean; shell: boolean; saved: boolean | null }
): Route {
	const demPath = DEM_HOSTS[url.host];
	if (demPath && url.pathname.startsWith(demPath))
		return opts.saved === false ? 'network' : 'saved';
	if (url.origin !== origin) return 'network';
	const p = url.pathname;
	if (p.startsWith('/api/tiles/') || p.startsWith('/api/glyphs/'))
		return opts.saved === false ? 'network' : 'saved';
	if (p.startsWith('/api/osm/')) return 'network-then-saved';
	if ([...PRIVATE, ...UNCACHED].some((x) => p.startsWith(x))) return 'network';
	if (FRAME.test(p)) return 'network';
	// A spot started early by the map isn't kept: the spot page's own request is.
	if (p === '/api/spot' && url.searchParams.has('early')) return 'network';
	if (p === '/api/spot' || p === '/api/spot/nearby') return 'spot';
	if (p.startsWith('/api/')) return 'api';
	if (opts.navigate) return 'page';
	if (opts.shell) return 'shell';
	return 'network';
}

/** Spots kept for offline use: the newest few of each kind (the forecast, what's nearby). */
export const SPOTS_KEPT = 10;

/** The saved spot answers to drop: all but the newest `keep` per path. */
export function spotsToDrop(entries: { url: string; at: number }[], keep = SPOTS_KEPT): string[] {
	const byPath = new Map<string, { url: string; at: number }[]>();
	for (const e of entries) {
		const path = new URL(e.url).pathname;
		if (path !== '/api/spot' && path !== '/api/spot/nearby') continue;
		byPath.set(path, [...(byPath.get(path) ?? []), e]);
	}
	const out: string[] = [];
	for (const list of byPath.values())
		out.push(
			...list
				.sort((a, b) => b.at - a.at)
				.slice(keep)
				.map((e) => e.url)
		);
	return out;
}
