<!--
  Controls for the Avalanche layer, at the foot of the map: the zone in the middle of the
  map with its published ratings, the day and the problem shown, and the key, whose
  runout half switches the runouts on and off. Three rows of a fixed height, whatever they
  hold. Where the server has the app's own estimate off, the layer is the terrain the
  bulletin's problems describe, and the key is that one colour.
-->
<script lang="ts">
	import { glide } from '../glide';
	import type { ZoneFeature } from '../types.gen';
	import { dangerWord } from '../conditions';
	import type { AreaState } from './layers/analysis';
	import {
		BAND_WORDS,
		DANGER_COLORS,
		ratingsOn,
		zoneDate,
		zoneName,
		zoneWhy,
		type AvyDayPick
	} from './avalanche';
	import { MATCH_COLOR } from './terrain/analysis';
	import {
		BANDS,
		CONCERN_CLASSES,
		DEFAULT_SIZES,
		RUNOUT_ALPHA,
		RUNOUT_COLOR,
		sizeRange
	} from './terrain/concern';

	interface Props {
		zonesState: 'idle' | 'loading' | 'ready' | 'failed';
		/** The zone in the middle of the map. */
		zone: ZoneFeature | null;
		/** Zoomed out too far for the terrain: the zones' own colours show instead. */
		tooFar: boolean;
		state: AreaState;
		/** The app's own estimate (start zones and runouts), or just the matching terrain. */
		estimate: boolean;
		day: AvyDayPick;
		/** The one problem shown, by name; null for all of them. */
		pick: string | null;
		runouts: boolean;
		onzone?: () => void;
	}

	let {
		zonesState,
		zone,
		tooFar,
		state: work,
		estimate,
		day = $bindable(),
		pick = $bindable(),
		runouts = $bindable(),
		onzone
	}: Props = $props();

	/** Who issues it, ahead of the zone's name where there's room. */
	const who = $derived.by(() => {
		const parts = zone ? zoneName(zone).split(' · ') : [];
		return parts.length > 1 ? parts[0] : '';
	});

	const DAYS: { id: AvyDayPick; label: string }[] = [
		{ id: 'today', label: 'Today' },
		{ id: 'tomorrow', label: 'Tomorrow' }
	];
	const rated = (d: AvyDayPick) =>
		zone ? ratingsOn(zone.properties.view, zoneDate(zone, d)) : null;
	const ratings = $derived(rated(day));
	/** Listed problems, one chip a name. */
	const problems = $derived(
		ratings
			? (zone?.properties.view.doc?.problems ?? []).filter(
					(p, i, all) => all.findIndex((q) => q.name === p.name) === i
				)
			: []
	);
	const why = $derived(
		zonesState === 'failed'
			? 'Not available'
			: zonesState !== 'ready' && !zone
				? 'Loading'
				: (zoneWhy(zone, day) ?? (estimate || problems.length ? null : 'No problems'))
	);
	/** A word on the terrain, when it isn't there to see. */
	const status = $derived(why ? '' : tooFar ? 'Zoom in' : work === 'failed' ? 'Failed' : '');
	/** The smallest and largest size among the problems shown. */
	const sizes = $derived.by(() => {
		const all = problems
			.filter((p) => !pick || p.name === pick)
			.map((p) => sizeRange(p.size) ?? DEFAULT_SIZES);
		return all.length
			? [Math.max(...all.map((s) => s[0])), Math.max(...all.map((s) => s[1]))]
			: DEFAULT_SIZES;
	});
	const RUNS = [
		{ alpha: RUNOUT_ALPHA.inner, word: 'smallest' },
		{ alpha: RUNOUT_ALPHA.outer, word: 'largest' }
	];
	$effect(() => {
		if (pick && zone && !problems.some((p) => p.name === pick)) pick = null;
	});
	$effect(() => {
		if (day === 'tomorrow' && zone && !rated('tomorrow')) day = 'today';
	});
</script>

