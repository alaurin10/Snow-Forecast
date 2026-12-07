// A sideways-scrolling row a mouse can scroll too: dragged with the button held, or with
// the ordinary (up and down) wheel. A finger or a trackpad already scrolls it sideways; a
// mouse has no way to, so the buttons past its edge were out of reach on a desktop.
//   <div class="row" use:hscroll use:dragscroll>…buttons…</div>
// A drag that moved the row doesn't count as a click on the button it started on. Only
// the mouse: touch and pen keep the browser's own scrolling.

/** A press that moves less than this (px) is still a click. */
export const DRAG_SLOP = 5;

export function dragscroll(node: HTMLElement) {
	let id: number | null = null;
	let startX = 0;
	let startLeft = 0;
	let dragged = false;
	/** The click at the end of a drag, swallowed. */
	let swallow = false;

	const overflows = () => node.scrollWidth > node.clientWidth + 1;

	const down = (e: PointerEvent) => {
		if (e.pointerType !== 'mouse' || e.button !== 0 || !overflows()) return;
		id = e.pointerId;
		startX = e.clientX;
		startLeft = node.scrollLeft;
		dragged = false;
	};
	const move = (e: PointerEvent) => {
		if (id !== e.pointerId) return;
		const dx = e.clientX - startX;
		if (!dragged) {
			if (Math.abs(dx) < DRAG_SLOP) return;
			dragged = true;
			node.dataset.dragging = '';
			// Keeps the drag going when the pointer leaves the row.
			try {
				node.setPointerCapture(e.pointerId);
			} catch {
				// Not every environment captures (tests); the drag still works over the row.
			}
		}
		node.scrollLeft = startLeft - dx;
		e.preventDefault();
	};
	const up = (e: PointerEvent) => {
		if (id !== e.pointerId) return;
		id = null;
		delete node.dataset.dragging;
		if (dragged) {
			swallow = true;
			// The click comes straight after the pointerup, if it comes at all (released
			// off the button it started on, there's none): don't swallow a later one.
			setTimeout(() => (swallow = false), 0);
		}
		dragged = false;
	};
	const click = (e: MouseEvent) => {
		if (!swallow) return;
		swallow = false;
		e.preventDefault();
		e.stopPropagation();
	};
	// The up-and-down wheel scrolls it sideways (a sideways wheel or trackpad swipe
	// already does), and only while it has further to go: at an end the page gets it.
	const wheel = (e: WheelEvent) => {
		if (e.ctrlKey || Math.abs(e.deltaY) <= Math.abs(e.deltaX) || !overflows()) return;
		const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? node.clientWidth : 1;
		const delta = e.deltaY * unit;
		const max = node.scrollWidth - node.clientWidth;
		if ((delta < 0 && node.scrollLeft <= 0) || (delta > 0 && node.scrollLeft >= max - 1)) return;
		node.scrollLeft = Math.max(0, Math.min(max, node.scrollLeft + delta));
		e.preventDefault();
	};

	node.addEventListener('pointerdown', down);
	node.addEventListener('pointermove', move);
	node.addEventListener('pointerup', up);
	node.addEventListener('pointercancel', up);
	node.addEventListener('click', click, true);
	node.addEventListener('wheel', wheel, { passive: false });
	return {
		destroy() {
			node.removeEventListener('pointerdown', down);
			node.removeEventListener('pointermove', move);
			node.removeEventListener('pointerup', up);
			node.removeEventListener('pointercancel', up);
			node.removeEventListener('click', click, true);
			node.removeEventListener('wheel', wheel);
		}
	};
}
