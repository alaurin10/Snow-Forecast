import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TapGate, whenCaughtUp } from './taps';

/** A gate on a clock the test moves. */
function gate() {
	let t = 1000;
	const g = new TapGate(() => t);
	const at = (ms: number) => (t += ms);
	const tap = (x = 100, y = 100) => {
		g.start(x, y, 1);
		at(60);
		g.end(0);
	};
	const pan = () => {
		g.start(100, 100, 1);
		for (let i = 1; i <= 5; i++) {
			at(30);
			g.move(100, 100 + i * 20, 1);
		}
		g.end(0);
	};
	const pinch = () => {
		g.start(100, 100, 1);
		g.start(200, 200, 2);
		at(200);
		g.move(90, 90, 2);
		g.end(1);
		g.end(0);
	};
	return { g, at, tap, pan, pinch };
}

describe('TapGate', () => {
	it('acts on a mouse click at once', () => {
		expect(new TapGate().click()).toBe('now');
	});

	it('waits on a tap', () => {
		const { g, tap } = gate();
		tap();
		expect(g.click()).toBe('wait');
	});

	it('takes the first tap after a pan or a pinch (the bug: it used to need two)', () => {
		const s = gate();
		s.pan();
		s.at(300);
		s.tap();
		expect(s.g.click()).toBe('wait');
		const p = gate();
		p.pinch();
		p.at(300);
		p.tap();
		expect(p.g.click()).toBe('wait');
	});

	it('takes the first tap after a double-tap zoom, once the double tap is over', () => {
		const { g, at, tap } = gate();
		tap();
		expect(g.click()).toBe('wait');
		at(100);
		tap();
		expect(g.click()).toBe('drop');
		at(800);
		tap();
		expect(g.click()).toBe('wait');
	});

	it('drops the second tap of a double tap, but not a quick tap somewhere else', () => {
		const { g, at, tap } = gate();
		tap();
		g.click();
		at(150);
		tap(110, 105);
		expect(g.click()).toBe('drop');
		at(150);
		tap(300, 300);
		expect(g.click()).toBe('wait');
	});

	it('drops a click that arrives after the next touch began', () => {
		const { g, at, tap } = gate();
		tap();
		at(50);
		g.start(100, 100, 1);
		expect(g.click()).toBe('drop');
	});

	it('drops the late click of a double tap held and dragged', () => {
		const { g, at, tap } = gate();
		tap();
		at(80);
		g.start(100, 100, 1);
		for (let i = 1; i <= 4; i++) g.move(100, 100 + i * 20, 1);
		g.end(0);
		expect(g.click()).toBe('drop');
	});
});

describe('whenCaughtUp', () => {
	beforeEach(() => vi.useFakeTimers());
	afterEach(() => vi.useRealTimers());
	/** A clock the page's busy stretches push past the timers' own. */
	function clock() {
		let lag = 0;
		return { now: () => Date.now() + lag, busy: (ms: number) => (lag += ms) };
	}

	it('fires on time on a page that keeps up', () => {
		const c = clock();
		const fn = vi.fn();
		whenCaughtUp(fn, 600, c.now);
		vi.advanceTimersByTime(599);
		expect(fn).not.toHaveBeenCalled();
		vi.advanceTimersByTime(1);
		expect(fn).toHaveBeenCalledOnce();
	});

	it('looks again when it fired late, and fires once a look is on time', () => {
		const c = clock();
		const fn = vi.fn();
		whenCaughtUp(fn, 600, c.now);
		c.busy(300);
		vi.advanceTimersByTime(600);
		expect(fn).not.toHaveBeenCalled();
		c.busy(200);
		vi.advanceTimersByTime(100);
		expect(fn).not.toHaveBeenCalled();
		vi.advanceTimersByTime(100);
		expect(fn).toHaveBeenCalledOnce();
	});

	it('can be called off while it waits to look again (a move that was queued)', () => {
		const c = clock();
		const fn = vi.fn();
		const cancel = whenCaughtUp(fn, 600, c.now);
		c.busy(300);
		vi.advanceTimersByTime(600);
		cancel();
		vi.advanceTimersByTime(1000);
		expect(fn).not.toHaveBeenCalled();
	});
});
