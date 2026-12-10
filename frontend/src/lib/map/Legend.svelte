<!--
  The keys in the map's top-right corner: the terrain overlay's (slope classes, aspect
  colours or elevation bands; Sun & shade and Wind effect carry theirs in their controls),
  and the Long range layer's, every colour of its view in words. The long range's folds
  away to its title (remembered).
-->
<script lang="ts">
	import type { UnitSystem } from '../units';
	import type { MapLongRange, MapOverlay } from '../prefs.svelte';
	import { ASPECT_COLORS, SECTORS, SLOPE_CLASSES } from './terrain/analysis';
	import { elevationBands } from './style';
	import { longLegend } from './longrange';

	interface Props {
		overlay: MapOverlay;
		units: UnitSystem;
		zoom: number;
		/** The Long range view on show, or null. */
		long?: MapLongRange | null;
	}

	let { overlay, units, zoom, long = null }: Props = $props();
	const bands = $derived(elevationBands(units).bands.slice().reverse());
	const terrain = $derived(overlay === 'slope' || overlay === 'aspect' || overlay === 'bands');
	const key = $derived(long ? longLegend(long, units) : null);

	const FOLD = 'sw.longKeyFolded';
	let folded = $state(read());
	function read(): boolean {
		try {
			return localStorage.getItem(FOLD) === '1';
		} catch {
			return false;
		}
	}
	function fold() {
		folded = !folded;
		try {
			localStorage.setItem(FOLD, folded ? '1' : '0');
		} catch {
			// private browsing: just for now
		}
	}
</script>

{#if terrain || key}
	<div class="stack">
		{#if key}
			<div class="legend glass long" role="note" aria-label="Long range key">
				<button class="head" aria-expanded={!folded} aria-controls="long-key-rows" onclick={fold}>
					<strong>{key.title}</strong>
					<svg viewBox="0 0 24 24" width="12" height="12" aria-hidden="true" class:folded
						><path d="M6 9l6 6 6-6" /></svg
					>
				</button>
				{#if !folded}
					<span class="rows" id="long-key-rows" role="list">
						{#each key.rows as r (r.label)}
							{#if r.group}<span class="group" role="listitem">{r.group}</span>{/if}
							<span class="row" role="listitem"
								><i class:clear={!r.color} style:background={r.color ?? 'transparent'}></i><span
									>{r.label}{#if r.note}<span class="faint">{` · ${r.note}`}</span>{/if}</span
								></span
							>
						{/each}
					</span>
				{/if}
			</div>
		{/if}
		{#if terrain}
			<div class="legend glass" role="note" aria-label="Terrain key">
				{#if overlay === 'slope'}
					<strong>Slope</strong>
					{#each SLOPE_CLASSES.slice().reverse() as c (c.from)}
						<span class="row"><i style:background={c.color}></i>{c.label}</span>
					{/each}
				{:else if overlay === 'aspect'}
					<strong>Faces</strong>
					<span class="rose" aria-hidden="true">
						{#each SECTORS as s, i (s)}
							<span class="petal" style:--a="{i * 45}deg" style:background={ASPECT_COLORS[s]}
							></span>
						{/each}
					</span>
					<span class="sectors">
						{#each SECTORS as s (s)}<span class="row"
								><i style:background={ASPECT_COLORS[s]}></i>{s}</span
							>{/each}
					</span>
				{:else}
					<strong>Elevation</strong>
					{#each bands as b (b.from)}
						<span class="row"><i style:background={b.color}></i>{b.label}</span>
					{/each}
				{/if}
				{#if overlay !== 'bands' && zoom < 8.5}
					<span class="hint faint">Zoom in to see it</span>
				{/if}
			</div>
		{/if}
	</div>
{/if}

<style>
	.stack {
		position: absolute;
		top: 44px;
		/* Left of the map panel while it's open (desktop). */
		right: calc(10px + var(--map-panel, 0px));
		transition: right 320ms cubic-bezier(0.2, 0.8, 0.2, 1);
		z-index: 1000;
		display: flex;
		flex-direction: column;
		align-items: flex-end;
		gap: 8px;
		pointer-events: none;
	}
	.legend {
		pointer-events: auto;
		display: grid;
		gap: 2px;
		padding: 8px 10px;
		border-radius: 12px;
		font-size: var(--fs-2xs);
		color: var(--text);
		max-width: 132px;
	}
	strong {
		font-size: var(--fs-2xs);
		margin-bottom: 2px;
	}
	.row {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		white-space: nowrap;
		font-variant-numeric: tabular-nums;
	}
	i {
		width: 12px;
		height: 10px;
		border-radius: 3px;
		box-shadow: inset 0 0 0 1px rgb(0 0 0 / 0.12);
		flex-shrink: 0;
	}
	.sectors {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 2px 8px;
	}
	.rose {
		position: relative;
		width: 54px;
		height: 54px;
		margin: 2px auto 4px;
	}
	.petal {
		position: absolute;
		left: 50%;
		top: 0;
		width: 16px;
		height: 27px;
		margin-left: -8px;
		transform-origin: 50% 100%;
		transform: rotate(var(--a));
		clip-path: polygon(50% 100%, 0 0, 100% 0);
	}
	.hint {
		margin-top: 2px;
		white-space: normal;
	}
	/* The long range's: wider, its words wrap. */
	.long {
		max-width: 176px;
		gap: 3px;
	}
	.long .row {
		align-items: flex-start;
		white-space: normal;
		line-height: 1.25;
	}
	.long .row i {
		margin-top: 1px;
		width: 16px;
		height: 13px;
		border-radius: 4px;
	}
	/* The pattern's groups by temperature. */
	.group {
		margin-top: 3px;
		font-size: 0.85em;
		font-weight: 600;
		letter-spacing: 0.02em;
		text-transform: uppercase;
		color: var(--text-3);
	}
	.group:first-child {
		margin-top: 0;
	}
	.rows {
		display: grid;
		gap: 3px;
		margin-bottom: 2px;
	}
	i.clear {
		background-image: repeating-linear-gradient(
			45deg,
			transparent 0 2px,
			rgb(127 127 127 / 0.35) 2px 3px
		);
	}
	.head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		padding: 0;
		border: 0;
		background: none;
		color: inherit;
		font: inherit;
		text-align: left;
		cursor: pointer;
	}
	.head strong {
		margin: 0;
	}
	.head svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2.5;
		stroke-linecap: round;
		stroke-linejoin: round;
		transition: transform 160ms;
	}
	.head svg.folded {
		transform: rotate(-90deg);
	}
</style>
