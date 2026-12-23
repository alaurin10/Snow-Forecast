import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { HOLD_MS } from '../hold';
import { metricDrag } from '../metricdrag';
import { plotGestures } from '../plotgestures';

/** The clock the page reads and events are stamped with: the timers', plus how far behind
 *  the page is. */
let lag = 0;
/** More behind each time it's read: a page that never catches up. */
let creep = 0;
let el: HTMLElement;
beforeEach(() => {
	vi.useFakeTimers();
	lag = creep = 0;
	vi.spyOn(performance, 'now').mockImplementation(() => Date.now() + (lag += creep));
	el = document.createElement('div');
	document.body.append(el);
});
afterEach(() => {
	el.remove();
	vi.restoreAllMocks();
	vi.useRealTimers();
});

/** A finger's pointer event at `t` ms after the first one. */
function finger(type: string, x: number, t: number, all: PointerEvent[] = []) {
	const e = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: 0 });
	const props = { pointerId: 1, pointerType: 'touch', isPrimary: true, timeStamp: t };
	for (const [k, value] of Object.entries(props)) Object.defineProperty(e, k, { value });
	Object.defineProperty(e, 'getCoalescedEvents', { value: () => all });
	return e as PointerEvent;
}

/** Each gesture that starts with a hold: a finger on it, and whether it has started. */
const gestures = {
	'a stretch on the plot'() {
		const onstretch = vi.fn();
		const off = () => {};
		plotGestures(el, {
			enabled: true,
			zoom: true,
			onread: off,
			onstretch,
			onclear: off,
			onpinchstart: off,
			onpinch: off,
			onpinchend: off
		});
		return onstretch;
	},
	'a metric card'() {
		const onmove = vi.fn();
		metricDrag(el, {
			id: 'temp',
			enabled: true,
			target: () => null,
			onmove,
			ondrop: () => {},
			onend: () => {}
		});
		return onmove;
	}
};

describe.each(Object.entries(gestures))('holding %s', (_, make) => {
	it('starts on time on a page that keeps up', () => {
		const started = make();
		el.dispatchEvent(finger('pointerdown', 0, 0));
		vi.advanceTimersByTime(HOLD_MS - 1);
		expect(started).not.toHaveBeenCalled();
		vi.advanceTimersByTime(1);
		expect(started).toHaveBeenCalledOnce();
	});

	it('is not a slide queued behind a late timer', () => {
		const started = make();
		el.dispatchEvent(finger('pointerdown', 0, 0));
		lag = 300;
		vi.advanceTimersByTime(HOLD_MS);
		for (let i = 1; i <= 5; i++) el.dispatchEvent(finger('pointermove', i * 14, 60 + i * 10));
		vi.advanceTimersByTime(3000);
		expect(started).not.toHaveBeenCalled();
	});

	it('is a finger that held, then moved, while the page was busy', () => {
		const started = make();
		el.dispatchEvent(finger('pointerdown', 0, 0));
		lag = 300;
		vi.advanceTimersByTime(HOLD_MS);
		expect(started).not.toHaveBeenCalled();
		el.dispatchEvent(finger('pointermove', 14, HOLD_MS + 60));
		expect(started).toHaveBeenCalledOnce();
	});

	it('goes by the first of the moves one event stands for', () => {
		const started = make();
		el.dispatchEvent(finger('pointerdown', 0, 0));
		lag = 300;
		vi.advanceTimersByTime(HOLD_MS);
		const all = [3, 20, 90].map((x, i) => finger('pointermove', x, 100 + i * 150));
		el.dispatchEvent(finger('pointermove', 90, 400, all));
		vi.advanceTimersByTime(3000);
		expect(started).not.toHaveBeenCalled();
	});

	it('still starts on a page that never catches up', () => {
		const started = make();
		el.dispatchEvent(finger('pointerdown', 0, 0));
		creep = 100;
		vi.advanceTimersByTime(HOLD_MS + 600);
		expect(started).toHaveBeenCalledOnce();
	});
});
