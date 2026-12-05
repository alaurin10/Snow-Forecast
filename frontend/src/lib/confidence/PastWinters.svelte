<!--
  How each model has done at the snow station over past winters (milestone 5): the
  self-hosted server's history (the start of each model run, so short range) and,
  lately, day-ahead runs, against the station's daily water. Shown from day one, until
  the live scorecard builds up, and folded away after.
-->
<script lang="ts">
	import { hscroll } from '../hscroll';
	import { historyName, historyRows, leanWords } from '../scores';
	import { monthDay } from '../time';
	import { converters, type UnitSystem } from '../units';
	import type { VerificationOut } from '../types.gen';

	interface Props {
		data: VerificationOut;
		units: UnitSystem;
		heading?: boolean;
	}

	let { data, units, heading = true }: Props = $props();
	const c = $derived(converters(units));
	const rows = $derived(historyRows(data.history ?? []));
	const first = $derived(
		rows
			.map((r) => r.first_day)
			.filter((d): d is string => !!d)
			.sort()[0] ?? null
	);
	const runs = $derived(Math.max(0, ...rows.map((r) => r.n_run)));
	const year = (d: string) => d.slice(0, 4);
	const wnum = (mm: number | null) => c.water(mm)?.toFixed(c.waterDigits) ?? '–';
	const pct = (v: number | null) => (v === null ? '–' : `${Math.round(v * 100)}%`);
	const bigWater = $derived(units === 'imperial' ? '0.5 in' : '13 mm');
</script>

{#if heading}<h3>Past winters</h3>{/if}
<p class="muted small">
	From past seasons, short-range model data: each model's first hours{runs
		? ' (and lately its day-ahead runs)'
		: ''} against what {data.station_name ?? 'the station'} measured, November to April{first
		? ` since ${monthDay(first)} ${year(first)}`
		: ''}. It shows how much each model's amounts run high or low here, not how well it does days
	ahead.
</p>
<div class="table-wrap" use:hscroll>
	<table class="data past">
		<thead>
			<tr>
				<th>Model</th>
				<th title="Its precipitation against the station's on wet days">Amounts</th>
				<th title="Average size of the miss on wet days">Average miss</th>
				<th title={`Days of ${bigWater} or more measured that it also forecast`}>Big days</th>
				<th title="Its say in the calibrated consensus (1 is an equal say)">Say</th>
				<th title="Wet days compared">Days</th>
			</tr>
		</thead>
		<tbody>
			{#each rows as r (r.model)}
				<tr>
					<th scope="row">{historyName(r.model)}</th>
					<td>{leanWords(r.bias)}</td>
					<td class="num">{wnum(r.mae_mm)}</td>
					<td class="num">{pct(r.hit_rate)}</td>
					<td class="num">×{r.weight.toFixed(2)}</td>
					<td class="num">{r.n_wet}</td>
				</tr>
			{/each}
		</tbody>
	</table>
</div>
<p class="faint small key">
	{c.waterUnit} of water a day, rain and snow alike, on days either side had any. A model's first two
	days and its longer range are learnt separately where they're different models (HRRR for GFS in the
	US, HRDPS for GEM).
	{#if data.calibration === 'apply'}
		The app's snow totals use a consensus corrected by these: each model scaled to take out how high
		or low it runs (by at most 0.6–1.6 times), the closer ones given more say.
	{:else if data.calibration === 'score'}
		A consensus corrected by these (each model scaled to take out how high or low it runs, the
		closer ones given more say) is scored next to the app's own; the app's totals switch to it once
		it has been closer.
	{/if}
</p>

<style>
	h3 {
		margin: 12px 0 4px;
		font-size: 0.95rem;
	}
	.small {
		font-size: 0.85rem;
	}
	.key {
		margin: 8px 0 0;
	}
	@media (max-width: 640px) {
		.past th:first-child {
			white-space: normal;
			min-width: 110px;
		}
	}
</style>
