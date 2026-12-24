// A popup or a panel that a swipe down puts away: from anywhere on it, once what's under the
// finger is scrolled to the top (or always, from its header). It follows the finger, and goes if pulled far enough or flicked; otherwise
// it springs back. A sideways or upward swipe is left alone (it scrolls, or taps).

export interface SwipeCloseOptions {
	onclose: () => void;
	/** Only where this media query matches (the panel's layout). */
	media?: string;
}

/** How far (px) or how fast (px/ms) a pull must be to put the popup away. */
export const CLOSE_DISTANCE = 72;
export const CLOSE_SPEED = 0.5;

/** Whether a pull of `dy` px over `ms` milliseconds puts the popup away. */
export function pullCloses(dy: number, ms: number, height: number): boolean {
	if (dy <= 0) return false;
	return (
		dy >= Math.min(CLOSE_DISTANCE, height * 0.35) || (dy > 16 && dy / Math.max(ms, 1) > CLOSE_SPEED)
	);
}

export function swipeClose(node: HTMLElement, opts: SwipeCloseOptions) {
	let o = opts;
	let g: { x0: number; y0: number; t0: number; mode: 'wait' | 'pull' | 'off'; dy: number } | null =
		null;

	const enabled = () => !o.media || typeof matchMedia !== 'function' || matchMedia(o.media).matches;
	const reset = (animate: boolean) => {
		node.style.transition = animate ? 'transform 200ms cubic-bezier(0.2, 0.8, 0.2, 1)' : '';
		node.style.transform = '';
	};

	/** Nothing from here up to the popup is scrolled down (a list in it, or its content). */
	const atTop = (from: Element | null) => {
		for (let el = from; el && el !== node; el = el.parentElement)
			if (el.scrollTop > 0) return false;
		return true;
	};

	const start = (e: TouchEvent) => {
		if (e.touches.length !== 1 || !enabled()) return void (g = null);
		const t = e.touches[0];
		g = { x0: t.clientX, y0: t.clientY, t0: e.timeStamp, mode: 'wait', dy: 0 };
	};
	const move = (e: TouchEvent) => {
		if (!g || g.mode === 'off' || e.touches.length !== 1) return;
		const t = e.touches[0];
		const dx = t.clientX - g.x0;
		const dy = t.clientY - g.y0;
		if (g.mode === 'wait') {
			if (Math.hypot(dx, dy) < 6) return;
			const down = dy > 0 && Math.abs(dy) > Math.abs(dx);
			g.mode = down && atTop(e.target as Element) ? 'pull' : 'off';
			if (g.mode === 'off') return;
			node.style.transition = '';
		}
		g.dy = Math.max(0, dy);
		node.style.transform = `translateY(${g.dy}px)`;
		if (e.cancelable) e.preventDefault();
	};
	const end = (e: TouchEvent) => {
		if (!g) return;
		const { mode, dy, t0 } = g;
		g = null;
		if (mode !== 'pull') return;
		if (pullCloses(dy, e.timeStamp - t0, node.offsetHeight)) {
			// Off the foot of the screen, from wherever the finger left it.
			const left = window.innerHeight - node.getBoundingClientRect().top;
			node.style.transition = 'transform 180ms ease-in';
			node.style.transform = `translateY(${dy + left + 24}px)`;
			setTimeout(() => o.onclose(), 160);
		} else reset(true);
	};
	const cancel = () => {
		if (g?.mode === 'pull') reset(true);
		g = null;
	};

	node.addEventListener('touchstart', start, { passive: true });
	node.addEventListener('touchmove', move, { passive: false });
	node.addEventListener('touchend', end);
	node.addEventListener('touchcancel', cancel);
	return {
		update(next: SwipeCloseOptions) {
			o = next;
		},
		destroy() {
			node.removeEventListener('touchstart', start);
			node.removeEventListener('touchmove', move);
			node.removeEventListener('touchend', end);
			node.removeEventListener('touchcancel', cancel);
		}
	};
}
