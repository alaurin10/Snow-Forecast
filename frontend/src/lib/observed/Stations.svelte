<!--
  What nearby stations measured on the chart's seven dates, as themselves
  (docs/OBSERVED-REDESIGN-PLAN.md, section 3): one card per station, with one switch for
  every card (Snow · Temp · Water). Measured is filled; "estimate there", the location's
  estimate at the station's height, is outlined beside it. A day the station hasn't
  published is a dash. Every card has the same fixed size; the switch changes only what's
  inside.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { glide } from '../glide';
	import { safeHref } from '../links';
	import { weekday } from '../time';
	import {
		converters,
		distance,
		elevation,
		snow as fmtSnow,
		temperature,
		water as fmtWater,
		type UnitSystem
	} from '../units';
	import type { Card, CardDay } from './stations';

	type View = 'snow' | 'temp' | 'water';

	interface Props {
		cards: Card[];
		units: UnitSystem;
		/** Under the cards, when the snow station's own 30 days are open. */
		detail?: Snippet;
	}

	let { cards, units, detail }: Props = $props();
	let view = $state<View>('snow');
	let open = $state(false);
	const c = $derived(converters(units));
	const dates = $derived(cards[0]?.days.map((d) => d.date) ?? []);

	const val = (d: CardDay, v: View): number | null =>
		v === 'snow' ? d.snow : v === 'water' ? d.water : d.hi;
	const sum = (rows: CardDay[], v: View): number | null => {
		const got = rows.map((d) => val(d, v)).filter((x): x is number => x !== null);
		return got.length ? got.reduce((a, b) => a + b, 0) : null;
	};
	const ext = (rows: CardDay[] | null, f: (d: CardDay) => number | null, pick: 'min' | 'max') => {
		const got = (rows ?? []).map(f).filter((x): x is number => x !== null);
		return got.length ? Math[pick](...got) : null;
	};
	function big(rows: CardDay[] | null): string {
		if (!rows) return '–';
		if (view === 'temp') {
			const lo = ext(rows, (d) => d.lo, 'min');
			const hi = ext(rows, (d) => d.hi, 'max');
			return lo === null || hi === null
				? '–'
				: `${temperature(lo, units).replace(/°.*/, '°')} / ${temperature(hi, units)}`;
		}
		const s = sum(rows, view);
		return s === null ? '–' : view === 'snow' ? fmtSnow(s, units) : fmtWater(s, units);
	}

	// One scale for every card, so they compare by eye.
	const top = $derived.by(() => {
		const all = cards.flatMap((k) => [...k.days, ...(k.est ?? [])]);
		if (view === 'snow') return Math.max(5, ...all.map((d) => d.snow ?? 0));
		if (view === 'water') return Math.max(5, ...all.map((d) => d.water ?? 0));
		return Math.max(5, ...all.map((d) => d.hi ?? -50));
	});
	const bottom = $derived(
		view === 'temp'
			? Math.min(-5, ...cards.flatMap((k) => [...k.days, ...(k.est ?? [])]).map((d) => d.lo ?? 50))
			: 0
	);
	const pctOf = (v: number) => ((v - bottom) / (top - bottom)) * 100;
	const depthTop = $derived(Math.max(10, ...cards.flatMap((k) => k.days.map((d) => d.depth ?? 0))));
	const depthPath = (k: Card): string =>
		k.days
			.map((d, i) =>
				d.depth === null
					? null
					: `${(((i + 0.5) / 7) * 100).toFixed(2)},${(100 - (d.depth / depthTop) * 90).toFixed(1)}`
			)
			.filter(Boolean)
			.join(' ');
	const measured = (d: CardDay) => (view === 'temp' ? d.hi !== null : val(d, view) !== null);
</script>

