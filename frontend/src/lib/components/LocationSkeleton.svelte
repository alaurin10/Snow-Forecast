<!-- A forecast page's own shape while its forecast loads: the header, tabs and cards at
     their final places (LocationView), so nothing moves when it arrives. A saved location's
     (`place`) has its name, three elevations and a Compare button; a spot's its coordinates
     under the phone's header and one elevation. The styles are in theme.css: app.html paints
     a spot's before the app has started. -->
<script lang="ts">
	import type { Snippet } from 'svelte';

	interface Props {
		place?: boolean;
		/** The place's name, where it's already known. */
		name?: string;
		coords?: string;
		/** The avalanche line above the chart (backcountry places, on wide screens). */
		avalanche?: boolean;
		/** An alert's line above the chart. */
		alert?: boolean;
		backHref: string;
		backLabel: string;
		/** What the chart's card says meanwhile. */
		children: Snippet;
	}
	let {
		place = false,
		name = '',
		coords = '',
		avalanche = false,
		alert = false,
		backHref,
		backLabel,
		children
	}: Props = $props();
</script>

{#snippet back(tablet: boolean)}
	<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved by the page -->
	<a class="ls-btn glass back" class:ls-tback={tablet} href={backHref} aria-label={backLabel}>
		<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
			<path d="M15 5l-7 7 7 7" />
		</svg>
	</a>
{/snippet}
{#snippet title()}
	{#if name}<h1>{name}</h1>{:else}<span class="mp-skel ls-title"></span>{/if}
{/snippet}

<div class="locskel" class:place class:alert aria-busy="true">
	<div class="ls-phone">
		<div class="ls-head">
			{@render back(false)}
			{@render title()}
			<span class="ls-btn glass"></span>
			{#if place}<span class="ls-btn glass"></span>{/if}
		</div>
		{#if !place}<p class="ls-note num">{coords}</p>{/if}
		<div class="ls-row">
			<span class="ls-pill glass"></span><span class="ls-elev glass"></span>
		</div>
		{#if alert}<div class="ls-alert glass"></div>{/if}
		<div class="ls-tabs">
			{#each [1, 2, 3, 4] as i (i)}<span class="mp-skel"></span>{/each}
		</div>
	</div>
	<div class="ls-wide">
		<div class="ls-lhead">
			<div class="ls-trow">{@render back(true)}{@render title()}</div>
			<div class="ls-pills">
				{#each place ? [1, 2, 3, 4] : [1, 2, 3] as i (i)}<span class="ls-pill glass"></span>{/each}
			</div>
		</div>
		<div class="ls-tools">
			<span class="ls-tabpill glass"></span><span class="ls-elev glass"></span>
		</div>
		{#if alert}<div class="ls-alert glass"></div>{/if}
		{#if avalanche}<div class="card ls-thin"></div>{/if}
	</div>
	<div class="card ls-chart">
		<p class="loading glass" aria-live="polite">{@render children()}</p>
	</div>
	<div class="ls-wide"><div class="card ls-outlook"></div></div>
</div>

<style>
	.back {
		display: grid;
		place-items: center;
		color: var(--text);
	}
	.back svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	/* As the page sets it. */
	h1 {
		margin: 0;
		font-family: var(--font-num);
		font-weight: 700;
		letter-spacing: -0.03em;
		line-height: 1.05;
	}
	.ls-head h1 {
		flex: 1 1 auto;
		min-width: 0;
		font-size: var(--fs-2xl);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.ls-trow h1 {
		font-size: var(--fs-4xl);
	}
</style>
