<!-- A chart's range buttons and its timeline switch (one setting for every chart). Styled
     by chart.css, like the rest of the chart's frame. -->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { glide } from '../glide';
	import { prefs } from '../prefs.svelte';
	import { viewport } from '../viewport.svelte';

	interface Props {
		ranges: number[];
		/** Days shown: none of the buttons when it's a number between. */
		range: number;
		onrange: (days: number) => void;
		/** Whether the timeline shows. */
		timeline: boolean;
		/** No switch: the timeline is always there (full screen). */
		hideTimeline?: boolean;
		/** More buttons at the end of the row. */
		children?: Snippet;
	}
	let { ranges, range, onrange, timeline, hideTimeline = false, children }: Props = $props();
	const words = $derived(timeline ? 'Hide the timeline' : 'Show the timeline');
</script>

<div class="controls">
	<div class="seg" role="group" use:glide aria-label="Time range">
		{#each ranges as r (r)}
			<!-- Five ranges (to 15 days, milestone 4B) fit a phone only as "15d". -->
			<button
				aria-pressed={range === r}
				aria-label="{r} {r === 1 ? 'day' : 'days'}"
				onclick={() => onrange(r)}
			>
				{viewport.phone ? `${r}d` : `${r} ${r === 1 ? 'day' : 'days'}`}
			</button>
		{/each}
	</div>
	<button
		class="tltoggle"
		hidden={hideTimeline}
		aria-pressed={timeline}
		aria-label={words}
		title={words}
		onclick={() => prefs.setShowTimeline(!timeline)}
	>
		<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true">
			<path d="M3 18h18M6 18v-4M10 18V9M14 18v-6M18 18V7" />
		</svg>
		<span>Timeline</span>
	</button>
	{@render children?.()}
</div>
