<!--
  Every elevation on the chart's days, highest first (docs/OBSERVED-REDESIGN-PLAN.md,
  section 2): each day's new snow with a bar on one scale for the whole table, the rain
  under it, and the day's high (warm above freezing); then the days' total and the snow on
  the ground. Tapping a day reads it on the chart. Fixed sizes throughout.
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
	/** One scale for every day in the table. */
	const top = $derived(Math.max(5, ...rows.flatMap((r) => r.days.map((d) => d.snow))));
	const snowTxt = (cm: number) => {
		const v = c.snow(cm) ?? 0;
		return v < (units === 'imperial' ? 0.05 : 0.5) ? '0' : v.toFixed(c.snowDigits);
	};
	const rainTxt = (mm: number) => (c.water(mm) ?? 0).toFixed(c.waterDigits);
	const tempTxt = (t: number) => `${Math.round(c.temp(t) ?? 0)}°`;
	const dayNum = (d: string) => String(Number(d.slice(8, 10)));
</script>

<section class="card be" aria-labelledby="be-h">
	<div class="head">
		<h2 id="be-h">By elevation</h2>
		<span class="key" aria-hidden="true">
			<span><i class="sw snow"></i>Snow {c.snowUnit}</span>
			<span><i class="sw rain"></i>Rain {c.waterUnit}</span>
			<span><i class="sw temp"></i>High</span>
		</span>
	</div>
	<div class="grid" role="table" aria-label="New snow by day at each elevation">
		<div class="hrow" role="row">
			<span role="columnheader"></span>
			{#each dates as d (d)}
				<span class="dh" class:today={d === today} role="columnheader"
					>{d === today ? 'Today' : weekday(d)}<small class="num">{dayNum(d)}</small></span
				>
			{/each}
			<span class="dh tot" role="columnheader">Total<small></small></span>
			<span class="dh" role="columnheader">Depth<small></small></span>
		</div>
		{#each rows as r (r.band.band)}
			<div class="row" role="row" class:picked={r.band.band === picked}>
				<span class="lab" role="rowheader">
					<b>{r.band.label.split(/[\s-]/)[0]}</b>
					<span class="num">{elevation(r.band.elev_m, units)}</span>
				</span>
				{#each r.days as d (d.date)}
					{@const wet = c.water(d.rain)! >= (units === 'imperial' ? 0.005 : 0.1)}
					<button
						class="cell"
						class:today={d.date === today}
						disabled={!d.hours}
						aria-label="{r.band.label}, {weekday(d.date)}: {d.hours
							? `${snowTxt(d.snow)} ${c.snowUnit} snow${wet ? `, ${rainTxt(d.rain)} ${c.waterUnit} rain` : ''}`
							: 'no estimate'}"
						onclick={() => onpick?.(r.band.band, d.date)}
					>
						<span class="amt num">{d.hours ? snowTxt(d.snow) : '–'}</span>
						<span class="bar"><i style:width="{d.hours ? (d.snow / top) * 100 : 0}%"></i></span>
						<span class="rn num">{d.hours && wet ? rainTxt(d.rain) : ''}</span>
						<span class="hi num" class:warm={d.high !== null && d.high > 0}
							>{d.high !== null ? tempTxt(d.high) : ''}</span
						>
					</button>
				{/each}
				<span class="cell sum tot" role="cell">
					<span class="amt num">{r.any ? snowTxt(r.total) : '–'}</span>
					<span class="bar"></span>
					<span class="rn num"
						>{r.any && c.water(r.rain)! >= (units === 'imperial' ? 0.005 : 0.1)
							? rainTxt(r.rain)
							: ''}</span
					>
					<span class="hi"></span>
				</span>
				<span class="cell sum" role="cell">
					<span class="amt num">{r.ground ? (c.snow(r.ground.depth) ?? 0).toFixed(0) : '–'}</span>
					<span class="bar"></span>
					<span class="rn"></span>
					<span class="hi"></span>
				</span>
			</div>
		{/each}
	</div>
</section>

<style>
	.be {
		display: grid;
		gap: 12px;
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
		color: var(--text-2);
		white-space: nowrap;
	}
	.key span {
		display: inline-flex;
		align-items: center;
		gap: 5px;
	}
	.sw {
		width: 10px;
		height: 3px;
		border-radius: 2px;
	}
	.sw.snow {
		background: var(--snow);
	}
	.sw.rain {
		background: var(--rain);
	}
	.sw.temp {
		background: var(--temp);
	}
	.grid {
		display: grid;
	}
	.hrow,
	.row {
		display: grid;
		grid-template-columns: 76px repeat(4, minmax(0, 1fr)) minmax(0, 0.9fr) minmax(0, 0.8fr);
		align-items: stretch;
	}
	.row {
		border-top: 1px solid var(--line, rgb(127 127 127 / 0.18));
	}
	.dh {
		display: grid;
		justify-items: center;
		height: 34px;
		font-size: var(--fs-xs);
		color: var(--text-2);
		white-space: nowrap;
	}
	.dh small {
		height: 14px;
		font-size: var(--fs-2xs, 0.7rem);
		color: var(--text-3);
	}
	.dh.today {
		color: var(--accent);
		font-weight: 600;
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
		display: grid;
		grid-template-rows: 22px 6px 15px 15px;
		align-content: center;
		justify-items: center;
		height: 70px;
		padding: 0 6px;
		border: 0;
		border-radius: 8px;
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
		color: var(--text-3);
	}
	.cell.sum {
		cursor: default;
	}
	.cell.tot {
		border-left: 1px solid var(--line, rgb(127 127 127 / 0.18));
		border-radius: 0;
	}
	.amt {
		font-size: var(--fs-md, 1rem);
		font-weight: 600;
		line-height: 22px;
	}
	.bar {
		align-self: center;
		width: 100%;
		max-width: 44px;
		height: 4px;
		border-radius: 2px;
		overflow: hidden;
	}
	.bar i {
		display: block;
		height: 100%;
		border-radius: 2px;
		background: var(--snow);
	}
	.rn,
	.hi {
		font-size: var(--fs-xs);
		line-height: 15px;
		color: var(--rain);
	}
	.hi {
		color: var(--text-3);
	}
	.hi.warm {
		color: var(--temp);
	}
	.cell:focus-visible {
		outline: 2px solid var(--accent);
		outline-offset: -2px;
	}
	@media (max-width: 640px) {
		.hrow,
		.row {
			grid-template-columns: 52px repeat(4, minmax(0, 1fr)) minmax(0, 0.95fr) minmax(0, 0.85fr);
		}
		.lab .num {
			display: none;
		}
		.cell {
			padding: 0 2px;
		}
		.key {
			gap: 8px;
		}
	}
</style>
