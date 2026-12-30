// Offline support.
// - App files (hashed JS/CSS, icons) are cached at install and served from cache (the
//   spare font files when first used).
// - /api/* is network-first, falling back to the last good response (up to 2 days
//   old) when offline, when the server is out of reach (Cloudflare's own error pages), or
//   when the network hasn't answered in 3.5 s (15 s for a spot). Owner endpoints (/api/me,
//   /api/auth, /api/admin) are never cached: they depend on who is signed in. Nor are the
//   map's tap-for-numbers answers (/api/map/point: every tap is a new spot) or the health
//   check. A spot's full forecast (/api/spot, a point tapped on the map) is network-first
//   too, keeping only the last 10.
//   The copy is written in the background, so the page never waits for it; entries past
//   2 days are pruned. Files named by content (map frames, snow-total and satellite
//   tiles) aren't copied: the browser's own cache keeps them a year.
// - Map tiles, terrain, label fonts and ski runs saved for offline use (Map → offline
//   maps; see lib/offlineMaps.ts) are answered from that cache first. Other map tiles
//   go straight to the network: they are many and big, and the server caches them. With
//   no area saved (most visitors), tiles don't pass through the service worker at all.
// - Page loads go to the network first (so a new version shows up) and fall back to the
//   cached app shell when it fails, is slow (3 s) or brings an error page.
/// <reference lib="webworker" />
import { self } from '$app/service-worker';
import { assets, immutable } from '$app/manifest';
import { netOrSaved } from './lib/swRace';
import { route, spotsToDrop } from './lib/swRoute';

const shellFiles = [
	'/',
	'/index.html',
	...immutable.map((f) => `/${f.path}`),
	...assets.map((f) => `/${f.path}`)
];
const SHELL = `shell-${hash(shellFiles.join('|'))}`;
/** App files left out of the install, kept when first used: the fonts' .woff beside each
 *  .woff2 (every browser this runs on takes .woff2), and the subsets for other scripts
 *  (fetched only when a page shows their letters). About 900 kB of the install. */
const later = (path: string) =>
	path.endsWith('.woff') || (path.endsWith('.woff2') && !/-latin-\d/.test(path));
const API = 'api-v2'; // v1 also held map tiles; dropped on activate
const API_MAX_AGE_MS = 2 * 24 * 3600 * 1000;
// Keep in step with OFFLINE_CACHE in lib/offlineMaps.ts.
const OFFLINE = 'offline-maps-v1';
/** Prune the API cache by age at most this often. */
const PRUNE_EVERY_MS = 3600 * 1000;

/** Whether any map area is saved for offline use; null until the first check. */
let saved: boolean | null = null;
const checkSaved = () =>
	caches.has(OFFLINE).then(
		(has) => (saved = has),
		() => (saved = null)
	);
void checkSaved();
let prunedAt = 0;

function hash(s: string): string {
	let h = 0;
	for (let i = 0; i < s.length; i++) h = (Math.imul(31, h) + s.charCodeAt(i)) | 0;
	return (h >>> 0).toString(36);
}

self.addEventListener('install', (event: ExtendableEvent) => {
	event.waitUntil(
		// A new version waits until the page says to take over (its "Reload" button), so
		// nobody's open page swaps code underneath them.
		caches.open(SHELL).then((c) => c.addAll(shellFiles.filter((f) => !later(f))))
	);
});

self.addEventListener('message', (event: ExtendableMessageEvent) => {
	const type = (event.data as { type?: string } | null)?.type;
	if (type === 'skip-waiting') void self.skipWaiting();
	// An area was saved or removed (lib/offlineMaps.ts).
	if (type === 'offline-maps') event.waitUntil(checkSaved());
});

self.addEventListener('activate', (event: ExtendableEvent) => {
	event.waitUntil(
		caches
			.keys()
			.then((keys) =>
				Promise.all(
					keys.filter((k) => k !== SHELL && k !== API && k !== OFFLINE).map((k) => caches.delete(k))
				)
			)
			.then(() => self.clients.claim())
			.then(() => pruneOld())
	);
});

/** Drop API answers older than the 2 days they may be used for offline. */
async function pruneOld() {
	prunedAt = Date.now();
	const cache = await caches.open(API);
	for (const req of await cache.keys()) {
		const res = await cache.match(req);
		const at = Number(res?.headers.get('x-sw-cached-at') ?? 0);
		if (Date.now() - at > API_MAX_AGE_MS) await cache.delete(req);
	}
}

/** Keep only the newest few spots (each is a forecast for one tapped point). */
async function pruneSpots() {
	const cache = await caches.open(API);
	const entries = [];
	for (const req of await cache.keys()) {
		if (!new URL(req.url).pathname.startsWith('/api/spot')) continue;
		const res = await cache.match(req);
		entries.push({ url: req.url, at: Number(res?.headers.get('x-sw-cached-at') ?? 0) });
	}
	for (const url of spotsToDrop(entries)) await cache.delete(url);
}

/** Keep a copy of a good answer for offline use, without holding up the page. */
async function keep(request: Request, copy: Response) {
	const headers = new Headers(copy.headers);
	headers.set('x-sw-cached-at', String(Date.now()));
	const body = await copy.blob();
	const cache = await caches.open(API);
	await cache.put(request, new Response(body, { status: copy.status, headers }));
	const path = new URL(request.url).pathname;
	if (path.startsWith('/api/spot')) await pruneSpots();
	if (Date.now() - prunedAt > PRUNE_EVERY_MS) await pruneOld();
}

