import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { netOrSaved, unreachable } from './swRace';

const after = (ms: number, status = 200) =>
	new Promise<Response>((done) => setTimeout(() => done(new Response('net', { status })), ms));
const copy = () => Promise.resolve(new Response('saved') as Response | undefined);
const none = () => Promise.resolve(undefined);
const text = async (p: Promise<Response>) => (await p).text();

describe('netOrSaved', () => {
	beforeEach(() => vi.useFakeTimers());
	afterEach(() => vi.useRealTimers());
	/** The answer once the clock has run on. */
	async function at(p: Promise<string>, ms: number) {
		let got: string | null = null;
		void p.then((t) => (got = t));
		await vi.advanceTimersByTimeAsync(ms);
		return got;
	}

	it('gives the network its time, then shows the saved copy', async () => {
		expect(await at(text(netOrSaved(after(2000), copy, 3000)), 2000)).toBe('net');
		const slow = text(netOrSaved(after(60_000), copy, 3000));
		expect(await at(slow, 2999)).toBeNull();
		expect(await at(slow, 1)).toBe('saved');
	});
	it('waits for the network when nothing is saved', async () => {
		const p = text(netOrSaved(after(9000), none, 3000));
		expect(await at(p, 8999)).toBeNull();
		expect(await at(p, 1)).toBe('net');
	});
	it('falls back at once when the network fails or the server is out of reach', async () => {
		expect(await at(text(netOrSaved(Promise.reject(new TypeError('x')), copy, 3000)), 0)).toBe(
			'saved'
		);
		expect(await at(text(netOrSaved(after(10, 530), copy, 3000)), 10)).toBe('saved');
		// The server's own answers are passed on, a 503 from the app included.
		expect(
			(await netOrSaved(Promise.resolve(new Response('', { status: 503 })), copy, 1)).status
		).toBe(503);
		// Nothing saved: the failure itself.
		expect(
			(await netOrSaved(Promise.resolve(new Response('', { status: 530 })), none, 1)).status
		).toBe(530);
		await expect(netOrSaved(Promise.reject(new TypeError('x')), none, 1)).rejects.toThrow('x');
	});
	it('knows which answers are not from the app', () => {
		expect([502, 504, 520, 530].every(unreachable)).toBe(true);
		expect([200, 304, 404, 429, 500, 503, 531].some(unreachable)).toBe(false);
	});
});
