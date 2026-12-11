<!--
  Every elevation on the same seven dates as the chart above, highest first, and the snow
  on the ground at the end (docs/OBSERVED-REDESIGN-PLAN.md, section 2). A cell is the
  day's new snow, filled more strongly the more fell; a day with rain is green with the
  snow over the rain; a red dot marks a day above freezing there. Today's cell is dashed.
  Tapping a cell picks its band and reads that day on the chart. Fixed sizes throughout.
-->
<script lang="ts">
	import type { BandOut } from '../types.gen';
	import { weekday } from '../time';
	import { converters, elevation, type UnitSystem } from '../units';
	import { days, groundOf, weekOf } from './week';

	interface Props {
		bands: BandOut[];
		now: string;
		units: UnitSystem;
		/** The band picked at the top of the page. */
		picked?: string;
		/** A cell tapped: its band and the day's index (0–6). */
		onpick?: (band: string, day: number) => void;
	}

	let { bands, now, units, picked, onpick }: Props = $props();
	const c = $derived(converters(units));
	const rows = $derived(
		[...bands].reverse().map((b) => {
			const w = weekOf(b, now);
			return { band: b, days: days(w), ground: groundOf(b, w.dates[0]), dates: w.dates };
		})
	);
	const dates = $derived(rows[0]?.dates ?? []);
	const snowTxt = (cm: number) => {
		const v = c.snow(cm) ?? 0;
		return v < (units === 'imperial' ? 0.05 : 0.5) ? '0' : v.toFixed(c.snowDigits);
	};
	const rainTxt = (mm: number) => (c.water(mm) ?? 0).toFixed(c.waterDigits);
	// Fill: how much fell, in steps of the forecast's snow-total blues.
	const fill = (cm: number) =>
		cm < 0.5 ? 0 : cm < 2.5 ? 1 : cm < 7.5 ? 2 : cm < 15 ? 3 : cm < 30 ? 4 : 5;
	const changeTxt = (cm: number | null) => {
		if (cm === null) return '';
		const v = c.snow(cm) ?? 0;
		if (Math.abs(v) < (units === 'imperial' ? 0.5 : 1)) return '±0';
		return `${v > 0 ? '+' : '−'}${Math.abs(v).toFixed(0)}`;
	};
</script>

