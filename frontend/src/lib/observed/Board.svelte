<!--
  The last five days on the mountain, on one board: a row per station, the highest first,
  under the same five days. A row has the snow that fell, in bars and by day, over a strip
  in its temperature's colours, and beside them what it reads now: the last day's snow,
  the five days', how deep it is and how cold. Pointing at an hour reads every row then, in
  the same places. Every number is that station's own, at its own height.
-->
<script lang="ts">
	import type { BoardOut, BoardRow } from '../types.gen';
	import { compass } from '../conditions';
	import { linePath, nearest } from '../map/stations';
	import { tempColor } from '../map/precip/totalgl';
	import { dayHour, weekday } from '../time';
	import { converters, distance, elevation, type UnitSystem } from '../units';
	import {
		BAR_H,
		bars,
		DAYS,
		daySpan,
		daySum,
		dayWind,
		heard,
		nearestRow,
		readRow,
		readWind,
		shortName,
		SLOTS,
		tallest,
		tempRuns,
		type Sum
	} from './board';

	interface Props {
		board: BoardOut;
		/** The location's name, left out of its stations' names. */
		place: string;
		units: UnitSystem;
		/** The elevation picked on the page: its nearest row is lit. */
		elev_m?: number | null;
	}

	let { board, place, units, elev_m = null }: Props = $props();
	const c = $derived(converters(units));
	const rows = $derived(board.rows ?? []);
	const on = $derived(rows.filter((r) => r.group === 'on'));
	const near = $derived(rows.filter((r) => r.group === 'near'));
	const wind = $derived(board.wind ?? null);
	const lit = $derived(nearestRow(rows, elev_m));
	const days = Array.from({ length: DAYS }, (_, d) => d);
	const today = $derived(Math.floor(board.now / 24));

	// --- The numbers ---
	/** Snow in whole units, but a little of it isn't none. */
	const snowTxt = (cm: number): string => {
		const v = c.snow(cm) ?? 0;
		return v >= 0.05 && v < 0.95 ? v.toFixed(1) : String(Math.round(v));
	};
	const sumTxt = (s: Sum | null) => (s === null ? '–' : snowTxt(s.v));
	const none = (s: Sum | null) => s === null || snowTxt(s.v) === '0';
	const whole = (v: number | null) => (v === null ? '–' : String(Math.round(v) || 0));
	const deg = (t: number | null) => (t === null ? '–' : `${whole(c.temp(t))}°`);
	const wet = (mm: number) => (units === 'imperial' ? mm >= 0.25 : mm >= 0.1);
	const rainTxt = (mm: number) => {
		const v = c.water(mm) ?? 0;
		return units === 'imperial' ? v.toFixed(v < 0.095 ? 2 : 1) : v.toFixed(v < 1 ? 1 : 0);
	};

	// --- The plots ---
	const BAR = 40; // px, the tallest bar
	const GUST = 34;
	let width = $state(500);
	const x = $derived((k: number) => (k / SLOTS) * width);
	const barW = $derived(Math.max(1, x(BAR_H) - (width > 420 ? 3 : 1.5)));
	const top = $derived(tallest(rows));
	const h = $derived((cm: number) => (cm > 0 ? Math.max(1.5, (cm / top) * BAR) : 0));
	const drawn = $derived(
		rows.map((r) => {
			const rain = r.rain_mm ? bars(r.rain_mm) : [];
			return {
				id: r.id,
				// Rain at the depth it would have had as snow, about ten times the water.
				bars: bars(r.new_cm).map((v, i) => ({
					snow: h(v ?? 0),
					rain: h(rain[i] ?? 0),
					none: v === null
				})),
				runs: tempRuns(r.temp_c, board.now)
			};
		})
	);
	const plotOf = $derived(new Map(drawn.map((d) => [d.id, d])));
	const gustTop = $derived(
		Math.max(40, ...(wind ? [...wind.gust_kmh, ...wind.wind_kmh].map((v) => v ?? 0) : []))
	);
	const gy = $derived((v: number) => GUST - (v / gustTop) * (GUST - 3));

	// --- Reading an hour ---
	let hour = $state<number | null>(null);
	/** Read by keyboard: put away when the focus moves on. */
	let keyed = false;
	const hours = $derived(heard(board));
	const isoAt = (k: number) =>
		`${board.dates[Math.floor(k / 24)]}T${String(k % 24).padStart(2, '0')}:00`;
	const when = $derived(hour === null ? 'Now' : dayHour(isoAt(hour)));
	function point(e: PointerEvent) {
		keyed = false;
		const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
		hour = nearest(hours, ((e.clientX - box.left) / Math.max(1, box.width)) * SLOTS);
	}
	/** A mouse that leaves reads now again; a finger's hour stays to be read. */
	const leave = (e: PointerEvent) => e.pointerType === 'mouse' && (hour = null);
	let el = $state<HTMLElement>();
	function outside(e: PointerEvent) {
		if (hour !== null && el && !el.contains(e.target as Node)) hour = null;
	}
	function key(e: KeyboardEvent) {
		if (e.key === 'Escape') {
			hour = null;
			return;
		}
		const step = { ArrowLeft: -1, ArrowRight: 1, Home: -SLOTS, End: SLOTS }[e.key];
		if (step === undefined || !hours.length) return;
		e.preventDefault();
		keyed = true;
		const at = hour === null ? hours.length : hours.indexOf(nearest(hours, hour)!);
		hour = hours[Math.min(hours.length - 1, Math.max(0, at + step))];
	}
	const spoken = $derived(
		`${when}: ${rows
			.map((r) => {
				const v = readRow(r, board.now, hour);
				return `${shortName(r.name, place)} ${whole(c.snow(v.depth))} ${c.snowUnit} deep, ${deg(v.temp)}`;
			})
			.join('; ')}`
	);
	const w = $derived(wind ? readWind(wind, board.now, hour) : null);
