// The API client against a fake fetch (jsdom, for AbortController and Response).
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
	ApiError,
	getHealth,
	getLocations,
	getSnapshot,
	getSpot,
	startSpot,
	waitForJob
} from './api';

const json = (status: number, body: unknown) =>
	new Response(JSON.stringify(body), {
		status,
		headers: { 'content-type': 'application/json' }
	});

afterEach(() => {
	vi.unstubAllGlobals();
	vi.useRealTimers();
});

describe('api client', () => {
	it('raises ApiError with the server’s detail', async () => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => json(409, { detail: 'a location with id x already exists' }))
		);
		await expect(getLocations()).rejects.toEqual(
			new ApiError(409, 'a location with id x already exists')
		);
	});

	it('falls back to the status text when the body is not JSON', async () => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => new Response('<html>', { status: 502, statusText: 'Bad Gateway' }))
		);
		const err = (await getLocations().catch((e) => e)) as ApiError;
		expect(err.status).toBe(502);
		expect(err.message).toBe('Bad Gateway');
	});

	it('treats a 503 from /api/health as an answer, not an error', async () => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => json(503, { status: 'stale', age_s: 50000, last_run: null }))
		);
		expect((await getHealth()).status).toBe('stale');
	});

	it('stops polling a job when the page is left', async () => {
		vi.useFakeTimers();
		const fetch = vi.fn(async () => json(200, { id: 1, status: 'running' }));
		vi.stubGlobal('fetch', fetch);
		const leaving = new AbortController();
		const done = waitForJob(1, undefined, leaving.signal);
		await vi.advanceTimersByTimeAsync(4100);
		leaving.abort();
		await vi.advanceTimersByTimeAsync(10_000);
		const job = await done;
		expect(job.status).toBe('running');
		expect(fetch.mock.calls.length).toBeLessThanOrEqual(4);
	});
});

describe('requests', () => {
	it('try a dropped connection once more, but not a server error', async () => {
		vi.useFakeTimers();
		let calls = 0;
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => {
				if (++calls === 1) throw new TypeError('Failed to fetch');
				return json(200, []);
			})
		);
		const got = getLocations();
		await vi.advanceTimersByTimeAsync(1000);
		expect(await got).toEqual([]);
		expect(calls).toBe(2);
		calls = 0;
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => (calls++, json(500, { detail: 'x' })))
		);
		await expect(getLocations()).rejects.toBeInstanceOf(ApiError);
		expect(calls).toBe(1);
	});
});

describe('forecasts kept this session', () => {
	it('share one request, are asked again after 5 minutes, and only 8 are kept', async () => {
		vi.useFakeTimers();
		const asked: string[] = [];
		vi.stubGlobal(
			'fetch',
			vi.fn(async (url: string) => {
				asked.push(url);
				return json(200, { location: { id: url } });
			})
		);
		// The sky's fresh ask and the page's ask at once: one request.
		const a = getSnapshot('kept-a', { fresh: true });
		const b = getSnapshot('kept-a');
		expect(a).toBe(b);
		await a;
		expect(asked).toEqual(['/api/locations/kept-a']);
		await getSnapshot('kept-a');
		expect(asked).toHaveLength(1);
		await vi.advanceTimersByTimeAsync(5 * 60_000 + 1);
		await getSnapshot('kept-a');
		expect(asked).toHaveLength(2);
		for (let i = 0; i < 8; i++) await getSnapshot(`kept-${i}`);
		asked.length = 0;
		await getSnapshot('kept-a'); // the oldest, gone
		expect(asked).toEqual(['/api/locations/kept-a']);
		// Spots, the same.
		asked.length = 0;
		for (let i = 0; i < 9; i++) await getSpot(40 + i, -100);
		await getSpot(48, -100);
		expect(asked).toHaveLength(9);
		await getSpot(40, -100); // the oldest, gone
		await vi.advanceTimersByTimeAsync(5 * 60_000 + 1);
		await getSpot(48, -100);
		expect(asked).toHaveLength(11);
	});
});

describe('spots started early', () => {
	it('the button waits for the one the map started, instead of asking again', async () => {
		const fetch = vi.fn(async (url: string) => json(200, { location: { id: 'spot-a' }, url }));
		vi.stubGlobal('fetch', fetch);
		startSpot(47.0001, -121.0001);
		const snap = await getSpot(47.0, -121.0);
		expect(snap).toMatchObject({ location: { id: 'spot-a' } });
		expect(fetch).toHaveBeenCalledTimes(1);
		expect(String(fetch.mock.calls[0][0])).toBe('/api/spot?lat=47.000&lon=-121.000&early=1');
		startSpot(47.0, -121.0); // already have it: nothing asked
		expect(fetch).toHaveBeenCalledTimes(1);
	});

	it('asks properly when the server skipped the early one', async () => {
		const fetch = vi.fn(async (url: string) =>
			url.includes('early=1')
				? new Response(null, { status: 204 })
				: json(200, { location: { id: 'spot-b' } })
		);
		vi.stubGlobal('fetch', fetch);
		startSpot(48.0, -121.0);
		const snap = await getSpot(48.0, -121.0);
		expect(snap).toMatchObject({ location: { id: 'spot-b' } });
		expect(fetch.mock.calls.map((c) => String(c[0]))).toEqual([
			'/api/spot?lat=48.000&lon=-121.000&early=1',
			'/api/spot?lat=48.000&lon=-121.000'
		]);
	});

	it('asks properly when the early one failed on the server', async () => {
		const fetch = vi.fn(async (url: string) =>
			url.includes('early=1')
				? json(500, { detail: 'Internal Server Error' })
				: json(200, { location: { id: 'spot-c' } })
		);
		vi.stubGlobal('fetch', fetch);
		startSpot(49.0, -121.0);
		await expect(getSpot(49.0, -121.0)).resolves.toMatchObject({ location: { id: 'spot-c' } });
	});

	it('tries once more after a short busy answer, and not after a long one', async () => {
		let n = 0;
		const busy = (wait: string) =>
			new Response(JSON.stringify({ detail: 'busy' }), {
				status: 503,
				headers: { 'content-type': 'application/json', 'Retry-After': wait }
			});
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => (n++ ? json(200, { location: { id: 'spot-d' } }) : busy('0.01')))
		);
		await expect(getSpot(50.0, -121.0)).resolves.toMatchObject({ location: { id: 'spot-d' } });
		expect(n).toBe(2);
		n = 0;
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => (n++ ? json(200, {}) : busy('600')))
		);
		await expect(getSpot(51.0, -121.0)).rejects.toMatchObject({ status: 503, retryAfter: 600 });
		expect(n).toBe(1);
	});
});
