<!--
  The top of the Observed tab: what the snow station measured, at a glance. The storm's
  new snow as one big number with its big idea in a few words ("Wet storm, then
  colder"), three tiles (on the ground, the water that fell, the last snow), and the
  last seven days beside what was forecast. Measured, not modelled.
-->
<script lang="ts">
	import type { Snotel } from '../types.gen';
	import { roughSnow } from '../confidence';
	import { ago } from '../time';
	import { converters, elevation, snowNum, type UnitSystem } from '../units';
	import { lastSnow, roughWater, stormOf, type StationRead } from './read';
	import WeekStrip from './WeekStrip.svelte';
	import type { StationFit } from './mountain';

	interface Props {
		station: Snotel;
		read: StationRead;
		/** Forecast new snow by date (cm), where the day was checked. */
		forecasts: Map<string, number>;
		/** The location's date today (YYYY-MM-DD). */
		today: string;
		units: UnitSystem;
		/** Whether the station is on the mountain; if not, the card says where it is. */
		fit?: StationFit;
	}

	let { station, read, forecasts, today, units, fit }: Props = $props();
	const away = $derived(fit !== undefined && !fit.onMountain);
	const c = $derived(converters(units));
	const storm = $derived(stormOf(read.days, today));
	const last = $derived(lastSnow(read.days, today));
	const big = $derived(storm ? storm.new_cm : (read.new7 ?? 0));
	const when = $derived(storm ? storm.since : 'last 7 days');
	const title = $derived(storm ? storm.title : read.headline);
	const change = $derived.by(() => {
		const w = read.weekChange;
		if (w === null || read.depth_cm === null) return null;
		const r = roughSnow(Math.abs(w), units);
		if (r === '0' || r === '0.0') return 'same as a week ago';
		return `${w > 0 ? '+' : '−'}${r} this week`;
	});
	const metaLine = $derived(
		[
			`Measured at ${station.name ?? station.triplet}`,
			station.elev_m === null ? '' : elevation(station.elev_m, units),
			station.obs_time ? ago(station.obs_time) : ''
		]
			.filter(Boolean)
			.join(' · ')
	);
	const sinceWords = {
		today: 'snowing today',
		thawed: 'above freezing since',
		cold: 'below freezing since'
	};
</script>

<section class="card hero" aria-labelledby="what-h">
	<div class="top">
		<h2 id="what-h" class="eyebrow">
			{away ? 'At the nearest snow station' : 'What happened'} · {when}
		</h2>
		<span class="meta">{metaLine}</span>
	</div>
	{#if away && fit?.note}<p class="away">{fit.note}</p>{/if}

	<div class="lead">
		<div class="bignum">
			<span class="num big">{roughSnow(big, units)}<small>{c.snowUnit}</small></span>
			<span class="label">new snow</span>
		</div>
		<p class="idea">{title}</p>
	</div>

	<div class="tiles">
		<div class="tile">
			{#if read.hasDepth}
				<strong class="num">{roughSnow(read.depth_cm, units)} {c.snowUnit}</strong>
				<span class="tl">on the ground</span>
				{#if change}<span class="sub">{change}</span>{/if}
			{:else}
				<strong class="num">{roughWater(station.swe_mm, units)}</strong>
				<span class="tl">snow water</span>
				<span class="sub">no depth sensor</span>
			{/if}
		</div>
		{#if storm?.water_mm !== null && storm?.water_mm !== undefined}
			<div class="tile">
				<strong class="num">{roughWater(storm.water_mm, units)}</strong>
				<span class="tl">of water</span>
				<span class="sub">snow and rain</span>
			</div>
		{/if}
		{#if last}
			<div class="tile">
				<strong class="num">{last.day}</strong>
				<span class="tl">last snow</span>
				{#if last.since}<span class="sub">{sinceWords[last.since]}</span>{/if}
			</div>
		{:else if read.new7 !== null}
			<div class="tile">
				<strong class="num">{snowNum(read.new7, units)} {c.snowUnit}</strong>
				<span class="tl">this week</span>
			</div>
		{/if}
	</div>

	<WeekStrip days={read.days} {forecasts} {units} {today} />
</section>

<style>
	.hero {
		display: grid;
		gap: 18px;
	}
	.away {
		margin: -8px 0 0;
		padding: 10px 14px;
		border-radius: var(--radius-sm);
		background: var(--surface-2);
		font-size: var(--fs-sm);
		font-weight: 600;
	}
	.top {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		justify-content: space-between;
		gap: 4px 16px;
	}
	.top h2 {
		margin: 0;
	}
	.meta {
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.lead {
		display: grid;
		gap: 4px;
	}
	.bignum {
		display: flex;
		align-items: baseline;
		flex-wrap: wrap;
		gap: 4px 12px;
	}
	.big {
		font-size: 4rem;
		font-weight: 800;
		line-height: 1;
		letter-spacing: -0.04em;
	}
	.big small {
		margin-left: 6px;
		font-size: var(--fs-2xl);
		font-weight: 700;
		letter-spacing: 0;
	}
	.label {
		font-size: var(--fs-lg);
		font-weight: 600;
		color: var(--text-2);
	}
	.idea {
		margin: 0;
		font-size: var(--fs-xl);
		font-weight: 700;
		line-height: 1.25;
	}
	.tiles {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(92px, 1fr));
		gap: 8px;
	}
	.tile {
		display: flex;
		flex-direction: column;
		gap: 1px;
		min-width: 0;
		padding: 12px 14px;
		border-radius: var(--radius-sm);
		background: var(--surface-2);
	}
	.tile strong {
		font-size: var(--fs-2xl);
		font-weight: 700;
		line-height: 1.15;
		white-space: nowrap;
	}
	.tl {
		font-size: var(--fs-xs);
		font-weight: 600;
		color: var(--text-2);
	}
	.sub {
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	@media (max-width: 640px) {
		.big {
			font-size: var(--fs-5xl);
		}
		.tile {
			padding: 10px 12px;
		}
		.tile strong {
			font-size: var(--fs-lg);
		}
		.idea {
			font-size: var(--fs-lg);
		}
	}
</style>