<section class="avy glass" aria-label="Avalanche">
	<div class="row top">
		{#if zone}
			<button class="zone" onclick={() => onzone?.()} title={zoneName(zone)}
				><span class="name"
					>{#if who}<span class="who">{`${who} · `}</span>{/if}{zone.properties.view.doc?.zone ??
						zoneName(zone)}</span
				><span aria-hidden="true">›</span></button
			>
		{/if}
		<span class="status" role="status">
			{#if status}{status}{:else if estimate}beta{#if work === 'working'}<i
						class="spin"
						aria-label="Working"
					></i>{/if}{/if}
		</span>
		<span class="bands" aria-label="Danger by elevation, as published">
			{#each BANDS as b (b)}
				{@const lvl = ratings?.[b] ?? null}
				<span
					class="lvl"
					class:none={!lvl}
					class:dark={lvl === 5}
					style:background={lvl ? DANGER_COLORS[lvl] : null}
					title={`${BAND_WORDS[b]}: ${lvl ?? '–'} ${dangerWord(lvl)}`}
					>{BAND_WORDS[b].split(' ')[0].slice(0, 3)} {lvl ?? '–'}</span
				>
			{/each}
		</span>
	</div>

	<div class="row picks">
		<div class="seg days" role="group" use:glide aria-label="Day">
			{#each DAYS as d (d.id)}
				<button
					aria-pressed={day === d.id}
					disabled={d.id === 'tomorrow' && !rated('tomorrow')}
					onclick={() => (day = d.id)}>{d.label}</button
				>
			{/each}
		</div>
		{#if why}
			<span class="why">{why}</span>
		{:else if problems.length}
			<div class="seg probs" role="group" use:glide aria-label="Problem">
				<button aria-pressed={pick === null} onclick={() => (pick = null)}>All</button>
				{#each problems as p (p.name)}
					<button
						aria-pressed={pick === p.name}
						onclick={() => (pick = p.name)}
						title={[p.likelihood, p.aspects?.join(' '), p.elevations?.join(', ')]
							.filter(Boolean)
							.join(' · ')}
						>{p.name}{#if p.size}<span class="size num">{p.size.replaceAll('.0', '')}</span
							>{/if}</button
					>
				{/each}
			</div>
		{/if}
	</div>

	<div class="row key" class:off={!!why}>
		{#if estimate}
			<span class="ramp" role="img" aria-label="Start zones, lower to very high">
				<span>Lower</span>
				<span class="steps">
					{#each CONCERN_CLASSES as c (c.label)}
						<i style:background={c.color} title={c.label}></i>
					{/each}
				</span>
				<span>Very high</span>
			</span>
			<button
				class="runs"
				aria-pressed={runouts}
				title="Runouts, by avalanche size"
				onclick={() => (runouts = !runouts)}
			>
				<span class="tick" aria-hidden="true"></span>Runouts
				{#each RUNS as r, i (r.word)}
					<span class="run" title="The {r.word} listed size"
						><i style:background={RUNOUT_COLOR} style:opacity={r.alpha / 255}></i>{sizes[i]}</span
					>
				{/each}
			</button>
		{:else}
			<span class="ramp"><i class="one" style:background={MATCH_COLOR}></i>Matches</span>
		{/if}
	</div>
</section>

<style>
	.avy {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		grid-template-rows: 26px 32px 28px;
		gap: 4px;
		padding: 8px 12px;
		border-radius: 18px;
		font-size: var(--fs-sm);
		color: var(--text);
		background: color-mix(in srgb, var(--surface) 92%, transparent);
	}
	.row {
		display: flex;
		align-items: center;
		gap: 8px;
		min-width: 0;
		white-space: nowrap;
	}
	.zone {
		display: inline-flex;
		align-items: baseline;
		gap: 5px;
		min-width: 0;
		border: 0;
		background: transparent;
		color: var(--text);
		font: inherit;
		font-weight: 650;
		padding: 2px 0;
		cursor: pointer;
		text-align: left;
	}
	.name {
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.status {
		flex: none;
		display: inline-flex;
		align-items: center;
		gap: 6px;
		/* Its longest word, so the row's name keeps its width whatever it says. */
		width: 44px;
		margin-left: auto;
		font-size: var(--fs-2xs);
		color: var(--text-2);
	}
	.bands {
		display: inline-flex;
		flex: none;
		gap: 3px;
	}
	.lvl {
		font-size: var(--fs-2xs);
		font-weight: 650;
		width: 42px;
		text-align: center;
		padding: 2px 0;
		border-radius: 6px;
		color: var(--d-ink); /* dark ink on the fixed light colour */
		box-shadow: inset 0 0 0 1px rgb(0 0 0 / 0.12);
		font-variant-numeric: tabular-nums;
	}
	.lvl.none {
		color: var(--text-2);
		background: var(--surface-2);
	}
	.lvl.dark {
		color: #fff;
	}
	.seg {
		display: flex;
		flex: none;
	}
	.probs {
		flex: 0 1 auto;
		min-width: 0;
		overflow-x: auto;
		scrollbar-width: none;
	}
	.seg button {
		font-size: var(--fs-xs);
		padding: 3px 10px;
		flex: 0 0 auto;
	}
	.seg button:disabled {
		opacity: 0.4;
		cursor: not-allowed;
	}
	.size {
		margin-left: 5px;
		opacity: 0.7;
	}
	.why {
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.key {
		font-size: var(--fs-2xs);
		justify-content: space-between;
	}
	.key.off {
		opacity: 0.4;
	}
	.ramp,
	.steps,
	.run {
		display: inline-flex;
		align-items: center;
		gap: 5px;
	}
	.steps {
		gap: 0;
		border-radius: 3px;
		overflow: hidden;
	}
	.steps i {
		width: 16px;
		height: 10px;
	}
	.one,
	.run i {
		width: 12px;
		height: 10px;
		border-radius: 3px;
	}
	.run {
		gap: 3px;
		font-variant-numeric: tabular-nums;
		min-width: 33px;
	}
	.runs {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		height: 28px;
		padding: 0 4px 0 9px;
		border: 0;
		border-radius: 999px;
		background: var(--surface-2);
		color: var(--text);
		font: inherit;
		cursor: pointer;
	}
	.tick {
		width: 9px;
		height: 9px;
		border-radius: 50%;
		box-shadow: inset 0 0 0 1.5px var(--text-3);
	}
	.runs[aria-pressed='true'] .tick {
		background: var(--accent);
		box-shadow: none;
	}
	.runs[aria-pressed='false'] .run {
		opacity: 0.4;
	}
	.spin {
		width: 11px;
		height: 11px;
		border: 2px solid var(--text-2);
		border-right-color: transparent;
		border-radius: 50%;
		animation: spin 0.8s linear infinite;
	}
	@keyframes spin {
		to {
			transform: rotate(360deg);
		}
	}
	@media (max-width: 640px) {
		.who {
			display: none;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.spin {
			animation-duration: 3s;
		}
	}
</style>
