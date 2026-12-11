<!--
  The Observed tab: what happened over the last few days, as one page to scroll
  (docs/OBSERVED-REDESIGN-PLAN.md). The forecast chart's own view of the past at the band
  picked at the top of the page (its ranges and timeline included), every elevation by
  day with the snow on the ground, what nearby stations measured, each as itself, and the
  snow station's snowpack this season against its median. A section with nothing to show
  isn't shown.
-->
<script lang="ts">
	import type { BandOut, NearbyOut, Snapshot } from '../types.gen';
	import type { UnitSystem } from '../units';
	import { dateOf, hourOf } from '../time';
	import ForecastChart from '../charts/ForecastChart.svelte';
	import type { Metric } from '../charts/forecast';
	import { stationRead } from './read';
	import { stationCards } from './stations';
	import ByElevation from './ByElevation.svelte';
	import Stations from './Stations.svelte';
	import SnowpackDetail from './SnowpackDetail.svelte';
	import SeasonChart from './SeasonChart.svelte';

	interface Props {
		snap: Snapshot;
		/** The band picked at the top of the page, and picking another. */
		band?: BandOut;
		onband?: (band: string) => void;
		nearby: NearbyOut | null;
		units: UnitSystem;
		/** A spot (a point tapped on the map): it shows only its own elevation. */
		spot?: boolean;
		width?: number;
	}

	let { snap, band = undefined, onband, nearby, units, spot = false, width }: Props = $props();
	const shown = $derived(band ?? snap.bands[1] ?? snap.bands[0]);
	const hasPast = $derived(!!shown?.past?.t.length);
	const hasTable = $derived(snap.bands.some((b) => !!b.past?.t.length || !!b.past_depth?.length));
	let metric = $state<Metric>('precip');
	/** The chart's range: all five days to start with. */
	let range = $state(5);
	let startMs = $state<number | null>(null);
	let hoverT = $state<string | null>(null);
	const station = $derived(snap.snotel ?? null);
	const read = $derived(station ? stationRead(station, units) : null);
	const cards = $derived(
		stationCards(
			snap.bands,
			snap.now,
			snap.on_mountain ?? [],
			station,
			(nearby?.stations ?? []).map((s) => ({ station: s.station, distance_km: s.distance_km }))
		)
	);
	/** A day tapped in the table: the chart's window moves to it and reads its middle (or
	 *  its last hour so far). */
	function readDay(b: string, date: string) {
		onband?.(b);
		const pick = snap.bands.find((x) => x.band === b) ?? shown;
		const ts = [...(pick.past?.t ?? []), ...pick.hourly.t.filter((t) => t <= snap.now)];
		const day = ts.filter((t) => dateOf(t) === date);
		// The window starts at that day (the chart keeps it within the days it has).
		if (day[0]) startMs = Date.parse(day[0]);
		hoverT = day.find((t) => hourOf(t) === 12) ?? day.at(-1) ?? hoverT;
	}
</script>

<div class="stackcol">
	{#if hasPast && shown}
		<section class="card chartcard">
			<ForecastChart
				band={shown}
				bands={snap.bands}
				{units}
				pastDays
				bind:metric
				bind:hoverT
				bind:range
				bind:startMs
			/>
		</section>
	{/if}
	{#if hasTable}
		<ByElevation
			bands={spot ? [shown] : snap.bands}
			now={snap.now}
			{units}
			picked={shown.band}
			onpick={readDay}
		/>
	{/if}
	<Stations {cards} now={snap.now} {units}>
		{#snippet detail()}
			{#if read}<SnowpackDetail {read} {units} {width} />{/if}
		{/snippet}
	</Stations>
	{#if station?.season}
		<SeasonChart season={station.season} name={station.name ?? station.triplet} {units} />
	{/if}
</div>

<style>
	.stackcol {
		display: grid;
		gap: 16px;
	}
	.chartcard {
		padding: 18px 20px 16px;
	}
	@media (max-width: 640px) {
		.stackcol {
			gap: 12px;
		}
		.chartcard {
			padding: 12px 10px;
		}
	}
</style>
