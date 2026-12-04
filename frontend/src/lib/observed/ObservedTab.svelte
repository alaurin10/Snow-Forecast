<!--
  The Observed tab: what actually happened, as one page to scroll. Where the resort has
  weather stations of its own (config/resort-stations.yaml), what they measured leads, and
  the storm timeline follows the one that measures snow. A snow station off the mountain
  (another valley, or far below the lifts) says so and where it is: it speaks only for its
  own spot (docs/OBSERVED-PLAN.md). First the answers, in
  big numbers and a few words: what the snow station measured (the storm's new snow, the
  ground, the last seven days beside the forecast), the storm day by day, the snow now
  at each elevation (an estimate, with the latest field report), and how the forecast
  did. Then the detail: hour by hour over the last two days, the station's last 30 days,
  the forecast checked day by day, snow by elevation, the models' snowpack and field
  reports.
-->
<script lang="ts">
	import type { LoadState } from '../load';
	import type { BandOut, NearbyOut, Snapshot, VerificationOut } from '../types.gen';
	import { roughSnow } from '../confidence';
	import { converters, distance, elevation, type UnitSystem } from '../units';
	import ForecastChart from '../charts/ForecastChart.svelte';
	import { dateOf } from '../time';
	import { forecastByDate, roughWater, stationRead, stormOf, stormSteps } from './read';
	import { mountainDays, stationFit, timelineStation } from './mountain';
	import OnMountain from './OnMountain.svelte';
	import WhatHappened from './WhatHappened.svelte';
	import StormTimeline from './StormTimeline.svelte';
	import SnowNow from './SnowNow.svelte';
	import ForecastCheck from './ForecastCheck.svelte';
	import SnowpackDetail from './SnowpackDetail.svelte';
	import MeasuredVsForecast from './MeasuredVsForecast.svelte';
	import NearbyStations from './NearbyStations.svelte';
	import FieldReports from './FieldReports.svelte';
	import ModelSnowpack from './ModelSnowpack.svelte';

	interface Props {
		snap: Snapshot;
		/** The elevation picked on the page (the past chart shows it); mid without one. */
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
		band,
		scores,
		scoresLoad = 'ready',
		nearby,
		nearbyLoad = 'ready',
		units,
		spot = false,
		width
	}: Props = $props();
	const c = $derived(converters(units));
	const station = $derived(snap.snotel ?? null);
	const shown = $derived(band ?? snap.bands[1]);
	const info = $derived(snap.past_info ?? null);
	const today = $derived(dateOf(snap.now));
	const read = $derived(station ? stationRead(station, units) : null);
	const storm = $derived(read ? stormOf(read.days, today) : null);
	const mountain = $derived(snap.on_mountain ?? []);
	const fit = $derived(station ? stationFit(station, snap.bands, units) : undefined);
	// The snow station is one of the mountain's own: its card (hourly depth, what fell) leads,
	// and the others follow as "More stations on the mountain".
	const ownLeads = $derived(!!station && !!read && mountain.some((m) => m.id === station.triplet));
	const others = $derived(ownLeads ? mountain.filter((m) => m.id !== station?.triplet) : mountain);
	// The storm timeline: from a station on the mountain that measures snow, else the
	// snow station, always saying which and how high. The snow station's own days carry
	// its water too, so where it's the one chosen, they're used.
	const follow = $derived.by(() => {
		const st = timelineStation(mountain);
		return st && ownLeads && st.id === station?.triplet ? null : st;
	});
	const steps = $derived.by(() => {
		if (follow) {
			const days = mountainDays(follow);
			return stormSteps(days, stormOf(days, today), today, units, { water: false });
		}
		return read ? stormSteps(read.days, storm, today, units) : [];
	});
	const stepsWhere = $derived.by(() => {
		const at = follow ?? station;
		if (!at) return '';
		const parts = [`At ${at.name ?? station?.triplet}`, elevation(at.elev_m, units)];
		if (!follow && fit && !fit.onMountain && station?.distance_km != null)
			parts.push(`${distance(station.distance_km, units)} from the resort`);
		return parts.join(' · ');
	});
	const forecasts = $derived(forecastByDate(scores));
	const checkDates = $derived(
		storm ? storm.days.map((d) => d.date) : (read?.days.slice(-7).map((d) => d.date) ?? [])
	);
	// The newest field report nearby, if it's from the last four days.
	const latest = $derived.by(() => {
		const all = [...(nearby?.reports ?? [])].sort((a, b) =>
			b.report.time.localeCompare(a.report.time)
		);
		const r = all[0];
		if (!r) return null;
		const age = (Date.parse(snap.now) - Date.parse(r.report.time)) / 86_400_000;
		return age <= 4 ? r : null;
	});
	// No station: the past hours' snow at the elevation shown, as an estimate.
	const pastSnow = $derived(
		shown?.past?.t.length ? shown.past.snow_cm.reduce<number>((a, v) => a + (v ?? 0), 0) : null
	);
	const pastRain = $derived(
		shown?.past?.t.length ? shown.past.rain_mm.reduce<number>((a, v) => a + (v ?? 0), 0) : 0
	);
	// Avalanche Canada's reports cover Canada: elsewhere the card shows only when one is close.
	const showReports = $derived(
		!!nearby &&
			(nearby.reports.length > 0 || (snap.location.country === 'CA' && !!nearby.reports_at))
	);
