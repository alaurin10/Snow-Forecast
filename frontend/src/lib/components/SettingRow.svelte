<!--
  One line of a settings card: a label (and at most a short note under it) on the left,
  its control on the right. Rows are split by hairlines; on a narrow screen the control
  wraps under the label and stays on the right. `stack` puts the control under the label
  at full width (the theme swatches, chips). With `href` the whole row is a link, with a
  chevron.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';

	let {
		label,
		sub,
		id,
		href,
		stack = false,
		children
	}: {
		label: string;
		sub?: string;
		id?: string;
		href?: string;
		stack?: boolean;
		children?: Snippet;
	} = $props();
</script>

{#snippet body()}
	<span class="label">
		<span {id}>{label}</span>
		{#if sub}<small>{sub}</small>{/if}
	</span>
	{#if children}<span class="control">{@render children()}</span>{/if}
	{#if href}<span class="chevron" aria-hidden="true"></span>{/if}
{/snippet}

{#if href}
	<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- callers pass resolve()d paths -->
	<a class="setrow link" {href}>{@render body()}</a>
{:else}
	<div class="setrow" class:stack>{@render body()}</div>
{/if}

<style>
	.setrow {
		display: flex;
		align-items: center;
		flex-wrap: wrap;
		gap: 8px 12px;
		padding: 11px 0;
		border-top: 1px solid var(--border);
		min-width: 0;
	}
	/* No line right under the card's title. */
	:global(h2) + .setrow,
	:global(.cardhead) + .setrow {
		border-top: 0;
		padding-top: 2px;
	}
	/* The label gives way first (its note wraps), so a control stays on the label's line
	   on a phone; only a control too wide for that drops under it. */
	.label {
		display: grid;
		gap: 1px;
		min-width: 0;
		flex: 1 1 7.5em;
	}
	small {
		font-size: var(--fs-xs);
		color: var(--text-3);
	}
	.control {
		display: flex;
		align-items: center;
		gap: 8px;
		margin-left: auto;
		min-width: 0;
		max-width: 100%;
	}
	.stack .control {
		flex-basis: 100%;
		margin-left: 0;
		display: block;
	}
	.link {
		color: inherit;
		text-decoration: none;
	}
	.link .label > span:first-child,
	.chevron {
		transition:
			color var(--ease),
			border-color var(--ease);
	}
	.link:hover .label > span:first-child {
		color: var(--accent-ink);
	}
	.link:hover .chevron {
		border-color: var(--accent-ink);
	}
	.link .control {
		color: var(--text-2);
		font-size: var(--fs-sm);
	}
	.chevron {
		width: 7px;
		height: 7px;
		border-right: 1.5px solid var(--text-3);
		border-top: 1.5px solid var(--text-3);
		transform: rotate(45deg);
		margin: 0 4px 0 2px;
		flex: none;
	}
	.link:not(:has(.control)) .chevron {
		margin-left: auto;
	}
</style>
