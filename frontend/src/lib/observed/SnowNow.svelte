<!--
  The snow now, estimated at each elevation from the last two days of weather there: a
  label in a few words and its facts as chips, highest first. Then the latest field
  report nearby, what someone actually saw. An estimate, never a report.
-->
<script lang="ts">
	import { safeHref } from '../links';
	import type { BandOut, NearbyReport } from '../types.gen';
	import { reportFrom } from '../webcams';
	import { weekday } from '../time';
	import { elevation, type UnitSystem } from '../units';
	import { surfaces } from './surface';

	interface Props {
		bands: BandOut[];
		/** The latest field report nearby, if any. */
		report?: NearbyReport | null;
		units: UnitSystem;
	}

	let { bands, report = null, units }: Props = $props();
	const rows = $derived(surfaces(bands, units));
	const away = (km: number) =>
		units === 'imperial'
			? `${Math.max(1, Math.round(km * 0.621371))} mi`
			: `${Math.max(1, Math.round(km))} km`;
	const seen = $derived(
		report ? weekday((report.report.day ?? report.report.time).slice(0, 10)) : ''
	);
</script>

{#if rows.length}
	<section class="card" aria-labelledby="now-h">
		<div class="head">
			<h2 id="now-h">The snow now</h2>
			<span class="tag">Estimate</span>
		</div>
		<ul>
			{#each rows as s (s.band)}
				<li>
					<span class="where">{s.label} · {elevation(s.elev_m, units)}</span>
					<strong>{s.title}</strong>
					<span class="chips">
						{#each s.chips as c (c)}<span class="chip">{c}</span>{/each}
					</span>
				</li>
			{/each}
		</ul>
		{#if report}
			<div class="seen">
				<span class="eyebrow">Seen {seen} · {away(report.distance_km)} away</span>
				{#if safeHref(report.report.url)}
					<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
					<a href={safeHref(report.report.url)} target="_blank" rel="noopener noreferrer"
						>{report.report.title || 'Field report'}</a
					>
				{:else}
					<strong>{report.report.title || 'Field report'}</strong>
				{/if}
				<span class="from">{reportFrom(report.report)}</span>
			</div>
		{/if}
	</section>
{/if}

<style>
	.head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		margin-bottom: 4px;
	}
	.head h2 {
		margin: 0;
	}
	.tag {
		padding: 3px 10px;
		border-radius: 999px;
		background: var(--surface-2);
		font-size: var(--fs-xs);
		font-weight: 600;
		color: var(--text-2);
	}
	ul {
		margin: 0;
		padding: 0;
		list-style: none;
	}
	li {
		display: grid;
		gap: 6px;
		padding: 12px 0;
		border-top: 1px solid var(--grid);
	}
	li:first-child {
		border-top: 0;
	}
	.where {
		font-size: var(--fs-xs);
		font-weight: 600;
		color: var(--text-2);
		white-space: nowrap;
	}
	strong {
		font-size: var(--fs-lg);
		line-height: 1.2;
	}
	.chips {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.chip {
		padding: 4px 10px;
		border-radius: 999px;
		background: var(--surface-2);
		font-size: var(--fs-xs);
		font-weight: 600;
		line-height: 1.2;
		white-space: nowrap;
	}
	.seen {
		display: grid;
		gap: 4px;
		margin-top: 6px;
		padding: 12px 14px;
		border-radius: var(--radius-sm);
		background: var(--surface-2);
	}
	.seen a,
	.seen strong {
		font-size: var(--fs-md);
		font-weight: 600;
		line-height: 1.35;
	}
	.from {
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
</style>
