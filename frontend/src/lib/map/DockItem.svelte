<!--
  One control at the foot of the map (terrain, weather, satellite, measure). At most one
  is open, above a single row of tabs naming them all (DockTabs.svelte), so the controls
  never stack up over the map; a closed one isn't drawn at all.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { lift } from '../motion';

	interface Props {
		/** The control's tab, to find it by (MapView measures the open one). */
		id: string;
		open: boolean;
		/** Touched while open (so it stays the one open). */
		ontouch: () => void;
		children: Snippet;
	}

	let { id, open, ontouch, children }: Props = $props();
</script>

{#if open}
	<div class="item" data-dock={id} onpointerdown={ontouch} role="presentation" transition:lift>
		{@render children()}
	</div>
{/if}

<style>
	.item {
		display: grid;
		justify-items: center;
		gap: 6px;
	}
	.item > :global(*) {
		width: 100%;
	}
	/* With details (the weather's player, the satellite's dates, the sun's clock) an open
	   control is one card: its details over its row of types, then its tab below. Not a
	   card stacked on a pill stacked on the row of tabs. The parts inside drop their own
	   glass; the types become a well in the card. */
	.item:has(> :global(:nth-child(2))) {
		gap: 2px;
		padding: 0 6px 6px;
		border-radius: 20px;
		background: color-mix(in srgb, var(--surface) 90%, transparent);
		border: 1px solid var(--glass-border);
		box-shadow: var(--glass-shadow);
		backdrop-filter: var(--blur-glass);
	}
	.item:has(> :global(:nth-child(2))) > :global(.glass) {
		background: none;
		border: 0;
		box-shadow: none;
		backdrop-filter: none;
	}
	.item:has(> :global(:nth-child(2))) > :global(.types) {
		background: var(--surface-2);
	}
</style>
