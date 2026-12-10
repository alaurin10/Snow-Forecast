<!--
  The weather layer's full key: every colour with its value or meaning, at the map's top
  right. Folded, just its title (the button that opens it). Compact on phones.
-->
<script lang="ts">
	import type { WeatherLegend } from './legend';
	import { PATTERN_CELLS } from './longrange';

	interface Props {
		legend: WeatherLegend;
		open: boolean;
		ontoggle: () => void;
		/** Phones: narrower, with smaller cells. */
		compact?: boolean;
		id?: string;
	}

	let { legend, open, ontoggle, compact = false, id }: Props = $props();

	/** A scale's cells, as tall as fit the card's height (temperature has 31). */
	const cellH = (n: number) =>
		compact
			? Math.max(4, Math.min(12, Math.floor(130 / n)))
			: Math.max(6, Math.min(18, Math.floor(200 / n)));
	const AXIS_T = ['Colder', 'Usual', 'Milder'];
	const AXIS_P = ['Wetter', 'Usual', 'Drier'];
	const cell = (t: number, p: number) => PATTERN_CELLS.find((c) => c.t === t && c.p === p)!;
</script>

<div
	class="lcard glass"
	class:folded={!open}
	class:compact
	{id}
	role="region"
	aria-label="Legend, {legend.title}"
>
	<button class="head" aria-expanded={open} onclick={ontoggle} title={open ? 'Fold' : 'Key'}>
		<strong>{legend.title}</strong>
		{#if legend.unit}<span class="unit">{legend.unit}</span>{/if}
		<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"
			><path d={open ? 'M7 14l5-5 5 5' : 'M7 10l5 5 5-5'} /></svg
		>
	</button>
	{#if open}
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
			{/if}
			{#if legend.scales}
				<div class="scales">
					{#each legend.scales as s, si (si)}
						<div class="scale">
							{#if s.name || s.unit}
								<span class="sname">{s.name ?? ''}<small>{s.unit ?? ''}</small></span>
							{/if}
							<span class="cells" role="list">
								{#each s.steps.slice().reverse() as st, i (i)}
									<span
										class="cell"
										role="listitem"
										style:height="{cellH(s.steps.length)}px"
										style:background={st.color}
										aria-label={st.label ? `${st.label}+` : undefined}
										>{#if st.label}<span class="tick num">{st.label}</span>{/if}</span
									>
								{/each}
							</span>
						</div>
					{/each}
				</div>
			{/if}
			{#if legend.rows && !legend.pattern}
				<div class="rows" role="list">
					{#each legend.rows as r (r.label)}
						{#if r.group}<span class="group" role="listitem">{r.group}</span>{/if}
						<span class="row" role="listitem"
							><i
								class:clear={!r.color && !r.hatch}
								class:hatch={r.hatch}
								style:background={r.color ?? undefined}
							></i><span class="num">{r.label}</span>{#if r.note}<span class="note">{r.note}</span
								>{/if}</span
						>
					{/each}
				</div>
			{/if}
		</div>
	{/if}
</div>

<style>
	.lcard {
		pointer-events: auto;
		width: 184px;
		box-sizing: border-box;
		border-radius: 14px;
		padding: 4px 10px 10px;
		color: var(--text);
		font-size: var(--fs-2xs);
	}
	.lcard.folded {
		padding-bottom: 4px;
	}
	/* Phones: narrower and solid (glass lets the pins under it show through). */
	.lcard.compact {
		width: 184px;
		padding: 2px 8px 8px;
		background: var(--surface);
	}
	.lcard.compact.folded {
		padding-bottom: 2px;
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
	.unit {
		color: var(--text-2);
		font-weight: 600;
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

	/* Columns of colour, highest at the top, each value at its cell's lower edge. */
	.scales {
		display: flex;
		gap: 4px;
	}
	.scale {
		flex: 1;
		display: grid;
		align-content: start;
		gap: 4px;
		min-width: 0;
	}
	.sname {
		display: grid;
		font-weight: 600;
		line-height: 1.15;
	}
	.sname small {
		font-weight: 400;
		color: var(--text-2);
		font-size: var(--fs-3xs);
		min-height: 1.15em;
	}
	.cells {
		display: flex;
		flex-direction: column;
		padding-bottom: 6px;
	}
	.cell {
		position: relative;
		width: 16px;
		flex-shrink: 0;
		box-shadow:
			inset 1px 0 0 rgb(0 0 0 / 0.1),
			inset -1px 0 0 rgb(0 0 0 / 0.1);
	}
	.cell:first-child {
		border-radius: 4px 4px 0 0;
		box-shadow:
			inset 0 1px 0 rgb(0 0 0 / 0.1),
			inset 1px 0 0 rgb(0 0 0 / 0.1),
			inset -1px 0 0 rgb(0 0 0 / 0.1);
	}
	.cell:last-child {
		border-radius: 0 0 4px 4px;
		box-shadow:
			inset 0 -1px 0 rgb(0 0 0 / 0.1),
			inset 1px 0 0 rgb(0 0 0 / 0.1),
			inset -1px 0 0 rgb(0 0 0 / 0.1);
	}
	.tick {
		position: absolute;
		left: 22px;
		bottom: 0;
		translate: 0 50%;
		line-height: 1;
		white-space: nowrap;
	}
	.tick::before {
		content: '';
		position: absolute;
		left: -6px;
		top: 50%;
		width: 4px;
		border-top: 1px solid var(--text-3);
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
	i.hatch {
		background: repeating-linear-gradient(
			-45deg,
			rgb(120 170 230 / 0.85) 0 2px,
			rgb(120 170 230 / 0.4) 2px 4px
		);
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
