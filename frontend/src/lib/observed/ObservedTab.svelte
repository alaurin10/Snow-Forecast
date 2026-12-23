<!--
  The Observed tab: what happened over the last five days, measured (docs/OBSERVED-BOARD.md).
  The stations on the mountain and near it, in a table and on one large chart; the wind up
  high; the layers those days left; and the snowpack this season against its median. Nothing
  here is an estimate.
-->
<script lang="ts">
	import type { BandOut, NearbyOut, Snapshot } from '../types.gen';
	import type { UnitSystem } from '../units';
	import Board from './Board.svelte';
	import Layers from './Layers.svelte';
	import WindChart from './WindChart.svelte';
	import SeasonChart from './SeasonChart.svelte';
	import { pits } from './board';

	interface Props {
		snap: Snapshot;
		/** The band picked at the top of the page: the station nearest it in height is lit. */
		band?: BandOut;
		nearby: NearbyOut | null;
		/** The stations are still on their way: the tab waits for them, so nothing it already
		 *  shows is pushed down. */
		waiting?: boolean;
		units: UnitSystem;
		/** A spot (a point tapped on the map), whose name isn't in its stations'. */
		spot?: boolean;
	}

	let { snap, band = undefined, nearby, waiting = false, units, spot = false }: Props = $props();
	const board = $derived(nearby?.board ?? null);
	const place = $derived(spot ? '' : snap.location.name);
	const holes = $derived(board ? pits(board, place) : []);
	const station = $derived(snap.snotel ?? null);

	// --- The hour pointed at, on either chart: both read it ---
	let hour = $state<number | null>(null);
	/** Read by keyboard: put away when the focus moves on. A finger's stays to be read. */
	let keyed = false;
	function onhour(k: number | null, by: 'pointer' | 'key') {
		if (k === null && by === 'key' && !keyed) return;
		keyed = by === 'key' && k !== null;
		hour = k;
	}
	function outside(e: PointerEvent) {
		if (hour !== null && !(e.target as Element).closest?.('[role=slider]')) hour = null;
	}
</script>

<svelte:window onpointerdown={outside} />

<div class="stackcol">
	{#if waiting}
		<section class="card none" aria-busy="true"><h2>Last 5 days</h2></section>
	{:else}
		{#if board}
			<Board
				{board}
				{place}
				{units}
				elev_m={spot ? null : (band?.elev_m ?? null)}
				{hour}
				{onhour}
			/>
			{#if board.wind}
				<WindChart
					wind={board.wind}
					{place}
					dates={board.dates}
					now={board.now}
					{units}
					{hour}
					{onhour}
				/>
			{/if}
			{#if holes.length}<Layers pits={holes} dates={board.dates} {units} />{/if}
		{:else}
			<section class="card none">
				<h2>Last 5 days</h2>
				<p>No stations nearby</p>
			</section>
		{/if}
		{#if station?.season}
			<SeasonChart season={station.season} name={station.name ?? station.triplet} {units} />
		{/if}
	{/if}
</div>

<style>
	.stackcol {
		display: grid;
		gap: 16px;
	}
	.none {
		min-height: 240px;
	}
	.none p {
		margin: 70px 0 0;
		text-align: center;
		color: var(--text-3);
	}
	@media (max-width: 640px) {
		.stackcol {
			gap: 12px;
		}
	}
</style>
