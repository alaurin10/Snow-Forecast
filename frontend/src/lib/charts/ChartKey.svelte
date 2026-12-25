<!-- A chart's legend, right over its plot. Each scale's metric is named over that scale:
     the chart's own on the left; on the right the snow total, or the second metric in its
     place, which a tap swaps with the first. Between them, the chart's view switch if it
     has one. Under the names, a line of the plot's other marks. Both lines keep their
     height and the switch its place, whatever is named (layout: chart.css). -->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { KeyMark, KeyName } from './key';
	import MarkRow from './MarkRow.svelte';
	import Swatch from './Swatch.svelte';

	interface Props {
		left: KeyName;
		right?: KeyName | null;
		marks: KeyMark[];
		shades?: KeyMark[];
		/** Swaps the two metrics: the right-hand name is then a button. */
		onswap?: () => void;
		/** The view switch. */
		children?: Snippet;
	}
	let { left, right = null, marks, shades, onswap, children }: Props = $props();
</script>

{#snippet named(k: KeyName)}<Swatch kind={k.kind} color={k.color} /><span class="words">
		{k.unit ? `${k.name} ` : k.name}{#if k.unit}<small>{k.unit}</small>{/if}
	</span>{/snippet}

<div class="key">
	<span class="name" aria-hidden="true">{@render named(left)}</span>
	<div class="mid">{@render children?.()}</div>
	{#if right && onswap}
		<button
			class="name right"
			onclick={onswap}
			aria-label="Swap {left.name} and {right.name}"
			title="Swap"
		>
			{@render named(right)}
		</button>
	{:else if right}
		<span class="name right" aria-hidden="true">{@render named(right)}</span>
	{/if}
</div>
<MarkRow {marks} {shades} />

<style>
	.name {
		display: inline-flex;
		align-items: center;
		justify-self: start;
		gap: 6px;
		min-width: 0;
		height: 28px;
		font-size: var(--fs-xs);
		font-weight: 600;
		color: var(--text);
		white-space: nowrap;
	}
	.name small {
		font-size: var(--fs-2xs);
		font-weight: 500;
		color: var(--text-3);
	}
	/* Mirrored: its mark at the scale's edge. */
	.right {
		grid-column: 3;
		justify-self: end;
		flex-direction: row-reverse;
	}
	button.right {
		margin-right: -8px;
		padding: 0 8px;
		border: 0;
		border-radius: 999px;
		background: none;
		font-family: inherit;
		cursor: pointer;
		-webkit-tap-highlight-color: transparent;
		transition: background-color var(--ease);
	}
	button.right:active {
		background: var(--surface-2);
	}
	@media (hover: hover) {
		button.right:hover {
			background: var(--surface-2);
		}
	}
</style>
