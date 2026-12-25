/**
 * Like setInterval, but skipped while the page is hidden (in the background, or the phone
 * locked): seen again with one due, it runs once at once. What's due goes by the clock,
 * since a locked phone may not run timers at all. Returns the function that stops it.
 */
export function visibleInterval(fn: () => void, ms: number): () => void {
	let last = Date.now();
	const run = () => {
		last = Date.now();
		fn();
	};
	const tick = () => {
		if (!document.hidden) run();
	};
	let id = setInterval(tick, ms);
	const onShow = () => {
		if (document.hidden || Date.now() - last < ms) return;
		// The next one is a whole interval from now.
		clearInterval(id);
		id = setInterval(tick, ms);
		run();
	};
	document.addEventListener('visibilitychange', onShow);
	return () => {
		clearInterval(id);
		document.removeEventListener('visibilitychange', onShow);
	};
}
