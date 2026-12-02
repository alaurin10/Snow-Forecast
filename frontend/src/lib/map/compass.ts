// The compass at the foot of the map on phones and tablets (CompassDial.svelte).

const POINTS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'] as const;

/** The way the map faces, as one of eight points: MapLibre's bearing, degrees clockwise
 *  from north (it may be negative or past 360). */
export function heading(bearing: number): (typeof POINTS)[number] {
	const b = ((bearing % 360) + 360) % 360;
	return POINTS[Math.round(b / 45) % 8];
}

const NAMES: Record<(typeof POINTS)[number], string> = {
	N: 'north',
	NE: 'northeast',
	E: 'east',
	SE: 'southeast',
	S: 'south',
	SW: 'southwest',
	W: 'west',
	NW: 'northwest'
};

/** The same in words, for screen readers and on hover ("west"). */
export function headingName(bearing: number): string {
	return NAMES[heading(bearing)];
}