</script>

<div class="stackcol">
	{#if others.length && !ownLeads}
		<OnMountain stations={others} bands={snap.bands} {today} {units} />
	{:else if station && read}
		<WhatHappened {station} {read} {forecasts} {today} {units} {fit} />
	{:else}
		<section class="card nostation" aria-labelledby="what-h">
			<h2 id="what-h" class="eyebrow">What happened · last 2 days</h2>
			{#if pastSnow !== null}
				<div class="bignum">
					<span class="num big">{roughSnow(pastSnow, units)}<small>{c.snowUnit}</small></span>
					<span class="label">new snow, estimated</span>
				</div>
				{#if pastRain >= 1}<p class="rain">Plus {roughWater(pastRain, units)} of rain</p>{/if}
			{/if}
			<p class="muted small">
				{spot
					? 'A point on the map has no snow station of its own'
					: 'No snow station is set for this location'}{info?.station
					? `: corrected with the ${info.station} station`
					: ': from the weather models'}.{spot ? '' : ' The owner can pick one on the Manage page.'}
			</p>
		</section>
	{/if}

	<div class="pair" class:single={!steps.length}>
		{#if steps.length}<StormTimeline {steps} where={stepsWhere} />{/if}
		<SnowNow bands={snap.bands} report={latest} {units} />
	</div>

	{#if ownLeads && others.length}
		<OnMountain
			stations={others}
			bands={snap.bands}
			{today}
			{units}
			title="More stations on the mountain"
		/>
	{:else if others.length && station && read}
		<WhatHappened {station} {read} {forecasts} {today} {units} {fit} />
	{/if}

	{#if station}
		<ForecastCheck
			data={scores}
			dates={checkDates}
			when={storm ? storm.since : 'last 7 days'}
			{units}
			load={scoresLoad}
		/>
	{/if}

	{#if shown?.past?.t.length}
		<section class="card chartcard" aria-label="Hour by hour, the past two days and today">
			<ForecastChart band={shown} bands={snap.bands} {units} pastDays />
			<p class="muted small pastnote">
				{#if info?.station}
					Measured at {info.station} ({elevation(
						info.station_elev_m,
						units
					)}){#if info.sources?.includes('mrms')}, placed by radar{/if}; wind, cloud and temperature
					from the models.
				{:else}
					The weather models’ estimate: no snow station is near enough.
				{/if}
				Right of now, the forecast.
			</p>
		</section>
	{/if}

	{#if read}<SnowpackDetail {read} {units} {width} />{/if}
	{#if station}<MeasuredVsForecast data={scores} {units} load={scoresLoad} {width} />{/if}
	<NearbyStations
		data={nearby}
		load={nearbyLoad}
		bands={snap.bands}
		own={station?.triplet ?? null}
		{units}
		{width}
	/>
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
	.pair {
		display: grid;
		gap: 16px;
	}
	@media (min-width: 900px) {
		.pair:not(.single) {
			grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		}
	}
	.small {
		font-size: var(--fs-sm);
	}
	.pastnote {
		margin: 8px 4px 0;
	}
	.nostation {
		display: grid;
		gap: 10px;
	}
	.nostation h2,
	.nostation p {
		margin: 0;
	}
	.bignum {
		display: flex;
		align-items: baseline;
		flex-wrap: wrap;
		gap: 4px 12px;
	}
	.big {
		font-size: var(--fs-5xl);
		font-weight: 800;
		line-height: 1;
		letter-spacing: -0.04em;
	}
	.big small {
		margin-left: 6px;
		font-size: var(--fs-xl);
		font-weight: 700;
		letter-spacing: 0;
	}
	.label {
		font-size: var(--fs-md);
		font-weight: 600;
		color: var(--text-2);
	}
	.rain {
		font-weight: 600;
	}
	@media (max-width: 640px) {
		.stackcol,
		.pair {
			gap: 12px;
		}
	}
</style>
