<!-- The day row under a chart's plot. It sits in the same row layout as the plot (the same
     scale columns either side), so every date lines up with the bars above it. Each day's
     column can be tapped. Styled by chart.css, like the rest of the chart's frame. -->
<script lang="ts">
	import { dayColumns, dayLabels, dayName } from './frame';

	interface Props {
		/** The hourly times, the window's first hour among them and its length (hours). */
		t: string[];
		i0: number;
		span: number;
		/** The plot's width (px), for which names fit. */
		plotW: number;
		/** The midnights in view (0–1), as the plot draws them. */
		edges: number[];
		/** The date to call "Today". */
		today: string | null;
		/** The day of the time being read. */
		current: string | null;
		/** The one day the chart shows, if it shows one. */
		shown?: string | null;
		/** A day tapped; without it the row is only its names. */
		ontap?: (date: string) => void;
	}
	let { t, i0, span, plotW, edges, today, current, shown = null, ontap }: Props = $props();

	// Canvas measures in a fallback face until the web fonts load: measure again then.
	let fontsIn = $state(false);
	$effect(() => {
		if (fontsIn || typeof document === 'undefined' || !document.fonts) return;
		let live = true;
		document.fonts.ready.then(() => live && (fontsIn = true));
		return () => (live = false);
	});
	// Placed once per range and width; which day is current is marked apart (below), so a
	// hover doesn't measure every label again.
	const labels = $derived.by(() => {
		void fontsIn;
		return dayLabels(t, i0, span, plotW, today);
	});
	const cols = $derived(ontap ? dayColumns(t, i0, span) : []);
</script>

<div class="xaxis">
	<div class="yaxis left xspace"></div>
	<div class="xticks" role={ontap ? 'group' : undefined} aria-label={ontap ? 'Days' : undefined}>
		{#each cols as d (d.d)}<button
				class="daybtn"
				aria-label={dayName(d.d)}
				aria-pressed={d.d === shown}
				style:left="{(d.a * 100).toFixed(2)}%"
				style:width="{((d.b - d.a) * 100).toFixed(2)}%"
				onclick={() => ontap?.(d.d)}
			></button>{/each}
		{#each edges as f (f)}<i class="xtick" style:left="{(f * 100).toFixed(2)}%"></i>{/each}
		{#each labels as x (x.key)}
			<span style:left="{x.x.toFixed(1)}px" class:cur={x.day && x.key === current}>
				{#if x.a}<b>{x.a}</b>{/if}{x.b}
			</span>
		{/each}
	</div>
	<div class="yaxis right xspace"></div>
</div>
