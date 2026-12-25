<!--
  The Confidence tab: how sure is this forecast? The answer first, then layers for the
  curious. On top, each window's confidence in big bars and a word, one plain sentence
  and its likely range with every number on the bar. Then how sure each of the next ten
  days is. Then the details, folded away, each saying what it found while still closed:
  what each model says, the chance of each amount, how the forecast has moved, and how
  it has done here.
-->
<script lang="ts">
	import { glide } from '../glide';
	import type { BandOut, Snapshot, TrendOut, VerificationOut } from '../types.gen';
	import type { LoadState } from '../load';
	import {
		confidenceNote,
		countWord,
		dayReads,
		headlineChance,
		isDry,
		modelName,
		outlierOf,
		roughSnow,
		trendRead,
		windowRead,
		type WindowRead
	} from '../confidence';
	import { headlineRow } from '../scores';
	import { modelRunsLine } from '../models';
	import { distance, elevation, snow, converters, type UnitSystem } from '../units';
	import ModelAgreement from '../charts/ModelAgreement.svelte';
	import ModelDays from '../charts/ModelDays.svelte';
	import TrendChart from '../charts/TrendChart.svelte';
	import TrendDays from '../components/TrendDays.svelte';
	import ConfidenceMeter from './ConfidenceMeter.svelte';
	import WindowRange from './WindowRange.svelte';
	import ModelSpread from './ModelSpread.svelte';
	import DayStrip from './DayStrip.svelte';
	import ModelTable from './ModelTable.svelte';
	import ChanceLadder from './ChanceLadder.svelte';
	import TrackRecord from './TrackRecord.svelte';
	import ForecastCheck from '../observed/ForecastCheck.svelte';
	import MeasuredVsForecast from '../observed/MeasuredVsForecast.svelte';
	import { stationRead, stormOf } from '../observed/read';
	import { dateOf } from '../time';

	interface Props {
		snap: Snapshot;
		/** The elevation chosen on the page. */
		band: BandOut;
		trend: TrendOut | null;
		trendLoad?: LoadState;
		scores: VerificationOut | null;
		scoresLoad?: LoadState;
		units: UnitSystem;
		/** Whether this place has a history (a saved location): the trend and the scorecard.
		 *  A spot, made on request, has neither. */
		history?: boolean;
		/** Fixed chart width (tests); otherwise each chart measures its container. */
		width?: number;
	}

	let {
		snap,
		band,
		trend,
		trendLoad = 'ready',
		scores,
		scoresLoad = 'ready',
		units,
		history = true,
		width
	}: Props = $props();
	const c = $derived(converters(units));
	const mid = $derived(snap.bands[1]);
	// The forecast against the snow station (moved here from the Observed tab): its storm,
	// or its last seven days.
	const stnRead = $derived(snap.snotel ? stationRead(snap.snotel, units) : null);
	const storm = $derived(stnRead ? stormOf(stnRead.days, dateOf(snap.now)) : null);
	const checkDates = $derived(
		storm ? storm.days.map((d) => d.date) : (stnRead?.days.slice(-7).map((d) => d.date) ?? [])
	);
	const checksShown = $derived(
		!!stnRead &&
			(scoresLoad !== 'ready' || (!!scores && (scores.pairs.length > 0 || scores.rows.length > 0)))
	);
	const reads = $derived<WindowRead[]>([windowRead(band, 'next5'), windowRead(band, 'd6_10')]);
	// Both windows on one scale, so their ranges compare by eye; the models' scale also
	// reaches the furthest model.
	const top = $derived(Math.max(1, ...reads.flatMap((r) => [r.snow_cm ?? 0, r.hi ?? 0])));
	const modelTop = $derived(Math.max(top, ...reads.flatMap((r) => r.models.map((m) => m.cm))));
	const days = $derived(dayReads(snap.daily));
	const r = (cm: number | null) => roughSnow(cm, units);

	/** "Expect about 21 in." where there's snow to expect. */
	const lead = (w: WindowRead) =>
		w.snow_cm === null || isDry(w) ? null : `${r(w.snow_cm)} ${c.snowUnit}`;

	const moved = $derived(trendRead(trend?.runs ?? []));
	const since = (iso: string) =>
		new Date(iso).toLocaleString('en-US', { weekday: 'short', hour: 'numeric' });
	const movedText = $derived.by(() => {
		if (!moved) return null;
		const span = moved.days === 1 ? 'the day both cover' : `the ${moved.days} days both cover`;
		const back = `${moved.runs_back} run${moved.runs_back === 1 ? '' : 's'} ago (${since(moved.since)})`;
		if (moved.direction === 'steady') return `Holding steady since ${back}, over ${span}.`;
		return `${moved.direction === 'up' ? 'Up' : 'Down'} ${snow(Math.abs(moved.change_cm), units)} since ${back}, over ${span}.`;
	});
	// A band's own ensemble members when they were asked for at every elevation;
	// otherwise mid's, scaled to it.
	const membersFor = (name: 'next5' | 'd6_10' | 'd11_16'): number[] => {
		const own = band.windows[name]?.members_cm;
		if (band.band !== 'mid' && own?.length) return own;
		const m = mid.windows[name]?.members_cm ?? [];
		const scale = band.band === 'mid' ? 1 : (band.windows[name]?.scale ?? null);
		return scale === null ? [] : m.map((v) => v * scale);
	};
	let view = $state<'days' | 'total'>('days');
	const runsLine = $derived(modelRunsLine(snap.model_runs, snap.models));

	// What each folded detail found, said on its row while it's closed.
	const modelsSummary = $derived.by(() => {
		const w = reads[0];
		const odd = outlierOf(w.models);
		if (odd)
			return `${modelName(odd.model)} ${r(odd.side === 'less' ? w.models[0].cm : w.models[w.models.length - 1].cm)} ${c.snowUnit}; the other ${countWord(odd.agree)} ${r(odd.lo)}–${r(odd.hi)} ${c.snowUnit}`;
		if (w.models.length < 2) return 'Each model, day by day';
		const lo = r(w.models[0].cm);
		const hi = r(w.models[w.models.length - 1].cm);
		const n = `${countWord(w.models.length)} models`;
		return lo === hi
			? `All ${n} about ${lo} ${c.snowUnit} by day 5`
			: `${n.charAt(0).toUpperCase()}${n.slice(1)}, ${lo}–${hi} ${c.snowUnit} by day 5`;
	});
	const chanceSummary = $derived.by(() => {
		const h = headlineChance(membersFor('next5'), units);
		return h
			? `${h.amount} ${c.snowUnit} or more: ${h.pct}% in the next 5 days`
			: 'No ensemble data in this run';
	});
	const trendSummary = $derived.by(() => {
		if (trendLoad === 'loading') return 'Loading…';
		if (trendLoad === 'error') return 'Couldn’t load the past runs';
		if (!moved) return 'Shows once there are two or more runs';
		const from = since(moved.since);
		if (moved.direction === 'steady') return `Holding steady since ${from}`;
		return `${moved.direction === 'up' ? 'Up' : 'Down'} ${snow(Math.abs(moved.change_cm), units)} since ${from}`;
	});
	const trackSummary = $derived.by(() => {
		if (scoresLoad === 'loading') return 'Loading…';
		if (scoresLoad === 'error') return 'Couldn’t load the scorecard';
		if (!scores || !scores.station) return 'Needs a snow station';
		if (!scores.ready) return 'Fills in after about a week of forecasts';
		const row = headlineRow(scores);
		return row?.mae_cm === null || row?.mae_cm === undefined
			? 'Not scored yet'
			: `Misses by ${snow(row.mae_cm, units)} a day on average`;
	});
	// The consensus calibrated from a snow station's past winters (milestone 5).
	const calibrationText = $derived.by(() => {
		const k = snap.calibration;
		if (!k) return null;
		const station = k.station_name ?? 'a snow station';
		const where =
			k.location_name && k.km !== null && k.km !== undefined
				? ` (${k.location_name}’s station, ${distance(k.km, units)} away)`
				: '';
		return `The app’s forecast is calibrated: each model is scaled by how high or low it ran at ${station}${where} over past winters, and the closer ones have more say. Each model’s own numbers, under the details, are as they came.`;
	});
	// Each detail draws only once opened, so a closed one costs nothing.
	let open = $state({ models: false, chance: false, trend: false, track: false });
