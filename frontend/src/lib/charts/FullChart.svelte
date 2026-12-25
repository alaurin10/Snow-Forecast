<!-- A chart over the whole window: a bar with its name, the chart (or every measure, one
     lane each) with nothing to scroll, and the range and the view at the foot, under the
     thumb. FullView (fullview.svelte.ts) opens and closes it. -->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { glide } from '../glide';
	import { modal } from '../modal';
	import { pop } from '../motion';
	import { portal } from '../portal';
	import type { FullView } from './fullview.svelte';

	interface Props {
		title: string;
		sub: string;
		/** Read aloud: "Forecast chart, full screen". */
		label: string;
		full: FullView;
		ranges: number[];
		range: number;
		onrange: (days: number) => void;
		/** The chart, or its lanes, for the view and the way the phone is held. */
		children: Snippet<['chart' | 'all', boolean]>;
	}
	let { title, sub, label, full, ranges, range, onrange, children }: Props = $props();

	/** A phone on its side: the lanes three across, two down. */
	let sideways = $state(false);
	$effect(() => {
		if (typeof matchMedia === 'undefined') return;
		const mq = matchMedia('(orientation: landscape)');
		sideways = mq.matches;
		const on = (e: MediaQueryListEvent) => (sideways = e.matches);
		mq.addEventListener('change', on);
		return () => mq.removeEventListener('change', on);
	});
</script>

<div class="fsx" use:portal use:modal={{ onclose: full.exit }} transition:pop={{ scale: 0.97 }}>
	<header class="fsbar">
		<button class="fsclose" onclick={full.exit} aria-label="Close the full screen chart">✕</button>
		<div class="fstitle">
			<strong>{title}</strong>
			{#if sub}<span>{sub}</span>{/if}
		</div>
	</header>
	<div
		class="fsbody"
		class:all={full.view === 'all'}
		class:sideways
		role="dialog"
		aria-label={label}
	>
		{@render children(full.view, sideways)}
	</div>
	<!-- Under the thumb: the range and the view. -->
	<footer class="fsfoot">
		<div class="seg fsrange" role="group" use:glide aria-label="Time range">
			{#each ranges as r (r)}
				<button aria-pressed={range === r} onclick={() => onrange(r)}>{r}d</button>
			{/each}
		</div>
		<div class="seg" role="group" use:glide aria-label="View">
			<button aria-pressed={full.view === 'chart'} onclick={() => (full.view = 'chart')}>
				Chart
			</button>
			<button
				aria-pressed={full.view === 'all'}
				onclick={() => (full.view = 'all')}
				title="Every measure, stacked on one time axis"
			>
				All
			</button>
		</div>
	</footer>
</div>

<style>
	/* ---- Full screen: the whole window, nothing to scroll -------------------------------
	   A bar (close, place), then the chart, whose plot takes the height left up to a
	   point; the metric cards are one row of chips, the timeline is always there; the
	   range and the view at the foot, under the thumb. */
	.fsx {
		position: fixed;
		inset: 0;
		z-index: 3000;
		display: flex;
		flex-direction: column;
		height: 100dvh;
		/* Clear of the notch and the rounded corners, whether or not the phone reports them.
		   On a tall screen the controls at the foot sit higher, nearer the thumb. */
		padding: calc(env(safe-area-inset-top) + 14px) calc(env(safe-area-inset-right) + 6px)
			calc(env(safe-area-inset-bottom) + clamp(20px, 100dvh - 700px, 32px))
			calc(env(safe-area-inset-left) + 6px);
		background: var(--surface);
		color: var(--text);
	}
	.fsbar {
		flex: none;
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 6px 10px 12px;
		border-bottom: 1px solid var(--border);
	}
	/* The range and the view, big enough to hit with a thumb. */
	.fsfoot {
		flex: none;
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 12px 10px 0;
		border-top: 1px solid var(--border);
	}
	.fsfoot .fsrange {
		flex: 1;
	}
	.fsfoot .seg button {
		height: 44px;
		padding: 0 14px;
		font-size: var(--fs-sm);
	}
	.fsfoot .fsrange button {
		flex: 1;
	}
	.fsclose {
		flex: none;
		width: 36px;
		height: 36px;
		border: 0;
		border-radius: 999px;
		background: var(--surface-2);
		color: var(--text);
		font-size: var(--fs-md);
		cursor: pointer;
	}
	.fstitle {
		flex: 1;
		min-width: 0;
		display: grid;
		line-height: 1.2;
	}
	.fstitle strong {
		font-family: var(--font-num);
		font-size: var(--fs-md);
	}
	.fstitle span {
		font-size: var(--fs-2xs);
		color: var(--text-2);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* A phone on its side: little height, so the range and view go up beside the title. */
	@media (orientation: landscape) and (max-height: 500px) {
		.fsx {
			display: grid;
			grid-template-columns: minmax(0, 1fr) auto;
			grid-template-rows: auto minmax(0, 1fr);
			padding-top: calc(env(safe-area-inset-top) + 8px);
			padding-bottom: calc(env(safe-area-inset-bottom) + 10px);
		}
		.fsbar {
			grid-row: 1;
			grid-column: 1;
		}
		.fsfoot {
			grid-row: 1;
			grid-column: 2;
			padding: 6px 10px 12px;
			border-top: 0;
			border-bottom: 1px solid var(--border);
		}
		.fsfoot .seg button {
			height: 34px;
			font-size: var(--fs-xs);
		}
		.fsbody {
			grid-row: 2;
			grid-column: 1 / -1;
		}
	}
	.fsbody {
		flex: 1;
		min-height: 0;
		display: flex;
		flex-direction: column;
		gap: 6px;
		padding: 8px 12px 10px;
		overflow: hidden;
	}
	/* "All": every lane stacked on one time axis, each with its value at the time read;
	   sideways, two by two. The timeline once, across the foot. */
	.fsbody.all {
		gap: 4px;
	}
	.fsbody.all.sideways {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		grid-template-rows: minmax(0, 1fr) minmax(0, 1fr) auto;
		column-gap: 14px;
	}
	.fsbody.all.sideways > :global(.fchart.tlonly) {
		grid-column: 1 / -1;
	}
</style>
