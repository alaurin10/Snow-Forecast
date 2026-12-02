// Motion for the app's moving parts: popups, sheets, menus, toasts, lists and numbers.
//
// Every transition here asks `still()` first and takes no time when the device asks for
// less motion or Settings → Motion is Off. That has to happen here: Svelte runs its
// transitions with the Web Animations API, which the theme's `animation: none` rule
// (theme.css, "Motion") doesn't reach.
//
// One rule for anything with glass on it: fade the glass itself, never a box around it.
// A box with opacity below 1 cuts the glass inside off from what's behind it (it becomes
// the glass's "backdrop root"), so the blur vanishes until the fade ends and then pops in.
// Moving a box (transform) is fine.
import { slide, type TransitionConfig } from 'svelte/transition';
import { flip } from 'svelte/animate';
import type { AnimationConfig } from 'svelte/animate';
import { prefs } from './prefs.svelte';

/** Whether things should stay still: the device's reduce-motion setting, or Motion Off.
 *  Test environments without matchMedia count as still, so they see final states. */
export function still(): boolean {
	if (typeof document === 'undefined' || typeof matchMedia !== 'function') return true;
	if (document.documentElement.dataset.motion === 'off') return true;
	return matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** Whether the playful extras run too (numbers that count, bars that grow): Motion Full. */
export function lively(): boolean {
	return !still() && prefs.motion === 'full';
}

/** Fast out of the gate, a long gentle landing (the app's standard entrance). */
export const easeOut = (t: number) => 1 - Math.pow(1 - t, 4);
/** Lands just past the mark and settles back: popovers and menus. */
export const springOut = (t: number) => {
	const s = 1.15;
	const u = t - 1;
	return u * u * ((s + 1) * u + s) + 1;
};

interface Common {
	/** ms; halved on the way out, so closing never keeps you waiting. */
	duration?: number;
	delay?: number;
	/** A transform the element already has (e.g. `translate(-50%, -50%)` to centre it). */
	base?: string;
}

const out = (o: { direction?: 'in' | 'out' | 'both' } | undefined) => o?.direction === 'out';
/** Leaving after a swipe already carried it off (swipeclose.ts leaves it moved). */
const swiped = (node: Element, o: { direction?: 'in' | 'out' | 'both' } | undefined) =>
	out(o) && !!(node as HTMLElement).style.transform;

/** Join style strings. Svelte stops reading a transition's styles at the first empty
 *  part, so a doubled `;` would silently drop everything after it. */
const styles = (...parts: (string | undefined)[]) =>
	parts
		.map((p) => (p ?? '').trim().replace(/;+$/, ''))
		.filter(Boolean)
		.join('; ');

/** Fade and lift into place (content, panels, toasts). */
export function rise(
	node: Element,
	{ y = 10, duration = 260, delay = 0, base = '' }: Common & { y?: number } = {},
	opts?: { direction?: 'in' | 'out' | 'both' }
): TransitionConfig {
	if (still() || swiped(node, opts)) return { duration: 0 };
	return {
		delay,
		duration: out(opts) ? Math.round(duration * 0.6) : duration,
		easing: easeOut,
		css: (t, u) => `opacity: ${t}; transform: ${base} translateY(${(u * y).toFixed(2)}px)`
	};
}

/** Grow out of where it was opened from (menus, popovers, dialogs): set `origin`. */
export function pop(
	node: Element,
	{
		scale = 0.94,
		y = 0,
		duration = 240,
		delay = 0,
		base = '',
		origin
	}: Common & { scale?: number; y?: number; origin?: string } = {},
	opts?: { direction?: 'in' | 'out' | 'both' }
): TransitionConfig {
	if (still() || swiped(node, opts)) return { duration: 0 };
	if (origin) (node as HTMLElement).style.transformOrigin = origin;
	const leaving = out(opts);
	return {
		delay,
		duration: leaving ? Math.round(duration * 0.6) : duration,
		easing: leaving ? easeOut : springOut,
		css: (t, u) =>
			`opacity: ${Math.min(1, t * 1.6)}; transform: ${base} translateY(${(u * y).toFixed(2)}px) scale(${(scale + (1 - scale) * t).toFixed(4)})`
	};
}

/**
 * A popup that's a bottom sheet on small screens and a dialog on wider ones: up from the
 * bottom edge as a sheet; as a dialog, a small grow (`wideFrom: 'center'`, with `base` its
 * centring transform) or in from the right edge (`'right'`, a drawer). `wide` is the
 * media query for the dialog layout. A sheet a swipe has already pulled away (swipeclose.ts
 * leaves it moved off) just goes: playing its way out again would jump it back first.
 */
export function sheet(
	node: Element,
	{
		wide = '(min-width: 641px)',
		wideFrom = 'center',
		base = 'translate(-50%, -50%)',
		duration = 360,
		delay = 0
	}: {
		wide?: string;
		wideFrom?: 'center' | 'right';
		base?: string;
		duration?: number;
		delay?: number;
	} = {},
	opts?: { direction?: 'in' | 'out' | 'both' }
): TransitionConfig {
	if (still() || swiped(node, opts)) return { duration: 0 };
	const leaving = out(opts);
	const isWide = matchMedia(wide).matches;
	if (isWide && wideFrom === 'center')
		return pop(node, { base, scale: 0.95, y: 8, duration: 260, delay }, opts);
	return {
		delay,
		duration: leaving ? 220 : duration,
		easing: easeOut,
		// A drawer starts beyond its margin too, so none of it shows at first.
		css: (_t, u) =>
			isWide
				? `transform: translateX(calc(${(u * 100).toFixed(3)}% + ${(u * 24).toFixed(1)}px))`
				: `transform: translateY(${(u * 100).toFixed(3)}%)`
	};
}

/** A floating panel: grows out of the button that opened it where `wide` matches (set
 *  `origin`), rises into place elsewhere. */
export function panel(
	node: Element,
	{
		wide = '(min-width: 1100px)',
		origin = 'top left',
		y = 28
	}: { wide?: string; origin?: string; y?: number } = {},
	opts?: { direction?: 'in' | 'out' | 'both' }
): TransitionConfig {
	if (still() || swiped(node, opts)) return { duration: 0 };
	return matchMedia(wide).matches
		? pop(node, { origin, scale: 0.94 }, opts)
		: rise(node, { y, duration: 320 }, opts);
}

/**
 * Up out of a bar below (the map's dock): it moves as one, and fades whichever part is
 * glass (itself if it blurs, else its children), so no blur is cut off mid-fade.
 */
export function lift(
	node: Element,
	{ y = 14, duration = 300 }: { y?: number; duration?: number } = {},
	opts?: { direction?: 'in' | 'out' | 'both' }
): TransitionConfig {
	if (still()) return { duration: 0 };
	const leaving = out(opts);
	const ms = leaving ? Math.round(duration * 0.5) : duration;
	const glassy = getComputedStyle(node).backdropFilter !== 'none';
	const fade = glassy ? [] : [...node.children];
	for (const el of fade)
		el.animate([{ opacity: leaving ? 1 : 0 }, { opacity: leaving ? 0 : 1 }], {
			duration: ms,
			easing: 'ease-out',
			fill: leaving ? 'forwards' : 'none'
		});
	return {
		duration: ms,
		easing: leaving ? easeOut : springOut,
		css: (t, u) =>
			`${glassy ? `opacity: ${Math.min(1, t * 1.5)};` : ''} transform: translateY(${(u * y).toFixed(2)}px) scale(${(0.97 + 0.03 * t).toFixed(4)}); transform-origin: 50% 100%`
	};
}

/** Opens downward, pushing what's under it along smoothly (a panel inside a card). */
export function reveal(
	node: Element,
	{ duration = 260 }: { duration?: number } = {},
	opts?: { direction?: 'in' | 'out' | 'both' }
): TransitionConfig {
	if (still()) return { duration: 0 };
	const s = slide(node, { duration: out(opts) ? 180 : duration, easing: easeOut });
	return { ...s, css: (t, u) => styles(s.css?.(t, u), `opacity: ${t}`) };
}

/** The dimmed page behind a popup. */
export function scrim(
	node: Element,
	{ duration = 260, delay = 0 }: { duration?: number; delay?: number } = {},
	opts?: { direction?: 'in' | 'out' | 'both' }
): TransitionConfig {
	if (still()) return { duration: 0 };
	return {
		delay,
		duration: out(opts) ? 200 : duration,
		css: (t) => `opacity: ${t}`
	};
}

/** How long a re-sorted row takes to glide to its new place. */
const flipMs = () => (still() ? 0 : 380);

/** animate:reorder — a list row gliding to its new place. Rows are clear (the panel shows
 *  through), so while one moves it takes a solid colour (`bg`: the panel's by default),
 *  rising rows on top: they pass over each other cleanly instead of their text running
 *  together. */
export function reorder(
	node: Element,
	rects: { from: DOMRect; to: DOMRect },
	{ bg = 'var(--panel-solid)' }: { bg?: string } = {}
): AnimationConfig {
	const f = flip(node, rects, { duration: flipMs, easing: easeOut });
	const up = rects.from.top > rects.to.top;
	// z-index needs a positioned box, and position can't be animated: set it for the trip.
	const el = node as HTMLElement;
	el.style.position = 'relative';
	return {
		...f,
		css: (t, u) => styles(f.css?.(t, u), `z-index: ${up ? 2 : 1}`, `background: ${bg}`),
		tick: (t) => {
			if (t === 1) el.style.position = '';
		}
	};
}

/** Scroll an element into view, smoothly unless things should stay still. */
export function scrollIntoViewMotion(el: Element, opts: ScrollIntoViewOptions = {}) {
	el.scrollIntoView({ ...opts, behavior: still() ? 'auto' : 'smooth' });
}
