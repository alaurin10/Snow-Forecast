// One raised marker that slides between a control's options as the choice changes,
// instead of the old one going flat and the new one popping up: segmented controls, the
// section tabs, the tab bar, the rail. Put it on the box that holds the options:
//   <div class="seg" use:glide>…buttons with aria-pressed…</div>
// The chosen option is the child with aria-pressed="true", aria-selected="true" or
// aria-current="page" (single-choice controls only). The marker is the box's ::before,
// placed through custom properties (theme.css, "Sliding marker"), so no element is added
// to a list Svelte manages; the options keep their size and place, only their own raised
// look is handed to the marker. `line` draws an underline instead (the phone's tabs).
// Resizes (fonts arriving, the tab bar folding to icons) move it at once; only a new
// choice slides.

const CHOSEN = '[aria-pressed="true"], [aria-selected="true"], [aria-current="page"]';

export function glide(node: HTMLElement, variant: 'pill' | 'line' = 'pill') {
	if (typeof window === 'undefined') return;
	let shown: Element | null = null;
	let frame = 0;

	if (getComputedStyle(node).position === 'static') node.style.position = 'relative';
	node.dataset.glide = variant;

	const chosen = () =>
		[...node.children].find((c) => c.matches(CHOSEN) && (c as HTMLElement).offsetParent !== null);

	const place = (slide: boolean) => {
		const el = chosen() as HTMLElement | undefined;
		if (!el || !node.offsetWidth) {
			node.style.setProperty('--glide-o', '0');
			shown = null;
			return;
		}
		// Layout boxes (offset*) ignore transforms, so a popup that's still growing in is
		// measured at its real size; the client rects add the sub-pixel part.
		const c = node.getBoundingClientRect();
		const r = el.getBoundingClientRect();
		const k = c.width / node.offsetWidth || 1;
		const x = (r.left - c.left) / k - node.clientLeft + node.scrollLeft;
		const y = (r.top - c.top) / k - node.clientTop + node.scrollTop;
		// The first placement, or after nothing was chosen, appears where it belongs.
		const jump = !slide || shown === null;
		if (jump) node.dataset.glideJump = '';
		node.style.setProperty('--glide-x', `${x.toFixed(2)}px`);
		node.style.setProperty('--glide-y', `${y.toFixed(2)}px`);
		node.style.setProperty('--glide-w', `${(r.width / k).toFixed(2)}px`);
		node.style.setProperty('--glide-h', `${(r.height / k).toFixed(2)}px`);
		node.style.setProperty('--glide-o', '1');
		if (el !== shown) node.style.setProperty('--glide-r', getComputedStyle(el).borderRadius);
		shown = el;
		if (jump) {
			cancelAnimationFrame(frame);
			frame = requestAnimationFrame(() => {
				frame = requestAnimationFrame(() => delete node.dataset.glideJump);
			});
		}
	};

	const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => place(false));
	const mo = new MutationObserver(() => {
		for (const c of node.children) ro?.observe(c);
		place(true);
	});
	mo.observe(node, {
		subtree: true,
		childList: true,
		attributes: true,
		attributeFilter: ['aria-pressed', 'aria-selected', 'aria-current']
	});
	ro?.observe(node);
	for (const c of node.children) ro?.observe(c);
	place(false);

	return {
		destroy() {
			mo.disconnect();
			ro?.disconnect();
			cancelAnimationFrame(frame);
			delete node.dataset.glide;
		}
	};
}
