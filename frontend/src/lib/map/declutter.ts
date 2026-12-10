// The location pins zoomed out on the globe, where they pile on each other: the snowiest
// of each pile stays, counting the ones it covers; the rest hide until the map is flat.

/** A pin on screen (px) and how much it matters (the snowiest first). */
export interface PinAt {
	x: number;
	y: number;
	rank: number;
}

/**
 * How many pins each one stands for: 1 on its own, more for the one shown over a pile, 0
 * for a pin hidden under another. Pins go in from the highest rank (then the first given);
 * one within `gap` px of a shown pin joins the nearest.
 */
export function declutter(pins: PinAt[], gap: number): number[] {
	const order = pins.map((_, i) => i).sort((a, b) => pins[b].rank - pins[a].rank || a - b);
	const counts = pins.map(() => 0);
	const shown: number[] = [];
	const g2 = gap * gap;
	for (const i of order) {
		let near = -1;
		let best = g2;
		for (const j of shown) {
			const d = (pins[i].x - pins[j].x) ** 2 + (pins[i].y - pins[j].y) ** 2;
			if (d < best) {
				best = d;
				near = j;
			}
		}
		if (near < 0) {
			shown.push(i);
			counts[i] = 1;
		} else counts[near]++;
	}
	return counts;
}
