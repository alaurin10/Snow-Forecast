<!--
  The Observed tab: what happened over the last seven days, as one page to scroll
  (docs/OBSERVED-REDESIGN-PLAN.md). The estimate at the band picked at the top of the page,
  every elevation by day with the snow on the ground, then what nearby stations measured,
  each as itself, and field reports. A section with nothing to show isn't shown.
-->
<script lang="ts">
	import type { BandOut, NearbyOut, Snapshot } from '../types.gen';
	import type { UnitSystem } from '../units';
	import { hourOf } from '../time';
	import { stationRead } from './read';
	import { stationCards } from './stations';
	import PastWeek from './PastWeek.svelte';
	import ByElevation from './ByElevation.svelte';
	import Stations from './Stations.svelte';
	import SnowpackDetail from './SnowpackDetail.svelte';
	import FieldReports from './FieldReports.svelte';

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
	let readSlot = $state<number | null>(null);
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
			pack={shown.band === 'mid' ? (snap.snowpack ?? null) : null}
			bind:read={readSlot}
		/>
	{/if}
	{#if hasTable}
		<ByElevation
			bands={spot ? [shown] : snap.bands}
			now={snap.now}
			{units}
			picked={shown.band}
			onpick={(b, day) => {
				onband?.(b);
				readSlot = Math.min(6 * 24 + hourOf(snap.now), day * 24 + 12);
			}}
		/>
	{/if}
	<Stations {cards} {units}>
		{#snippet detail()}
			{#if read}<SnowpackDetail {read} {units} {width} />{/if}
		{/snippet}
	</Stations>
	{#if showReports && nearby}
		<FieldReports data={nearby} {units} />
	{/if}
</div>

<style>
	.stackcol {
		display: grid;
		gap: 16px;
	}
	@media (max-width: 640px) {
		.stackcol {
			gap: 12px;
		}
	}
</style>
