<!-- One line of a chart's marks, right over its plot: the chart's own from the left, the
     shades every chart shares from the right, so those hold their place as the others
     change. Its height is fixed; on a narrow phone a shade that doesn't fit is left out
     whole, the first one last. A small chart with many marks can take a second line
     (`wrap`). -->
<script lang="ts">
	import type { KeyMark } from './key';
	import Swatch from './Swatch.svelte';

	interface Props {
		marks: KeyMark[];
		/** From the right edge inward. */
		shades?: KeyMark[];
		wrap?: boolean;
		/** What the axis counts, at the right edge. */
		unit?: string;
	}
	let { marks, shades = [], wrap = false, unit }: Props = $props();
</script>

{#snippet item(m: KeyMark)}<span class="mark" title={m.title}>
		<Swatch kind={m.kind} color={m.color} />{m.label}
	</span>{/snippet}

<div class="legend" class:wrap>
	<div class="marks">
		{#each marks as m (m.label)}{@render item(m)}{/each}
	</div>
	{#if shades.length}<div class="shades">
			{#each shades as m (m.label)}{@render item(m)}{/each}
		</div>{/if}
	{#if unit}<span class="unit">{unit}</span>{/if}
</div>

<style>
	.legend {
		display: flex;
		justify-content: space-between;
		--gap: 12px;
		gap: 0 var(--gap);
		min-width: 0;
		height: 18px;
		font-size: var(--fs-2xs);
		font-weight: 500;
		line-height: 18px;
		color: var(--text-2);
		white-space: nowrap;
	}
	.marks,
	.shades {
		display: flex;
		gap: 0 var(--gap);
	}
	.marks {
		flex: none;
	}
	.shades {
		flex: 0 1 auto;
		min-width: 0;
		flex-flow: row-reverse wrap;
		overflow: hidden;
	}
	/* Nothing, first: so even the first shade goes to the hidden line rather than be cut. */
	.shades::before {
		content: '';
		height: 18px;
		margin-left: calc(-1 * var(--gap));
	}
	.mark {
		display: inline-flex;
		align-items: center;
		gap: 5px;
		height: 18px;
	}
	.unit {
		flex: none;
		color: var(--text-3);
	}
	@media (max-width: 400px) {
		.legend {
			--gap: 10px;
		}
	}
	.wrap {
		height: auto;
		min-height: 18px;
		margin-bottom: 6px;
	}
	.wrap .marks {
		flex: 1 1 auto;
		flex-wrap: wrap;
	}
</style>
