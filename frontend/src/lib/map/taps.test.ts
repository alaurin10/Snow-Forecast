import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TAP_LATEST_MS, TAP_WAIT_MS, TapGate, whenCaughtUp, whenOneTap } from './taps';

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
	it('tells a touch that makes a double tap, however slow, from one that does not', () => {
		const second = (gap: number, x = 100, first: 'tap' | 'pan' = 'tap', fingers = 1) => {
			const s = gate();
			s[first]();
			s.at(gap);
			return s.g.start(x, 100, fingers);
		};
		expect(second(100)).toBe(true);
		expect(second(450)).toBe(true);
		expect(second(520)).toBe(false);
		expect(second(300, 140)).toBe(false);
		expect(second(300, 100, 'pan')).toBe(false);
		expect(second(300, 100, 'tap', 2)).toBe(false);
		expect(gate().g.start(100, 100, 1)).toBe(false);
	});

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

	it('goes by when the touches happened, not when a busy page handled them', () => {
		// The page's clock (when each event is handled) runs behind a stalled main thread;
		// each event carries the time it happened (its timeStamp), which the gate goes by.
		let handled = 0;
		const g = new TapGate(() => handled);
		// A tap at 1000 handled 600 ms late, then one 700 ms later handled on time: by
		// the page's clock 160 ms apart, but no double tap (nor for MapLibre).
		handled = 1600;
		g.start(100, 100, 1, 1000);
		g.end(0, 1060);
		expect(g.click(1060)).toBe('wait');
		handled = 1760;
		g.start(100, 100, 1, 1760);
		g.end(0, 1820);
		expect(g.click(1820)).toBe('wait');
		// A double tap whose clicks come 1.2 s after its touches: still a double tap, not
		// a mouse's click.
		handled = 4000;
		g.start(100, 100, 1, 3000);
		g.end(0, 3060);
		g.start(100, 100, 1, 3150);
		g.end(0, 3210);
		handled = 4400;
		expect(g.click(3060)).toBe('drop');
		expect(g.click(3210)).toBe('drop');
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

	it('fires late only once the page has kept up for a while', () => {
		const c = clock();
		const fn = vi.fn();
		whenCaughtUp(fn, 600, c.now, () => false);
		c.busy(300);
		vi.advanceTimersByTime(600);
		expect(fn).not.toHaveBeenCalled();
		vi.advanceTimersByTime(250);
		expect(fn).not.toHaveBeenCalled();
		vi.advanceTimersByTime(50);
		expect(fn).toHaveBeenCalledOnce();
	});

	it('starts the wait again when the page falls behind again', () => {
		const c = clock();
		const fn = vi.fn();
		whenCaughtUp(fn, 600, c.now, () => false);
		c.busy(300);
		vi.advanceTimersByTime(600);
		vi.advanceTimersByTime(200);
		c.busy(200);
		vi.advanceTimersByTime(50);
		vi.advanceTimersByTime(250);
		expect(fn).not.toHaveBeenCalled();
		vi.advanceTimersByTime(50);
		expect(fn).toHaveBeenCalledOnce();
	});

	it('waits while input is still queued', () => {
		const c = clock();
		const fn = vi.fn();
		let queued = true;
		whenCaughtUp(fn, 600, c.now, () => queued);
		vi.advanceTimersByTime(2000);
		expect(fn).not.toHaveBeenCalled();
		queued = false;
		vi.advanceTimersByTime(250);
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

describe('whenOneTap', () => {
	beforeEach(() => vi.useFakeTimers());
	afterEach(() => vi.useRealTimers());

	it('acts 220 ms after a tap on a page that keeps up', () => {
		const fn = vi.fn();
		whenOneTap(fn, undefined, () => false);
		vi.advanceTimersByTime(TAP_WAIT_MS - 1);
		expect(fn).not.toHaveBeenCalled();
		vi.advanceTimersByTime(1);
		expect(fn).toHaveBeenCalledOnce();
	});

	it('leaves a second touch queued behind the late timer time to call it off', () => {
		// The page froze after the first tap: the timer, due at 220, ran at 600, just ahead of
		// a second touch from 350 (as a double tap on a busy map logged).
		let lag = 0;
		const fn = vi.fn();
		const cancel = whenOneTap(
			fn,
			() => Date.now() + lag,
			() => false
		);
		lag = 380;
		vi.advanceTimersByTime(TAP_WAIT_MS);
		expect(fn).not.toHaveBeenCalled();
		cancel(); // The second touch, 2 ms later.
		vi.advanceTimersByTime(2000);
		expect(fn).not.toHaveBeenCalled();
	});

	/** A page that never keeps up: every timer runs 100 ms late. */
	function neverSteady() {
		let lag = 0;
		return () => Date.now() + (lag += 100);
	}

	it('still acts on a page that never keeps up', () => {
		const fn = vi.fn();
		whenOneTap(fn, neverSteady(), () => false);
		vi.advanceTimersByTime(TAP_WAIT_MS + TAP_LATEST_MS);
		expect(fn).toHaveBeenCalledOnce();
	});

	it('but not while a touch is queued', () => {
		const fn = vi.fn();
		whenOneTap(fn, neverSteady(), () => true);
		vi.advanceTimersByTime(3000);
		expect(fn).not.toHaveBeenCalled();
	});
});
