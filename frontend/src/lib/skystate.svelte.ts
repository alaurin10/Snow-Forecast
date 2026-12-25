// Which sky the backdrop shows, and the clock it follows. The layout sets `home` (the
// first location's next days, which come with the overview); a location page sets `page` to
// its own forecast's while it is open; the Settings preview sets `preview`. Every minute
// (not while the tab is hidden) the clock moves on and the sky is worked out again, so day
// turns to dusk on its own; when the clock runs past a location's hours, its page is asked
// for a newer forecast (the overview is asked for every few minutes anyway).
import {
	darkPhase,
	DEFAULT_SKY,
	pastData,
	shownAt,
	skyOf,
	type SkySource,
	type SkyState
} from './sky';

const TICK_MS = 60_000;
/** The page's forecast is asked for again at most this often. */
const REFETCH_MS = 10 * 60_000;

class SkyStore {
	home = $state.raw<SkySource | null>(null);
	page = $state.raw<SkySource | null>(null);
	preview = $state<SkyState | null>(null);
	/** The clock the sky follows (ms). */
	now = $state(Date.now());

	private refetch: (() => void) | null = null;
	private asked = 0;

	readonly live: SkyState = $derived.by(() => {
		const s = this.page ?? this.home;
		return s ? skyOf(s, this.now) : DEFAULT_SKY;
	});

	readonly current: SkyState = $derived(this.preview ?? this.live);

	/** Whether any forecast (or the Settings preview) gives the sky yet. */
	readonly known: boolean = $derived(!!(this.preview || this.page || this.home));

	/** The sky calls for dark mode (night or dusk), for Auto. */
	readonly dark: boolean = $derived(darkPhase(this.current.phase));

	/** Show a location's own sky while its page is open (null: not any more); `refetch` is
	 *  called (now and then) once the clock passes its hours. */
	open(source: SkySource | null, refetch: (() => void) | null = null) {
		this.page = source;
		this.refetch = refetch;
	}

	/** The time a forecast's "now" is at, following the clock. */
	timeOf(forecast: Pick<SkySource, 'now'>): number {
		return shownAt(forecast, this.now);
	}

	tick(at = Date.now()) {
		this.now = at;
		if (!this.page || !this.refetch || !pastData(this.page, at)) return;
		if (at - this.asked < REFETCH_MS) return;
		this.asked = at;
		this.refetch();
	}

	/** Keep the clock running while the page is visible. Returns the stop function. */
	watch(): () => void {
		let timer: ReturnType<typeof setInterval> | null = null;
		const start = () => {
			if (timer) return;
			this.tick();
			timer = setInterval(() => this.tick(), TICK_MS);
		};
		const stop = () => {
			if (timer) clearInterval(timer);
			timer = null;
		};
		const onVis = () => (document.hidden ? stop() : start());
		if (!document.hidden) start();
		document.addEventListener('visibilitychange', onVis);
		return () => {
			stop();
			document.removeEventListener('visibilitychange', onVis);
		};
	}
}

export const skyState = new SkyStore();
