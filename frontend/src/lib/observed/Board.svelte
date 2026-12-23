<!--
  The last five days on the mountain: a table of what each station says now, the highest
  first, each number under its own heading and with its unit, and beside it one large chart
  of them all (StationChart). Tap a station to see it alone. Every number is that station's
  own, at its own height.
-->
<script lang="ts">
	import type { BoardOut, BoardRow } from '../types.gen';
	import { glide } from '../glide';
	import { dayHour, weekday } from '../time';
	import { converters, distance, elevation, type UnitSystem } from '../units';
	import {
		amount,
		charted,
		daySum,
		heard,
		lastBy,
		nearestRow,
		readRow,
		shortName,
		total,
		type Sum
	} from './board';
	import StationChart, { type Series, type View } from './StationChart.svelte';

	interface Props {
		board: BoardOut;
		/** The location's name, left out of its stations' names. */
		place: string;
		units: UnitSystem;
		/** The elevation picked on the page: picking another shows the station nearest it. */
		elev_m?: number | null;
		hour: number | null;
		onhour: (hour: number | null, by: 'pointer' | 'key') => void;
	}

	let { board, place, units, elev_m = null, hour, onhour }: Props = $props();
	const c = $derived(converters(units));
	const rows = $derived(board.rows ?? []);
	const on = $derived(rows.filter((r) => r.group === 'on'));
	const near = $derived(rows.filter((r) => r.group === 'near'));

	const VIEWS: { id: View; label: string }[] = [
		{ id: 'snow', label: 'New snow' },
		{ id: 'depth', label: 'Depth' },
		{ id: 'temp', label: 'Temp' }
	];
	let view = $state<View>('snow');

	// --- Which stations the chart has ---
	const COLORS = ['var(--cmp1)', 'var(--cmp2)', 'var(--cmp3)', 'var(--cmp4)'];
	const all = $derived<Series[]>(
		charted(board).map((row, i) => ({
			row,
			name: shortName(row.name, place),
			color: COLORS[i % COLORS.length]
		}))
	);
	let picked = $state<string | null>(null);
	const one = $derived(rows.find((r) => r.id === picked) ?? null);
	const colorOf = $derived(
		new Map([
			...all.map((s) => [s.row.id, s.color] as const),
			// One that isn't among them, seen alone.
			...(one && !all.some((s) => s.row.id === one.id) ? [[one.id, COLORS[3]] as const] : [])
		])
	);
	const series = $derived<Series[]>(
		one
			? [
					{
						row: one,
						name: shortName(one.name, place),
						color: colorOf.get(one.id) ?? 'var(--snow)'
					}
				]
			: all
	);
	/** The stations named over the chart: all of them, the one picked alone among them. */
	const keys = $derived(one && !all.some((s) => s.row.id === one.id) ? series : all);
	const pick = (id: string) => (picked = picked === id ? null : id);
	// Another elevation picked at the top of the page: the station nearest it.
	let last: number | null | undefined;
	$effect(() => {
		if (last !== undefined && elev_m !== last) picked = nearestRow(rows, elev_m);
		last = elev_m;
	});

	// --- The readouts over the chart: a station each, and the forecast ---
	const hours = $derived(heard(board));
	const day = $derived(hour === null ? null : Math.floor(hour / 24));
	const isoAt = (k: number) =>
		`${board.dates[Math.floor(k / 24)]}T${String(k % 24).padStart(2, '0')}:00`;
	const when = $derived(
		view === 'snow'
			? day === null
				? '5 days'
				: weekday(board.dates[day])
			: hour === null
				? 'Now'
				: dayHour(isoAt(hour))
	);
	const sumTxt = (s: Sum | null) => {
		const a = amount(s?.v ?? null, units);
		return `${a.n}${a.u}${s?.atLeast ? '+' : ''}`;
	};
	const deg = (t: number | null) => (t === null ? '–' : `${Math.round(c.temp(t) ?? 0) || 0}°`);
	function value(r: BoardRow): string {
		if (view === 'snow')
			return sumTxt(
				day === null ? total(r.new_cm, board.now, board.now) : daySum(r.new_cm, day, board.now)
			);
		const back = hour === null ? (view === 'depth' ? 24 : 5) : 3;
		const v = lastBy(view === 'depth' ? r.depth_cm : r.temp_c, hour ?? board.now, back);
		if (view === 'temp') return deg(v);
		const a = amount(v, units);
		return a.n + a.u;
	}
	const guess = $derived.by(() => {
		const f = board.forecast;
		if (!f) return null;
		if (day !== null) return f.snow_cm[day] ?? null;
		const got = f.snow_cm.filter((v): v is number => v !== null);
		return got.length ? got.reduce((a, b) => a + b, 0) : null;
	});
	const guessTxt = $derived.by(() => {
		const a = amount(guess, units);
		return a.n + a.u;
	});
	const spoken = $derived(
		`${when}: ${series.map((s) => `${s.name} ${value(s.row)}`).join(', ')}${
			view === 'snow' && board.forecast ? `, forecast ${guessTxt}` : ''
		}`
	);

	const wet = (r: BoardRow) => (r.rain_mm ?? []).reduce<number>((a, v) => a + (v ?? 0), 0);
	const rainTxt = (mm: number) =>
		units === 'imperial' ? `${((c.water(mm) ?? 0) as number).toFixed(1)}″` : `${Math.round(mm)} mm`;
