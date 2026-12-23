<!--
  The mountain's own weather stations (ski areas' and avalanche centers'), on the tab's
  five days: one chart with a line per station, and under it a row per station, highest
  first, whose days sit under the chart's. A row is the line's key: its colour, its name
  and height, each day's high and low (or strongest wind and where from), and what it
  reads at the hour pointed at, or now. Pointing at a row, or tapping it, picks out its
  line. Everything keeps its place whatever the view, the hour or the row.
-->
<script lang="ts">
	import type { NearbyResort } from '../types.gen';
	import { glide } from '../glide';
	import { linePath, nearest } from '../map/stations';
	import { compass } from '../conditions';
	import { dateOf, dayHour, hourOf, weekday } from '../time';
	import { converters, distance, elevation, type UnitSystem } from '../units';
	import { niceScale } from './stations';
	import {
		dayCells,
		datesTo,
		SLOTS,
		readAt,
		spread,
		viewsOf,
		weatherLines,
		type Line,
		type View
	} from './weather';

	interface Props {
		stations: NearbyResort[];
		/** The first hour of their readings (UTC, ISO). */
		from: string;
		now: string;
		/** The location's name, left out of its stations' names. */
		place: string;
		units: UnitSystem;
	}

	let { stations, from, now, place, units }: Props = $props();
	const c = $derived(converters(units));
	const dates = $derived(datesTo(now));
	const lines = $derived(weatherLines(stations, from, dates, place));
	const views = $derived(viewsOf(lines));
	let chosen = $state<View>('temp');
	const view = $derived<View>(
		views.some((v) => v.id === chosen) ? chosen : (views[0]?.id ?? 'temp')
	);

	const conv = $derived((v: number | null): number | null =>
		v === null ? null : view === 'temp' ? c.temp(v) : view === 'humidity' ? v : c.speed(v)
	);
	const unit = $derived(view === 'temp' ? c.tempUnit : view === 'humidity' ? '%' : c.speedUnit);
	const txt = (v: number | null) => {
		const q = conv(v);
		return q === null ? '–' : String(Math.round(q) || 0);
	};

	// --- The chart ---
	const H = 190;
	const PT = 8;
	const PB = 8;
	let width = $state(600);
	const x = $derived((k: number) => (k / SLOTS) * width);
	const drawn = $derived(lines.map((l) => ({ ...l, pts: l.v[view].map(conv) })));
	const scale = $derived.by(() => {
		const got = drawn.flatMap((l) => l.pts).filter((v): v is number => v !== null);
		if (view === 'humidity') return { lo: 0, hi: 100, ticks: [0, 25, 50, 75, 100] };
		if (view !== 'temp') return niceScale(0, Math.max(units === 'imperial' ? 10 : 15, ...got), 4);
		if (!got.length) return niceScale(c.freezing - 10, c.freezing + 10, 4);
		// Freezing is in view when it's anywhere near.
		const room = units === 'imperial' ? 12 : 6;
		let lo = Math.min(...got);
		let hi = Math.max(...got);
		if (hi < c.freezing && c.freezing - hi <= room) hi = c.freezing + 1;
		if (lo > c.freezing && lo - c.freezing <= room) lo = c.freezing - 1;
		return niceScale(lo, hi, 4);
	});
	const y = $derived(
		(v: number) => PT + ((scale.hi - v) / (scale.hi - scale.lo || 1)) * (H - PT - PB)
	);
	const freezing = $derived(
		view === 'temp' && scale.lo < c.freezing && scale.hi > c.freezing ? c.freezing : null
	);
	const today = $derived(dates.indexOf(dateOf(now)));

	/** Each line's name beside its last reading, where there's room for names (wide). One
	 *  that stopped days ago doesn't end there. */
	const ends = $derived.by(() => {
		const last = drawn.map((l) => l.pts.findLastIndex((v) => v !== null));
		const recent = Math.max(...last) - 12;
		const got = drawn.flatMap((l, i) =>
			last[i] < 0 || last[i] < recent ? [] : [{ i, name: l.name, y: y(l.pts[last[i]]!) }]
		);
		const ys = spread(
			got.map((g) => g.y),
			16,
			8,
			H - 8
		);
		return got.map((g, j) => ({ ...g, y: ys[j] }));
	});

	// --- Reading an hour ---
	let hour = $state<number | null>(null);
	/** The hours some station has a reading at in this view. */
	const heard = $derived(
		Array.from({ length: SLOTS }, (_, k) => k).filter((k) => drawn.some((l) => l.pts[k] !== null))
	);
	const isoAt = (k: number) => `${dates[Math.floor(k / 24)]}T${String(k % 24).padStart(2, '0')}:00`;
	const when = $derived(hour === null ? 'Now' : dayHour(isoAt(hour)));
	const read = (l: Line): number | null => {
		if (hour === null) return l.now[view];
		const k = readAt(l.v[view], hour);
		return k === null ? null : l.v[view][k];
	};
	/** Beside a reading: its unit, or where the wind is from. */
	const beside = (l: Line) => {
		if (read(l) === null) return '';
		if (view !== 'wind' && view !== 'gust') return unit;
		const d = hour === null ? l.now.dir : l.dir[readAt(l.v[view], hour) ?? hour];
		return d === null || !read(l) ? '' : compass(d);
	};
	function point(e: PointerEvent) {
		const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
		hour = nearest(heard, ((e.clientX - box.left) / Math.max(1, box.width)) * SLOTS);
	}
	function key(e: KeyboardEvent) {
		if (e.key === 'Escape') {
			hour = null;
			return;
		}
		const step = { ArrowLeft: -1, ArrowRight: 1, Home: -SLOTS, End: SLOTS }[e.key];
		if (step === undefined || !heard.length) return;
		e.preventDefault();
		const at = hour === null ? heard.length : heard.indexOf(nearest(heard, hour)!);
		hour = heard[Math.min(heard.length - 1, Math.max(0, at + step))];
	}
	const spoken = $derived(
		`${when}: ${lines.map((l) => `${l.name} ${txt(read(l))} ${unit}`).join(', ')}`
	);

	// --- The line picked out: the row under the pointer, else the one tapped ---
	let over = $state<string | null>(null);
	let picked = $state<string | null>(null);
	const lit = $derived(over ?? picked);
