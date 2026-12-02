<!-- High, medium or low confidence: three rising bars, like a phone's signal, and the word.
     No colour scale: this is about how sure the forecast is, never about how safe or how
     good a day is. A pill by default; `hero` is the big answer at the top of the
     Confidence tab; `bars` is the bars alone (the word is said elsewhere). -->
<script lang="ts">
	import { CONFIDENCE_WORD, type Confidence } from '../confidence';

	let {
		level,
		short = false,
		variant = 'pill'
	}: { level: Confidence | null; short?: boolean; variant?: 'pill' | 'hero' | 'bars' } = $props();
	const n = $derived(level === 'high' ? 3 : level === 'medium' ? 2 : level === 'low' ? 1 : 0);
	const word = $derived(level ? CONFIDENCE_WORD[level] : 'Unknown');
	// Each bar's height in px, shortest first.
	const heights = $derived(
		variant === 'hero' ? [14, 22, 30] : variant === 'bars' ? [6, 9.5, 13] : [7, 10, 13]
	);
</script>

{#if variant === 'bars'}
	<span class="meter bars-only {level ?? 'none'}" aria-hidden="true">
		<span class="bars">
			{#each heights as h, i (i)}<i class:on={i < n} style:height="{h}px"></i>{/each}
		</span>
	</span>
{:else}
	<span
		class="meter {variant} {level ?? 'none'}"
		title={short && variant === 'pill' ? `${word} confidence` : undefined}
	>
		<span class="bars" aria-hidden="true">
			{#each heights as h, i (i)}<i class:on={i < n} style:height="{h}px"></i>{/each}
		</span>
		{#if variant === 'hero'}
			<span class="hword"><strong>{word}</strong> confidence</span>
		{:else}
			<span class="word"
				>{word}{#if !short}&nbsp;confidence{:else}<span class="sr-only">&nbsp;confidence</span
					>{/if}</span
			>
		{/if}
	</span>
{/if}

<style>
	.meter {
		display: inline-flex;
		align-items: center;
		white-space: nowrap;
	}
	.pill {
		gap: 7px;
		padding: 3px 11px 3px 9px;
		border-radius: 999px;
		background: var(--surface-2);
		font-size: var(--fs-xs);
		font-weight: 600;
	}
	.bars {
		display: inline-flex;
		align-items: flex-end;
		gap: 2px;
		height: 13px;
	}
	.bars i {
		width: 4px;
		border-radius: 1.5px;
		background: var(--text-3);
		opacity: 0.3;
	}
	.bars i.on {
		background: var(--text);
		opacity: 1;
	}
	.none .word {
		color: var(--text-2);
		font-weight: 500;
	}
	/* The answer: big bars, the word large and "confidence" quiet beside it. */
	.hero {
		gap: 14px;
		flex-wrap: wrap;
	}
	.hero .bars {
		gap: 4px;
		height: 30px;
	}
	.hero .bars i {
		width: 9px;
		border-radius: 3px;
	}
	.hword {
		font-size: var(--fs-md);
		color: var(--text-2);
	}
	.hword strong {
		font-family: var(--font-num);
		font-size: var(--fs-3xl);
		font-weight: 700;
		line-height: 1.1;
		letter-spacing: -0.03em;
		color: var(--text);
		margin-right: 4px;
	}
	.none .hword strong {
		color: var(--text-2);
	}
	@media (max-width: 640px) {
		.hword strong {
			font-size: var(--fs-2xl);
		}
	}
</style>
