// How sharp the map draws: a budget of device pixels, so a big high-density desktop
// screen isn't asked for several times the pixels a phone draws.
//
// Every pixel of the map's canvas is drawn again for every frame of a pan, a zoom or a
// played loop, and the weather layers draw over all of it. A phone draws about 1.5
// million (390 × 844 at 2×); a desktop window on a 4K screen at 150% asks for over 8
// million, more than five times as many, from graphics that are often slower than a
// phone's. So past the budget the map draws a little less sharp, down to one device pixel
// per CSS pixel and never below it (text and lines stay as crisp as on an ordinary screen).

/** Device pixels the map's canvas is held to: a laptop's high-density screen (1512 × 982
 *  at 2×) fits; a 2560 × 1440 window at 150% draws at about 1.28×. */
export const MAP_PIXELS = 6_000_000;
/** The moving wind lines' canvas: thin lines on a clear canvas need fewer. */
export const FLOW_PIXELS = 2_500_000;

/**
 * The pixel ratio to draw a `width` by `height` (CSS px) view at: the screen's own (`dpr`),
 * at most 2, and within `budget` device pixels, but never below 1 (or the screen's own,
 * if that's less).
 */
export function budgetRatio(width: number, height: number, dpr: number, budget: number): number {
	const own = Math.min(2, dpr > 0 ? dpr : 1);
	const area = width * height;
	if (!(area > 0)) return own;
	const fit = Math.sqrt(budget / area);
	return Math.max(Math.min(1, own), Math.min(own, fit));
}
