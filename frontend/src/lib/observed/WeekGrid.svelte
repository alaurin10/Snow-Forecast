<!--
  The last seven days on the mountain (grid.ts): every elevation on the same dates, ending
  today. A solid cell was measured by a station at that elevation; a dashed one is the
  estimate standing in where there's no station, or for a day it hasn't published yet.
  Each row ends in its week in a few words and, under it, when it last snowed or rained.
-->
<script lang="ts">
	import type { BandOut, MountainStation } from '../types.gen';
	import { safeHref } from '../links';
	import { roughSnow } from '../confidence';
	import { weekday } from '../time';
	import { elevation, type UnitSystem } from '../units';
	import { weekGrid } from './grid';

	interface Props {
		bands: BandOut[];
		stations: MountainStation[];
		/** The location's date today (YYYY-MM-DD). */
		today: string;
		units: UnitSystem;
		/** A point tapped on the map: it never has stations of its own. */
		spot?: boolean;
	}

	let { bands, stations, today, units, spot = false }: Props = $props();
	const grid = $derived(weekGrid(bands, stations, today, units));
	const snowUnit = $derived(units === 'imperial' ? 'inches' : 'cm');
	const nets = $derived([...new Set(stations.map((s) => s.network))].join(' and '));
	const note = $derived(
		[
			grid.measured
				? `Measured by ${nets}${grid.late ? '; a station that reports late shows the estimate until it does' : ''}.`
				: spot
					? 'A point on the map has no station of its own: every day is the weather models’ estimate.'
					: 'No station reports from this mountain: every day is the weather models’ estimate.',
			`New snow in ${snowUnit}, rain with its unit; a dash is a day with neither a record nor an estimate.`
		].join(' ')
	);
</script>

<section class="card" aria-labelledby="week-h">
	<div class="head">
		<h2 id="week-h">Last 7 days on the mountain</h2>
		<span class="legend" aria-hidden="true">
			{#if grid.measured}<span><i class="sw m"></i>Measured</span>{/if}
			<span><i class="sw e"></i>Estimate</span>
		</span>
	</div>
	<ol class="dates" aria-hidden="true">
		{#each grid.dates as d (d.date)}
			<li class:today={d.today}><b>{d.day}</b>{d.num}</li>
		{/each}
	</ol>
	<ul class="rows">
		{#each grid.rows as row (row.key)}
			<li>
				<div class="label">
					<span class="where">
						<strong>{row.label}</strong>
						<span class="muted">{elevation(row.elev_m, units)} · {row.how}</span>
					</span>
					<span class="sum">
						{row.summary}{#if row.depth}{` · ${
								row.depth.cm < 1
									? 'no snow'
									: `${roughSnow(row.depth.cm, units)} ${units === 'imperial' ? 'in' : 'cm'}`
							} on the ground (${weekday(row.depth.date)})`}{/if}
					</span>
				</div>
				<ol class="cells" aria-label="Day by day at {row.label}">
					{#each row.cells as c, i (c.date)}
						<li class="{c.source} {c.kind ?? ''}" class:today={grid.dates[i].today} title={c.label}>
							<span class="sr-only">{c.label}</span>
							<span class="amt" aria-hidden="true">{c.amount}</span>
							{#if c.source === 'estimate'}<span class="est" aria-hidden="true">est</span>{/if}
						</li>
					{/each}
				</ol>
				{#if row.now}<p class="now">{row.now}</p>{/if}
				{#if row.station && safeHref(row.station.url)}
					<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
					<a class="src" href={safeHref(row.station.url)} target="_blank" rel="noopener noreferrer"
						>{row.station.name}’s records</a
					>
				{/if}
			</li>
		{/each}
	</ul>
	<p class="muted small note">{note}</p>
</section>

<style>
	.head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		flex-wrap: wrap;
		gap: 4px 12px;
		margin-bottom: 10px;
	}
	.head h2 {
		margin: 0;
	}
	.legend {
		display: flex;
		gap: 10px;
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.legend span {
		display: inline-flex;
		align-items: center;
		gap: 5px;
	}
	.sw {
		display: inline-block;
		width: 14px;
		height: 12px;
		border-radius: 3px;
	}
	.sw.m {
		background: var(--surface-2);
		border-bottom: 3px solid var(--snow);
	}
	.sw.e {
		border: 1.5px dashed var(--text-3);
	}
	ul,
	ol {
		margin: 0;
		padding: 0;
		list-style: none;
	}
	.dates,
	.cells {
		display: grid;
		grid-template-columns: repeat(7, minmax(0, 1fr));
		gap: 4px;
	}
	.dates li {
		display: grid;
		justify-items: center;
		padding: 4px 0 6px;
		border-radius: var(--radius-sm) var(--radius-sm) 0 0;
		font-size: var(--fs-xs);
		color: var(--text-3);
	}
	.dates b {
		color: var(--text-2);
	}
	.dates .today {
		background: var(--surface-2);
		color: var(--text);
	}
	.dates .today b {
		color: var(--text);
	}
	.rows > li {
		display: grid;
		gap: 7px;
		padding: 12px 0;
		border-top: 1px solid var(--grid);
	}
	.label {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		justify-content: space-between;
		gap: 2px 10px;
	}
	.where {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		gap: 0 6px;
	}
	.where .muted {
		font-size: var(--fs-xs);
	}
	.sum {
		font-size: var(--fs-sm);
		font-weight: 600;
		color: var(--text-2);
	}
	.cells li {
		display: grid;
		justify-items: center;
		align-content: center;
		min-height: 38px;
		padding: 5px 1px;
		border-radius: var(--radius-sm);
		background: var(--surface-2);
		border-bottom: 3px solid transparent;
	}
	.cells .snow {
		border-bottom-color: var(--snow);
	}
	.cells .rain,
	.cells .mix,
	.cells .unsure {
		border-bottom-color: var(--rain);
	}
	.cells .estimate {
		background: transparent;
		border: 1.5px dashed var(--text-3);
		color: var(--text-2);
	}
	.cells .estimate.snow {
		border-bottom: 3px solid var(--snow);
	}
	.cells .estimate.rain,
	.cells .estimate.mix {
		border-bottom: 3px solid var(--rain);
	}
	.cells .missing .amt,
	.cells .dry .amt {
		color: var(--text-3);
	}
	.cells .today {
		outline: 2px solid var(--surface-2);
		outline-offset: 1px;
	}
	.amt {
		font-size: var(--fs-sm);
		font-weight: 700;
		white-space: nowrap;
	}
	.est {
		font-size: 10px;
		line-height: 1;
		color: var(--text-3);
	}
	.now {
		margin: 0;
		font-size: var(--fs-sm);
		color: var(--text-2);
	}
	.src {
		font-size: var(--fs-xs);
		justify-self: start;
	}
	.small {
		font-size: var(--fs-sm);
	}
	.note {
		margin: 4px 0 0;
	}
</style>
