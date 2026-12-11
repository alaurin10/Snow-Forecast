<!--
  Every elevation on the chart's days, highest first (docs/OBSERVED-REDESIGN-PLAN.md,
  section 2): each day's new snow, with the rain under it only on a day it rained, then
  the days' total and the snow on the ground. Tapping a day reads it on the chart. Every
  cell is the same size, with rain or without.
-->
<script lang="ts">
	import type { BandOut } from '../types.gen';
	import { dateOf, weekday } from '../time';
	import { converters, elevation, type UnitSystem } from '../units';
	import { days, groundOf, weekOf } from './week';

	interface Props {
		bands: BandOut[];
		now: string;
		units: UnitSystem;
		/** The band picked at the top of the page. */
		picked?: string;
		/** A day tapped: its band and date. */
		onpick?: (band: string, date: string) => void;
	}

	let { bands, now, units, picked, onpick }: Props = $props();
	const c = $derived(converters(units));
	const rows = $derived(
		[...bands].reverse().map((b) => {
			const w = weekOf(b, now);
			const ds = days(w);
			return {
				band: b,
				days: ds,
				total: ds.reduce((a, d) => a + d.snow, 0),
				rain: ds.reduce((a, d) => a + d.rain, 0),
				any: ds.some((d) => d.hours > 0),
				ground: groundOf(b, w.dates[0]),
				dates: w.dates
			};
		})
	);
	const dates = $derived(rows[0]?.dates ?? []);
	const today = $derived(dateOf(now));
	const snowTxt = (cm: number) => {
		const v = c.snow(cm) ?? 0;
		return v < (units === 'imperial' ? 0.05 : 0.5) ? '0' : v.toFixed(c.snowDigits);
	};
	/** Rain worth showing: a hundredth of an inch, a tenth of a millimetre. */
	const wet = (mm: number) => (c.water(mm) ?? 0) >= (units === 'imperial' ? 0.005 : 0.1);
	const rainTxt = (mm: number) => (c.water(mm) ?? 0).toFixed(c.waterDigits);
	const dry = (cm: number) => snowTxt(cm) === '0';
</script>

<section class="card be" aria-labelledby="be-h">
	<div class="head">
		<h2 id="be-h">By elevation</h2>
		<span class="key" aria-hidden="true">
			<span class="ks">Snow {c.snowUnit}</span>
			<span class="kr">Rain {c.waterUnit}</span>
		</span>
	</div>
	<div class="grid" role="table" aria-label="New snow by day at each elevation">
		<div class="hrow" role="row">
			<span role="columnheader"></span>
			{#each dates as d (d)}
				<span class="dh" class:today={d === today} role="columnheader"
					>{d === today ? 'Today' : weekday(d)}</span
				>
			{/each}
			<span class="dh sep" role="columnheader">Total</span>
			<span class="dh" role="columnheader">Depth</span>
		</div>
		{#each rows as r (r.band.band)}
			<div class="row" role="row" class:picked={r.band.band === picked}>
				<span class="lab" role="rowheader">
					<b>{r.band.label.split(/[\s-]/)[0]}</b>
					<span class="num">{elevation(r.band.elev_m, units)}</span>
				</span>
				{#each r.days as d (d.date)}
					<button
						class="cell"
						class:today={d.date === today}
						class:dry={!d.hours || dry(d.snow)}
						disabled={!d.hours}
						aria-label="{r.band.label}, {weekday(d.date)}: {d.hours
							? `${snowTxt(d.snow)} ${c.snowUnit} snow${wet(d.rain) ? `, ${rainTxt(d.rain)} ${c.waterUnit} rain` : ''}`
							: 'no estimate'}"
						onclick={() => onpick?.(r.band.band, d.date)}
					>
						<span class="amt num">{d.hours ? snowTxt(d.snow) : '–'}</span>
						{#if d.hours && wet(d.rain)}<span class="rn num">{rainTxt(d.rain)}</span>{/if}
					</button>
				{/each}
				<span class="cell sum sep" role="cell">
					<span class="amt num">{r.any ? snowTxt(r.total) : '–'}</span>
					{#if r.any && wet(r.rain)}<span class="rn num">{rainTxt(r.rain)}</span>{/if}
				</span>
				<span class="cell sum" role="cell">
					<span class="amt num">{r.ground ? (c.snow(r.ground.depth) ?? 0).toFixed(0) : '–'}</span>
				</span>
			</div>
		{/each}
	</div>
</section>

<style>
	.be {
		display: grid;
		gap: 10px;
	}
	.head {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 8px;
		height: 1.6em;
	}
	.head h2 {
		margin: 0;
	}
	.key {
		display: flex;
		gap: 12px;
		font-size: var(--fs-xs);
		white-space: nowrap;
	}
	.ks {
		color: var(--text);
	}
	.kr {
		color: var(--rain);
	}
	.grid {
		display: grid;
	}
	.hrow,
	.row {
		display: grid;
		grid-template-columns: 84px repeat(7, minmax(0, 1fr));
		align-items: stretch;
	}
	.row {
		border-top: 1px solid var(--line, rgb(127 127 127 / 0.18));
	}
	.dh {
		height: 22px;
		font-size: var(--fs-xs);
		color: var(--text-2);
		text-align: center;
		white-space: nowrap;
	}
	.dh.today {
		color: var(--accent);
		font-weight: 600;
	}
	.sep {
		border-left: 1px solid var(--line, rgb(127 127 127 / 0.18));
	}
	.lab {
		display: grid;
		align-content: center;
		font-size: var(--fs-xs);
		color: var(--text-2);
		white-space: nowrap;
		overflow: hidden;
	}
	.lab b {
		font-size: var(--fs-sm);
		color: var(--text);
		font-weight: 600;
	}
	.row.picked .lab b {
		color: var(--accent);
	}
	.cell {
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: 1px;
		height: 52px;
		padding: 0 2px;
		border: 0;
		font: inherit;
		color: var(--text);
		background: transparent;
		cursor: pointer;
		min-width: 0;
	}
	button.cell:hover:not(:disabled) {
		background: rgb(127 127 127 / 0.08);
	}
	.cell.today {
		background: rgb(127 127 127 / 0.06);
	}
	.cell:disabled {
		cursor: default;
	}
	.cell.dry .amt {
		color: var(--text-3);
		font-weight: 400;
	}
	.cell.sum {
		cursor: default;
	}
	.amt {
		font-size: var(--fs-md, 1rem);
		font-weight: 600;
		line-height: 20px;
	}
	.rn {
		font-size: var(--fs-xs);
		line-height: 14px;
		color: var(--rain);
	}
	.cell:focus-visible {
		outline: 2px solid var(--accent);
		outline-offset: -2px;
	}
	@media (max-width: 640px) {
		.hrow,
		.row {
			grid-template-columns: 52px repeat(7, minmax(0, 1fr));
		}
		.lab .num {
			display: none;
		}
		.amt {
			font-size: var(--fs-sm);
		}
	}
</style>
