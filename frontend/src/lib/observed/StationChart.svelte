<!--
  One large chart of what the stations measured over the five days, one thing at a time.
  Snow: a bar a station for each day, the highest station first, with its number on it and
  the day's forecast over them, a dashed line at its height. One station alone: its snow
  every three hours, with each day's sum over them. Depth and temperature: a line a station, hour by hour. The same
  size whatever it shows; pointing at it reads that hour (the page's readouts say it).
-->
<script lang="ts">
	import type { BoardForecast, BoardRow } from '../types.gen';
	import { niceScale, roundedTopBar } from '../charts/geom';
	import { nearest } from '../map/stations';
	import { weekday } from '../time';
	import { converters, type UnitSystem } from '../units';
	import {
		amount,
		BAR_H,
		bars,
		dayEnds,
		DAYS,
		daySum,
		lastBy,
		path,
		roomFor,
		SLOTS,
		type Sum
	} from './board';

	export type View = 'snow' | 'depth' | 'temp';
	export interface Series {
		row: BoardRow;
		name: string;
		color: string;
	}

	interface Props {
		view: View;
		series: Series[];
		forecast?: BoardForecast | null;
		dates: string[];
		now: number;
		units: UnitSystem;
		/** The hour pointed at, here or on the wind; null for none. */
		hour: number | null;
		/** The hours there's anything to read at. */
		hours: number[];
		onhour: (hour: number | null, by: 'pointer' | 'key') => void;
		spoken: string;
	}

	let {
		view,
		series,
		forecast = null,
		dates,
		now,
		units,
		hour,
		hours,
		onhour,
		spoken
	}: Props = $props();
	const c = $derived(converters(units));
	const imperial = $derived(units === 'imperial');
	const days = Array.from({ length: DAYS }, (_, d) => d);
	const today = $derived(Math.floor(now / 24));
	const alone = $derived(series.length === 1);

	// --- The frame ---
	let width = $state(340);
	const roomy = $derived(width >= 560);
	const H = $derived(roomy ? 300 : 244);
	/** Room for the scale's longest number: 100″, 200 cm. */
	const L = $derived(imperial ? 36 : 48);
	const R = 4;
	const B = 28;
	const T = $derived(view !== 'snow' ? 18 : alone ? 50 : forecast ? 42 : 24);
	const iw = $derived(Math.max(1, width - L - R));
	const x = $derived((k: number) => L + (k / SLOTS) * iw);
	const dayW = $derived(iw / DAYS);

	// --- What's drawn, in the units shown ---
	const conv = $derived((v: number | null): number | null =>
		view === 'temp' ? c.temp(v) : c.snow(v)
	);
	const pts = $derived(
		series.map((s) =>
			((view === 'temp' ? s.row.temp_c : s.row.depth_cm) ?? Array<null>(SLOTS).fill(null)).map(conv)
		)
	);
	const sums = $derived(series.map((s) => days.map((d) => daySum(s.row.new_cm, d, now))));
	const fell = $derived(alone && series[0] ? bars(series[0].row.new_cm).map(c.snow) : []);
	const rained = $derived(alone && series[0]?.row.rain_mm ? bars(series[0].row.rain_mm) : []);
	const guess = $derived(days.map((d) => forecast?.snow_cm[d] ?? null));

	const scale = $derived.by(() => {
		if (view === 'snow') {
			// The forecast doesn't set the scale: one far off would flatten what fell.
			const all = alone ? fell : sums.flat().map((s) => c.snow(s?.v ?? null));
			const least = alone ? (imperial ? 1.5 : 4) : imperial ? 3 : 8;
			return niceScale(0, Math.max(least, ...all.map((v) => v ?? 0)), 5);
		}
		const got = pts.flat().filter((v): v is number => v !== null);
		if (view === 'depth') {
			if (!got.length) return niceScale(0, imperial ? 40 : 100, 5);
			const room = imperial ? 4 : 10;
			return niceScale(Math.max(0, Math.min(...got) - room), Math.max(...got) + room, 5);
		}
		// The freezing line is in view when it's anywhere near.
		if (!got.length) return niceScale(c.freezing - 10, c.freezing + 10, 4);
		const near = imperial ? 14 : 8;
		// Alone, its numbers go over and under the line.
		const air = alone ? (imperial ? 5 : 3) : 0;
		let lo = Math.min(...got) - air;
		let hi = Math.max(...got) + air;
		if (hi < c.freezing && c.freezing - hi <= near) hi = c.freezing + 1;
		if (lo > c.freezing && lo - c.freezing <= near) lo = c.freezing - 1;
		return niceScale(lo, hi, 5);
	});
	const y = $derived(
		(v: number) => T + ((scale.hi - v) / (scale.hi - scale.lo || 1)) * (H - T - B)
	);
	const foot = $derived(H - B);
	const tick = $derived((t: number, top: boolean) =>
		view === 'temp' ? `${t}°` : imperial ? `${t}″` : top ? `${t} cm` : `${t}`
	);
	const freezing = $derived(
		view === 'temp' && scale.lo <= c.freezing && scale.hi >= c.freezing ? c.freezing : null
	);

	// --- Snow by day: a bar a station, and the forecast ---
	const perDay = $derived(series.length);
	const pad = $derived(roomy ? 16 : 6);
	const barW = $derived(
		Math.min(roomy ? 26 : 20, Math.max(3, (dayW - 2 * pad - (perDay - 1) * 2) / perDay))
	);
	const barX = $derived(
		(d: number, i: number) =>
			L + d * dayW + (dayW - (perDay * barW + (perDay - 1) * 2)) / 2 + i * (barW + 2)
	);
	const cap = $derived((s: Sum | null) => (s === null ? '–' : `${amount(s.v, units).n}`));
	/** On the plot: the scale says cm; an inch's mark is short enough to go with each. */
	const text = (cm: number | null) => {
		const a = amount(cm, units);
		return imperial ? a.n + a.u : a.n;
	};

	// --- One station's own marks ---
	const threeW = $derived((BAR_H / SLOTS) * iw);
	const rainTxt = (mm: number) => {
		const v = c.water(mm) ?? 0;
		return imperial ? `${v.toFixed(v < 0.095 ? 2 : 1)}″` : `${v.toFixed(v < 1 ? 1 : 0)} mm`;
	};
	const deg = (v: number) => `${Math.round(v) || 0}°`;
	/** One station's temperature: each day's high and low, the highest and lowest of all
	 *  first, those that have room. */
	const ends = $derived.by(() => {
		if (view !== 'temp' || !alone) return [];
		const v = pts[0];
		const found = dayEnds(v).flatMap((e) => [
			{ k: e.hi, up: true },
			...(e.lo === e.hi ? [] : [{ k: e.lo, up: false }])
		]);
		const most = (up: boolean) =>
			found.filter((e) => e.up === up).sort((a, b) => (up ? 1 : -1) * (v[b.k]! - v[a.k]!));
		const [hi, lo] = [most(true), most(false)];
		const order = [...hi.slice(0, 1), ...lo.slice(0, 1), ...hi.slice(1), ...lo.slice(1)];
		return roomFor(
			order.map((e) => ({
				x: Math.max(L + 14, Math.min(width - 16, x(e.k))),
				y: y(v[e.k]!),
				up: e.up,
				text: deg(v[e.k]!)
			})),
			foot
		);
	});

	// --- Reading an hour ---
	function point(e: PointerEvent) {
		const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
		const k = ((e.clientX - box.left - L) / iw) * SLOTS;
		onhour(nearest(hours, k), 'pointer');
	}
	const leave = (e: PointerEvent) => e.pointerType === 'mouse' && onhour(null, 'pointer');
	function key(e: KeyboardEvent) {
		if (e.key === 'Escape') return onhour(null, 'key');
		const by = view === 'snow' ? 24 : 1;
		const step = { ArrowLeft: -by, ArrowRight: by, Home: -SLOTS, End: SLOTS }[e.key];
		if (step === undefined || !hours.length) return;
		e.preventDefault();
		const from = hour ?? (step < 0 && view !== 'snow' ? now + 1 : now);
		onhour(nearest(hours, Math.min(now, Math.max(0, from + step))), 'key');
	}
	const hourDay = $derived(hour === null ? null : Math.floor(hour / 24));
</script>

<div
	class="chart"
	bind:clientWidth={width}
	style:height="{H}px"
	role="slider"
	tabindex="0"
	aria-label="Hour"
	aria-valuemin="0"
	aria-valuemax={SLOTS - 1}
	aria-valuenow={hour ?? now}
	aria-valuetext={spoken}
	onpointermove={point}
	onpointerdown={point}
	onpointerleave={leave}
	onkeydown={key}
	onblur={() => onhour(null, 'key')}
>
	<svg {width} height={H} aria-hidden="true">
		{#if view === 'snow' && hourDay !== null}
			<rect class="on" x={L + hourDay * dayW} width={dayW} y="0" height={foot} rx="6" />
		{/if}
		{#each scale.ticks as t, i (t)}
			<line class="grid" x1={L} x2={width - R} y1={y(t)} y2={y(t)} />
			{#if freezing === null || Math.abs(y(t) - y(freezing)) > 13}
				<text class="tick num" x={L - 6} y={y(t) + 4}>{tick(t, i === scale.ticks.length - 1)}</text>
			{/if}
		{/each}
		{#each days as d (d)}
			{#if d}<line class="grid" x1={x(d * 24)} x2={x(d * 24)} y1="0" y2={H - 4} />{/if}
			<text class="dayname" class:today={d === today} x={L + (d + 0.5) * dayW} y={H - 8}>
				{d === today ? 'Today' : weekday(dates[d])}
			</text>
		{/each}

		{#if view === 'snow' && !alone}
			{#each days as d (d)}
				{@const mid = L + (d + 0.5) * dayW}
				{@const dry = sums.every((s) => s[d] !== null && !s[d]!.v)}
				{#each series as s, i (s.row.id)}
					{@const at = y(c.snow(sums[i][d]?.v ?? 0) ?? 0)}
					<path d={roundedTopBar(barX(d, i), at, barW, foot - at)} fill={s.color} />
				{/each}
				{#if guess[d] !== null}
					{@const f = c.snow(guess[d]) ?? 0}
					<text class="under num" x={mid} y="14">Fcst {text(guess[d])}</text>
					{#if f > 0 && f <= scale.hi}
						<line
							class="guess"
							x1={L + d * dayW + 3}
							x2={L + (d + 1) * dayW - 3}
							y1={y(f)}
							y2={y(f)}
						/>
					{/if}
				{/if}
				{#if !dry}
					{#each series as s, i (s.row.id)}
						{@const v = sums[i][d]}
						<text
							class="cap num"
							class:small={barW < 17}
							class:tiny={barW < 13}
							class:none={!v?.v}
							x={barX(d, i) + barW / 2}
							y={y(c.snow(v?.v ?? 0) ?? 0) - 5}
						>
							{cap(v)}
						</text>
					{/each}
				{/if}
				{#if dry}<text class="cap num none" x={mid} y={foot - 6}>{text(0)}</text>{/if}
			{/each}
		{:else if view === 'snow'}
			{#each fell as v, i (i)}
				{@const wet = Math.min(rained[i] ?? 0, 60)}
				{#if v}
					<path
						d={roundedTopBar(x(i * BAR_H) + 1, y(v), threeW - 2, foot - y(v), 3)}
						fill={series[0].color}
					/>
				{:else if wet > 0.2}
					{@const rise = Math.max(3, Math.min(foot - T, wet * 3))}
					<path
						d={roundedTopBar(x(i * BAR_H) + 1, foot - rise, threeW - 2, rise, 3)}
						fill="var(--rain)"
					/>
				{/if}
			{/each}
			{#each days as d (d)}
				{@const v = sums[0]?.[d] ?? null}
				{@const wet = series[0]?.row.rain_mm ? (daySum(series[0].row.rain_mm, d, now)?.v ?? 0) : 0}
				{@const mid = L + (d + 0.5) * dayW}
				<text class="sum num" class:none={!v?.v} x={mid} y="22">
					{v ? text(v.v) : '–'}{v?.atLeast ? '+' : ''}
				</text>
				<text class="under num" x={mid} y="39">
					{#if wet > 0.2}{rainTxt(wet)} rain{:else if guess[d] !== null}Fcst {text(guess[d])}{/if}
				</text>
			{/each}
		{:else}
			{#if freezing !== null}
				<line class="frz" x1={L} x2={width - R} y1={y(freezing)} y2={y(freezing)} />
				<text class="tick num frzt" x={L - 6} y={y(freezing) + 4}>{freezing}°</text>
			{/if}
			{#if alone && view === 'depth'}
				{@const known = pts[0].flatMap((v, k) => (v === null ? [] : [k]))}
				{#if known.length > 1}
					<path
						class="wash"
						fill={series[0].color}
						d="M{x(known[0])},{foot}{known
							.map((k) => `L${x(k).toFixed(1)},${y(pts[0][k]!).toFixed(1)}`)
							.join('')}L{x(known.at(-1)!)},{foot}Z"
					/>
				{/if}
			{/if}
			{#if hour !== null}
				<line class="cursor" x1={x(hour)} x2={x(hour)} y1="0" y2={foot} />
			{/if}
			{#each series as s, i (s.row.id)}
				<path class="line" stroke={s.color} d={path(pts[i], x, y)} />
			{/each}
			{#each ends as e, i (i)}
				<circle cx={e.x} cy={e.y} r="4" fill={series[0].color} />
				<text class="cap num" x={e.x} y={e.y + (e.up ? -9 : 19)}>{e.text}</text>
			{/each}
			{#each series as s, i (s.row.id)}
				{@const v = lastBy(pts[i], hour ?? now, hour === null ? 24 : 3)}
				{#if v !== null && !(ends.length && hour === null)}
					<circle class="dot" cx={x(hour ?? now)} cy={y(v)} r="5" fill={s.color} />
				{/if}
			{/each}
		{/if}
	</svg>
</div>

<style>
	.chart {
		position: relative;
		width: 100%;
		min-width: 0;
		border-radius: 8px;
		cursor: crosshair;
		touch-action: pan-y;
		user-select: none;
	}
	.chart:focus-visible {
		outline: 2px solid var(--focus);
		outline-offset: 2px;
	}
	svg {
		display: block;
		overflow: visible;
	}
	.grid {
		stroke: var(--grid);
	}
	text {
		text-anchor: middle;
		fill: var(--text);
	}
	.tick {
		text-anchor: end;
		font-size: var(--fs-xs);
		fill: var(--text-2);
	}
	.dayname {
		font-size: var(--fs-md);
		font-weight: 600;
		fill: var(--text-2);
	}
	.dayname.today {
		fill: var(--accent);
	}
	/* A number a line runs through is still read. */
	.cap {
		font-size: var(--fs-sm);
		font-weight: 700;
		paint-order: stroke;
		stroke: var(--panel-solid);
		stroke-width: 3px;
		stroke-linejoin: round;
	}
	.cap.small {
		font-size: var(--fs-2xs);
	}
	.cap.tiny {
		font-size: var(--fs-3xs);
		letter-spacing: -0.03em;
	}
	.cap.none,
	.sum.none {
		font-weight: 500;
		fill: var(--text-2);
	}
	.sum {
		font-size: var(--fs-xl);
		font-weight: 700;
	}
	.under {
		font-size: var(--fs-xs);
		fill: var(--text-2);
	}
	.on {
		fill: color-mix(in srgb, var(--accent) 12%, transparent);
	}
	.guess {
		fill: none;
		stroke: var(--text-2);
		stroke-width: 1.5;
		stroke-dasharray: 5 3;
	}
	.tick.frzt {
		font-weight: 700;
		fill: var(--text);
	}
	.frz {
		stroke: var(--text-2);
		stroke-width: 1.5;
		stroke-dasharray: 6 4;
	}
	.cursor {
		stroke: var(--text-2);
	}
	.line {
		fill: none;
		stroke-width: 2.5;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.wash {
		opacity: 0.14;
	}
	circle {
		stroke: var(--surface);
		stroke-width: 2;
	}
</style>
