// Every location with its totals (the overview), in one place for the rail, the palette and
// every page that lists locations. It's asked for again every few minutes while the app is in
// view, when it's seen again after a while, and when the connection returns, so a page left
// open shows a newer forecast by itself. Every page's numbers are at the chosen elevation;
// all three come with each answer, so switching asks for nothing. The locations' names are
// kept in this browser, so the lists hold their places from the first moment of the next
// visit.
import { getOverview } from './api';
import { atBand, eachBand, type BandName } from './bands';
import { weekTotal } from './daybars';
import { friendlyError } from './errors';
import { prefs } from './prefs.svelte';
import { stormCycles } from './stormcycles';
import type { OverviewRow, OverviewSky } from './types.gen';
import { visibleInterval } from './visibleInterval';

/** How often the rows are asked for while the app is in view. */
const CHECK_MS = 5 * 60_000;
/** Going from page to page asks again only for rows older than this. */
const FRESH_MS = 60_000;
/** A saved copy came first (a slow connection): the answer behind it, a little later. */
const SOON_MS = 20_000;

const KEY = 'sw.places';
/** Rows shown while the first visit's load. */
const FIRST_VISIT = 6;

/** A location as listed last time. */
interface Place {
	id: string;
	name: string;
	region: string;
	kind: string;
	/** Its week's snow (cm) at each elevation, for the order by most snow. */
	week: Record<BandName, number>;
	/** An alert's line stood on its page. */
	alert: boolean;
}
interface Kept {
	places: Place[];
	/** Storms ahead across the locations, at each elevation. */
	storms: Record<BandName, number>;
}

/** A number for each elevation, from storage: a single one (as first kept, mid-mountain's)
 *  stands for all three. */
const numbers = (v: unknown): Record<BandName, number> =>
	eachBand((b) => Number(typeof v === 'object' ? (v as Record<BandName, unknown>)?.[b] : v) || 0);

function readKept(): Kept {
	try {
		const k = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Partial<Kept> | null;
		if (k && Array.isArray(k.places))
			return {
				places: k.places
					.filter((p) => typeof p?.id === 'string' && typeof p.name === 'string')
					.map((p) => ({ ...p, week: numbers(p.week) })),
				storms: numbers(k.storms)
			};
	} catch {
		// Storage blocked, or not ours: as on a first visit.
	}
	return { places: [], storms: numbers(0) };
}

/** A row with a name and no forecast yet. */
const waiting = (p: Pick<Place, 'id' | 'name' | 'region' | 'kind'>): OverviewRow => ({
	id: p.id,
	name: p.name,
	region: p.region ?? '',
	kind: p.kind ?? 'resort',
	country: '',
	run_id: null
});

class Forecasts {
	/** As the server sent them. Null until the first answer. Replaced only when something in
	 *  them changed, so a check that finds nothing new redraws nothing. */
	private sent = $state.raw<OverviewRow[] | null>(null);
	/** Every location at the chosen elevation. */
	readonly rows: OverviewRow[] | null = $derived(this.at(prefs.band));
	/** The first location's next days, for the sky on pages that aren't about one. */
	readonly sky: OverviewSky | null = $derived(this.sent?.find((r) => r.sky)?.sky ?? null);
	/** Why there are no rows, once asking has failed. */
	error = $state<string | null>(null);
	/** The rows came from the copy saved on this device: the server is out of reach or slow. */
	saved = $state(false);
	/** Checks answered so far. What follows the forecasts (an open location's page), or asks
	 *  again after a failure (the map), looks once more after each. */
	checks = $state(0);
	private kept = $state.raw<Kept>(readKept());

	/** The rows; until they arrive, last time's locations without their numbers (on a first
	 *  visit a few without names). */
	readonly listed: OverviewRow[] = $derived(
		this.rows ??
			(this.kept.places.length
				? this.kept.places.map(waiting)
				: Array.from({ length: FIRST_VISIT }, (_, i) =>
						waiting({ id: `-${i}`, name: '', region: '', kind: 'resort' })
					))
	);
	/** Storms ahead at the chosen elevation, as last time until the rows arrive. */
	readonly stormsLast: number = $derived(this.kept.storms[prefs.band]);
	/** The most at any elevation: the lists of storms keep room for these, so nothing under
	 *  them moves with the elevation. */
	readonly stormRoom: number = $derived(Math.max(...Object.values(this.kept.storms)));

	private asking: Promise<void> | null = null;
	private asked = 0;
	private print = '';
	private soon: ReturnType<typeof setTimeout> | undefined;

	/** A location's row, or what was kept of it. */
	of(id: string): OverviewRow | undefined {
		return this.listed.find((r) => r.id === id);
	}
	/** Whether a location's page has an alert's line above it, as far as is known. */
	alertAt(id: string): boolean {
		const row = this.rows?.find((r) => r.id === id);
		return row ? !!row.alerts?.length : !!this.kept.places.find((p) => p.id === id)?.alert;
	}
	/** Last time's week of snow at a location, for the order while the rows load. */
	weekLast(id: string): number {
		return this.kept.places.find((p) => p.id === id)?.week[prefs.band] ?? 0;
	}
	/** Every location at one elevation (Compare has its own). */
	at(band: BandName): OverviewRow[] | null {
		return this.sent?.map((r) => atBand(r, band)) ?? null;
	}

	/** Ask for the rows, unless they were just now (`now`: even then). */
	load({ now = false } = {}): Promise<void> {
		if (!now && this.sent && Date.now() - this.asked < FRESH_MS) return Promise.resolve();
		this.asking ??= this.ask().finally(() => (this.asking = null));
		return this.asking;
	}

	/** Again after an error, by hand. */
	retry() {
		this.error = null;
		void this.load({ now: true });
	}

	private async ask(): Promise<void> {
		clearTimeout(this.soon);
		try {
			const { rows, saved } = await getOverview();
			this.asked = Date.now();
			const print = JSON.stringify(rows);
			if (print !== this.print) {
				this.print = print;
				this.sent = rows;
				this.keep();
			}
			// Once more soon, but only once: with no connection the next check will do.
			if (saved && !this.saved && navigator.onLine)
				this.soon = setTimeout(() => void this.load({ now: true }), SOON_MS);
			this.saved = saved;
			this.error = null;
			this.checks++;
		} catch (e) {
			// What's shown stays; the next check tries again.
			if (!this.sent) this.error = friendlyError(e);
		}
	}

	private keep() {
		const rows = eachBand((b) => this.at(b) ?? []);
		this.kept = {
			places: rows.mid.map((r, i) => ({
				id: r.id,
				name: r.name,
				region: r.region,
				kind: r.kind,
				week: eachBand((b) => weekTotal(rows[b][i].periods ?? [])),
				alert: !!r.alerts?.length
			})),
			storms: eachBand((b) => stormCycles(rows[b].filter((r) => r.run_id != null)).length)
		};
		try {
			localStorage.setItem(KEY, JSON.stringify(this.kept));
		} catch {
			// Storage full or blocked: the next visit starts like a first one.
		}
	}

	/** Keep the rows current while the app is open. Returns the stop function. */
	watch(): () => void {
		const check = () => void this.load({ now: true });
		check();
		const stop = visibleInterval(check, CHECK_MS);
		window.addEventListener('online', check);
		return () => {
			stop();
			clearTimeout(this.soon);
			window.removeEventListener('online', check);
		};
	}
}

export const forecasts = new Forecasts();