/** How long the network has before a saved copy is shown instead (its answer still goes into
 *  the cache when it comes, for next time). On a weak signal the app otherwise sat blank, or
 *  on "Loading…", for a minute with a forecast on hand. A spot can take a while to be made,
 *  so it waits longer. With no saved copy it waits for the network. */
const PAGE_WAIT_MS = 3000;
const API_WAIT_MS = 3500;
const SPOT_WAIT_MS = 15_000;

async function apiFirst(event: FetchEvent, waitMs: number): Promise<Response> {
	const { request } = event;
	const net = fetch(request).then((res) => {
		if (res.ok && res.type === 'basic') event.waitUntil(keep(request, res.clone()).catch(() => {}));
		return res;
	});
	event.waitUntil(net.then(noop, noop)); // let a late one land in the cache
	try {
		return await netOrSaved(net, () => savedCopy(request), waitMs);
	} catch {
		return offline();
	}
}

const noop = () => {};

/** The last good answer, if it's no more than 2 days old. */
async function savedCopy(request: Request): Promise<Response | undefined> {
	const cached = await caches.match(request, { cacheName: API });
	const at = Number(cached?.headers.get('x-sw-cached-at') ?? 0);
	return cached && Date.now() - at < API_MAX_AGE_MS ? cached : undefined;
}

function offline(): Response {
	return new Response(JSON.stringify({ detail: 'offline' }), {
		status: 503,
		headers: { 'content-type': 'application/json' }
	});
}

/** Saved map files first (they don't change), then the network. */
async function savedFirst(request: Request): Promise<Response> {
	const saved = await caches.match(request.url, { cacheName: OFFLINE, ignoreVary: true });
	if (saved) return saved;
	try {
		return await fetch(request);
	} catch {
		return new Response(null, { status: 504 });
	}
}

/** Ski runs change weekly: the network first, the saved copy when offline. */
async function networkThenSaved(request: Request): Promise<Response> {
	try {
		return await fetch(request);
	} catch {
		const saved = (ignoreSearch: boolean) =>
			caches.match(request.url, { cacheName: OFFLINE, ignoreVary: true, ignoreSearch });
		// An area saved before the file's address changed (SKI_DATA) has it by the old one.
		return (await saved(false)) ?? (await saved(true)) ?? new Response(null, { status: 504 });
	}
}

/** App files from the install's cache; one left out of it is kept when first fetched. */
async function shellFirst(event: FetchEvent): Promise<Response> {
	const { request } = event;
	const hit = await caches.match(request, { cacheName: SHELL });
	if (hit) return hit;
	const res = await fetch(request);
	if (res.ok) {
		const copy = res.clone();
		event.waitUntil(
			caches
				.open(SHELL)
				.then((c) => c.put(request, copy))
				.catch(noop)
		);
	}
	return res;
}

/** Page loads: the network, so a new version shows up; the installed app's own page when the
 *  network fails or is slow, or when what comes is an error page (the server is down). */
async function pageFirst(event: FetchEvent): Promise<Response> {
	const net = fetch(event.request);
	event.waitUntil(net.then(noop, noop));
	const installed = () => caches.match('/index.html', { cacheName: SHELL });
	try {
		return await netOrSaved(net, installed, PAGE_WAIT_MS, (status) => status >= 500);
	} catch {
		return Response.error();
	}
}

self.addEventListener('fetch', (event: FetchEvent) => {
	const { request } = event;
	if (request.method !== 'GET') return;
	const url = new URL(request.url);
	const how = route(url, self.location.origin, {
		navigate: request.mode === 'navigate',
		shell: shellFiles.includes(url.pathname),
		saved
	});
	if (how === 'saved') event.respondWith(savedFirst(request));
	else if (how === 'network-then-saved') event.respondWith(networkThenSaved(request));
	else if (how === 'api') event.respondWith(apiFirst(event, API_WAIT_MS));
	else if (how === 'spot') event.respondWith(apiFirst(event, SPOT_WAIT_MS));
	else if (how === 'page') event.respondWith(pageFirst(event));
	else if (how === 'shell') event.respondWith(shellFirst(event));
	// 'network': not answered here, so the browser goes straight to the network.
});

// Push alerts (W3C Web Push). The server sends {title, body, url, tag}. Each day's
// briefing has the same tag, so it replaces the last one; `renotify` still alerts.
interface PushPayload {
	title?: string;
	body?: string;
	url?: string;
	tag?: string;
}

self.addEventListener('push', (event: PushEvent) => {
	let data: PushPayload;
	try {
		data = (event.data?.json() as PushPayload) ?? {};
	} catch {
		data = { title: event.data?.text() };
	}
	// `renotify` is in the spec but not in TypeScript's NotificationOptions.
	const options: NotificationOptions & { renotify?: boolean } = {
		body: data.body ?? '',
		tag: data.tag,
		renotify: !!data.tag,
		icon: '/icons/icon-192.png',
		badge: '/icons/icon-192.png',
		data: { url: data.url ?? '/' }
	};
	event.waitUntil(self.registration.showNotification(data.title ?? 'Snow Watch', options));
});

self.addEventListener('notificationclick', (event: NotificationEvent) => {
	event.notification.close();
	const target = new URL(
		(event.notification.data as { url?: string } | null)?.url ?? '/',
		self.location.origin
	);
	if (target.origin !== self.location.origin) return; // only open our own pages
	event.waitUntil(
		self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
			const open = wins.find((w) => new URL(w.url).origin === target.origin);
			if (open) {
				return open.focus().then((w) => w.navigate(target.href));
			}
			return self.clients.openWindow(target.href);
		})
	);
});