{#if cards.length}
	<section class="card st" aria-labelledby="st-h">
		<div class="head">
			<h2 id="st-h">Stations</h2>
			<div class="seg" role="group" aria-label="Station view" use:glide>
				<button aria-pressed={view === 'snow'} onclick={() => (view = 'snow')}>Snow</button>
				<button aria-pressed={view === 'temp'} onclick={() => (view = 'temp')}>Temp</button>
				<button aria-pressed={view === 'water'} onclick={() => (view = 'water')}>Water</button>
			</div>
		</div>
		<div class="cards">
			{#each cards as k (k.id)}
				<article class="sc" aria-label={k.name}>
					<div class="top">
						<strong class="nm">
							{#if safeHref(k.url)}
								<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
								<a href={safeHref(k.url)} target="_blank" rel="noopener noreferrer">{k.name}</a>
							{:else}{k.name}{/if}
						</strong>
						<span class="kd">{k.kind}</span>
					</div>
					<div class="where num">
						{elevation(k.elev_m, units)}{k.distance_km !== null
							? ` · ${distance(k.distance_km, units)}`
							: ''}
						{#if k.snotel && detail}
							<button class="more" aria-expanded={open} onclick={() => (open = !open)}
								>30 days</button
							>
						{/if}
					</div>
					<div class="bigs">
						<span class="b"><small>Measured</small><strong class="num">{big(k.days)}</strong></span>
						<span class="b est"
							><small>Estimate there</small><strong class="num">{big(k.est)}</strong></span
						>
					</div>
					<div class="plot" aria-hidden="true">
						{#each k.days as d, i (d.date)}
							{@const e = k.est?.[i] ?? null}
							<div class="col">
								{#if !measured(d)}<span class="dash">–</span>{/if}
								{#if view === 'temp'}
									{#if d.lo !== null && d.hi !== null}
										<i
											class="rng m"
											style:bottom="{pctOf(d.lo)}%"
											style:height="{Math.max(2, pctOf(d.hi) - pctOf(d.lo))}%"
										></i>
									{/if}
									{#if e && e.lo !== null && e.hi !== null}
										<i
											class="rng e"
											style:bottom="{pctOf(e.lo)}%"
											style:height="{Math.max(2, pctOf(e.hi) - pctOf(e.lo))}%"
										></i>
									{/if}
								{:else}
									{@const mv = val(d, view)}
									{@const ev = e ? val(e, view) : null}
									{#if mv !== null && mv > 0}
										<i class="bar m {view}" style:height="{Math.max(2, pctOf(mv))}%"></i>
									{/if}
									{#if ev !== null && ev > 0}
										<i class="bar e {view}" style:height="{Math.max(2, pctOf(ev))}%"></i>
									{/if}
								{/if}
							</div>
						{/each}
						{#if view === 'temp'}
							<i class="frz" style:bottom="{pctOf(0)}%"></i>
						{/if}
						{#if view === 'snow'}
							<svg viewBox="0 0 100 100" preserveAspectRatio="none">
								<polyline points={depthPath(k)} />
							</svg>
						{/if}
					</div>
					<div class="days">
						{#each dates as d, i (d)}
							<span>{i === dates.length - 1 ? 'Today' : weekday(d).slice(0, 2)}</span>
						{/each}
					</div>
				</article>
			{/each}
		</div>
		<div class="key" aria-hidden="true">
			<span><i class="sw m {view}"></i>Measured</span>
			<span><i class="sw e"></i>Estimate there</span>
			{#if view === 'snow'}<span><i class="ln"></i>Depth</span>{/if}
			<span class="unit"
				>{view === 'snow' ? c.snowUnit : view === 'water' ? c.waterUnit : c.tempUnit}</span
			>
		</div>
		{#if open && detail}{@render detail()}{/if}
	</section>
{/if}

<style>
	.st {
		display: grid;
		gap: 12px;
	}
	.head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		height: 32px;
	}
	.head h2 {
		margin: 0;
	}
	.cards {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 10px;
	}
	.sc {
		display: grid;
		grid-template-rows: 20px 18px 40px 72px 16px;
		gap: 4px;
		padding: 10px 12px;
		border-radius: 12px;
		background: rgb(127 127 127 / 0.06);
		min-width: 0;
	}
	.top {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 8px;
		min-width: 0;
	}
	.nm {
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.nm a {
		color: inherit;
	}
	.kd,
	.where,
	.days,
	.key {
		font-size: var(--fs-xs);
		color: var(--text-2);
		white-space: nowrap;
	}
	.where {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.more {
		margin-left: auto;
		padding: 0 8px;
		height: 18px;
		border: 1px solid var(--line, rgb(127 127 127 / 0.3));
		border-radius: 9px;
		background: none;
		font: inherit;
		color: var(--text-2);
		cursor: pointer;
	}
	.bigs {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 8px;
	}
	.b {
		display: grid;
		grid-template-rows: 14px 24px;
		min-width: 0;
	}
	.b small {
		font-size: var(--fs-2xs, 0.7rem);
		color: var(--text-2);
		white-space: nowrap;
	}
	.b strong {
		font-size: 1.1rem;
		line-height: 24px;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.b.est strong {
		color: var(--text-2);
		font-weight: 600;
	}
	.plot {
		position: relative;
		display: grid;
		grid-template-columns: repeat(7, minmax(0, 1fr));
		border-bottom: 1px solid var(--line, rgb(127 127 127 / 0.25));
	}
	.col {
		position: relative;
		display: flex;
		align-items: flex-end;
		justify-content: center;
		gap: 2px;
	}
	.dash {
		position: absolute;
		bottom: 2px;
		left: 0;
		right: 0;
		text-align: center;
		color: var(--text-3);
		font-size: var(--fs-xs);
	}
	.bar {
		width: 34%;
		border-radius: 2px 2px 0 0;
	}
	.bar.m.snow {
		background: var(--snow);
	}
	.bar.m.water {
		background: var(--rain);
	}
	.bar.e {
		background: transparent;
		border: 1.5px solid var(--text-2);
		border-bottom: 0;
	}
	.rng {
		position: absolute;
		width: 26%;
		border-radius: 3px;
	}
	.rng.m {
		left: 18%;
		background: var(--temp);
	}
	.rng.e {
		right: 18%;
		border: 1.5px solid var(--text-2);
	}
	.frz {
		position: absolute;
		left: 0;
		right: 0;
		height: 0;
		border-top: 1px dashed var(--text-3);
		pointer-events: none;
	}
	.plot svg {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		overflow: visible;
		pointer-events: none;
	}
	.plot polyline {
		fill: none;
		stroke: color-mix(in srgb, var(--snow) 65%, #0b1f4d);
		stroke-width: 1.5;
		vector-effect: non-scaling-stroke;
	}
	.days {
		display: grid;
		grid-template-columns: repeat(7, minmax(0, 1fr));
		text-align: center;
		font-size: var(--fs-2xs, 0.7rem);
	}
	.key {
		display: flex;
		gap: 12px;
		align-items: center;
	}
	.key span {
		display: inline-flex;
		align-items: center;
		gap: 4px;
	}
	.sw {
		width: 10px;
		height: 10px;
		border-radius: 2px;
	}
	.sw.m {
		background: var(--snow);
	}
	.sw.m.temp {
		background: var(--temp);
	}
	.sw.m.water {
		background: var(--rain);
	}
	.sw.e {
		border: 1.5px solid var(--text-2);
	}
	.ln {
		width: 12px;
		height: 0;
		border-top: 2px solid color-mix(in srgb, var(--snow) 65%, #0b1f4d);
	}
	.unit {
		margin-left: auto;
		color: var(--text-3);
	}
	@media (max-width: 640px) {
		.cards {
			grid-template-columns: minmax(0, 1fr);
		}
	}
</style>
