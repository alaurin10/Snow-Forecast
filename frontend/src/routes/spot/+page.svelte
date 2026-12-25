<!-- A spot: the full forecast for any point in the US or Canada, made now on the server
     (docs/OPEN-METEO-PLAN.md, milestone 2), at /spot?lat=…&lon=… (shareable). The same
     page a saved location has (LocationView), without its history: no trend, scorecard
     or webcams. A cold area can take ~10 s, so the page's shape shows while it's made. -->
<script lang="ts">
	import { untrack } from 'svelte';
	import { page } from '$app/state';
	import { resolve } from '$app/paths';
	import { ApiError, getMe, getSpot, getSpotNearby, spotQuery } from '../../lib/api';
	import type { NearbyOut, Snapshot } from '../../lib/types.gen';
	import LocationView from '../../lib/components/LocationView.svelte';
	import LocationSkeleton from '../../lib/components/LocationSkeleton.svelte';
	import ErrorNote from '../../lib/components/ErrorNote.svelte';
	import { friendlyError } from '../../lib/errors';
	import { rememberSpot } from '../../lib/recentSpots';
	import { keepSpot } from '../../lib/map/lastView';
	import { spotTitle } from '../../lib/spotname';
	import { prefs } from '../../lib/prefs.svelte';
	import { visibleInterval } from '../../lib/visibleInterval';

	const num = (v: string | null) => (v === null || v.trim() === '' ? NaN : Number(v));
	const lat = $derived(num(page.url.searchParams.get('lat')));
	const lon = $derived(num(page.url.searchParams.get('lon')));
	const valid = $derived(
		Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180
	);
	const key = $derived(valid ? spotQuery(lat, lon) : '');
	const coords = $derived(
		valid
			? `${Math.abs(lat).toFixed(3)}° ${lat >= 0 ? 'N' : 'S'}, ${Math.abs(lon).toFixed(3)}° ${lon >= 0 ? 'E' : 'W'}`
			: ''
	);

	let snap = $state.raw<Snapshot | null>(null);
	let shown = $state('');
	let error = $state<string | null>(null);
	let outside = $state(false);
	let retry = $state(0);
	let owner = $state(false);
	// Seconds spent making it, shown while it's made (a new area takes a while), and whether
	// its shape was on screen meanwhile (one that's already here takes no time).
	let waited = $state(0);
	let shape = $state(false);
	$effect(() => {
		if (snap && shown === key) return;
		if (error) return;
		waited = 0;
		shape = false;
		const t0 = Date.now();
		const seen = setTimeout(() => (shape = true), 150);
		const tick = setInterval(() => (waited = Math.floor((Date.now() - t0) / 1000)), 1000);
		return () => {
			clearTimeout(seen);
			clearInterval(tick);
		};
	});

	$effect(() => {
		getMe()
			.then((m) => (owner = m.is_owner))
			.catch(() => {});
	});

	$effect(() => {
		const k = key;
		void retry;
		let live = true;
		snap = null;
		error = null;
		outside = false;
		if (!k) {
			error = 'This link is missing the spot’s coordinates.';
			return;
		}
		const [a, b] = [lat, lon];
		getSpot(a, b)
			.then((s) => {
				if (!live) return;
				snap = s;
				shown = k;
				// The map shows this spot's panel again when it's next opened (Back).
				keepSpot({ lat: a, lon: b });
				if (s.spot)
					rememberSpot({
						lat: s.spot.lat,
						lon: s.spot.lon,
						name: spotTitle(s, prefs.units),
						elev_m: s.spot.elev_m
					});
			})
			.catch((e: Error) => {
				if (!live) return;
				outside = e instanceof ApiError && e.status === 422;
				error = outside ? e.message : spotError(e);
			});
		return () => (live = false);
	});

	function spotError(e: Error): string {
		if (e instanceof ApiError && e.status === 503 && e.message !== 'offline')
			return 'A forecast for this spot can’t be made right now: the forecast server isn’t answering, or this site doesn’t offer forecasts anywhere. Try again in a minute.';
		if (e instanceof ApiError && e.status === 429)
			return 'Too many new spots just now. Wait a few seconds and try again.';
		return friendlyError(e);
	}

	// Left open, it looks for a newer forecast every hour and swaps it in.
	$effect(() => {
		const [k, a, b] = [key, lat, lon];
		if (!k) return;
		let live = true;
		const stop = visibleInterval(() => {
			if (!untrack(() => snap)) return;
			getSpot(a, b, { fresh: true })
				.then((s) => live && s.generated_at !== snap?.generated_at && (snap = s))
				.catch(() => {});
		}, 3600_000);
		return () => {
			live = false;
			stop();
		};
	});

	// What's nearby is asked for once and feeds both the Observed and Backcountry tabs; again
	// when the page asks for something fresher.
	let nearbyFor = '';
	let nearbyAt = 0;
	let nearbyP: Promise<NearbyOut> | null = null;
	const nearby = (fresh: boolean) => {
		// Both tabs' asks come together: the second one takes the first one's answer.
		if (!nearbyP || nearbyFor !== shown || (fresh && Date.now() - nearbyAt > 60_000)) {
			nearbyFor = shown;
			nearbyAt = Date.now();
			nearbyP = getSpotNearby(lat, lon, fresh);
		}
		return nearbyP;
	};
	const mapHref = $derived(
		snap?.spot ? `${resolve('/map')}?lat=${snap.spot.lat}&lon=${snap.spot.lon}` : resolve('/map')
	);
	// The owner can keep a spot as a location: Manage's zone form, with the spot as its mid
	// pin, to place the low and high points.
	const saveHref = $derived.by(() => {
		const s = snap;
		if (!s?.spot) return '';
		const q = new URLSearchParams({
			spot: `${s.spot.lat},${s.spot.lon}`,
			name: spotTitle(s, prefs.units)
		});
		return `${resolve('/admin')}?${q}`;
	});
