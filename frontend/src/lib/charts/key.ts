// What a chart's legend is made of (ChartKey.svelte, MarkRow.svelte): each entry a mark
// drawn as the plot draws it (Swatch.svelte), in its colour, and a word or two.

/** How a mark is drawn: `ref` a thin dashed guide, `band` a soft range, `fade` a colour
 *  growing fainter, `dense` thin to thick, `zones` the snow ratio's, wet to dry. */
export type MarkKind =
	| 'bar'
	| 'line'
	| 'dash'
	| 'dots'
	| 'ref'
	| 'tick'
	| 'dot'
	| 'band'
	| 'night'
	| 'fade'
	| 'dense'
	| 'zones';

export interface KeyMark {
	kind: MarkKind;
	/** A CSS colour; the text's own quieter one without. */
	color?: string;
	label: string;
	title?: string;
}

/** What a scale measures, named over it: its unit in a quieter tone. */
export interface KeyName {
	kind: MarkKind;
	color?: string;
	name: string;
	unit?: string;
}

export const NIGHT: KeyMark = { kind: 'night', label: 'Night' };
/** The veil over the far days, as it leaves the metric's own colour. */
export const lessCertain = (color?: string): KeyMark => ({
	kind: 'fade',
	color,
	label: 'Less certain'
});

/** The bars that aren't plain snow. */
export const barKinds = (heavy?: string): KeyMark[] => [
	{ kind: 'bar', color: 'var(--snow-heavy)', label: 'Heavy', title: heavy },
	{ kind: 'bar', color: 'var(--mix)', label: 'Mixed' },
	{ kind: 'bar', color: 'var(--rain)', label: 'Rain' }
];