</script>

<div class="stackcol">
	<section class="card" aria-labelledby="conf-h">
		<div class="cardhead">
			<h2 id="conf-h">How sure is this forecast?</h2>
			<span class="muted small">At {band.label} · {elevation(band.elev_m, units)}</span>
		</div>
		<div class="reads">
			{#each reads as w (w.key)}
				{@const ahead = lead(w)}
				{@const est = !!w.estimated && w.lo !== null}
				<div class="read">
					<h3 class="eyebrow">
						{w.label}<span
							class="est"
							class:on={est}
							aria-hidden={!est}
							title="Range estimated from the mid-mountain ensemble">Est.</span
						>
					</h3>
					<ConfidenceMeter level={w.confidence} variant="hero" />
					<p class="say">
						{#if ahead}Expect about <strong>{ahead}</strong>.&#32;{/if}{confidenceNote(w)}
					</p>
					<WindowRange read={w} max={top} {units} {width} />
				</div>
			{/each}
		</div>
		{#if calibrationText}
			<details class="how">
				<summary>Calibrated</summary>
				<p>{calibrationText}</p>
			</details>
		{/if}
	</section>

	<section class="card" aria-labelledby="days-h">
		<div class="cardhead">
			<h2 id="days-h">Day by day</h2>
			<span class="muted small">At {mid.label} · {elevation(mid.elev_m, units)}</span>
		</div>
		<DayStrip {days} {units} />
		<details class="how">
			<summary>How to read it</summary>
			<p>
				Midnight to midnight. Each bar is where 8 in 10 ensemble runs land that day; the dot is the
				models’ middle value.
			</p>
		</details>
	</section>

	<section class="card details" aria-labelledby="more-h">
		<h2 id="more-h">The details</h2>

		<details class="fold" bind:open={open.models}>
			<summary
				><span class="ftitle">What each model says</span><span class="fsum">{modelsSummary}</span
				></summary
			>
			{#if open.models}
				<div class="fbody">
					<div class="spreads">
						{#each reads as w (w.key)}
							<div class="spread">
								<h3 class="eyebrow">{w.label}</h3>
								<ModelSpread read={w} max={modelTop} {units} {width} />
							</div>
						{/each}
					</div>
					<p class="faint small">
						At {band.label} ({elevation(band.elev_m, units)}). The shaded band is where 8 in 10
						ensemble runs land, the tick is the app’s forecast, and each dot a model that reaches
						the end of the window.
					</p>
					<div class="subhead">
						<h3>Each model, day by day</h3>
						<div class="seg" role="group" use:glide aria-label="Chart">
							<button aria-pressed={view === 'days'} onclick={() => (view = 'days')}
								>Each day</button
							>
							<button aria-pressed={view === 'total'} onclick={() => (view = 'total')}
								>Running total</button
							>
						</div>
					</div>
					{#if view === 'days'}
						<ModelDays {days} models={snap.models} {units} {width} />
					{:else}
						<ModelAgreement daily={snap.daily} models={snap.models} {units} {width} />
					{/if}
					<ModelTable {days} models={snap.models} {units} />
					<p class="faint small">
						At {mid.label} ({elevation(mid.elev_m, units)}), midnight to midnight, so a day here can
						differ a little from the Forecast tab’s 6 AM to 6 AM days. A model’s line ends where its
						run does.
					</p>
					{#if runsLine}
						<p class="faint small runs">Model runs: {runsLine}</p>
					{/if}
				</div>
			{/if}
		</details>

		<details class="fold" bind:open={open.chance}>
			<summary
				><span class="ftitle">Chance of at least…</span><span class="fsum">{chanceSummary}</span
				></summary
			>
			{#if open.chance}
				<div class="fbody">
					<ChanceLadder
						heading={false}
						next5={membersFor('next5')}
						d6_10={membersFor('d6_10')}
						d11_16={membersFor('d11_16')}
						{units}
						estimated={band.band !== 'mid' && !band.windows.next5?.members_cm?.length}
					/>
				</div>
			{/if}
		</details>

		{#if history}
			<details class="fold" bind:open={open.trend}>
				<summary
					><span class="ftitle">How the forecast has moved</span><span class="fsum"
						>{trendSummary}</span
					></summary
				>
				{#if open.trend}
					<div class="fbody">
						{#if trendLoad === 'loading'}
							<p class="muted small" aria-live="polite">Loading the past runs…</p>
						{:else if trendLoad === 'error'}
							<p class="muted small" role="alert">
								Couldn’t load the past runs. Try again in a moment.
							</p>
						{:else if (trend?.runs.length ?? 0) < 2}
							<p class="muted small">
								Each run’s forecast is kept, so this shows how it moves once there are two or more.
							</p>
						{:else}
							{#if movedText}<p class="lede">{movedText}</p>{/if}
							<TrendChart runs={trend?.runs ?? []} {units} {width} />
							<TrendDays runs={trend?.runs ?? []} {units} />
						{/if}
					</div>
				{/if}
			</details>

			<details class="fold" bind:open={open.track}>
				<summary
					><span class="ftitle">Track record here</span><span class="fsum">{trackSummary}</span
					></summary
				>
				{#if open.track}
					<div class="fbody">
						<TrackRecord heading={false} data={scores} {units} load={scoresLoad} />
						{#if checksShown}
							<ForecastCheck
								data={scores}
								dates={checkDates}
								when={storm ? storm.since : 'last 7 days'}
								{units}
								load={scoresLoad}
							/>
							<MeasuredVsForecast data={scores} {units} load={scoresLoad} {width} />
						{/if}
					</div>
				{/if}
			</details>
		{/if}
	</section>
</div>

<style>
	.stackcol {
		display: grid;
		gap: 16px;
	}
	.cardhead {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		align-items: baseline;
		gap: 2px 12px;
		margin-bottom: 14px;
	}
	.cardhead h2 {
		margin: 0;
	}
	h3.eyebrow {
		margin: 0;
	}
	/* Its slot is kept when the range isn't estimated, so nothing below moves. */
	.est {
		margin-left: 6px;
		padding: 0 5px;
		border-radius: 4px;
		background: var(--surface-2);
		color: var(--text-2);
		font-size: var(--fs-2xs);
		letter-spacing: 0;
		text-transform: none;
		visibility: hidden;
	}
	.est.on {
		visibility: visible;
	}
	.small {
		font-size: var(--fs-xs);
	}
	.reads {
		display: grid;
		gap: 22px 32px;
	}
	.read {
		display: grid;
		gap: 10px;
		align-content: start;
		min-width: 0;
	}
	.read + .read {
		padding-top: 20px;
		border-top: 1px solid var(--grid);
	}
	.read p {
		margin: 0;
	}
	/* Three lines kept for the longest sentence, so the meter and range below stay put
	   whichever elevation is read. */
	.say {
		font-size: var(--fs-md);
		line-height: 1.45;
		min-height: calc(1.45em * 3);
	}
	/* The details: rows that fold open, each with its finding on the right. */
	.details {
		padding-bottom: 4px;
	}
	.details h2 {
		margin-bottom: 4px;
	}
	.fold {
		border-top: 1px solid var(--grid);
	}
	.fold > summary {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 2px 16px;
		min-height: 52px;
		padding: 12px 30px 12px 0;
		position: relative;
		list-style: none;
		cursor: pointer;
	}
	.fold > summary::-webkit-details-marker {
		display: none;
	}
	.fold > summary::after {
		content: '';
		position: absolute;
		right: 6px;
		top: 50%;
		width: 8px;
		height: 8px;
		margin-top: -6px;
		border-right: 2px solid var(--text-2);
		border-bottom: 2px solid var(--text-2);
		transform: rotate(45deg);
		transition: transform var(--ease);
	}
	.fold[open] > summary::after {
		margin-top: -2px;
		transform: rotate(-135deg);
	}
	.ftitle {
		flex: 1 1 200px;
		font-weight: 600;
	}
	.fsum {
		flex: 0 1 auto;
		font-size: var(--fs-sm);
		color: var(--text-2);
	}
	.fold > summary:hover .ftitle {
		text-decoration: underline;
		text-underline-offset: 3px;
	}
	.fbody {
		display: grid;
		gap: 12px;
		padding: 2px 0 20px;
		min-width: 0;
	}
	.fbody p {
		margin: 0;
	}
	.spreads {
		display: grid;
		gap: 18px 32px;
	}
	.spread {
		display: grid;
		gap: 8px;
		min-width: 0;
	}
	.subhead {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		align-items: center;
		gap: 8px 12px;
		margin-top: 8px;
	}
	.subhead h3 {
		margin: 0;
		font-size: var(--fs-md);
	}
	.lede {
		font-size: var(--fs-sm);
	}
	@media (min-width: 768px) {
		.reads,
		.spreads {
			grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		}
		.read + .read {
			padding-top: 0;
			padding-left: 32px;
			border-top: 0;
			border-left: 1px solid var(--grid);
		}
	}
	@media (max-width: 640px) {
		.stackcol {
			gap: 12px;
		}
		/* The elevation always on its own line, so a longer band name doesn't add one. */
		.cardhead {
			flex-direction: column;
			align-items: flex-start;
		}
		.fold > summary {
			flex-direction: column;
			align-items: flex-start;
		}
		.ftitle {
			flex: none;
		}
	}
</style>
