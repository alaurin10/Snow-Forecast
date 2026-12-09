<!-- How well you'll see at each of a location's heights, as a small mountain cut into its
     bands: the summit is the tip, the base the foot, each slice in its visibility colour
     (clear, overcast, flat light, whiteout). The words go in its label (and title), so
     colour is never the only cue. -->
<script lang="ts">
	import { mountainSlices, sightWords, VIS_COLOR, type Vis } from '../visibility';

	interface Props {
		/** Each band's word, base first; null where there's none. */
		vs: readonly (Vis | null)[];
		/** The bands' names, base first. */
		names: readonly string[];
		/** Width in px (the height follows). */
		size?: number;
		/** Said before the words, e.g. "Lift hours". */
		lead?: string;
	}

	let { vs, names, size = 18, lead = '' }: Props = $props();
	const W = 18;
	const Hh = 15;
	// Drawn tip first, so the summit's slice is on top.
	const slices = $derived(
		mountainSlices(vs.length)
			.map((pts, i) => ({ i, pts, v: vs[i] }))
			.reverse()
	);
	const words = $derived(sightWords(names, vs));
	const label = $derived(words ? (lead ? `${lead}: ${words}` : words) : 'No visibility estimate');
</script>

<svg
	class="msight"
	viewBox="0 0 {W} {Hh}"
	width={size}
	height={(size * Hh) / W}
	role="img"
	aria-label={label}
>
	<title>{label}</title>
	{#each slices as s (s.i)}
		<polygon points={s.pts} class:none={!s.v} style:fill={s.v ? VIS_COLOR[s.v] : undefined} />
	{/each}
</svg>

<style>
	.msight {
		display: block;
		flex: none;
		overflow: visible;
	}
	polygon.none {
		fill: none;
		stroke: var(--text-3);
		stroke-width: 0.8;
		stroke-dasharray: 1.5 1.5;
	}
</style>
