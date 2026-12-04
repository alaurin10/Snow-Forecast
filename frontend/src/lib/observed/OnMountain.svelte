<!--
  The top of the Observed tab where the resort has weather stations of its own: what
  each measured over its last seven days, highest first, by the elevation it stands at.
  Measured on the mountain, as the station's observer recorded it; a day with no record
  shows a dash, never a zero.
-->
<script lang="ts">
	import type { BandOut, MountainStation } from '../types.gen';
	import { safeHref } from '../links';
	import { weekday } from '../time';
	import { roughSnow } from '../confidence';
	import { elevation, type UnitSystem } from '../units';
	import { mountainRead } from './mountain';

	interface Props {
		stations: MountainStation[];
		bands: BandOut[];
		/** The location's date today (YYYY-MM-DD). */
		today: string;
		units: UnitSystem;
	}

	let { stations, bands, today, units }: Props = $props();
	const order = ['summit', 'mid', 'base'];
	const rows = $derived(
		[...stations]
			.sort((a, b) => order.indexOf(a.band) - order.indexOf(b.band))
			.map((st) => ({
				st,
				read: mountainRead(st, today, units),
				label: bands.find((b) => b.band === st.band)?.label ?? st.band
			}))
	);
	const networks = $derived([...new Set(stations.map((s) => s.network))].join(' and '));
	// Days a station hasn't published yet, by station: "Wed at Whistler Roundhouse".
	const pending = $derived(
		rows
			.filter((r) => r.read.pending)
			.map((r) => `${r.read.pending} at ${r.st.name}`)
			.join(', ') || null
	);
</script>

<section class="card" aria-labelledby="mtn-h">
	<div class="head">
		<h2 id="mtn-h">On the mountain · last 7 days</h2>
		<span class="tag">Measured</span>
	</div>
	<ul class="stations">
		{#each rows as { st, read, label } (st.id)}
			<li>
				<span class="where">
					{label} · {st.name} · {elevation(st.elev_m, units)}
				</span>
				<strong>{read.headline}</strong>
				{#if read.depth}
					<span class="chips">
						<span class="chip">
							{read.depth.cm < 1
								? 'No snow'
								: `${roughSnow(read.depth.cm, units)} ${units === 'imperial' ? 'in' : 'cm'}`} on the ground{read
								.depth.date === read.latest
								? ''
								: ` (${weekday(read.depth.date)})`}
						</span>
					</span>
				{/if}
				<ol class="week" aria-label="Day by day at {st.name}">
					{#each read.week as c (c.date)}
						<li class={c.kind}>
							<span class="sr-only">{c.label}</span>
							<span class="wd" aria-hidden="true">{c.day}</span>
							<span class="amt" aria-hidden="true">{c.amount}</span>
						</li>
					{/each}
				</ol>
				{#if safeHref(st.url)}
					<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
					<a class="src" href={safeHref(st.url)} target="_blank" rel="noopener noreferrer"
						>The station’s records</a
					>
				{/if}
			</li>
		{/each}
	</ul>
	<p class="muted small note">
		Recorded once a day by {networks}{pending ? `; ${pending} not published yet` : ''}. New snow in {units ===
		'imperial'
			? 'inches'
			: 'cm'}, rain with its unit; a dash is a day with no record.
	</p>
</section>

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
	ul,
	ol {
		margin: 0;
		padding: 0;
		list-style: none;
	}
	.stations > li {
		display: grid;
		gap: 8px;
		padding: 14px 0;
		border-top: 1px solid var(--grid);
	}
	.stations > li:first-child {
		border-top: 0;
	}
	.where {
		font-size: var(--fs-xs);
		font-weight: 600;
		color: var(--text-2);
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
	.week {
		display: grid;
		grid-template-columns: repeat(7, minmax(0, 1fr));
		gap: 4px;
	}
	.week li {
		display: grid;
		justify-items: center;
		gap: 2px;
		padding: 6px 2px;
		border-radius: var(--radius-sm);
		background: var(--surface-2);
		border-bottom: 3px solid transparent;
	}
	.week .snow {
		border-bottom-color: var(--snow);
	}
	.week .rain,
	.week .mix,
	.week .unsure {
		border-bottom-color: var(--rain);
	}
	.week .missing .amt {
		color: var(--text-3);
	}
	.wd {
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.amt {
		font-size: var(--fs-sm);
		font-weight: 700;
		white-space: nowrap;
	}
	.src {
		font-size: var(--fs-xs);
		justify-self: start;
	}
	.small {
		font-size: var(--fs-sm);
	}
	.note {
		margin: 4px 0 0;
	}
</style>
