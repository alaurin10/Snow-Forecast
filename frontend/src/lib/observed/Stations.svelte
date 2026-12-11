<!--
  What nearby stations measured on the chart's days, as themselves
  (docs/OBSERVED-REDESIGN-PLAN.md, section 3): one card per station, a plot of what it
  measured each day (new snow with its depth, the low to high, or the water), on one
  scale for every card, each day's bar over its number; then a row of what it measured
  each day and in all, and, for a station on or near the mountain, the location's
  estimate at its height in the row under it; then its snow depth. One switch for every
  card (Snow · Temp · Water). A day the station hasn't published is a dash. Every card
  has the same rows whatever the switch shows.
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
	// One scale for every card, so they compare by eye (display units).
	const PH = 64; // the plot's height, px
	const vals = (k: Card) =>
		k.days.map((d) => {
			const v = view === 'snow' ? d.snow : view === 'water' ? d.water : null;
			return v === null ? null : view === 'snow' ? (c.snow(v) ?? 0) : (c.water(v) ?? 0);
		});
	const top = $derived(
		Math.max(
			units === 'imperial' ? (view === 'snow' ? 2 : 0.5) : view === 'snow' ? 5 : 10,
			...cards.flatMap((k) => vals(k).map((v) => v ?? 0))
		)
	);
	const temps = $derived(
		cards.flatMap((k) => k.days.flatMap((d) => [d.lo, d.hi])).filter((v): v is number => v !== null)
	);
	const tLo = $derived(Math.min(-8, ...temps));
	const tHi = $derived(Math.max(4, ...temps));
	const ty = (t: number) => PH - 4 - ((t - tLo) / (tHi - tLo)) * (PH - 8);
	const depthTop = $derived(Math.max(10, ...cards.flatMap((k) => k.days.map((d) => d.depth ?? 0))));
	const dy = (cm: number) => PH - 2 - (cm / depthTop) * (PH - 10);
	/** Day i's centre in the plot's 0–100 × n box. */
	const cx = (i: number) => i * 100 + 50;
	const depthLine = (k: Card) =>
		k.days
			.map((d, i) => (d.depth === null ? null : `${cx(i)},${dy(d.depth).toFixed(1)}`))
			.filter(Boolean)
			.join(' ');
	const scaleTxt = $derived(
		view === 'temp'
			? `${Math.round(c.temp(tHi) ?? 0)}°`
			: top.toFixed(view === 'snow' ? c.snowDigits : c.waterDigits)
	);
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
		<div class="key" aria-hidden="true">
			{#if view === 'snow'}
				<span><i class="sw bar snow"></i>New snow</span><span><i class="sw ln"></i>Depth</span>
			{:else if view === 'temp'}
				<span><i class="sw bar temp"></i>Low to high</span><span
					><i class="sw frz"></i>{units === 'imperial' ? '32°F' : '0°C'}</span
				>
			{:else}
				<span><i class="sw bar water"></i>Water</span>
			{/if}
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
					<div class="plotrow" aria-hidden="true">
						<span class="rl num">{scaleTxt}</span>
						<svg viewBox="0 0 {dates.length * 100} {PH}" preserveAspectRatio="none">
							{#if view === 'temp'}
								{#if 0 > tLo && 0 < tHi}<line
										class="frz"
										x1="0"
										x2={dates.length * 100}
										y1={ty(0)}
										y2={ty(0)}
									/>{/if}
								{#each k.days as d, i (d.date)}
									{#if d.lo !== null && d.hi !== null}
										<rect
											class="bar temp"
											class:warm={d.hi > 0}
											x={cx(i) - 14}
											width="28"
											y={ty(d.hi)}
											height={Math.max(2, ty(d.lo) - ty(d.hi))}
											rx="4"
										/>
									{/if}
								{/each}
							{:else}
								{#each vals(k) as v, i (i)}
									{#if v !== null && v > 0}
										<rect
											class="bar {view}"
											x={cx(i) - 20}
											width="40"
											y={PH - 2 - (v / top) * (PH - 6)}
											height={(v / top) * (PH - 6)}
											rx="4"
										/>
									{/if}
								{/each}
								{#if view === 'snow'}<polyline class="ln" points={depthLine(k)} />{/if}
							{/if}
							<line class="base" x1="0" x2={dates.length * 100} y1={PH - 1} y2={PH - 1} />
						</svg>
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
		grid-template-rows: 22px 18px 64px auto;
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
	.tr,
	.plotrow {
		display: grid;
		grid-template-columns: 74px repeat(5, minmax(0, 1fr)) minmax(0, 1.3fr);
		align-items: center;
		height: 26px;
		font-size: var(--fs-sm);
		text-align: center;
	}
	.plotrow {
		height: 64px;
		align-items: stretch;
	}
	.plotrow svg {
		grid-column: 2 / span 5;
		width: 100%;
		height: 64px;
		overflow: visible;
	}
	.plotrow .rl {
		align-self: start;
		font-size: var(--fs-2xs, 0.7rem);
		color: var(--text-3);
	}
	.bar.snow {
		fill: var(--snow);
	}
	.bar.water {
		fill: var(--rain);
	}
	.bar.temp {
		fill: color-mix(in srgb, var(--snow) 70%, transparent);
	}
	.bar.temp.warm {
		fill: var(--temp);
	}
	polyline.ln {
		fill: none;
		stroke: var(--text);
		stroke-width: 2;
		vector-effect: non-scaling-stroke;
		stroke-linejoin: round;
	}
	line.frz {
		stroke: var(--text-3);
		stroke-dasharray: 4 3;
		vector-effect: non-scaling-stroke;
	}
	line.base {
		stroke: var(--line, rgb(127 127 127 / 0.25));
		vector-effect: non-scaling-stroke;
	}
	.key {
		display: flex;
		gap: 14px;
		height: 16px;
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.key span {
		display: inline-flex;
		align-items: center;
		gap: 5px;
	}
	.sw {
		display: inline-block;
		width: 10px;
		height: 10px;
		border-radius: 3px;
	}
	.sw.snow {
		background: var(--snow);
	}
	.sw.water {
		background: var(--rain);
	}
	.sw.temp {
		background: linear-gradient(
			var(--temp) 0 50%,
			color-mix(in srgb, var(--snow) 70%, transparent) 50%
		);
	}
	.sw.ln {
		height: 2px;
		width: 14px;
		background: var(--text);
	}
	.sw.frz {
		height: 0;
		width: 14px;
		border-top: 2px dashed var(--text-3);
		border-radius: 0;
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
		.tr,
		.plotrow {
			grid-template-columns: 62px repeat(5, minmax(0, 1fr)) minmax(0, 1.3fr);
		}
	}
</style>