<section class="card be" aria-labelledby="be-h">
	<div class="head">
		<h2 id="be-h">By elevation</h2>
		<span class="key" aria-hidden="true">
			<span><i class="sw snow"></i>Snow</span>
			<span><i class="sw rain"></i>Rain</span>
			<span><i class="dot"></i>Above {units === 'imperial' ? '32°F' : '0°C'}</span>
			<span class="unit">{c.snowUnit}</span>
		</span>
	</div>
	<div class="grid" role="table" aria-label="New snow by day at each elevation">
		<div class="hrow" role="row">
			<span class="lab" role="columnheader"></span>
			{#each dates as d, i (d)}
				<span class="dh" class:today={i === dates.length - 1} role="columnheader"
					>{i === dates.length - 1 ? 'Today' : weekday(d)}</span
				>
			{/each}
			<span class="dh gh" role="columnheader">Ground</span>
		</div>
		{#each rows as r (r.band.band)}
			<div class="row" role="row" class:picked={r.band.band === picked}>
				<span class="lab" role="rowheader">
					<b>{r.band.label.split(/[\s-]/)[0]}</b>
					<span class="num">{elevation(r.band.elev_m, units)}</span>
				</span>
				{#each r.days as d, i (d.date)}
					{@const wet = d.rain >= 0.5}
					<button
						class="cell f{fill(d.snow)}"
						class:wet
						class:today={i === r.days.length - 1}
						class:none={!d.hours}
						aria-label="{r.band.label}, {weekday(d.date)}: {d.hours
							? `${snowTxt(d.snow)} ${c.snowUnit} snow${wet ? `, ${rainTxt(d.rain)} ${c.waterUnit} rain` : ''}`
							: 'no estimate'}"
						onclick={() => onpick?.(r.band.band, i)}
					>
						{#if d.hours}
							<span class="amt num">{snowTxt(d.snow)}</span>
							<span class="rn num">{wet ? rainTxt(d.rain) : ''}</span>
						{:else}
							<span class="amt">–</span><span class="rn"></span>
						{/if}
						{#if d.high !== null && d.high > 0}<i class="dot" aria-hidden="true"></i>{/if}
					</button>
				{/each}
				<span class="ground" role="cell">
					<span class="amt num">{r.ground ? (c.snow(r.ground.depth) ?? 0).toFixed(0) : '–'}</span>
					<span class="rn num">{r.ground ? changeTxt(r.ground.change) : ''}</span>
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
		gap: 10px;
		font-size: var(--fs-xs);
		color: var(--text-2);
		white-space: nowrap;
	}
	.key span {
		display: inline-flex;
		align-items: center;
		gap: 4px;
	}
	.sw {
		width: 10px;
		height: 10px;
		border-radius: 3px;
	}
	.sw.snow {
		background: var(--snow);
	}
	.sw.rain {
		background: var(--rain);
	}
	.dot {
		width: 6px;
		height: 6px;
		border-radius: 50%;
		background: var(--temp);
	}
	.unit {
		color: var(--text-3);
	}
	.grid {
		display: grid;
		gap: 4px;
	}
	.hrow,
	.row {
		display: grid;
		grid-template-columns: 68px repeat(7, minmax(0, 1fr)) 52px;
		gap: 4px;
		align-items: stretch;
	}
	.dh {
		height: 18px;
		font-size: var(--fs-xs);
		color: var(--text-2);
		text-align: center;
		white-space: nowrap;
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
		color: var(--text);
		font-weight: 600;
	}
	.row.picked .lab b {
		color: var(--accent);
	}
	.cell,
	.ground {
		position: relative;
		display: grid;
		grid-template-rows: 20px 14px;
		align-content: center;
		justify-items: center;
		height: 44px;
		padding: 0;
		border: 1px solid transparent;
		border-radius: 8px;
		font: inherit;
		color: var(--text);
		background: rgb(127 127 127 / 0.06);
		cursor: pointer;
		min-width: 0;
	}
	.ground {
		cursor: default;
		background: transparent;
		border-color: var(--line, rgb(127 127 127 / 0.2));
	}
	.amt {
		font-size: var(--fs-sm);
		font-weight: 600;
		line-height: 20px;
	}
	.rn {
		font-size: var(--fs-2xs, 0.7rem);
		line-height: 14px;
		color: var(--text-2);
	}
	.cell.f1 {
		background: color-mix(in srgb, var(--snow) 18%, transparent);
	}
	.cell.f2 {
		background: color-mix(in srgb, var(--snow) 34%, transparent);
	}
	.cell.f3 {
		background: color-mix(in srgb, var(--snow) 52%, transparent);
	}
	.cell.f4 {
		background: color-mix(in srgb, var(--snow) 72%, transparent);
		color: #fff;
	}
	.cell.f5 {
		background: color-mix(in srgb, var(--snow) 90%, #0b1f4d);
		color: #fff;
	}
	.cell.wet {
		background: linear-gradient(
			to bottom,
			var(--cellsnow, rgb(127 127 127 / 0.06)) 0 55%,
			color-mix(in srgb, var(--rain) 40%, transparent) 55% 100%
		);
	}
	.cell.wet.f1 {
		--cellsnow: color-mix(in srgb, var(--snow) 18%, transparent);
	}
	.cell.wet.f2 {
		--cellsnow: color-mix(in srgb, var(--snow) 34%, transparent);
	}
	.cell.wet.f3 {
		--cellsnow: color-mix(in srgb, var(--snow) 52%, transparent);
	}
	.cell.wet.f4,
	.cell.wet.f5 {
		--cellsnow: color-mix(in srgb, var(--snow) 72%, transparent);
	}
	.cell.wet .rn {
		color: var(--rain-ink, var(--text));
	}
	.cell.today {
		border: 1px dashed var(--text-3);
	}
	.cell.none {
		cursor: default;
		color: var(--text-3);
	}
	.cell .dot {
		position: absolute;
		top: 4px;
		right: 4px;
	}
	.cell:focus-visible {
		outline: 2px solid var(--accent);
		outline-offset: 1px;
	}
	@media (max-width: 640px) {
		.hrow,
		.row {
			grid-template-columns: 44px repeat(7, minmax(0, 1fr)) 38px;
			gap: 3px;
		}
		.lab .num {
			display: none;
		}
		.key .unit,
		.key span:nth-child(3) {
			display: none;
		}
		.dh {
			font-size: var(--fs-2xs, 0.7rem);
		}
	}
</style>
