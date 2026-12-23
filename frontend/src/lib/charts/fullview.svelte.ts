// A chart over the whole window (phones and tablets), where a finger can scrub without
// scrolling the page. A CSS overlay (FullChart.svelte), not only the Fullscreen API, which
// iPhones don't offer for elements; the browser's own full screen is asked for as well
// where it's offered. Make one while a component starts up.
export class FullView {
	open = $state(false);
	/** The one chart, or every measure stacked ("All"). */
	view = $state<'chart' | 'all'>('chart');
	/** The browser's own full screen was entered (Android); iPhones get the overlay only. */
	#native = false;

	constructor() {
		// Leaving the browser's full screen (its own gesture or key) closes the view too.
		$effect(() => {
			if (!this.open) return;
			const off = () => {
				if (this.#native && !document.fullscreenElement) {
					this.#native = false;
					this.open = false;
				}
			};
			document.addEventListener('fullscreenchange', off);
			return () => document.removeEventListener('fullscreenchange', off);
		});
	}

	/** Inside the tap, as browsers require; where it isn't offered, the overlay alone. */
	enter = () => {
		this.open = true;
		const root = document.documentElement;
		if (root.requestFullscreen && !document.fullscreenElement)
			root.requestFullscreen({ navigationUI: 'hide' }).then(
				() => (this.#native = true),
				() => {}
			);
	};
	exit = () => {
		this.open = false;
		if (this.#native && document.fullscreenElement) void document.exitFullscreen().catch(() => {});
		this.#native = false;
	};
}
