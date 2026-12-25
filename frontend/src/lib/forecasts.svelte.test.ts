// The forecasts' list against a fake server and clock.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { BandName } from './bands';
import type { OverviewBand, OverviewRow } from './types.gen';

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
/** Pick an elevation, as a page's button does. */
const pick = async (b: BandName) => (await import('./prefs.svelte')).prefs.setBand(b);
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

	it('is at the chosen elevation, with nothing asked for when that changes', async () => {
		// Two storms at the summit, one at mid, and only rain at the base.
		const days = ['2026-12-24', '2026-12-25', '2026-12-26', '2026-12-27'];
		const snowOf = { base: [0, 0, 0, 0], mid: [20, 0, 0, 2], summit: [30, 10, 0, 12] };
		const band = (b: 'base' | 'summit'): OverviewBand => ({
			band: b,
			next5_cm: snowOf[b].reduce((a, v) => a + v),
			snow_cm: snowOf[b],
			rain_mm: days.map(() => (b === 'base' ? 9 : 0)),
			ptype: days.map(() => (b === 'base' ? 'rain' : 'snow'))
		});
		const sky = { now: '2026-12-24T08:00-08:00', sun: [], hours: {} } as unknown;
		const periods = days.map((date, i) => ({ date, kind: 'day', snow_cm: snowOf.mid[i] }));
		next = {
			rows: [
				row('new', null),
				row('a', 1, {
					next5_cm: 22,
					periods: periods.map((p) => ({ ...p, ptype: 'snow' })) as OverviewRow['periods'],
					bands: [band('base'), band('summit')],
					sky: sky as OverviewRow['sky']
				})
			]
		};
		const f = await start();
		void f.load();
		await answered();
		const seen = () => {
			const r = f.of('a')!;
			const { snow_cm, rain_mm, ptype } = r.periods![0];
			return [r.next5_cm, snow_cm, rain_mm, ptype, f.weekLast('a'), f.stormsLast, f.stormRoom];
		};
		expect(seen()).toEqual([22, 20, undefined, 'snow', 22, 1, 2]);
		await pick('summit');
		expect(seen()).toEqual([52, 30, 0, 'snow', 52, 2, 2]);
		await pick('base');
		expect(seen()).toEqual([0, 0, 9, 'rain', 0, 0, 2]);
		expect(f.of('new')).toMatchObject({ name: 'Mount new', run_id: null });
		// Compare has its own elevation; the sky is mid-mountain's, whichever is picked.
		expect(f.at('summit')?.[1].next5_cm).toBe(52);
		expect(f.sky).toEqual(sky);
		expect(asked).toBe(1);

		// The next visit keeps the same room for the storms, at the elevation picked last.
		const again = await start();
		expect([again.stormsLast, again.stormRoom, again.weekLast('a')]).toEqual([0, 2, 0]);
		await pick('summit');
		expect([again.stormsLast, again.stormRoom, again.weekLast('a')]).toEqual([2, 2, 52]);
	});

	it('reads what it first kept: one number, for mid-mountain', async () => {
		const place = { id: 'a', name: 'Mount a', region: 'Here', kind: 'resort', alert: false };
		localStorage.setItem(
			'sw.places',
			JSON.stringify({ places: [{ ...place, week: 7 }], storms: 3 })
		);
		const f = await start();
		expect([f.listed[0].name, f.weekLast('a'), f.stormsLast, f.stormRoom]).toEqual([
			'Mount a',
			7,
			3,
			3
		]);
	});
});