</script>

{#if lines.length && views.length}
	<section class="card mw" aria-labelledby="mw-h">
		<div class="top">
			<h2 id="mw-h">Mountain weather</h2>
			<div class="seg" role="group" aria-label="Weather view" use:glide>
				{#each views as v (v.id)}
					<button aria-pressed={view === v.id} onclick={() => (chosen = v.id)}>{v.label}</button>
				{/each}
			</div>
		</div>
		<div class="bar">
			<span>{unit}</span>
			<strong class="num when">{when}</strong>
		</div>
		<div class="plotrow">
			<div class="ticks" aria-hidden="true">
				{#each scale.ticks as t (t)}
					<span class="num" style:top="{y(t)}px">{t}</span>
				{/each}
			</div>
			<div
				class="plot"
				bind:clientWidth={width}
				role="slider"
				tabindex="0"
				aria-label="Hour"
				aria-valuemin="0"
				aria-valuemax={SLOTS - 1}
				aria-valuenow={hour ?? Math.max(0, today) * 24 + hourOf(now)}
				aria-valuetext={spoken}
				onpointermove={point}
				onpointerdown={point}
				onpointerleave={() => (hour = null)}
				onpointercancel={() => (hour = null)}
				onblur={() => (hour = null)}
				onkeydown={key}
			>
				<svg {width} height={H} aria-hidden="true">
					{#if today >= 0}
						<rect class="todaybg" x={x(today * 24)} width={width / dates.length} y="0" height={H} />
					{/if}
					{#each scale.ticks as t (t)}
						<line class="grid" x1="0" x2={width} y1={y(t)} y2={y(t)} />
					{/each}
					{#each dates.slice(1) as d, i (d)}
						<line class="grid" x1={x((i + 1) * 24)} x2={x((i + 1) * 24)} y1="0" y2={H} />
					{/each}
					{#if freezing !== null}
						<line class="frz" x1="0" x2={width} y1={y(freezing)} y2={y(freezing)} />
					{/if}
					{#if hour !== null}
						<line class="cursor" x1={x(hour)} x2={x(hour)} y1="0" y2={H} />
					{/if}
					{#each drawn as l, i (l.id)}
						<g class="k{i}" class:dim={lit !== null && lit !== l.id}>
							<path d={linePath(l.pts, x, y)} />
							{#if hour !== null && readAt(l.pts, hour) !== null}
								{@const k = readAt(l.pts, hour)!}
								<circle cx={x(k)} cy={y(l.pts[k]!)} r="4" />
							{/if}
						</g>
					{/each}
				</svg>
			</div>
			<div class="ends" aria-hidden="true">
				{#each ends as e (e.i)}
					<span class="k{e.i}" class:dim={lit !== null && lit !== lines[e.i].id} style:top="{e.y}px"
						><i></i>{e.name}</span
					>
				{/each}
			</div>
		</div>
		<div class="tbl" role="table" aria-label="Weather stations by day">
			<div class="tr th" role="row">
				<span class="who" role="columnheader"
					>{view === 'wind' || view === 'gust' ? 'Strongest' : 'High, low'}</span
				>
				{#each dates as d, i (d)}
					<span class="day" role="columnheader" style:--col={i + 2} class:today={i === today}
						>{i === today ? 'Today' : weekday(d)}</span
					>
				{/each}
				<span class="val num" role="columnheader">{when}</span>
			</div>
			{#each lines as l, i (l.id)}
				<div
					class="tr k{i}"
					class:dim={lit !== null && lit !== l.id}
					role="row"
					tabindex="-1"
					onpointerenter={(e) => e.pointerType === 'mouse' && (over = l.id)}
					onpointerleave={() => (over = null)}
				>
					<span class="who" role="rowheader">
						<button
							aria-pressed={picked === l.id}
							title={l.full}
							onclick={() => (picked = picked === l.id ? null : l.id)}
						>
							<i></i>
							<b>{l.name}</b>
							<span class="num">{elevation(l.elev_m, units)} · {distance(l.km, units)}</span>
						</button>
					</span>
					{#each dayCells(l, view) as d, j (j)}
						<span class="day num" role="cell" style:--col={j + 2}>
							<b class:none={d.top === null}>{txt(d.top)}</b>
							{#if d.low !== null}<small>{txt(d.low)}</small>{/if}
							{#if d.from}<small>{d.from}</small>{/if}
						</span>
					{/each}
					<span class="val num" role="cell">
						<b class:none={read(l) === null}>{txt(read(l))}</b>
						<small>{beside(l)}</small>
					</span>
				</div>
			{/each}
		</div>
	</section>
{/if}

<style>
	.mw {
		--gut: 172px;
		--end: 136px;
		display: grid;
		gap: 8px;
	}
	.k0 {
		--k: var(--cmp1);
	}
	.k1 {
		--k: var(--cmp2);
	}
	.k2 {
		--k: var(--cmp3);
	}
	.k3 {
		--k: var(--cmp4);
	}
	.top {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		height: 34px;
	}
	.top h2 {
		margin: 0;
	}
	.bar {
		display: flex;
		justify-content: space-between;
		padding-left: calc(var(--gut) - 26px);
		height: 18px;
		font-size: var(--fs-xs);
		line-height: 18px;
		color: var(--text-3);
	}
	.bar .when {
		display: none;
		color: var(--text-2);
	}
	.plotrow,
	.tr {
		display: grid;
		grid-template-columns: var(--gut) repeat(5, minmax(0, 1fr)) var(--end);
	}
	.plotrow {
		height: 190px;
	}
	.plot {
		grid-column: 2 / span 5;
		min-width: 0;
		overflow: hidden;
		border-radius: 6px;
		cursor: crosshair;
		touch-action: pan-y;
		user-select: none;
	}
	svg {
		display: block;
	}
	.ticks,
	.ends {
		position: relative;
	}
	.ticks span,
	.ends span {
		position: absolute;
		transform: translateY(-50%);
		line-height: 1;
	}
	.ticks span {
		right: 8px;
		font-size: var(--fs-2xs);
		color: var(--text-3);
	}
	.ends span {
		left: 8px;
		right: 0;
		overflow: hidden;
		padding: 2px 0;
		font-size: var(--fs-xs);
		color: var(--text-2);
		text-overflow: ellipsis;
		white-space: nowrap;
		transition: opacity var(--ease);
	}
	i {
		display: inline-block;
		flex: none;
		width: 10px;
		height: 3px;
		margin-right: 6px;
		border-radius: 2px;
		background: var(--k);
		vertical-align: middle;
	}
	.grid {
		stroke: var(--grid);
	}
	.todaybg {
		fill: color-mix(in srgb, var(--accent) 6%, transparent);
	}
	.frz {
		stroke: var(--text-3);
		stroke-dasharray: 5 4;
	}
	.cursor {
		stroke: var(--text-3);
	}
	g {
		transition: opacity var(--ease);
	}
	g path {
		fill: none;
		stroke: var(--k);
		stroke-width: 2;
		stroke-linejoin: round;
		stroke-linecap: round;
	}
	g circle {
		fill: var(--k);
		stroke: var(--surface);
		stroke-width: 2;
	}
	g.dim {
		opacity: 0.16;
	}
	.ends .dim {
		opacity: 0.35;
	}
	.tbl {
		display: grid;
	}
	.tr {
		align-items: center;
		height: 44px;
		border-top: 1px solid var(--line, rgb(127 127 127 / 0.18));
		transition: opacity var(--ease);
	}
	.tr.dim {
		opacity: 0.5;
	}
	.th {
		height: 24px;
		border-top: 0;
		font-size: var(--fs-xs);
		color: var(--text-3);
	}
	.day,
	.val {
		min-width: 0;
		text-align: center;
		white-space: nowrap;
	}
	.day {
		grid-column: var(--col);
	}
	.day b {
		font-size: var(--fs-md);
		font-weight: 600;
	}
	.val b {
		font-size: var(--fs-lg);
		font-weight: 650;
	}
	b.none {
		color: var(--text-3);
		font-weight: 400;
	}
	small {
		margin-left: 3px;
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.val {
		text-align: right;
	}
	/* The unit's or the direction's place, held when there's neither: the number stays put. */
	.val small {
		display: inline-block;
		width: 22px;
		text-align: left;
	}
	.th .val {
		color: var(--text-2);
		font-weight: 600;
	}
	.today {
		color: var(--accent);
		font-weight: 600;
	}
	.who {
		min-width: 0;
	}
	.who button {
		display: grid;
		grid-template-columns: 16px minmax(0, 1fr);
		align-items: center;
		width: 100%;
		height: 43px;
		align-content: center;
		padding: 0 8px 0 0;
		border: 0;
		border-radius: 8px;
		font: inherit;
		text-align: left;
		color: var(--text);
		background: transparent;
		cursor: pointer;
	}
	.who button:focus-visible,
	.plot:focus-visible {
		outline: 2px solid var(--accent);
		outline-offset: -2px;
	}
	.who button b {
		overflow: hidden;
		font-size: var(--fs-sm);
		font-weight: 600;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.who button span {
		grid-column: 2;
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	/* Narrow: the chart takes the width; a station's name and reading go over its days. */
	@media (max-width: 760px) {
		.mw {
			--gut: 28px;
			--end: 0px;
		}
		.top {
			display: grid;
			justify-content: stretch;
			gap: 8px;
			height: auto;
		}
		.top .seg {
			display: flex;
		}
		.top .seg button {
			flex: 1;
			padding-inline: 4px;
		}
		.bar {
			padding-left: 0;
		}
		.bar .when {
			display: block;
		}
		.ends,
		.th .val,
		.th .who {
			display: none;
		}
		.tr {
			grid-template-rows: 30px 26px;
			height: 60px;
		}
		.th {
			grid-template-rows: 24px;
			height: 24px;
		}
		.tr:not(.th) .who {
			grid-area: 1 / 1 / 2 / 6;
		}
		.tr:not(.th) .val {
			grid-area: 1 / 5 / 2 / 7;
		}
		.tr:not(.th) .day {
			grid-row: 2;
		}
		.who button {
			display: flex;
			height: 30px;
			gap: 6px;
			padding-right: 0;
		}
		i {
			margin-right: 0;
		}
		.day b {
			font-size: var(--fs-sm);
		}
	}
</style>