</script>

<svelte:window onpointerdown={outside} />

{#snippet who(
	r: { name: string; url?: string | null; elev_m: number | null; km: number; network: string },
	away: boolean
)}
	<span class="who" role="rowheader" title="{r.name}, {r.network}">
		<b>{shortName(r.name, place)}</b>
		<span class="num">{elevation(r.elev_m, units)}{away ? ` · ${distance(r.km, units)}` : ''}</span>
	</span>
{/snippet}

{#snippet days5()}
	{#each days as d (d)}
		<i class="day" class:today={d === today} style:left="{(d / DAYS) * 100}%"
			><small>{d === today ? 'Today' : weekday(board.dates[d])}</small></i
		>
	{/each}
	{#if hour !== null}<i class="cur" style:left="{(hour / SLOTS) * 100}%"></i>{/if}
{/snippet}

{#snippet line(r: BoardRow)}
	{@const v = readRow(r, board.now, hour)}
	{@const p = plotOf.get(r.id)!}
	<div class="r" class:lit={r.id === lit} role="row">
		{@render who(r, r.group === 'near')}
		<span
			class="plot"
			role="presentation"
			onpointermove={point}
			onpointerdown={point}
			onpointerleave={leave}
		>
			{@render days5()}
			<svg {width} height={BAR + 1} aria-hidden="true">
				{#each p.bars as b, i (i)}
					{#if !b.none}
						<line
							class="ground"
							x1={x(i * BAR_H)}
							x2={x((i + 1) * BAR_H)}
							y1={BAR + 0.5}
							y2={BAR + 0.5}
						/>
					{/if}
					{#if b.snow}
						<rect
							class="snow"
							x={x(i * BAR_H) + (x(BAR_H) - barW) / 2}
							width={barW}
							y={BAR - b.snow}
							height={b.snow}
							rx="1.5"
						/>
					{/if}
					{#if b.rain}
						<rect
							class="rain"
							x={x(i * BAR_H) + (x(BAR_H) - barW) / 2}
							width={barW}
							y={BAR - b.snow - b.rain}
							height={b.rain}
							rx="1.5"
						/>
					{/if}
				{/each}
			</svg>
			<span class="sums">
				{#each days as d (d)}
					{@const s = daySum(r.new_cm, d, board.now)}
					{@const wetDay = r.rain_mm ? (daySum(r.rain_mm, d, board.now)?.v ?? 0) : 0}
					<span class="num" role="cell">
						<b class:zero={none(s)}
							>{sumTxt(s)}{#if s?.atLeast}<sup>+</sup>{/if}</b
						>
						{#if wet(wetDay)}<em>{rainTxt(wetDay)}</em>{/if}
					</span>
				{/each}
			</span>
			<svg {width} height="7" aria-hidden="true">
				{#each p.runs as t (t.from)}
					<rect
						x={x(t.from)}
						width={x(t.to - t.from) + 0.4}
						y="0"
						height="7"
						fill="rgb({tempColor(t.t).join(',')})"
					/>
				{/each}
			</svg>
			<span class="spans">
				{#each days as d (d)}
					{@const t = daySpan(r.temp_c, d)}
					<span class="num" role="cell">
						{#if t}<i>{deg(t[0])}</i> <b class:thaw={t[1] > 0}>{deg(t[1])}</b>{:else}<i>–</i>{/if}
					</span>
				{/each}
			</span>
		</span>
		<span class="say num">
			<span role="cell" class="big" class:zero={none(v.day)}
				>{sumTxt(v.day)}{#if v.day?.atLeast}<sup>+</sup>{/if}</span
			>
			<span role="cell" class="big" class:zero={none(v.all)}
				>{sumTxt(v.all)}{#if v.all?.atLeast}<sup>+</sup>{/if}</span
			>
			<span role="cell">{whole(c.snow(v.depth))}</span>
			<span role="cell">{deg(v.temp)}</span>
		</span>
	</div>
{/snippet}

<section class="card board" aria-labelledby="board-h" bind:this={el}>
	<div class="r head" role="row">
		<h2 id="board-h">Last 5 days</h2>
		<div
			class="plot dates"
			bind:clientWidth={width}
			role="slider"
			tabindex="0"
			aria-label="Hour"
			aria-valuemin="0"
			aria-valuemax={SLOTS - 1}
			aria-valuenow={hour ?? board.now}
			aria-valuetext={spoken}
			onpointermove={point}
			onpointerdown={point}
			onpointerleave={leave}
			onblur={() => keyed && (hour = null)}
			onkeydown={key}
		>
			{#each days as d (d)}
				<span class:today={d === today}>{d === today ? 'Today' : weekday(board.dates[d])}</span>
			{/each}
		</div>
		<span class="when num" class:then={hour !== null}>{when}</span>
		<span class="say">
			<span>24 h<small>{c.snowUnit}</small></span>
			<span>Total<small>{c.snowUnit}</small></span>
			<span>Depth<small>{c.snowUnit}</small></span>
			<span>Temp<small>{c.tempUnit}</small></span>
		</span>
	</div>

	{#if wind && w}
		<div class="r windy" role="row">
			{@render who(wind, wind.group === 'near')}
			<span
				class="plot"
				role="presentation"
				onpointermove={point}
				onpointerdown={point}
				onpointerleave={leave}
			>
				{@render days5()}
				<svg {width} height={GUST + 1} aria-hidden="true">
					<line class="ground" x1="0" x2={x(board.now)} y1={GUST + 0.5} y2={GUST + 0.5} />
					<path class="blow" d={linePath(wind.wind_kmh, x, gy)} />
					<path class="gust" d={linePath(wind.gust_kmh, (k) => x(k + 1), gy)} />
				</svg>
				<span class="sums">
					{#each days as d (d)}
						{@const g = dayWind(wind, d)}
						<span class="num" role="cell">
							<b class:zero={!g}>{g ? whole(c.speed(g.v)) : '–'}</b>
							{#if g?.dir != null}<small>{compass(g.dir)}</small>{/if}
						</span>
					{/each}
				</span>
			</span>
			<span class="say num">
				<span role="cell"><small>Wind</small>{whole(c.speed(w.wind))}</span>
				<span role="cell"><small>Gust</small>{whole(c.speed(w.gust))}</span>
				<span role="cell"
					><small>From</small>{w.dir === null || !w.wind ? '–' : compass(w.dir)}</span
				>
				<span role="cell"><small>&nbsp;</small><i>{c.speedUnit}</i></span>
			</span>
		</div>
	{/if}
	{#each on as r (r.id)}
		{@render line(r)}
	{/each}
	{#if board.forecast}
		<div class="r fc" role="row">
			<span class="who" role="rowheader">
				<b>Forecast</b>
				<span class="num">{elevation(board.forecast.elev_m, units)}</span>
			</span>
			<span class="plot" role="presentation">
				<span class="sums">
					{#each days as d (d)}
						{@const f = board.forecast.snow_cm[d] ?? null}
						<span class="num" role="cell"
							><b class:zero={f === null}>{f === null ? '–' : snowTxt(f)}</b></span
						>
					{/each}
				</span>
			</span>
			<span class="say"></span>
		</div>
	{/if}
	{#if near.length}
		<h3>Nearby</h3>
		{#each near as r (r.id)}
			{@render line(r)}
		{/each}
	{/if}
</section>

<style>
	.board {
		--who: 178px;
		--say: 212px;
		display: grid;
		padding-bottom: 8px;
	}
	.r {
		display: grid;
		grid-template-columns: var(--who) minmax(0, 1fr) var(--say);
		column-gap: 14px;
		align-items: center;
		height: 96px;
		border-top: 1px solid var(--border);
	}
	.head {
		grid-template-rows: 26px 18px;
		height: 50px;
		padding-bottom: 6px;
		border-top: 0;
	}
	h2 {
		grid-row: 1 / 3;
		align-self: center;
		margin: 0;
		white-space: nowrap;
	}
	h3 {
		height: 34px;
		margin: 0;
		padding-top: 14px;
		border-top: 1px solid var(--border);
		font-size: var(--fs-2xs);
		font-weight: 600;
		letter-spacing: 0.05em;
		line-height: 18px;
		text-transform: uppercase;
		color: var(--text-3);
	}
	h3 + .r {
		border-top: 0;
	}
	.who {
		display: grid;
		min-width: 0;
		gap: 1px;
	}
	.who b {
		overflow: hidden;
		font-size: var(--fs-md);
		font-weight: 650;
		line-height: 1.25;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.who span {
		font-size: var(--fs-xs);
		color: var(--text-2);
		white-space: nowrap;
	}
	.lit .who b {
		color: var(--accent);
	}

	/* The five days: the same width in every row, so they line up. */
	.plot {
		position: relative;
		display: block;
		height: 100%;
		min-width: 0;
		padding-top: 7px;
		cursor: crosshair;
		touch-action: pan-y;
		user-select: none;
	}
	.plot svg {
		position: relative;
		display: block;
		overflow: visible;
	}
	.day,
	.cur {
		position: absolute;
		top: 0;
		bottom: 0;
	}
	.day {
		width: 20%;
		border-left: 1px solid var(--grid);
	}
	.day.today {
		background: color-mix(in srgb, var(--accent) 6%, transparent);
	}
	.day small {
		display: none;
	}
	.cur {
		width: 1px;
		background: var(--text-3);
		pointer-events: none;
	}
	.dates {
		grid-row: 1 / 3;
		align-self: end;
		display: grid;
		grid-template-columns: repeat(5, minmax(0, 1fr));
		height: 24px;
		padding: 0;
		border-radius: 6px;
		font-size: var(--fs-sm);
		line-height: 24px;
		text-align: center;
		color: var(--text-2);
	}
	.dates:focus-visible {
		outline: 2px solid var(--focus);
		outline-offset: 2px;
	}
	.dates .today {
		font-weight: 650;
		color: var(--accent);
	}
	.ground {
		stroke: var(--text-3);
		opacity: 0.55;
	}
	.snow {
		fill: var(--snow);
	}
	.rain {
		fill: var(--rain);
	}
	.sums,
	.spans {
		position: relative;
		display: grid;
		grid-template-columns: repeat(5, minmax(0, 1fr));
		text-align: center;
		white-space: nowrap;
	}
	.sums {
		height: 23px;
		line-height: 23px;
	}
	.sums b {
		position: relative;
		font-size: var(--fs-md);
		font-weight: 700;
	}
	.sums em {
		margin-left: 5px;
		font-size: var(--fs-xs);
		font-style: normal;
		font-weight: 650;
		color: var(--rain-ink);
	}
	.sums small {
		margin-left: 4px;
		font-size: var(--fs-2xs);
		color: var(--text-2);
	}
	.spans {
		height: 15px;
		font-size: var(--fs-2xs);
		line-height: 15px;
		color: var(--text-2);
	}
	.spans i {
		font-style: normal;
		color: var(--text-3);
	}
	.spans b {
		margin-left: 5px;
		font-weight: 600;
	}
	.spans .thaw {
		color: var(--warn);
	}
	.zero {
		font-weight: 500 !important;
		color: var(--text-3) !important;
	}
	/* "At least": beside the number, not moving it. */
	sup {
		position: absolute;
		font-size: 0.7em;
		line-height: 1;
	}

	/* What it reads now, or at the hour pointed at. */
	.say {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		align-items: center;
		text-align: center;
		white-space: nowrap;
	}
	.r:not(.head) .say > span {
		font-size: var(--fs-lg);
		font-weight: 650;
	}
	.r:not(.head) .say .big {
		font-size: var(--fs-2xl);
		font-weight: 700;
		letter-spacing: -0.02em;
	}
	.head .say {
		font-size: var(--fs-xs);
		line-height: 18px;
		color: var(--text-2);
	}
	.head .say small {
		margin-left: 3px;
		font-size: var(--fs-2xs);
		color: var(--text-3);
	}
	.when {
		justify-self: end;
		font-size: var(--fs-sm);
		font-weight: 650;
		line-height: 26px;
		color: var(--text-2);
	}
	.when.then {
		color: var(--accent);
	}

	.windy {
		height: 76px;
	}
	.windy .say small {
		display: block;
		font-family: var(--font-ui);
		font-size: var(--fs-2xs);
		font-weight: 500;
		line-height: 14px;
		color: var(--text-2);
	}
	.windy .say i {
		font-size: var(--fs-xs);
		font-style: normal;
		font-weight: 500;
		color: var(--text-3);
	}
	.blow,
	.gust {
		fill: none;
		stroke: var(--wind);
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.blow {
		stroke-width: 1.5;
		opacity: 0.45;
	}
	.gust {
		stroke-width: 2;
	}

	/* What was forecast, beside what fell: hollow. */
	.fc {
		height: 50px;
	}
	.fc .plot {
		cursor: default;
		padding: 0;
	}
	.fc .sums {
		align-items: center;
		height: 100%;
	}
	.fc .sums b {
		display: inline-block;
		min-width: 40px;
		padding: 0 8px;
		border: 1.5px dashed var(--snow);
		border-radius: 8px;
		line-height: 22px;
	}
	.fc .sums b.zero {
		border-color: transparent;
	}

	/* Narrow: a station's name and what it reads go over its days. */
	@media (max-width: 760px) {
		.board {
			--say: 192px;
			padding: 14px 12px 6px;
		}
		.r {
			grid-template: 38px 1fr / minmax(0, 1fr) var(--say);
			column-gap: 6px;
			height: 150px;
			padding-top: 6px;
		}
		.plot {
			grid-area: 2 / 1 / 3 / 3;
			padding-top: 15px;
		}
		.say {
			grid-area: 1 / 2 / 2 / 3;
		}
		.head {
			grid-template: 26px 18px 24px / minmax(0, 1fr) var(--say);
			height: 74px;
			padding: 0 0 4px;
		}
		.head h2 {
			grid-area: 1 / 1 / 2 / 2;
		}
		.head .when {
			grid-area: 1 / 2 / 2 / 3;
		}
		.head .say {
			grid-area: 2 / 2 / 3 / 3;
		}
		.head .dates {
			grid-area: 3 / 1 / 4 / 3;
			padding: 0;
		}
		.head .say,
		.head .say small {
			font-size: var(--fs-2xs);
			letter-spacing: -0.02em;
		}
		.r:not(.head) .say .big {
			font-size: var(--fs-xl);
		}
		.r:not(.head) .say > span {
			font-size: var(--fs-md);
		}
		.who b {
			font-size: 0.93rem;
		}
		.day small {
			display: block;
			padding-left: 3px;
			font-size: var(--fs-3xs);
			font-style: normal;
			line-height: 11px;
			color: var(--text-3);
		}
		.windy {
			height: 126px;
		}
		.fc {
			grid-template: 1fr 32px / minmax(0, 1fr) var(--say);
			height: 74px;
		}
	}
</style>
