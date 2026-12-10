<!--
  The long range's full key, popped up from the panel's own key: every colour in words,
  the storm pattern as its grid. Compact on phones. Its head closes it.
-->
<script lang="ts">
	import type { WeatherLegend } from './legend';
	import { PATTERN_CELLS } from './longrange';

	interface Props {
		legend: WeatherLegend;
		onclose: () => void;
		/** Phones: narrower, with smaller cells. */
		compact?: boolean;
	}

	let { legend, onclose, compact = false }: Props = $props();

	const AXIS_T = ['Colder', 'Usual', 'Milder'];
	const AXIS_P = ['Wetter', 'Usual', 'Drier'];
	const cell = (t: number, p: number) => PATTERN_CELLS.find((c) => c.t === t && c.p === p)!;
</script>

<div class="lcard glass" class:compact role="region" aria-label="Legend, {legend.title}">
	<button class="head" onclick={onclose} title="Close" aria-label="Close the key">
		<strong>{legend.title}</strong>
		<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"
			><path d="M7 10l5 5 5-5" /></svg
		>
	</button>
	<div class="body">
		{#if legend.pattern}
			<div class="pattern" role="list" aria-label="Storm pattern">
				<span></span>
				{#each AXIS_T as a (a)}<span class="ax top">{a}</span>{/each}
				{#each [2, 1, 0] as p (p)}
					<span class="ax side">{AXIS_P[2 - p]}</span>
					{#each [0, 1, 2] as t (t)}
						{@const c = cell(t, p)}
						<i
							role="listitem"
							class:clear={!c.color}
							style:background={c.color ?? 'transparent'}
							title={c.label}
							aria-label={c.label}
						></i>
					{/each}
				{/each}
			</div>
		{:else}
			<div class="rows" role="list">
				{#each legend.rows as r (r.label)}
					{#if r.group}<span class="group" role="listitem">{r.group}</span>{/if}
					<span class="row" role="listitem"
						><i class:clear={!r.color} style:background={r.color ?? undefined}></i><span class="num"
							>{r.label}</span
						>{#if r.note}<span class="note">{r.note}</span>{/if}</span
					>
				{/each}
			</div>
		{/if}
	</div>
</div>

<style>
	/* Solid: glass lets the pins under it show through. */
	.lcard {
		pointer-events: auto;
		width: 212px;
		background: var(--surface);
		box-sizing: border-box;
		border-radius: 14px;
		padding: 4px 10px 10px;
		color: var(--text);
		font-size: var(--fs-2xs);
	}
	/* Phones: narrower. */
	.lcard.compact {
		width: 184px;
		padding: 2px 8px 8px;
	}
	.compact .head {
		min-height: 28px;
	}
	.compact .body {
		gap: 8px;
		padding-top: 2px;
	}
	.compact .pattern {
		grid-template-columns: 34px repeat(3, 1fr);
	}
	.compact .pattern i {
		height: 20px;
	}
	.compact .rows {
		gap: 2px;
	}
	.head {
		display: flex;
		align-items: center;
		gap: 6px;
		width: 100%;
		min-height: 30px;
		padding: 0;
		border: 0;
		background: none;
		color: inherit;
		font: inherit;
		cursor: pointer;
		text-align: left;
	}
	.head strong {
		font-size: var(--fs-xs);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.head svg {
		margin-left: auto;
		flex-shrink: 0;
		fill: none;
		stroke: var(--text-2);
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.body {
		display: grid;
		gap: 10px;
		padding-top: 4px;
	}
	.num {
		font-variant-numeric: tabular-nums;
	}

	/* Rows: a swatch and its words. */
	.rows {
		display: grid;
		gap: 3px;
	}
	.row {
		display: flex;
		align-items: center;
		gap: 7px;
		min-width: 0;
	}
	.row .note {
		color: var(--text-2);
		margin-left: auto;
		white-space: nowrap;
	}
	.group {
		margin-top: 4px;
		font-weight: 600;
		color: var(--text-2);
	}
	.group:first-child {
		margin-top: 0;
	}
	i {
		width: 16px;
		height: 12px;
		border-radius: 3px;
		flex-shrink: 0;
		box-shadow: inset 0 0 0 1px rgb(0 0 0 / 0.12);
	}
	i.clear {
		box-shadow: inset 0 0 0 1px var(--border);
		background-image: repeating-linear-gradient(
			45deg,
			transparent 0 2px,
			rgb(127 127 127 / 0.35) 2px 3px
		) !important;
	}
	/* The storm pattern: temperature across, precipitation down. */
	.pattern {
		display: grid;
		grid-template-columns: 38px repeat(3, 1fr);
		grid-auto-rows: auto;
		gap: 3px;
		align-items: center;
	}
	.pattern i {
		width: auto;
		height: 26px;
		border-radius: 5px;
	}
	.ax {
		color: var(--text-2);
		font-weight: 600;
		font-size: var(--fs-3xs);
	}
	.ax.top {
		text-align: center;
	}
</style>
