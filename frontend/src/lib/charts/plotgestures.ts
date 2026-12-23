// A Svelte action for a chart's plot (the forecast's and Compare's). One finger sideways
// reads the chart, up or down scrolls the page; held still a moment,
// it then drags out a stretch to total. Two fingers pinch the days shown. A mouse drags
// out a stretch once it has moved a few pixels with the button down, and a trackpad pinch
// (which browsers send as a wheel with ctrl) zooms.
import { heldFirst, TOUCH_SLOP, whenHeld, type Touched } from './hold';

export interface PlotGestureOpts {
	/** Off: reading only (the "All" view's lanes). */
	enabled: boolean;
	/** Whether a pinch changes the days shown (not in the popup's one day). */
	zoom: boolean;
	/** A finger or pointer reads the chart at this point (client x). */
	onread: (x: number) => void;
	/** A stretch being dragged out, from where it was held to here (client x). */
	onstretch: (from: number, to: number) => void;
	/** A plain press: whatever stretch is showing goes. */
	onclear: () => void;
	/** Two fingers down: the window to pinch is the one showing now. */
	onpinchstart: () => void;
	/** Fingers `scale` times as far apart as at first; `f0`, `f1`: where their middle was
	 *  and is (0–1 across the plot). */
	onpinch: (scale: number, f0: number, f1: number) => void;
	onpinchend: () => void;
}

/** How far a mouse moves before it drags (px). */
const MOUSE_SLOP = 5;
/** A trackpad pinch has no end of its own: this long without a wheel (ms). */
const WHEEL_REST = 180;