</script>

<svelte:head
	><title>{snap ? `${spotTitle(snap, prefs.units)} · Snow Watch` : 'A spot · Snow Watch'}</title
	></svelte:head
>

{#snippet saveAction()}
	{#if owner && saveHref}
		<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved above -->
		<a class="pill glass savelink" href={saveHref} title="Keep this spot as a saved location">
			<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"
				><path d="M6 3h12v18l-6-4-6 4z" /></svg
			>
			Save as location
		</a>
	{/if}
{/snippet}

{#if error}
	{#if outside}
		<div class="card">
			<h1 class="nf">No forecast here</h1>
			<p class="muted">{error}.</p>
			<a class="btn" href={resolve('/map')}>Back to the map</a>
		</div>
	{:else}
		<ErrorNote message={error} onretry={key ? () => retry++ : undefined}>
			<a href={resolve('/map')}>Back to the map</a>
		</ErrorNote>
	{/if}
{:else if !snap || shown !== key}
	<!-- The page's own shape while it's made (the same as app.html's first paint). -->
	<LocationSkeleton {coords} avalanche backHref={resolve('/map')} backLabel="Back to the map"
		>Making a forecast…<span class="num wait">{waited >= 3 ? `${waited} s` : ''}</span
		></LocationSkeleton
	>
{:else}
	{#key shown}
		<LocationView
			bind:snap
			id={snap.location.id}
			refresh={() => getSpot(lat, lon, { fresh: true })}
			loadNearby={nearby}
			loadAvalanche={(fresh) => nearby(fresh).then((n) => n.avalanche ?? null)}
			still={shape}
			{mapHref}
			backHref={mapHref}
			backLabel="Back to the map"
			actions={owner ? saveAction : undefined}
		/>
	{/key}
{/if}

<style>
	.nf {
		font-size: var(--fs-lg);
		margin: 0 0 6px;
	}
	.wait {
		display: inline-block;
		min-width: 3.2em;
		margin-left: 0.4em;
		text-align: right;
	}
	.savelink {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		padding: 6px 14px 6px 12px;
		border-radius: 999px;
		font-size: var(--fs-sm);
		font-weight: 500;
		color: var(--text);
		text-decoration: none;
		white-space: nowrap;
	}
	.savelink:hover {
		background-color: var(--hover);
	}
	.savelink svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 1.9;
		stroke-linejoin: round;
	}
</style>
