// A Svelte action for the forecast chart's metric cards: drag one onto the plot to draw
// it there too, on the right-hand scale. A mouse or pen drags once it has moved a few
// pixels; a finger first holds the card a moment, so a swipe across the cards still
// scrolls the page (or the full screen view's row of cards). A tap stays a tap: the
// click after a drag is swallowed, so the card isn't also picked as the chart's metric.

export interface MetricDragOpts {
	id: string;
	/** Off: the card is a plain button. */
	enabled: boolean;
	/** Where a card can be dropped. */
	target: () => HTMLElement | null;
	/** While dragging: where the pointer is, and whether it is over the target. */
	onmove: (x: number, y: number, over: boolean) => void;
	/** Let go over the target. */
	ondrop: (id: string) => void;
	/** The drag ended, dropped or not. */
	onend: () => void;
}

/** How far a mouse moves before it drags, and how far a held finger may wander (px). */
const MOUSE_SLOP = 5;
const TOUCH_SLOP = 8;
/** How long a finger holds a card to pick it up (ms). */
export const HOLD_MS = 280;

export function metricDrag(node: HTMLElement, initial: MetricDragOpts) {
	let opts = initial;
	let press: { pointer: number; touch: boolean; x: number; y: number } | null = null;
	let last = { x: 0, y: 0 };
	let active = false;
	let swallow = false;
	let timer: ReturnType<typeof setTimeout> | null = null;

	const overTarget = (x: number, y: number) => {
		const r = opts.target()?.getBoundingClientRect();
		return !!r && x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
	};
	const begin = () => {
		if (!press || active) return;
		active = true;
		node.classList.add('dragging');
		if (press.touch) navigator.vibrate?.(8);
		opts.onmove(last.x, last.y, overTarget(last.x, last.y));
	};
	const finish = (drop: boolean) => {
		if (timer) clearTimeout(timer);
		timer = null;
		const was = active;
		active = false;
		press = null;
		node.classList.remove('dragging');
		window.removeEventListener('pointermove', move);
		window.removeEventListener('pointerup', up);
		window.removeEventListener('pointercancel', cancel);
		window.removeEventListener('touchmove', holdStill);
		window.removeEventListener('keydown', key);
		if (!was) return;
		// The click that follows the release, if any, belongs to the drag.
		swallow = true;
		setTimeout(() => (swallow = false), 0);
		if (drop && overTarget(last.x, last.y)) opts.ondrop(opts.id);
		opts.onend();
	};
	const move = (e: PointerEvent) => {
		if (!press || e.pointerId !== press.pointer) return;
		last = { x: e.clientX, y: e.clientY };
		if (active) return opts.onmove(last.x, last.y, overTarget(last.x, last.y));
		const d = Math.hypot(last.x - press.x, last.y - press.y);
		if (press.touch) {
			// Moved before the hold: a swipe, which the page scrolls with.
			if (d > TOUCH_SLOP) finish(false);
		} else if (d > MOUSE_SLOP) begin();
	};
	const up = (e: PointerEvent) => {
		if (press && e.pointerId === press.pointer) finish(true);
	};
	const cancel = (e: PointerEvent) => {
		if (press && e.pointerId === press.pointer) finish(false);
	};
	// Once a card is picked up the page mustn't scroll under the finger.
	const holdStill = (e: TouchEvent) => {
		if (active && e.cancelable) e.preventDefault();
	};
	const key = (e: KeyboardEvent) => {
		if (e.key === 'Escape') finish(false);
	};
	const down = (e: PointerEvent) => {
		if (!opts.enabled || press || e.button !== 0 || !e.isPrimary) return;
		const touch = e.pointerType !== 'mouse';
		press = { pointer: e.pointerId, touch, x: e.clientX, y: e.clientY };
		last = { x: e.clientX, y: e.clientY };
		if (touch) timer = setTimeout(begin, HOLD_MS);
		window.addEventListener('pointermove', move);
		window.addEventListener('pointerup', up);
		window.addEventListener('pointercancel', cancel);
		window.addEventListener('touchmove', holdStill, { passive: false });
		window.addEventListener('keydown', key);
	};
	const click = (e: MouseEvent) => {
		if (!swallow) return;
		swallow = false;
		e.preventDefault();
		e.stopImmediatePropagation();
	};
	// A held finger opens the long-press menu on Android: not while it could be a drag.
	const menu = (e: Event) => {
		if (press?.touch) e.preventDefault();
	};
	node.addEventListener('pointerdown', down);
	node.addEventListener('click', click, true);
	node.addEventListener('contextmenu', menu);
	return {
		update(o: MetricDragOpts) {
			opts = o;
		},
		destroy() {
			finish(false);
			node.removeEventListener('pointerdown', down);
			node.removeEventListener('click', click, true);
			node.removeEventListener('contextmenu', menu);
		}
	};
}