export function plotGestures(node: HTMLElement, initial: PlotGestureOpts) {
	let opts = initial;
	// --- One finger or the mouse ---
	let press: (Touched & { id: number; touch: boolean }) | null = null;
	let lastX = 0;
	let mode: 'idle' | 'read' | 'scroll' | 'stretch' | 'pinch' = 'idle';
	/** Calls off the hold being waited for. */
	let hold: (() => void) | null = null;
	let swallow = false;
	// --- Two fingers ---
	let pinch: { d: number; f: number } | null = null;
	// --- Trackpad ---
	let wheel: { scale: number; f: number } | null = null;
	let wheelRest: ReturnType<typeof setTimeout> | null = null;

	const frac = (x: number) => {
		const r = node.getBoundingClientRect();
		return Math.max(0, Math.min(1, (x - r.left) / Math.max(1, r.width)));
	};
	const unhold = () => {
		hold?.();
		hold = null;
	};
	const beginStretch = () => {
		unhold();
		if (!press) return;
		mode = 'stretch';
		if (press.touch) navigator.vibrate?.(8);
		opts.onstretch(press.x, lastX);
	};

	const down = (e: PointerEvent) => {
		if (!e.isPrimary || e.button !== 0) return;
		const touch = e.pointerType !== 'mouse';
		press = { id: e.pointerId, touch, x: e.clientX, y: e.clientY, t: e.timeStamp };
		lastX = e.clientX;
		mode = 'idle';
		swallow = false;
		opts.onclear();
		opts.onread(e.clientX);
		// A mouse can leave the plot with its button down: keep hearing it.
		if (!touch && opts.enabled) node.setPointerCapture?.(e.pointerId);
		unhold();
		if (touch && opts.enabled) hold = whenHeld(beginStretch);
	};
	const move = (e: PointerEvent) => {
		if (mode === 'pinch') return;
		// The pointer passing over with nothing pressed reads the chart.
		if (!press) {
			if (e.pointerType !== 'touch') opts.onread(e.clientX);
			return;
		}
		if (e.pointerId !== press.id) return;
		lastX = e.clientX;
		const dx = lastX - press.x;
		if (mode === 'stretch') return opts.onstretch(press.x, lastX);
		if (press.touch) {
			if (hold && Math.hypot(dx, e.clientY - press.y) > TOUCH_SLOP) {
				if (heldFirst(press, e)) return beginStretch();
				unhold();
			}
			if (mode !== 'scroll') opts.onread(lastX);
		} else if (!opts.enabled) opts.onread(lastX);
		else if (Math.abs(dx) > MOUSE_SLOP) beginStretch();
	};
	const up = (e: PointerEvent) => {
		if (!press || e.pointerId !== press.id) return;
		unhold();
		// The click after a drag belongs to the drag.
		if (mode === 'stretch') {
			swallow = true;
			setTimeout(() => (swallow = false), 0);
		}
		press = null;
		if (mode !== 'pinch') mode = 'idle';
	};
	const click = (e: MouseEvent) => {
		if (!swallow) return;
		swallow = false;
		e.preventDefault();
		e.stopImmediatePropagation();
	};

	// Touch events decide who gets the finger: the page (up and down) or the chart.
	const spread = (t: TouchList) => ({
		d: Math.max(20, Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY)),
		f: frac((t[0].clientX + t[1].clientX) / 2)
	});
	const tstart = (e: TouchEvent) => {
		if (e.touches.length !== 2 || !opts.zoom) return;
		unhold();
		opts.onclear();
		mode = 'pinch';
		pinch = spread(e.touches);
		opts.onpinchstart();
		if (e.cancelable) e.preventDefault();
	};
	const tmove = (e: TouchEvent) => {
		if (mode === 'pinch') {
			if (e.cancelable) e.preventDefault();
			if (!pinch || e.touches.length !== 2) return;
			const now = spread(e.touches);
			return opts.onpinch(now.d / pinch.d, pinch.f, now.f);
		}
		if (mode === 'stretch') {
			if (e.cancelable) e.preventDefault();
			return;
		}
		if (!press || e.touches.length !== 1) return;
		if (mode === 'idle') {
			const dx = e.touches[0].clientX - press.x;
			const dy = e.touches[0].clientY - press.y;
			if (Math.hypot(dx, dy) < TOUCH_SLOP) return;
			unhold();
			mode = Math.abs(dx) >= Math.abs(dy) ? 'read' : 'scroll';
		}
		if (mode === 'read' && e.cancelable) e.preventDefault();
	};
	const tend = (e: TouchEvent) => {
		if (mode === 'pinch' && pinch && e.touches.length < 2) {
			pinch = null;
			opts.onpinchend();
		}
		// One finger of a pinch still down doesn't read or drag: all up, then start again.
		if (!e.touches.length) {
			unhold();
			mode = 'idle';
			press = null;
		}
	};

	const onwheel = (e: WheelEvent) => {
		if (!e.ctrlKey || !opts.zoom) return;
		e.preventDefault();
		if (!wheel) {
			wheel = { scale: 1, f: frac(e.clientX) };
			opts.onclear();
			opts.onpinchstart();
		}
		wheel.scale *= Math.exp(-Math.max(-50, Math.min(50, e.deltaY)) * 0.01);
		opts.onpinch(wheel.scale, wheel.f, wheel.f);
		if (wheelRest) clearTimeout(wheelRest);
		wheelRest = setTimeout(() => {
			wheel = wheelRest = null;
			opts.onpinchend();
		}, WHEEL_REST);
	};
	// A held finger opens the long-press menu on Android: not while it could be a drag.
	const menu = (e: Event) => {
		if (press?.touch) e.preventDefault();
	};

	const on: [string, EventListener, AddEventListenerOptions?][] = [
		['pointerdown', down as EventListener],
		['pointermove', move as EventListener],
		['pointerup', up as EventListener],
		['pointercancel', up as EventListener],
		['click', click as EventListener, { capture: true }],
		['touchstart', tstart as EventListener, { passive: false }],
		['touchmove', tmove as EventListener, { passive: false }],
		['touchend', tend as EventListener],
		['touchcancel', tend as EventListener],
		['wheel', onwheel as EventListener, { passive: false }],
		['contextmenu', menu]
	];
	for (const [type, fn, o] of on) node.addEventListener(type, fn, o);
	return {
		update(o: PlotGestureOpts) {
			opts = o;
		},
		destroy() {
			unhold();
			if (wheelRest) clearTimeout(wheelRest);
			for (const [type, fn, o] of on) node.removeEventListener(type, fn, o);
		}
	};
}
