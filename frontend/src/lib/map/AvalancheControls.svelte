<!--
  Controls for the Avalanche layer, at the foot of the map. A row for each thing: the zone
  in the middle of the map and the day; its published danger by elevation; its problems,
  to show one or all; and the key, with the runouts' switch. Fixed heights, whatever they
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
		{ alpha: RUNOUT_ALPHA.outer, word: 'largest', at: 1 },
		{ alpha: RUNOUT_ALPHA.inner, word: 'smallest', at: 0 }
	];
	/** One problem has the row to itself: how likely, and how big. */
	const lone = $derived(
		problems.length === 1
			? [
					problems[0].likelihood,
					problems[0].size && `size ${problems[0].size.replaceAll('.0', '')}`
				]
					.filter(Boolean)
					.join(' · ')
			: ''
	);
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
			<button class="zone" onclick={() => onzone?.()} title={zoneName(zone)}>
				<span class="name">
					{#if who}<span class="who">{`${who} · `}</span>{/if}{zone.properties.view.doc?.zone ??
						zoneName(zone)}
				</span><span aria-hidden="true">›</span>
			</button>
		{/if}
		<div class="seg sideways days" role="group" use:glide aria-label="Day">
			{#each DAYS as d (d.id)}
				<button
					aria-pressed={day === d.id}
					disabled={d.id === 'tomorrow' && !rated('tomorrow')}
					onclick={() => (day = d.id)}
				>
					{d.label}
				</button>
			{/each}
		</div>
	</div>

	<div class="row bands" role="group" aria-label="Danger by elevation, as published">
		{#each BANDS as b (b)}
			{@const lvl = ratings?.[b] ?? null}
			<span
				class="lvl"
				class:none={!lvl}
				class:dark={lvl === 5}
				style:background={lvl ? DANGER_COLORS[lvl] : null}
				title={`${BAND_WORDS[b]}: ${lvl ?? '–'} ${dangerWord(lvl)}`}
			>
				{BAND_WORDS[b].split(' ')[0]}<b>{lvl ?? '–'}</b>
			</span>
		{/each}
	</div>

	<div class="row picks">
		{#if why}
			<span class="why">{why}</span>
		{:else if problems.length === 1}
			<span class="one">
				<b>{problems[0].name}</b>{#if lone}<span class="lone">{lone}</span>{/if}
			</span>
		{:else if problems.length}
			<div class="seg sideways probs" role="group" use:glide aria-label="Problem">
				<button aria-pressed={pick === null} onclick={() => (pick = null)}>All</button>
				{#each problems as p (p.name)}
					<button
						aria-pressed={pick === p.name}
						onclick={() => (pick = p.name)}
						title={[
							p.likelihood,
							p.size && `size ${p.size.replaceAll('.0', '')}`,
							p.aspects?.join(' '),
							p.elevations?.join(', ')
						]
							.filter(Boolean)
							.join(' · ')}
					>
						{p.name}
					</button>
				{/each}
			</div>
		{/if}
		<span class="status" role="status">
			{#if status}{status}{:else if estimate}beta{#if work === 'working'}<i
						class="spin"
						aria-label="Working"
					></i>{/if}{/if}
		</span>
	</div>

	<div class="row key" class:off={!!why}>
		{#if estimate}
			<span class="part">
				Start zones
				<span class="steps">
					{#each CONCERN_CLASSES.slice(1) as c (c.label)}
						<i style:background={c.color} style:opacity={c.alpha} title={c.label}></i>
					{/each}
				</span>
			</span>
			<button
				class="part runs"
				role="switch"
				aria-checked={runouts}
				onclick={() => (runouts = !runouts)}
			>
				Runouts
				<span class="steps">
					{#each RUNS as r (r.word)}
						<i
							style:background={RUNOUT_COLOR}
							style:opacity={r.alpha}
							title="The {r.word} listed size, {sizes[r.at]}"
						></i>
					{/each}
				</span>
				<span class="toggle" aria-hidden="true"><i></i></span>
			</button>
		{:else}
			<span class="part">
				<span class="steps"><i style:background={MATCH_COLOR}></i></span>Matches
			</span>
		{/if}
	</div>
</section>

<style>
	.avy {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		grid-template-rows: 32px 26px 30px 28px;
		gap: 5px;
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
		/* On a wide window, clear of an open spot panel, which covers the right of the dock. */
		max-width: 530px;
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
	.days {
		margin-left: auto;
	}
	.bands {
		gap: 4px;
	}
	.lvl {
		flex: 1 1 0;
		display: flex;
		align-items: center;
		justify-content: center;
		gap: 6px;
		height: 100%;
		font-size: var(--fs-xs);
		border-radius: 8px;
		color: var(--d-ink); /* dark ink on the fixed light colour */
		box-shadow: inset 0 0 0 1px rgb(0 0 0 / 0.12);
		font-variant-numeric: tabular-nums;
	}
	.lvl b {
		font-size: var(--fs-sm);
		font-weight: 750;
	}
	.lvl.none {
		color: var(--text-2);
		background: var(--surface-2);
	}
	.lvl.dark {
		color: #fff;
		box-shadow: inset 0 0 0 1px var(--d4);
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
	.one {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		font-size: var(--fs-xs);
	}
	.one b {
		font-weight: 650;
	}
	.lone {
		margin-left: 8px;
		color: var(--text-2);
	}
	.why {
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.status {
		flex: none;
		display: inline-flex;
		align-items: center;
		justify-content: flex-end;
		gap: 6px;
		/* Its longest word, so the row keeps its widths whatever it says. */
		width: 44px;
		margin-left: auto;
		font-size: var(--fs-2xs);
		color: var(--text-2);
	}
	.key {
		font-size: var(--fs-xs);
		justify-content: space-between;
	}
	.key.off {
		opacity: 0.4;
	}
	.part {
		display: inline-flex;
		align-items: center;
		gap: 7px;
	}
	.steps {
		display: inline-flex;
		border-radius: 4px;
		overflow: hidden;
	}
	.steps i {
		width: 15px;
		height: 12px;
	}
	.runs {
		height: 28px;
		padding: 0;
		border: 0;
		background: transparent;
		color: var(--text);
		font: inherit;
		cursor: pointer;
	}
	.toggle {
		position: relative;
		width: 32px;
		height: 20px;
		border-radius: 999px;
		background: var(--surface-2);
		box-shadow: inset 0 0 0 1px var(--border);
		transition: background-color var(--ease);
	}
	.toggle i {
		position: absolute;
		top: 3px;
		left: 3px;
		width: 14px;
		height: 14px;
		border-radius: 50%;
		background: var(--text-3);
		transition: transform var(--ease);
	}
	.runs[aria-checked='true'] .toggle {
		background: var(--accent);
	}
	.runs[aria-checked='true'] .toggle i {
		transform: translateX(12px);
		background: #fff;
	}
	.runs[aria-checked='false'] .steps {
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