</script>

{#snippet cm()}
	{#if units === 'metric'}<small>cm</small>{/if}
{/snippet}

{#snippet num(a: { n: string; u: string }, more = false)}
	<span class:none={a.n === '–' || a.n === '0'}
		>{a.n}<small>{units === 'metric' ? '' : a.u}{more ? '+' : ''}</small></span
	>
{/snippet}

{#snippet line(r: BoardRow)}
	{@const v = readRow(r, board.now, null)}
	{@const rain = wet(r)}
	<tr class:picked={picked === r.id}>
		<th scope="row">
			<button
				aria-pressed={picked === r.id}
				title="{r.name}, {r.network}"
				onclick={() => pick(r.id)}
			>
				<i style:background={colorOf.get(r.id) ?? 'transparent'} class:off={!colorOf.has(r.id)}></i>
				<b>{shortName(r.name, place)}</b>
				<span class="num"
					>{elevation(r.elev_m, units)}{r.group === 'near'
						? ` · ${distance(r.km, units)}`
						: ''}</span
				>
			</button>
		</th>
		<td class="num big">{@render num(amount(v.day?.v ?? null, units), v.day?.atLeast)}</td>
		<td class="num big">
			{@render num(amount(v.all?.v ?? null, units), v.all?.atLeast)}
			{#if rain >= 1.2}<em>{rainTxt(rain)} rain</em>{/if}
		</td>
		<td class="num">{@render num(amount(v.depth, units))}</td>
		<td class="num"><span class:none={v.temp === null}>{deg(v.temp)}</span></td>
	</tr>
{/snippet}

<section class="card board" aria-labelledby="board-h">
	<h2 id="board-h">Last 5 days</h2>
	<div class="cols">
		<table>
			<thead>
				<tr>
					<th scope="col"><span class="sr-only">Station</span></th>
					<th scope="col">24 h {@render cm()}</th>
					<th scope="col">5 days {@render cm()}</th>
					<th scope="col">Depth {@render cm()}</th>
					<th scope="col">Temp</th>
				</tr>
			</thead>
			<tbody>
				{#each on as r (r.id)}{@render line(r)}{/each}
			</tbody>
			{#if near.length}
				<tbody>
					<tr class="group"><th scope="rowgroup" colspan="5">Nearby</th></tr>
					{#each near as r (r.id)}{@render line(r)}{/each}
				</tbody>
			{/if}
		</table>
		{#if all.length}
			<div class="big-chart">
				<div class="bar">
					<div class="seg" role="group" aria-label="Chart" use:glide>
						{#each VIEWS as v (v.id)}
							<button aria-pressed={view === v.id} onclick={() => (view = v.id)}>{v.label}</button>
						{/each}
					</div>
					<strong class="when num" class:then={hour !== null}>{when}</strong>
				</div>
				<div class="reads" role="group" aria-label="Stations">
					{#each keys as s (s.row.id)}
						<button
							class:dim={one && one.id !== s.row.id}
							aria-pressed={one?.id === s.row.id}
							onclick={() => pick(s.row.id)}
						>
							<span><i style:background={s.color}></i>{s.name}</span>
							<b class="num">{value(s.row)}</b>
						</button>
					{/each}
					{#if board.forecast}
						<div class:gone={view !== 'snow'}>
							<span><i class="dash"></i>Forecast</span>
							<b class="num">{guessTxt}</b>
						</div>
					{/if}
				</div>
				<StationChart
					{view}
					{series}
					forecast={board.forecast}
					dates={board.dates}
					now={board.now}
					{units}
					{hour}
					{hours}
					{onhour}
					{spoken}
				/>
			</div>
		{/if}
	</div>
</section>

<style>
	.board {
		display: grid;
		gap: 12px;
	}
	h2 {
		height: 24px;
		margin: 0;
	}
	.cols {
		display: grid;
		grid-template-columns: minmax(0, 436px) minmax(0, 1fr);
		gap: 28px;
		align-items: start;
	}

	/* --- The table --- */
	table {
		width: 100%;
		border-collapse: collapse;
		table-layout: fixed;
	}
	thead th {
		width: 58px;
		height: 38px;
		padding: 0 0 5px;
		font-size: var(--fs-sm);
		font-weight: 600;
		line-height: 1.15;
		text-align: right;
		vertical-align: bottom;
		color: var(--text-2);
	}
	thead small {
		display: block;
		font-size: var(--fs-2xs);
		font-weight: 500;
		color: var(--text-3);
	}
	thead th:first-child {
		width: auto;
	}
	tbody tr {
		height: 54px;
		border-top: 1px solid var(--border);
	}
	tbody tr.group {
		height: 32px;
	}
	.group th {
		padding-top: 8px;
		font-size: var(--fs-2xs);
		font-weight: 600;
		letter-spacing: 0.05em;
		text-align: left;
		text-transform: uppercase;
		color: var(--text-3);
	}
	.group + tr {
		border-top: 0;
	}
	tr.picked {
		background: color-mix(in srgb, var(--accent) 12%, transparent);
	}
	tbody th {
		padding: 0;
		text-align: left;
	}
	td {
		padding: 0;
		font-size: var(--fs-md);
		font-weight: 650;
		text-align: right;
		white-space: nowrap;
	}
	td.big {
		font-size: var(--fs-xl);
		font-weight: 700;
	}
	td small {
		font-size: 0.75em;
		font-weight: 600;
		color: var(--text-2);
	}
	td em {
		display: block;
		margin-top: -3px;
		font-size: var(--fs-2xs);
		font-style: normal;
		font-weight: 600;
		line-height: 13px;
		color: var(--rain-ink);
	}
	.none {
		font-weight: 500;
		color: var(--text-3);
	}
	tbody button {
		display: grid;
		grid-template-columns: 12px minmax(0, 1fr);
		column-gap: 8px;
		align-content: center;
		align-items: center;
		width: 100%;
		height: 53px;
		padding: 0 6px 0 4px;
		border: 0;
		border-radius: 8px;
		font: inherit;
		text-align: left;
		color: var(--text);
		background: transparent;
		cursor: pointer;
	}
	tbody button:focus-visible {
		outline: 2px solid var(--focus);
		outline-offset: -2px;
	}
	tbody button b {
		overflow: hidden;
		font-size: var(--fs-md);
		font-weight: 650;
		line-height: 1.2;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	tbody button span {
		grid-column: 2;
		font-size: var(--fs-xs);
		font-weight: 400;
		color: var(--text-2);
		white-space: nowrap;
	}
	i {
		display: inline-block;
		flex: none;
		width: 12px;
		height: 12px;
		border-radius: 3px;
	}
	i.off {
		border: 1.5px solid var(--text-3);
	}
	.reads i.dash {
		height: 0;
		border-top: 2px dashed var(--text-2);
		border-radius: 0;
	}

	/* --- The chart and what it reads --- */
	.big-chart {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: 10px;
		min-width: 0;
	}
	.bar {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 10px;
		height: 38px;
	}
	.when {
		font-size: var(--fs-md);
		font-weight: 650;
		white-space: nowrap;
		color: var(--text-2);
	}
	.when.then {
		color: var(--accent);
	}
	.reads {
		position: relative;
		display: flex;
		gap: 22px;
		height: 44px;
	}
	.reads > * {
		min-width: 46px;
		transition: opacity var(--ease);
	}
	.reads button {
		padding: 0;
		border: 0;
		border-radius: 6px;
		font: inherit;
		text-align: left;
		color: var(--text);
		background: transparent;
		cursor: pointer;
	}
	.reads button:focus-visible {
		outline: 2px solid var(--focus);
		outline-offset: 3px;
	}
	.reads .dim {
		opacity: 0.45;
	}
	.reads .gone {
		visibility: hidden;
	}
	.reads span {
		display: flex;
		align-items: center;
		gap: 5px;
		overflow: hidden;
		font-size: var(--fs-xs);
		line-height: 18px;
		white-space: nowrap;
		color: var(--text-2);
	}
	.reads span i {
		width: 11px;
		height: 11px;
	}
	.reads b {
		display: block;
		font-size: var(--fs-xl);
		font-weight: 700;
		line-height: 26px;
	}
	@media (max-width: 1000px) {
		.cols {
			grid-template-columns: minmax(0, 1fr);
			gap: 18px;
		}
	}
	@media (max-width: 640px) {
		.board {
			padding-inline: 14px;
		}
		thead th {
			width: 50px;
			font-size: var(--fs-xs);
		}
		tbody button {
			column-gap: 7px;
			padding: 0 4px 0 0;
		}
		tbody button b {
			display: -webkit-box;
			-webkit-box-orient: vertical;
			-webkit-line-clamp: 2;
			line-clamp: 2;
			font-size: var(--fs-sm);
			line-height: 1.1;
			white-space: normal;
		}
		tbody button span {
			font-size: var(--fs-2xs);
		}
		tbody button i {
			grid-row: 1 / 3;
		}
		.seg button {
			padding-inline: 12px;
		}
		.when {
			font-size: var(--fs-sm);
		}
		/* A long name goes on two lines: every one is whole. */
		.reads {
			align-items: end;
			justify-content: space-between;
			gap: 8px;
			height: 56px;
		}
		.reads > * {
			flex: 0 1 auto;
		}
		.reads span {
			align-items: baseline;
			overflow: visible;
			font-size: var(--fs-2xs);
			line-height: 14px;
			letter-spacing: -0.01em;
			white-space: normal;
		}
	}
	/* The narrowest phones. */
	@media (max-width: 350px) {
		thead th {
			width: 43px;
			font-size: var(--fs-2xs);
		}
		td {
			font-size: var(--fs-sm);
		}
		td.big {
			font-size: var(--fs-md);
		}
		tbody button b {
			font-size: var(--fs-xs);
		}
		tbody button span,
		.reads span {
			font-size: var(--fs-3xs);
			letter-spacing: -0.02em;
		}
		.reads {
			gap: 5px;
		}
		.reads > * {
			min-width: 0;
		}
		.seg button {
			padding-inline: 9px;
		}
		.reads b {
			font-size: var(--fs-lg);
		}
		.reads span i {
			width: 8px;
			height: 8px;
		}
	}
</style>
