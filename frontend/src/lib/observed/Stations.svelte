<!--
  What nearby stations measured on the chart's days, as themselves
  (docs/OBSERVED-REDESIGN-PLAN.md, section 3): one card per station, a row of what it
  measured each day and in all, and, for a station on or near the mountain, the
  location's estimate at its height in the row under it; then its snow depth. One switch
  for every card (Snow · Temp · Water). A day the station hasn't published is a dash.
  Every card has the same rows whatever the switch shows.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { glide } from '../glide';
	import { safeHref } from '../links';
	import { dateOf, weekday } from '../time';
	import { converters, distance, elevation, type UnitSystem } from '../units';
	import type { Card, CardDay } from './stations';

	type View = 'snow' | 'temp' | 'water';

	interface Props {
		cards: Card[];
		now: string;
		units: UnitSystem;
		/** Under the cards, when the snow station's own 30 days are open. */
		detail?: Snippet;
	}

	let { cards, now, units, detail }: Props = $props();
	let view = $state<View>('snow');
	let open = $state(false);
	const c = $derived(converters(units));
	const dates = $derived(cards[0]?.days.map((d) => d.date) ?? []);
	const today = $derived(dateOf(now));

	const fmt = (v: number | null, kind: View): string => {
		if (v === null) return '–';
		if (kind === 'snow') return (c.snow(v) ?? 0).toFixed(c.snowDigits);
		if (kind === 'water') return (c.water(v) ?? 0).toFixed(c.waterDigits);
		return `${Math.round(c.temp(v) ?? 0)}°`;
	};
	/** A day's value in the view: temp is the day's high. */
	const cell = (d: CardDay | undefined): string =>
		!d ? '–' : view === 'temp' ? fmt(d.hi, 'temp') : fmt(view === 'snow' ? d.snow : d.water, view);
	/** The days together: a sum, or the coldest low and warmest high. */
	const all = (rows: CardDay[] | null): string => {
		if (!rows) return '–';
		if (view === 'temp') {
			const lo = rows.map((d) => d.lo).filter((x): x is number => x !== null);
			const hi = rows.map((d) => d.hi).filter((x): x is number => x !== null);
			return lo.length && hi.length
				? `${fmt(Math.min(...lo), 'temp')}/${fmt(Math.max(...hi), 'temp')}`
				: '–';
		}
		const got = rows
			.map((d) => (view === 'snow' ? d.snow : d.water))
			.filter((x): x is number => x !== null);
		return got.length
			? fmt(
					got.reduce((a, b) => a + b, 0),
					view
				)
			: '–';
	};
	const depth = (d: CardDay) => (d.depth === null ? '–' : (c.snow(d.depth) ?? 0).toFixed(0));
	const lastDepth = (k: Card) => {
		const d = [...k.days].reverse().find((x) => x.depth !== null);
		return d ? depth(d) : '–';
	};
	const unit = $derived(
		view === 'snow' ? c.snowUnit : view === 'water' ? c.waterUnit : c.tempUnit.slice(1)
	);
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
						{#if k.snotel && detail}
							<button class="more" aria-expanded={open} onclick={() => (open = !open)}
								>30 days</button
							>
						{/if}
					</div>
					<div class="where num">
						{k.kind} · {elevation(k.elev_m, units)}{k.distance_km !== null
							? ` · ${distance(k.distance_km, units)}`
							: ''}
					</div>
					<div class="tbl" role="table" aria-label="{k.name} by day">
						<div class="tr th" role="row">
							<span class="rl num" role="columnheader">{unit}</span>
							{#each dates as d (d)}
								<span role="columnheader" class:today={d === today}
									>{d === today ? 'Today' : weekday(d)}</span
								>
							{/each}
							<span role="columnheader" class="all">{view === 'temp' ? 'Range' : 'Total'}</span>
						</div>
						<div class="tr meas" role="row">
							<span class="rl" role="rowheader">Measured</span>
							{#each k.days as d (d.date)}<span class="num" role="cell">{cell(d)}</span>{/each}
							<span class="num all" role="cell">{all(k.days)}</span>
						</div>
						<div class="tr est" role="row" class:off={!k.est}>
							<span class="rl" role="rowheader">Estimate</span>
							{#each dates as d, i (d)}<span class="num" role="cell">{cell(k.est?.[i])}</span
								>{/each}
							<span class="num all" role="cell">{all(k.est)}</span>
						</div>
						<div class="tr dep" role="row">
							<span class="rl" role="rowheader">Depth</span>
							{#each k.days as d (d.date)}<span class="num" role="cell">{depth(d)}</span>{/each}
							<span class="num all" role="cell">{lastDepth(k)}</span>
						</div>
					</div>
				</article>
			{/each}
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
		height: 34px;
	}
	.head h2 {
		margin: 0;
	}
	.cards {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
		gap: 10px;
	}
	.sc {
		display: grid;
		grid-template-rows: 22px 18px auto;
		gap: 6px;
		padding: 12px 14px;
		border: 1px solid var(--line, rgb(127 127 127 / 0.18));
		border-radius: 12px;
		min-width: 0;
	}
	.top {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		min-width: 0;
	}
	.nm {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		font-size: var(--fs-sm);
	}
	.nm a {
		color: inherit;
		text-decoration: none;
	}
	.nm a:hover {
		text-decoration: underline;
	}
	.more {
		flex: none;
		padding: 2px 8px;
		border: 1px solid var(--line, rgb(127 127 127 / 0.3));
		border-radius: 999px;
		font: inherit;
		font-size: var(--fs-xs);
		color: var(--text-2);
		background: transparent;
		cursor: pointer;
	}
	.more[aria-expanded='true'] {
		color: var(--accent);
		border-color: var(--accent);
	}
	.where {
		font-size: var(--fs-xs);
		color: var(--text-2);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.tbl {
		display: grid;
		margin-top: 4px;
	}
	.tr {
		display: grid;
		grid-template-columns: 74px repeat(4, minmax(0, 1fr)) minmax(0, 1.25fr);
		align-items: center;
		height: 26px;
		font-size: var(--fs-sm);
		text-align: right;
	}
	.tr > span {
		white-space: nowrap;
		overflow: hidden;
	}
	.tr .rl {
		text-align: left;
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.th {
		height: 20px;
		font-size: var(--fs-xs);
		color: var(--text-3);
	}
	.th .rl {
		color: var(--text-3);
	}
	.th .today {
		color: var(--accent);
		font-weight: 600;
	}
	.meas {
		font-weight: 600;
		border-top: 1px solid var(--line, rgb(127 127 127 / 0.18));
	}
	.est {
		color: var(--text-2);
	}
	.est.off {
		color: var(--text-3);
	}
	.dep {
		color: var(--text-2);
		border-top: 1px dashed var(--line, rgb(127 127 127 / 0.18));
	}
	.all {
		font-weight: 600;
	}
	.th .all {
		font-weight: 400;
	}
	@media (max-width: 640px) {
		.cards {
			grid-template-columns: 1fr;
		}
		.tr {
			grid-template-columns: 64px repeat(4, minmax(0, 1fr)) minmax(0, 1.3fr);
		}
	}
</style>
