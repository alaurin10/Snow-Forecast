// Telling a tap on the map from the start of a double tap, on touch screens.
//
// A double tap zooms the map in, and a double tap held and dragged zooms with one finger
// (MapLibre's own gestures). Neither should open the map panel, so a tap waits a moment
// (TAP_WAIT_MS) before it counts, and a second touch in that moment calls it off. Pans
// and pinches are gestures too, never taps: they don't count towards a double tap, so the
// tap after one acts the first time.
//
// MapLibre takes a second tap for longer (DOUBLE_TAP_MS) than a tap waits, so that a tap
// stays quick. A slower double tap comes after its first tap was acted on, and takes that
// back (TapGate.start says so).
//
// The browser's click for a tap can arrive late (after the next touch has begun, when the
// page is busy), so a click is judged by the touches around it, not by the order events
// arrive in. And it's judged by when each touch happened (the events' timeStamp, as
// MapLibre judges its double tap), not when a busy page got round to handling it: by that
// clock two taps 700 ms apart could look 300 ms apart (the second dropped as a double tap
// MapLibre never zoomed for), or a tap's click a second late (taken for a mouse's).

/** How long a tap waits for a second one before it counts. */
export const TAP_WAIT_MS = 220;
/** The longest a tap waits past that for a busy page: a page that never catches up (a slow
 *  phone playing the radar) still opens the panel. */
export const TAP_LATEST_MS = 600;
/** MapLibre zooms on a second tap this soon after the first and this close to it. */
export const DOUBLE_TAP_MS = 500;
export const DOUBLE_TAP_PX = 30;
/** A finger that moves further than this is panning, not tapping. */
const MOVE_PX = 10;
/** A click this soon after a touch began came from the touch. */
const TOUCH_CLICK_MS = 1000;

interface Gesture {
	start: number;
	end: number | null;
	/** Panned, pinched, or more than one finger: not a tap. */
	moved: boolean;
	x: number;
	y: number;
}

/** Whether `tap` makes a double tap with the gesture before it, as MapLibre judges it. */
const doubles = (prev: Gesture | undefined, tap: Gesture) =>
	!!prev &&
	!prev.moved &&
	prev.end != null &&
	tap.start - prev.end < DOUBLE_TAP_MS &&
	Math.hypot(tap.x - prev.x, tap.y - prev.y) < DOUBLE_TAP_PX;

export type TapVerdict = 'now' | 'wait' | 'drop';

export class TapGate {
	private gestures: Gesture[] = [];
	private current: Gesture | null = null;

	/** `now`: the clock the events' times are on, for calls that don't give one. */
	constructor(private now: () => number = () => performance.now()) {}

	/**
	 * A finger touched the map (`fingers` now on it) at time `t` (the event's timeStamp).
	 * Returns whether it makes a double tap with the tap before it.
	 */
	start(x: number, y: number, fingers: number, t = this.now()): boolean {
		const first = !this.current;
		if (!this.current) {
			this.current = { start: t, end: null, moved: false, x, y };
			this.gestures = [...this.gestures.slice(-3), this.current];
		}
		if (fingers > 1) this.current.moved = true;
		return first && fingers === 1 && doubles(this.gestures.at(-2), this.current);
	}

	move(x: number, y: number, fingers: number) {
		const g = this.current;
		if (!g) return;
		if (fingers > 1 || Math.hypot(x - g.x, y - g.y) > MOVE_PX) g.moved = true;
	}

	/** A finger lifted (`fingers` still on the map) at time `t`. */
	end(fingers: number, t = this.now()) {
		if (!this.current || fingers > 0) return;
		this.current.end = t;
		this.current = null;
	}

	/**
	 * A click on the map at time `t` (a tap's click is stamped with its lift): act on it now
	 * (a mouse), wait for a possible second tap, or drop it (part of a double tap).
	 */
	click(t = this.now()): TapVerdict {
		const last = this.gestures.at(-1);
		if (!last || t - last.start > TOUCH_CLICK_MS) return 'now';
		// The tap this click is for: the latest finished touch that stayed put.
		let i = this.gestures.length - 1;
		while (i >= 0 && (this.gestures[i].end == null || this.gestures[i].moved)) i--;
		if (i < 0) return 'wait';
		const tap = this.gestures[i];
		// Another touch began before its click arrived.
		if (i < this.gestures.length - 1) return 'drop';
		// The second tap of a double tap (MapLibre zooms for it).
		if (doubles(this.gestures[i - 1], tap)) return 'drop';
		return 'wait';
	}
}

/** A timer that fires this much after it was due ran on a busy page. */
const LATE_MS = 50;
/** How soon a late timer looks again. */
const RECHECK_MS = 50;
/** How long a page that was busy must keep up before a late timer fires. */
const SETTLE_MS = 300;

/** Chrome's own word on whether input is queued (a held touchmove), where it has one. */
function inputPending(): boolean {
	const s = (
		globalThis.navigator as
			| { scheduling?: { isInputPending?: (o?: { includeContinuous?: boolean }) => boolean } }
			| undefined
	)?.scheduling;
	try {
		return s?.isInputPending?.({ includeContinuous: true }) ?? false;
	} catch {
		return false;
	}
}

/**
 * Like setTimeout, but `fn` only runs once the page has caught up with its input.
 *
 * A tap waits for a second one, and a long press for a finger to stay put: a second touch,
 * or a move, calls it off. On a busy page the timer can fire late, with that touch or move
 * still queued behind it (Chrome can hold a touchmove for hundreds of milliseconds after
 * the page is free again), so a double tap opened the map panel and a pan the full
 * forecast. A timer that fires late keeps looking until the page has kept up for SETTLE_MS
 * in a row, with no input queued; anything that arrives in the meantime cancels it as
 * usual. It stops waiting `atMost` ms after it was due, unless input is queued then. On a
 * page that keeps up it fires on time. Returns the cancel.
 */
export function whenCaughtUp(
	fn: () => void,
	ms: number,
	now: () => number = () => performance.now(),
	pending: () => boolean = inputPending,
	atMost = Infinity
): () => void {
	let id: ReturnType<typeof setTimeout>;
	/** Since when the page has kept up, once it has been late; null while it never was. */
	let steadySince: number | null = null;
	const latest = now() + ms + atMost;
	/** It had to look again: whatever was queued when it first came due has had its turn. */
	let looked = false;
	const arm = (wait: number) => {
		const due = now() + wait;
		id = setTimeout(() => {
			const t = now();
			if (looked && t >= latest && !pending()) return fn();
			looked = true;
			if (t - due > LATE_MS || pending()) {
				steadySince = t;
				return arm(RECHECK_MS);
			}
			if (steadySince !== null && t - steadySince < SETTLE_MS) return arm(RECHECK_MS);
			fn();
		}, wait);
	};
	arm(ms);
	return () => clearTimeout(id);
}

/** Runs `fn` for a tap once no second one can still be on its way. Returns the cancel. */
export function whenOneTap(
	fn: () => void,
	now?: () => number,
	pending?: () => boolean
): () => void {
	return whenCaughtUp(fn, TAP_WAIT_MS, now, pending, TAP_LATEST_MS);
}
