<!--
  The last seven days at the station, one column each: rain or snow, the new snow
  measured beside what was forecast the evening before (dashed), the amount, and the
  high and low. Every day shares one scale. A high above freezing is bold.
-->
<script lang="ts">
	import { converters, snowNum, temperature, type UnitSystem } from '../units';
	import { weekday } from '../time';
	import type { ObsDay } from './read';

	interface Props {
		days: ObsDay[];
		/** Forecast new snow by date (cm), where the day was checked. */
		forecasts: Map<string, number>;
		units: UnitSystem;
		/** The location's date today (YYYY-MM-DD). */
		today: string;
	}

	let { days, forecasts, units, today }: Props = $props();
	const c = $derived(converters(units));
	const week = $derived(days.slice(-7));
	const hasForecast = $derived(week.some((d) => forecasts.has(d.date)));
	const top = $derived(
		Math.max(5.08, ...week.flatMap((d) => [d.new_cm ?? 0, forecasts.get(d.date) ?? 0]))
	);
	const pct = (cm: number | null | undefined) =>
		cm === null || cm === undefined ? 0 : Math.min(100, (100 * cm) / top);
	const deg = (t: number | null) => temperature(t, units).replace(/[CF]$/, '');
	const KIND: Record<string, string> = {
		snow: 'snow',
		mix: 'rain and snow',
		rain: 'rain',
		dry: 'dry'
	};
	const said = (d: ObsDay) => {
		const f = forecasts.get(d.date);
		return [
			d.new_cm === null ? 'no reading' : `${snowNum(d.new_cm, units)} ${c.snowUnit} new snow`,
			f === undefined ? '' : `forecast ${snowNum(f, units)} ${c.snowUnit}`,
			d.kind ? KIND[d.kind] : '',
			d.tmax_c === null ? '' : `high ${temperature(d.tmax_c, units)}`,
			d.tmin_c === null ? '' : `low ${temperature(d.tmin_c, units)}`
		]
			.filter(Boolean)
			.join(', ');
	};
</script>

<div class="strip">
	<div class="head">
		<h3>Last 7 days</h3>
		{#if hasForecast}
			<span class="legend" aria-hidden="true">
				<span><i class="key fell"></i>Fell</span>
				<span><i class="key fc"></i>Forecast</span>
			</span>
		{/if}
	</div>
	<ol>
		{#each week as d (d.date)}
			{@const f = forecasts.get(d.date)}
			<li class:today={d.date === today}>
				<span class="when" aria-hidden="true"
					><span class="wd">{d.date === today ? 'Today' : weekday(d.date)}</span><span class="md"
						>{Number(d.date.slice(8))}</span
					></span
				>
				<span class="kind" aria-hidden="true">
					{#if d.kind === 'snow'}
						<svg width="14" height="14" viewBox="0 0 18 18"
							><path class="flake" d="M9 2v14M3 5.5l12 7M3 12.5l12-7" /></svg
						>
					{:else if d.kind === 'rain'}
						<svg width="14" height="14" viewBox="0 0 18 18"
							><path
								class="drop"
								d="M9 2.5c-2.6 3.3-4 5.5-4 7.4a4 4 0 0 0 8 0c0-1.9-1.4-4.1-4-7.4z"
							/></svg
						>
					{:else if d.kind === 'mix'}
						<svg width="24" height="14" viewBox="0 0 30 18"
							><path
								class="drop"
								d="M7 3c-2.3 3-3.6 5-3.6 6.7a3.6 3.6 0 0 0 7.2 0C10.6 8 9.3 6 7 3z"
							/><path class="flake" d="M21 3v12M15.8 6l10.4 6M15.8 12l10.4-6" /></svg
						>
					{/if}
				</span>
				<span class="bars" aria-hidden="true">
					<i class="bar fell" style:height="max(2px, {pct(d.new_cm)}%)"></i>
					{#if hasForecast}
						<i class="bar fc" class:none={f === undefined} style:height="max(2px, {pct(f)}%)"></i>
					{/if}
				</span>
				<span class="amt num" aria-hidden="true"
					>{d.new_cm === null
						? '–'
						: Number(snowNum(d.new_cm, units)) > 0
							? snowNum(d.new_cm, units)
							: '0'}</span
				>
				<span class="temps num" aria-hidden="true"
					><span class:warm={(d.tmax_c ?? -1) > 0}>{deg(d.tmax_c)}</span><span class="lo"
						>{deg(d.tmin_c)}</span
					></span
				>
				<span class="sr-only">{weekday(d.date)}: {said(d)}</span>
			</li>
		{/each}
	</ol>
</div>

<style>
	.strip {
		display: grid;
		gap: 10px;
		min-width: 0;
	}
	.head {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		justify-content: space-between;
		gap: 4px 12px;
	}
	h3 {
		margin: 0;
		font-size: var(--fs-md);
	}
	.legend {
		display: inline-flex;
		gap: 12px;
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.legend span {
		display: inline-flex;
		align-items: center;
		gap: 5px;
	}
	.key {
		display: inline-block;
		width: 11px;
		height: 11px;
		border-radius: 3px;
	}
	.key.fell {
		background: var(--snow);
	}
	.key.fc {
		border: 1.5px dashed var(--text-2);
	}
	ol {
		display: grid;
		grid-template-columns: repeat(7, minmax(0, 1fr));
		gap: 2px;
		margin: 0;
		padding: 0;
		list-style: none;
	}
	li {
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 6px;
		min-width: 0;
		padding: 8px 0;
		border-radius: 14px;
	}
	li.today {
		background: color-mix(in srgb, var(--snow) 9%, transparent);
	}
	.when {
		display: flex;
		flex-direction: column;
		align-items: center;
		line-height: 1.2;
		white-space: nowrap;
	}
	.wd {
		font-size: var(--fs-xs);
		font-weight: 600;
	}
	.md {
		font-size: var(--fs-2xs);
		color: var(--text-3);
	}
	.kind {
		display: flex;
		align-items: center;
		justify-content: center;
		height: 16px;
	}
	.kind path {
		fill: none;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.flake {
		stroke: var(--snow-night);
	}
	.drop {
		stroke: var(--rain-ink);
	}
	.bars {
		display: flex;
		align-items: flex-end;
		justify-content: center;
		gap: 3px;
		width: 100%;
		height: 96px;
		border-bottom: 1px solid var(--border);
	}
	.bar {
		display: block;
		width: 13px;
		border-radius: 4px 4px 0 0;
	}
	.bar.fell {
		background: var(--snow);
	}
	.bar.fc {
		border: 1.5px dashed var(--text-2);
		border-bottom: 0;
	}
	.bar.fc.none {
		visibility: hidden;
	}
	.amt {
		font-size: var(--fs-md);
		font-weight: 700;
		line-height: 1.1;
	}
	.temps {
		display: flex;
		flex-direction: column;
		align-items: center;
		line-height: 1.25;
		font-size: var(--fs-xs);
		white-space: nowrap;
	}
	.temps .warm {
		font-weight: 700;
	}
	.temps .lo {
		color: var(--text-3);
	}
	@media (max-width: 640px) {
		.bars {
			height: 80px;
		}
		.bar {
			width: 11px;
		}
	}
</style>
