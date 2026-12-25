// The forecasts' list against a fake server and clock.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { OverviewRow } from './types.gen';

const row = (id: string, run_id: number | null, over: Partial<OverviewRow> = {}): OverviewRow => ({
	id,
	name: `Mount ${id}`,
	region: 'Here',
	kind: 'resort',
	country: 'US',
	run_id,
	...over
});

/** What the server says next: rows, a saved copy of them (the service worker's), or nothing. */
let next: { rows: OverviewRow[]; saved?: boolean } | null;
let asked: number;

/** The app as it starts: a new list, with what this browser kept. */
async function start() {
	vi.resetModules();
	return (await import('./forecasts.svelte')).forecasts;
}
/** Let the answer in (and the client's second try, after a failure). */
const answered = () => vi.advanceTimersByTimeAsync(1000);

beforeEach(() => {
	localStorage.clear();
	vi.useFakeTimers();
	next = { rows: [row('a', 1), row('b', 1)] };
	asked = 0;
	vi.stubGlobal(
		'fetch',
		vi.fn(async () => {
			asked++;
			if (!next) throw new TypeError('no connection');
			return new Response(JSON.stringify(next.rows), {
				headers: next.saved ? { 'x-sw-cached-at': '1' } : {}
			});
		})
	);
});
afterEach(() => {
	vi.unstubAllGlobals();
	vi.useRealTimers();
});

describe('the forecasts’ list', () => {
	it('is asked for every five minutes, and changes only when a forecast did', async () => {
		const f = await start();
		const stop = f.watch();
		await answered();
		const first = f.rows;
		expect(first?.map((r) => r.run_id)).toEqual([1, 1]);

		await vi.advanceTimersByTimeAsync(5 * 60_000);
		expect([asked, f.checks]).toEqual([2, 2]);
		expect(f.rows).toBe(first); // nothing new: nothing is redrawn

		next = { rows: [row('a', 1), row('b', 2)] };
		await vi.advanceTimersByTimeAsync(5 * 60_000);
		expect(f.of('b')?.run_id).toBe(2);

		stop();
		await vi.advanceTimersByTimeAsync(60 * 60_000);
		expect(asked).toBe(3);
	});

	it('going from page to page asks again only after a minute', async () => {
		const f = await start();
		await Promise.all([f.load(), f.load(), answered()]);
		await f.load();
		expect(asked).toBe(1);
		vi.advanceTimersByTime(61_000);
		await f.load();
		expect(asked).toBe(2);
	});

	it('a failure keeps what’s shown; with nothing to show it says so', async () => {
		const f = await start();
		next = null;
		void f.load();
		await answered();
		expect(f.rows).toBeNull();
		expect(f.error).toBeTruthy();

		next = { rows: [row('a', 1)] };
		f.retry();
		await answered();
		expect([f.error, f.rows?.length]).toEqual([null, 1]);

		next = null;
		void f.load({ now: true });
		await answered();
		expect([f.error, f.rows?.length]).toEqual([null, 1]);
	});

	it('after a copy saved on the device, asks the server again soon, once', async () => {
		const f = await start();
		next = { rows: [row('a', 1)], saved: true };
		void f.load();
		await answered();
		expect([f.saved, asked]).toEqual([true, 1]);
		await vi.advanceTimersByTimeAsync(20_000);
		expect([f.saved, asked]).toEqual([true, 2]);
		await vi.advanceTimersByTimeAsync(60_000);
		expect(asked).toBe(2);

		next = { rows: [row('a', 2)] };
		void f.load({ now: true });
		await answered();
		expect([f.saved, f.of('a')?.run_id]).toEqual([false, 2]);
	});

	it('the next visit starts with last time’s places, without their numbers', async () => {
		const f = await start();
		expect(f.listed.map((r) => r.name)).toEqual(['', '', '', '', '', '']); // a first visit
		const snowy = (date: string) => ({ date, snow_cm: 20, ptype: 'snow' });
		next = {
			rows: [
				row('a', 1, { alerts: ['Winter Storm Warning'] }),
				row('b', 1, {
					kind: 'backcountry',
					periods: [snowy('2026-12-24'), snowy('2026-12-25')] as OverviewRow['periods']
				})
			]
		};
		void f.load();
		await answered();

		const again = await start();
		expect(again.rows).toBeNull();
		expect(again.listed.map((r) => [r.name, r.kind, r.run_id])).toEqual([
			['Mount a', 'resort', null],
			['Mount b', 'backcountry', null]
		]);
		expect([again.alertAt('a'), again.alertAt('b')]).toEqual([true, false]);
		expect([again.weekLast('b'), again.stormsLast]).toEqual([40, 1]);
	});
});
