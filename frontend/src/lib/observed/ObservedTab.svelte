<!--
  The Observed tab: what actually happened, as one page to scroll
  (docs/OBSERVED-REDESIGN-PLAN.md). It leads with the last seven days at the band picked
  at the top of the page, then every elevation on one grid ending today. A snow station on
  the mountain follows with its last 30 days and how the forecast did there. One off the mountain (another valley, or far below the lifts)
  speaks only for its own spot: its cards fold away under its name and where it is. Then
  the nearby stations by height, the models' snowpack and field reports. A card with
  nothing to show yet isn't shown.
-->
<script lang="ts">
	import type { LoadState } from '../load';
	import type { BandOut, NearbyOut, Snapshot, VerificationOut } from '../types.gen';
	import { distance, elevation, type UnitSystem } from '../units';
	import { dateOf } from '../time';
	import { stationRead, stormOf } from './read';
	import { snowStation } from './grid';
	import { stationFit } from './mountain';
	import WeekGrid from './WeekGrid.svelte';
	import PastWeek from './PastWeek.svelte';
	import ForecastCheck from './ForecastCheck.svelte';
	import SnowpackDetail from './SnowpackDetail.svelte';
	import MeasuredVsForecast from './MeasuredVsForecast.svelte';
	import NearbyStations from './NearbyStations.svelte';
	import FieldReports from './FieldReports.svelte';
	import ModelSnowpack from './ModelSnowpack.svelte';

	interface Props {
		snap: Snapshot;
		/** The band picked at the top of the page. */
		band?: BandOut;
		scores: VerificationOut | null;
		scoresLoad?: LoadState;
		nearby: NearbyOut | null;
		nearbyLoad?: LoadState;
		units: UnitSystem;
		/** A spot (a point tapped on the map): it never has a snow station of its own. */
		spot?: boolean;
		width?: number;
	}

	let {
		snap,
		band = undefined,
		scores,
		scoresLoad = 'ready',
		nearby,
		nearbyLoad = 'ready',
		units,
		spot = false,
		width
	}: Props = $props();
	const shown = $derived(band ?? snap.bands[1] ?? snap.bands[0]);
	const hasPast = $derived(!!shown?.past?.t.length);
	let readSlot = $state<number | null>(null);
	const station = $derived(snap.snotel ?? null);
	const today = $derived(dateOf(snap.now));
	const read = $derived(station ? stationRead(station, units) : null);
	const storm = $derived(read ? stormOf(read.days, today) : null);
	const mountain = $derived(snap.on_mountain ?? []);
	const fit = $derived(station ? stationFit(station, snap.bands, units) : undefined);
	// The snow station speaks for the resort when it's on the mountain; otherwise its cards
	// fold away under its name.
	const ownStation = $derived(
		!!station && !!read && (fit?.onMountain || mountain.some((m) => m.id === station.triplet))
	);
	// The grid's stations: the snow station joins them when it speaks for the resort.
	const gridStations = $derived(
		station && ownStation && !mountain.some((m) => m.id === station.triplet)
			? [...mountain, snowStation(station, snap.bands)]
			: mountain
	);
	// The grid, where there's anything to put on it: a station on the mountain, or the
	// past hours' estimate at the elevations.
	const gridShown = $derived(gridStations.length > 0 || snap.bands.some((b) => !!b.past?.t.length));
	const nearestSummary = $derived.by(() => {
		if (!station) return '';
		const parts = [`Nearest snow station: ${station.name ?? station.triplet}`];
		if (station.elev_m != null) parts.push(elevation(station.elev_m, units));
		if (station.distance_km != null) parts.push(`${distance(station.distance_km, units)} away`);
		return parts.join(' · ');
	});
	const checkDates = $derived(
		storm ? storm.days.map((d) => d.date) : (read?.days.slice(-7).map((d) => d.date) ?? [])
	);
	// The forecast checks, once there's something to show (or while it loads).
	const scoresShown = $derived(
		scoresLoad !== 'ready' || (!!scores && (scores.pairs.length > 0 || scores.rows.length > 0))
	);
	const nearbyShown = $derived(nearbyLoad !== 'ready' || (nearby?.stations.length ?? 0) > 0);
	// Avalanche Canada's reports cover Canada: elsewhere the card shows only when one is close.
	const showReports = $derived(
		!!nearby &&
			(nearby.reports.length > 0 || (snap.location.country === 'CA' && !!nearby.reports_at))
	);
</script>

<div class="stackcol">
	{#if hasPast && shown}
		<PastWeek
			band={shown}
			now={snap.now}
			{units}
			pack={snap.snowpack ?? null}
			bind:read={readSlot}
		/>
	{/if}
	{#if gridShown}
		<WeekGrid bands={snap.bands} stations={gridStations} {today} {units} {spot} />
	{:else if !station}
		<section class="card" aria-labelledby="what-h">
			<h2 id="what-h">Last 7 days on the mountain</h2>
			<p class="muted small">
				{spot
					? 'A point on the map has no station of its own, and no estimate yet.'
					: 'No station reports from this mountain yet, and no estimate yet.'}
			</p>
		</section>
	{/if}

	{#snippet stationCards()}
		{#if station && read}
			{#if scoresShown}
				<ForecastCheck
					data={scores}
					dates={checkDates}
					when={storm ? storm.since : 'last 7 days'}
					{units}
					load={scoresLoad}
				/>
			{/if}
			<SnowpackDetail {read} {units} {width} />
			{#if scoresShown}<MeasuredVsForecast data={scores} {units} load={scoresLoad} {width} />{/if}
		{/if}
	{/snippet}

	{#if ownStation}
		{@render stationCards()}
	{:else if station && read}
		<details class="nearest">
			<summary class="card">
				<span>{nearestSummary}</span>
				<span class="muted small">{fit?.note ?? ''}</span>
			</summary>
			<div class="stackcol inner">{@render stationCards()}</div>
		</details>
	{/if}

	{#if nearbyShown}
		<NearbyStations
			data={nearby}
			load={nearbyLoad}
			bands={snap.bands}
			own={station?.triplet ?? null}
			{units}
			{width}
		/>
	{/if}
	<ModelSnowpack {snap} {units} />
	{#if showReports && nearby}
		<FieldReports data={nearby} {units} />
	{/if}
</div>

<style>
	.stackcol {
		display: grid;
		gap: 16px;
	}
	.small {
		font-size: var(--fs-sm);
	}
	.nearest summary {
		display: grid;
		gap: 4px;
		cursor: pointer;
		list-style: none;
		font-weight: 700;
	}
	.nearest summary::-webkit-details-marker {
		display: none;
	}
	.nearest summary > span:first-child::before {
		content: '▸ ';
		color: var(--text-3);
	}
	.nearest[open] summary > span:first-child::before {
		content: '▾ ';
	}
	.nearest summary .muted {
		font-weight: 500;
	}
	.inner {
		margin-top: 16px;
	}
	@media (max-width: 640px) {
		.stackcol {
			gap: 12px;
		}
		.inner {
			margin-top: 12px;
		}
	}
</style>
