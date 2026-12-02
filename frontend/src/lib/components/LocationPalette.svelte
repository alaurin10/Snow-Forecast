<!-- Jump to a location: Ctrl/⌘ K anywhere. Type to filter, arrows to move, Enter to
     open, Escape to close. -->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { modal } from '../modal';
	import { pop, scrim } from '../motion';
	import { getSnapshot } from '../api';
	import { recentSpots, spotSearch } from '../recentSpots';
	import { favourites, regionGroup } from '../locgroups.svelte';

	interface Props {
		locations: { id: string; name: string; region: string }[];
		onclose: () => void;
	}
	let { locations, onclose }: Props = $props();

	let q = $state('');
	let at = $state(0);
	// Saved locations, then the spots opened lately in this browser (points on the map).
	type Item = { key: string; name: string; region: string; href: string };
	const spots: Item[] = recentSpots().map((sp) => ({
		key: `spot:${sp.lat},${sp.lon}`,
		name: sp.name,
		region: 'Recent spot',
		href: resolve('/spot') + spotSearch(sp.lat, sp.lon)
	}));
	// Favourites (starred on the Overview) first, then the Manage order.
	const ordered = $derived([
		...locations.filter((l) => favourites.has(l.id)),
		...locations.filter((l) => !favourites.has(l.id))
	]);
	const items = $derived<Item[]>([
		...ordered.map((l) => ({
			key: l.id,
			name: l.name,
			region: l.region,
			href: resolve('/location/[id]', { id: l.id })
		})),
		...spots
	]);
	// Every word must match the name, the region or its state or province.
	const shown = $derived.by(() => {
		const words = q.toLowerCase().split(/\s+/).filter(Boolean);
		return items.filter((l) => {
			const hay = `${l.name} ${l.region} ${regionGroup(l.region)}`.toLowerCase();
			return words.every((w) => hay.includes(w));
		});
	});
	// With ~50 locations the list scrolls: keep the highlighted one in view.
	let list = $state<HTMLUListElement | null>(null);
	$effect(() => {
		void at;
		list?.querySelector('[aria-selected="true"]')?.scrollIntoView?.({ block: 'nearest' });
	});
	// Pointed at: start loading its forecast, so it's there by the click.
	const prefetch = (item: Item) => {
		if (!item.key.startsWith('spot:')) getSnapshot(item.key).catch(() => {});
	};
	const open = (item: Item) => {
		onclose();
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved above
		void goto(item.href);
	};
	function onkey(e: KeyboardEvent) {
		if (e.key === 'ArrowDown') at = Math.min(shown.length - 1, at + 1);
		else if (e.key === 'ArrowUp') at = Math.max(0, at - 1);
		else if (e.key === 'Enter' && shown[at]) open(shown[at]);
		else return;
		e.preventDefault();
	}
</script>

<div class="wrap" use:modal={{ onclose }}>
	<button class="scrim" aria-label="Close" tabindex="-1" onclick={onclose} transition:scrim
	></button>
	<div
		class="sheet glass"
		role="dialog"
		aria-modal="true"
		aria-label="Jump to a location"
		transition:pop={{ origin: 'top center', y: -8, scale: 0.96 }}
	>
		<label class="field">
			<span class="sr-only">Jump to a location</span>
			<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"
				><circle cx="11" cy="11" r="7" /><path d="M20 20l-4-4" /></svg
			>
			<input
				type="search"
				placeholder="Jump to a location"
				bind:value={q}
				oninput={() => (at = 0)}
				onkeydown={onkey}
				autocomplete="off"
			/>
		</label>
		<ul role="listbox" aria-label="Locations" bind:this={list}>
			{#each shown as l, i (l.key)}
				<li role="option" aria-selected={i === at}>
					<!-- eslint-disable svelte/no-navigation-without-resolve -- resolved above -->
					<a
						href={l.href}
						class:on={i === at}
						onclick={onclose}
						onmouseenter={() => {
							at = i;
							prefetch(l);
						}}
					>
						<strong>{l.name}</strong><span class="faint">{l.region}</span>
					</a>
					<!-- eslint-enable svelte/no-navigation-without-resolve -->
				</li>
			{:else}
				<li class="none muted">No location matches “{q}”.</li>
			{/each}
		</ul>
		<p class="hint faint">↑ ↓ to move · Enter to open · Esc to close</p>
	</div>
</div>

<style>
	.wrap {
		position: fixed;
		inset: 0;
		z-index: 60;
		display: grid;
		justify-items: center;
		align-items: start;
		padding: 12vh 16px 16px;
	}
	.scrim {
		position: fixed;
		inset: 0;
		border: 0;
		background: rgb(10 16 30 / 0.28);
		cursor: default;
	}
	.sheet {
		position: relative;
		width: min(520px, 100%);
		border-radius: 24px;
		padding: 10px;
		display: grid;
		gap: 6px;
		background: var(--surface);
	}
	.field {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 4px 12px;
		border-radius: 16px;
		background: var(--surface-2);
	}
	.field svg {
		fill: none;
		stroke: var(--text-2);
		stroke-width: 2;
		stroke-linecap: round;
	}
	.field input {
		flex: 1;
		border: 0;
		background: transparent;
		padding: 10px 0;
		font-size: var(--fs-md);
		outline: none;
	}
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
		max-height: 50vh;
		overflow-y: auto;
	}
	a {
		display: flex;
		justify-content: space-between;
		align-items: baseline;
		gap: 12px;
		padding: 10px 12px;
		border-radius: 14px;
		color: var(--text);
		text-decoration: none;
	}
	a {
		transition:
			background-color 120ms ease,
			box-shadow 120ms ease;
	}
	a.on {
		background: var(--sel);
		box-shadow: var(--sel-shadow);
	}
	a span {
		font-size: var(--fs-xs);
	}
	.none {
		padding: 12px;
	}
	.hint {
		margin: 2px 12px 4px;
		font-size: var(--fs-xs);
	}
</style>
