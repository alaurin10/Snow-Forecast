<!-- One saved location: its forecast loads here, then LocationView shows it (one view per
     location, so nothing from the last one lingers), with its trend, scorecard, what's
     nearby and its avalanche forecast loaded alongside. A newer forecast is swapped in where
     the old one is shown, so a page left open stays current. -->
<script lang="ts">
	import { page } from '$app/state';
	import { resolve } from '$app/paths';
	import {
		ApiError,
		getAvalanche,
		getNearby,
		getSnapshot,
		getTrend,
		getVerification
	} from '../../../lib/api';
	import type { Snapshot } from '../../../lib/types.gen';
	import LocationView from '../../../lib/components/LocationView.svelte';
	import LocationSkeleton from '../../../lib/components/LocationSkeleton.svelte';
	import ErrorNote from '../../../lib/components/ErrorNote.svelte';
	import { friendlyError } from '../../../lib/errors';
	import { forecasts } from '../../../lib/forecasts.svelte';

	const id = $derived(page.params.id ?? '');
	let snap = $state.raw<Snapshot | null>(null);
	let shownId = $state('');
	let loading = $state(true);
	let error = $state<string | null>(null);
	let notFound = $state(false);
	let retry = $state(0);

	function show(at: string, s: Snapshot) {
		snap = s;
		shownId = at;
		error = null;
		notFound = false;
	}

	$effect(() => {
		const current = id;
		void retry; // the Retry button runs this again
		// Answers for a location we've already left must not land on this one.
		let live = true;
		snap = null;
		loading = true;
		error = null;
		notFound = false;
		getSnapshot(current)
			.then((s) => live && show(current, s))
			.catch((e: Error) => {
				if (!live) return;
				notFound = e instanceof ApiError && e.status === 404;
				error = notFound ? null : friendlyError(e);
			})
			.finally(() => live && (loading = false));
		return () => (live = false);
	});

	// The overview is checked every few minutes and says which run each forecast is from: a
	// newer one is fetched and swapped in. Once per check, as an old saved copy may be all
	// there is. One that failed to load, or whose first run hadn't finished, comes this way.
	const have = $derived(shownId === id ? (snap?.run_id ?? 0) : 0);
	const newest = $derived(forecasts.rows?.find((r) => r.id === id)?.run_id ?? 0);
	$effect(() => {
		void forecasts.checks;
		const [current, mine] = [id, have];
		if (loading || newest <= mine) return;
		let live = true;
		getSnapshot(current, { fresh: true })
			.then((s) => live && (s.run_id ?? 0) > mine && show(current, s))
			.catch(() => {});
		return () => (live = false);
	});
	// The shape stood in for the page for a moment (not a forecast that was already here).
	let waited = $state(false);
	$effect(() => {
		if (snap) return;
		waited = false;
		const t = setTimeout(() => (waited = true), 150);
		return () => clearTimeout(t);
	});
</script>

<svelte:head
	><title>{snap ? `${snap.location.name} · Snow Watch` : 'Snow Watch'}</title></svelte:head
>

{#if notFound}
	<div class="card">
		<h1 class="nf">No forecast here</h1>
		<p class="muted">
			This location doesn’t exist, or its first forecast hasn’t finished yet (that takes a few
			minutes after it’s added).
		</p>
		<a class="btn" href={resolve('/')}>All locations</a>
	</div>
{:else if error}
	<ErrorNote message={error} onretry={() => retry++}>
		<a href={resolve('/')}>All locations</a>
	</ErrorNote>
{:else if !snap || shownId !== id}
	{@const known = forecasts.of(id)}
	<LocationSkeleton
		place
		name={known?.name}
		avalanche={known?.kind === 'backcountry'}
		alert={forecasts.alertAt(id)}
		backHref={resolve('/')}
		backLabel="All locations">Loading…</LocationSkeleton
	>
{:else}
	{#key shownId}
		<LocationView
			bind:snap
			id={shownId}
			refresh={() => getSnapshot(shownId, { fresh: true })}
			loadTrend={(fresh) => getTrend(shownId, fresh)}
			loadVerification={(fresh) => getVerification(shownId, fresh)}
			loadNearby={(fresh) => getNearby(shownId, fresh)}
			loadAvalanche={() => getAvalanche().then((all) => all[shownId] ?? null)}
			still={waited}
			openPeriod={page.url.searchParams.get('period')}
			mapHref="{resolve('/map')}?loc={encodeURIComponent(shownId)}"
			compareHref="{resolve('/compare')}?loc={encodeURIComponent(shownId)}&add=1"
		/>
	{/key}
{/if}

<style>
	.nf {
		font-size: var(--fs-lg);
		margin: 0 0 6px;
	}
</style>
