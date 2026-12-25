<!--
  How sure each day is, the next ten in two rows of five (side by side on a wide
  screen): the day's amount, a bar from the ensembles' 10% to 90% for that day with the
  models' middle value as a dot, and the confidence bars. Every day shares one scale,
  so a long bar is an unsure day at a glance.
-->
<script lang="ts">
	import { CONFIDENCE_WORD, type DayRead } from '../confidence';
	import { weekday } from '../time';
	import { converters, snowNum, type UnitSystem } from '../units';
	import ConfidenceMeter from './ConfidenceMeter.svelte';

	interface Props {
		/** Day by day from today; the first ten are shown. */
		days: DayRead[];
		units: UnitSystem;
	}

	let { days, units }: Props = $props();
	const c = $derived(converters(units));
	const value = (d: DayRead) => d.median ?? d.mid;
	const shown = $derived(days.slice(0, 10));
	const groups = $derived(
		[
			{ label: 'Next 5 days', days: shown.slice(0, 5), from: 0 },
			{ label: 'Days 6–10', days: shown.slice(5, 10), from: 5 }
		].filter((g) => g.days.length)
	);
	// One scale for every day, never under 2 in (5 cm) so a dry week isn't all bar.
	const top = $derived(Math.max(5.08, ...shown.flatMap((d) => [d.hi ?? 0, value(d) ?? 0])));
	const pct = (cm: number) => Math.min(100, Math.max(0, (100 * cm) / top));
	const said = (d: DayRead) => {
		const v = value(d);
		const parts = [v === null ? 'no forecast' : `${snowNum(v, units)} ${c.snowUnit}`];
		if (d.lo !== null && d.hi !== null)
			parts.push(`likely ${snowNum(d.lo, units)} to ${snowNum(d.hi, units)} ${c.snowUnit}`);
		parts.push(d.confidence ? `${CONFIDENCE_WORD[d.confidence]} confidence` : 'confidence unknown');
		return parts.join(', ');
	};
</script>

<div class="groups">
	{#each groups as g (g.label)}
		<div class="group">
			<h3 class="eyebrow">{g.label}</h3>
			<ul>
				{#each g.days as d, i (d.date)}
					{@const v = value(d)}
					<li>
						<span class="when">
							<span class="wd">{g.from + i === 0 ? 'Today' : weekday(d.date)}</span><span
								class="md"
							>
								{Number(d.date.slice(8))}
							</span>
						</span>
						<span class="amt num" aria-hidden="true">{v === null ? '–' : snowNum(v, units)}</span>
						<span class="col" aria-hidden="true">
							{#if d.lo !== null && d.hi !== null}
								<i
									class="cap"
									style:bottom="{pct(d.lo)}%"
									style:height="max(8px, {pct(d.hi) - pct(d.lo)}%)"
								></i>
							{/if}
							{#if v !== null}<i class="dot" style:bottom="calc({pct(v)}% - 5px)"></i>{/if}
						</span>
						<ConfidenceMeter level={d.confidence} variant="bars" />
						<span class="sr-only">{said(d)}</span>
					</li>
				{/each}
			</ul>
		</div>
	{/each}
</div>

<style>
	.groups {
		display: grid;
		gap: 22px 48px;
	}
	@media (min-width: 768px) {
		.groups {
			grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		}
	}
	.group {
		display: grid;
		gap: 12px;
		min-width: 0;
	}
	h3 {
		margin: 0;
	}
	ul {
		display: grid;
		grid-template-columns: repeat(5, minmax(0, 1fr));
		gap: 2px;
		margin: 0;
		padding: 0;
		list-style: none;
	}
	li {
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 7px;
		min-width: 0;
	}
	.when {
		display: flex;
		flex-direction: column;
		align-items: center;
		line-height: 1.2;
	}
	.wd {
		font-size: var(--fs-sm);
		font-weight: 600;
	}
	.md {
		font-size: var(--fs-xs);
		color: var(--text-3);
	}
	.amt {
		font-size: var(--fs-lg);
		font-weight: 700;
		line-height: 1.1;
	}
	.col {
		position: relative;
		display: block;
		width: 16px;
		height: 96px;
		border-radius: 8px;
		background: var(--grid);
	}
	.cap {
		position: absolute;
		left: 0;
		right: 0;
		border-radius: 8px;
		background: color-mix(in srgb, var(--snow) 40%, transparent);
	}
	.dot {
		position: absolute;
		left: 3px;
		width: 10px;
		height: 10px;
		border-radius: 50%;
		background: var(--text);
		box-shadow: 0 0 0 2px var(--surface);
	}
	@media (max-width: 640px) {
		.col {
			height: 80px;
		}
	}
</style>
