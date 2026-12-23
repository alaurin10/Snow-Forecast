// A finger held still on a chart: what tells a hold (drag out a stretch, pick up a card)
// from a slide or a swipe. On a busy page a plain timer can come due with the finger's
// moves still queued behind it, and a slide counted as a hold; so the timer waits for the
// page, and a finger that moves is judged by when it moved (the events' timeStamp), not
// when the page got round to it.
import { TAP_LATEST_MS, whenCaughtUp } from '../map/taps';

/** How long a finger holds still first (ms). */
export const HOLD_MS = 280;
/** How far a held finger may wander (px). */
export const TOUCH_SLOP = 8;

/** Runs `fn` once a finger that has just touched has held still. Returns the cancel. */
export function whenHeld(fn: () => void, now?: () => number, pending?: () => boolean): () => void {
	return whenCaughtUp(fn, HOLD_MS, now, pending, TAP_LATEST_MS);
}

/** Where and when (its event's timeStamp) a finger touched. */
export interface Touched {
	x: number;
	y: number;
	t: number;
}

/**
 * Whether a finger that `e` finds away from where it touched had held still first. One move
 * can stand for several on a busy page: the first of them to wander counts.
 */
export function heldFirst(from: Touched, e: PointerEvent): boolean {
	const away = (p: PointerEvent) => Math.hypot(p.clientX - from.x, p.clientY - from.y) > TOUCH_SLOP;
	const first = e.getCoalescedEvents?.().find(away) ?? e;
	return first.timeStamp - from.t >= HOLD_MS;
}
