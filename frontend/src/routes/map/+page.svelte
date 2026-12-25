<script lang="ts">
	import ErrorNote from '../../lib/components/ErrorNote.svelte';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { forecasts } from '../../lib/forecasts.svelte';
	import { prefs } from '../../lib/prefs.svelte';
	import { savedAreas } from '../../lib/offlineMaps';
	import MapView from '../../lib/components/MapView.svelte';
	import type { OverviewRow } from '../../lib/types.gen';

	// Start downloading the map's code alongside the overview, not after it (MapView
	// imports the same modules, so it finds them loaded or on their way).
	void import('maplibre-gl');
	void import('maplibre-contour');

	// No connection and no recent copy: still open the map on the areas saved for offline
	// use, with no forecast numbers, until the forecasts come.
	const saved = $derived(
		forecasts.error
			? Object.values(savedAreas()).map(
					(a) =>
						({
							id: a.id,
							name: a.name,
							lat: a.lat,
							lon: a.lon,
							next5_cm: null
						}) as unknown as OverviewRow
				)
			: []
	);
	const rows = $derived(forecasts.rows ?? (saved.length ? saved : null));

	const href = (id: string) => resolve('/location/[id]', { id });
	// From a location's Map button (/map?loc=<id>): open on that location.
	const focus = $derived(page.url.searchParams.get('loc'));
	// From a spot's Map button (/map?lat=…&lon=…): open on that point.
	const focusPoint = $derived.by(() => {
		const lat = Number(page.url.searchParams.get('lat') ?? NaN);
		const lon = Number(page.url.searchParams.get('lon') ?? NaN);
		return Number.isFinite(lat) && Number.isFinite(lon) ? { lat, lon } : null;
	});
</script>

<svelte:head><title>Map · Snow Watch</title></svelte:head>

<h1>Map</h1>

{#if rows}
	<MapView {rows} units={prefs.units} {href} {focus} {focusPoint} radar />
{:else if forecasts.error}
	<ErrorNote message={forecasts.error} onretry={() => forecasts.retry()} />
{:else}
	<p class="loading glass" aria-live="polite">Loading…</p>
{/if}

<style>
	/* The map fills the window; the title is for screen readers. */
	h1 {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip-path: inset(50%);
		margin: 0;
	}
</style>
