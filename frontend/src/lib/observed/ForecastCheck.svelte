<!--
  How the forecast did over the storm (or the last week): the verdict in a few words,
  what fell and what was forecast the evening before each day, and each model's water
  against the gauge's, closest first. The 30-day check is its own card further down.
-->
<script lang="ts">
	import type { LoadState } from '../load';
	import type { VerificationOut } from '../types.gen';
	import { MODEL_NAMES, modelColor } from '../models';
	import { snow, type UnitSystem } from '../units';
	import { roughWater, stormCheck } from './read';

	interface Props {
		data: VerificationOut | null;
		/** The days to check: the storm's, or the last week's. */
		dates: string[];
		/** "since Tuesday", "last 7 days". */
		when: string;
		units: UnitSystem;
		load?: LoadState;
	}

	let { data, dates, when, units, load = 'ready' }: Props = $props();
	const check = $derived(data ? stormCheck(data, dates) : null);
	const scale = $derived(
		check?.water ? Math.max(check.water.observed, ...check.models.map((m) => m.mm), 0.1) : 1
	);
	const gaugeAt = $derived(check?.water ? (100 * check.water.observed) / scale : 0);
</script>

<section class="card" class:pending={!check} aria-labelledby="fc-h">
	<!-- With a verdict, the heading is a small label over it (like What happened); with
	     nothing yet, it's the card's plain title over the one line why. -->
	<h2 id="fc-h" class:eyebrow={!!check}>
		How the forecast did{check ? ` · ${when}` : ''}
	</h2>
	{#if load === 'loading'}
		<p class="muted small" aria-live="polite">Loading…</p>
	{:else if load === 'error'}
		<p class="muted small" role="alert">Couldn’t load the forecast check. Try again in a moment.</p>
	{:else if !data || !data.station}
		<p class="muted small">Needs a snow station to check against.</p>
	{:else if !check}
		<p class="muted small">Starts after a day of forecasts.</p>
	{:else}
		<p class="idea">{check.title}</p>
		<div class="tiles">
			{#if check.snow}
				<div class="tile">
					<span class="tl">Snow fell</span>
					<strong class="num">{snow(check.snow.observed, units)}</strong>
					<span class="sub">forecast {snow(check.snow.forecast, units)}</span>
				</div>
			{/if}
			{#if check.water}
				<div class="tile">
					<span class="tl">Water caught</span>
					<strong class="num">{roughWater(check.water.observed, units)}</strong>
					<span class="sub">forecast {roughWater(check.water.forecast, units)}</span>
				</div>
			{/if}
		</div>
		{#if check.water && check.models.length}
			<div class="mhead">
				<h3>Each model’s water</h3>
				<span class="key" aria-hidden="true"><i></i> what fell</span>
			</div>
			<ul class="models">
				{#each check.models as m, i (m.model)}
					<li class:best={i === 0}>
						<span class="name"
							><i class="dot" style:background={modelColor(m.model)}></i>{MODEL_NAMES[m.model] ??
								m.model}</span
						>
						<span class="track" aria-hidden="true">
							<i
								class="fill"
								style:width="{(100 * m.mm) / scale}%"
								style:background={modelColor(m.model)}
							></i>
							<i class="gauge" style:left="{gaugeAt}%"></i>
						</span>
						<span class="val num">{roughWater(m.mm, units)}</span>
					</li>
				{/each}
			</ul>
			<p class="sr-only">The gauge caught {roughWater(check.water.observed, units)}.</p>
		{/if}
	{/if}
</section>

<style>
	h2 {
		margin: 0 0 6px;
	}
	.small {
		font-size: var(--fs-sm);
		margin: 4px 0 0;
	}
	.idea {
		margin: 0 0 14px;
		font-size: var(--fs-xl);
		font-weight: 700;
		line-height: 1.25;
	}
	.tiles {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
		gap: 8px;
	}
	.tile {
		display: flex;
		flex-direction: column;
		gap: 2px;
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
		white-space: nowrap;
	}
	.mhead {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 8px;
		margin: 18px 0 8px;
	}
	h3 {
		margin: 0;
		font-size: var(--fs-md);
	}
	.key {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.key i {
		display: inline-block;
		width: 2px;
		height: 14px;
		background: var(--text);
	}
	.models {
		display: grid;
		gap: 10px;
		margin: 0;
		padding: 0;
		list-style: none;
	}
	.models li {
		display: grid;
		grid-template-columns: 74px minmax(0, 1fr) 58px;
		align-items: center;
		gap: 12px;
		font-size: var(--fs-sm);
	}
	.best {
		font-weight: 700;
	}
	.name {
		display: inline-flex;
		align-items: center;
		gap: 7px;
		white-space: nowrap;
	}
	.dot {
		display: inline-block;
		width: 9px;
		height: 9px;
		border-radius: 50%;
	}
	.track {
		position: relative;
		height: 12px;
		border-radius: 6px;
		background: var(--surface-2);
	}
	.fill {
		display: block;
		height: 100%;
		border-radius: 6px;
	}
	.gauge {
		position: absolute;
		top: -4px;
		bottom: -4px;
		width: 2px;
		margin-left: -1px;
		background: var(--text);
	}
	.val {
		text-align: right;
		white-space: nowrap;
	}
</style>
