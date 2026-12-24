// Motion for the app's moving parts: popups, panels, menus, toasts, lists and numbers.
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

/** What a `transition:` returns: Svelte asks which way it's going by calling it. The
 *  transition itself is only ever told 'both', so anything different on the way out has to
 *  be worked out in here. */
type EachWay = (opts?: { direction?: 'in' | 'out' }) => TransitionConfig;
const eachWay =
	(way: (leaving: boolean) => TransitionConfig): EachWay =>
	(opts) =>
		still() ? { duration: 0 } : way(opts?.direction === 'out');

/** Join style strings. Svelte stops reading a transition's styles at the first empty
 *  part, so a doubled `;` would silently drop everything after it. */
const styles = (...parts: (string | undefined)[]) =>
	parts
		.map((p) => (p ?? '').trim().replace(/;+$/, ''))
		.filter(Boolean)
		.join('; ');

/** Fade and lift into place (content, panels, toasts). */
export function rise(
	_node: Element,
	{ y = 10, duration = 260, delay = 0, base = '' }: Common & { y?: number } = {}
): EachWay {
	return eachWay((leaving) => ({
		delay,
		duration: leaving ? Math.round(duration * 0.6) : duration,
		easing: easeOut,
		css: (t, u) => `opacity: ${t}; transform: ${base} translateY(${(u * y).toFixed(2)}px)`
	}));
}

/** Grow out of where it was opened from (menus, popovers): set `origin`. */
export function pop(
	node: Element,
	{
		scale = 0.94,
		y = 0,
		duration = 240,
		delay = 0,
		base = '',
		origin
	}: Common & { scale?: number; y?: number; origin?: string } = {}
): EachWay {
	if (origin) (node as HTMLElement).style.transformOrigin = origin;
	return eachWay((leaving) => ({
		delay,
		duration: leaving ? Math.round(duration * 0.6) : duration,
		easing: leaving ? easeOut : springOut,
		css: (t, u) =>
			`opacity: ${Math.min(1, t * 1.6)}; transform: ${base} translateY(${(u * y).toFixed(2)}px) scale(${(scale + (1 - scale) * t).toFixed(4)})`
	}));
}

/** The app's popup windows and the map's panels, coming up into place with a fade: `in:popup`,
 *  with `out:dropaway`. */
export function popup(
	node: Element,
	{ y = 36, duration = 320 }: { y?: number; duration?: number } = {}
): TransitionConfig {
	// Opened again while a swipe was still carrying it off.
	const s = (node as HTMLElement).style;
	s.transform = s.transition = '';
	if (still()) return { duration: 0 };
	return {
		duration,
		easing: easeOut,
		css: (t, u) =>
			`opacity: ${Math.min(1, t * 1.4)}; transform: translateY(${(u * y).toFixed(2)}px) scale(${(0.97 + 0.03 * t).toFixed(4)})`
	};
}

/** And dropped off the foot of the screen, from wherever it is: at rest, still on its way
 *  up, or where a swipe let go of it (swipeclose.ts). */
export function dropaway(node: Element): TransitionConfig {
	if (still()) return { duration: 0 };
	const now = getComputedStyle(node).transform;
	const at = now && now !== 'none' ? new DOMMatrixReadOnly(now) : null;
	const from = at?.m42 ?? 0;
	const scale = at?.a ?? 1;
	const fall = window.innerHeight - node.getBoundingClientRect().top + 24;
	const thrown = !!(node as HTMLElement).style.transform;
	return {
		duration: thrown ? Math.min(240, Math.max(120, fall / 2.5)) : 240,
		// From rest it gathers speed; let go by a finger, it's already moving.
		easing: thrown ? (p) => p * (0.7 + 0.3 * p) : (p) => p * p,
		css: (_t, u) => `transform: translateY(${(from + u * fall).toFixed(1)}px) scale(${scale})`
	};
}

/** The fades running on a lifted box's parts, to pick up from if it turns round. */
const fades = new WeakMap<Element, Animation>();

/**
 * Up out of a bar below (the map's dock): it moves as one, and fades whichever part is
 * glass (itself if it blurs, else its children), so no blur is cut off mid-fade.
 */
export function lift(
	node: Element,
	{ y = 14, duration = 300 }: { y?: number; duration?: number } = {}
): EachWay {
	return eachWay((leaving) => {
		const ms = leaving ? Math.round(duration * 0.5) : duration;
		const glassy = getComputedStyle(node).backdropFilter !== 'none';
		for (const el of glassy ? [] : node.children) {
			const before = fades.get(el);
			const from = before || leaving ? getComputedStyle(el).opacity : 0;
			before?.cancel();
			fades.set(
				el,
				el.animate([{ opacity: from }, { opacity: leaving ? 0 : 1 }], {
					duration: ms,
					easing: 'ease-out',
					fill: leaving ? 'forwards' : 'none'
				})
			);
		}
		return {
			duration: ms,
			easing: leaving ? easeOut : springOut,
			css: (t, u) =>
				`${glassy ? `opacity: ${Math.min(1, t * 1.5)};` : ''} transform: translateY(${(u * y).toFixed(2)}px) scale(${(0.97 + 0.03 * t).toFixed(4)}); transform-origin: 50% 100%`
		};
	});
}

/** Opens downward, pushing what's under it along smoothly (a panel inside a card). */
export function reveal(node: Element, { duration = 260 }: { duration?: number } = {}): EachWay {
	// Measured here, once, at its full height: not again if it turns round halfway.
	const s = slide(node, { easing: easeOut });
	return eachWay((leaving) => ({
		...s,
		duration: leaving ? 180 : duration,
		css: (t, u) => styles(s.css?.(t, u), `opacity: ${t}`)
	}));
}

/** The dimmed page behind a popup. */
export function scrim(
	_node: Element,
	{ duration = 260, delay = 0 }: { duration?: number; delay?: number } = {}
): EachWay {
	return eachWay((leaving) => ({
		delay,
		duration: leaving ? 200 : duration,
		css: (t) => `opacity: ${t}`
	}));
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
