<!--
  The wind up high over the same five days: the strongest gust in every three hours as a
  bar, the wind itself inside it, each day's strongest numbered, and arrows the way it blew.
  Bars, as anemometers up there miss hours: a gap is a gap, not a broken line.
-->
<script lang="ts">
	import type { BoardWind } from '../types.gen';
	import { compass } from '../conditions';
	import { niceScale, roundedTopBar } from '../charts/geom';
	import { nearest } from '../map/stations';
	import { dayHour, weekday } from '../time';
	import { converters, distance, elevation, type UnitSystem } from '../units';
	import { apart, BAR_H, DAYS, dayWind, lastBy, peaks, readWind, shortName, SLOTS } from './board';

	interface Props {
		wind: BoardWind;
		place: string;
		dates: string[];
		now: number;
		units: UnitSystem;
		hour: number | null;
		onhour: (hour: number | null, by: 'pointer' | 'key') => void;
	}

	let { wind, place, dates, now, units, hour, onhour }: Props = $props();
	const c = $derived(converters(units));
	const days = Array.from({ length: DAYS }, (_, d) => d);
	const today = $derived(Math.floor(now / 24));

	let width = $state(340);
	const H = 196;
	const L = $derived(units === 'imperial' ? 36 : 48); // as the stations' chart, so the days line up
	const R = 4;
	const T = 22;
	const B = 50; // the arrows, then the days
	const foot = H - B;
	const iw = $derived(Math.max(1, width - L - R));
	const x = $derived((k: number) => L + (k / SLOTS) * iw);
	const dayW = $derived(iw / DAYS);
	const barW = $derived(Math.max(2, (BAR_H / SLOTS) * iw - 2));

	const gusts = $derived(peaks(wind.gust_kmh).map(c.speed));
	const blows = $derived(peaks(wind.wind_kmh).map(c.speed));
	const scale = $derived(
		niceScale(
			0,
			Math.max(units === 'imperial' ? 20 : 30, ...[...gusts, ...blows].map((v) => v ?? 0)),
			5
		)
	);
	const y = $derived((v: number) => T + ((scale.hi - v) / scale.hi) * (foot - T));
	/** Each day's strongest, over its own bar. */
	const strongest = $derived(
		days.flatMap((d) => {
			const w = dayWind(wind, d);
			if (!w) return [];
			const of = wind.gust_kmh.slice(d * 24, d * 24 + 24).some((v) => v !== null)
				? wind.gust_kmh
				: wind.wind_kmh;
			const k = of.indexOf(w.v, d * 24);
			const v = c.speed(w.v) ?? 0;
			return [{ d, v, at: x(Math.floor(k / BAR_H) * BAR_H) + barW / 2 + 1 }];
		})
	);
	const tops = $derived.by(() => {
		const xs = apart(
			strongest.map((t) => t.at),
			24,
			L + 10,
			width - 12
		);
		return strongest.map((t, i) => ({ ...t, at: xs[i] }));
	});
	const arrows = $derived(
		Array.from({ length: SLOTS / 6 }, (_, i) => {
			const dir = lastBy(wind.wind_dir, i * 6 + 5, 5);
			const blew = lastBy(wind.wind_kmh, i * 6 + 5, 5);
			return dir === null || !blew ? null : { x: x(i * 6 + 3), to: (dir + 180) % 360 };
		})
	);

	const read = $derived(readWind(wind, now, hour));
	const whole = (kmh: number | null) =>
		kmh === null ? '–' : String(Math.round(c.speed(kmh) ?? 0));
	const from = $derived(read.dir === null || !read.wind ? '–' : compass(read.dir));
	const isoAt = (k: number) => `${dates[Math.floor(k / 24)]}T${String(k % 24).padStart(2, '0')}:00`;
	const when = $derived(hour === null ? 'Now' : dayHour(isoAt(hour)));
	const hours = $derived(
		Array.from({ length: now + 1 }, (_, k) => k).filter(
			(k) => wind.wind_kmh[k] !== null || wind.gust_kmh[Math.max(0, k - 1)] !== null
		)
	);
	function point(e: PointerEvent) {
		const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
		onhour(nearest(hours, ((e.clientX - box.left - L) / iw) * SLOTS), 'pointer');
	}
	const leave = (e: PointerEvent) => e.pointerType === 'mouse' && onhour(null, 'pointer');
	function key(e: KeyboardEvent) {
		if (e.key === 'Escape') return onhour(null, 'key');
		const step = { ArrowLeft: -1, ArrowRight: 1, Home: -SLOTS, End: SLOTS }[e.key];
		if (step === undefined || !hours.length) return;
		e.preventDefault();
		const at = hour === null ? hours.length : hours.indexOf(nearest(hours, hour)!);
		onhour(hours[Math.min(hours.length - 1, Math.max(0, at + step))], 'key');
	}
</script>

<section class="card wind" aria-labelledby="wind-h">
	<div class="top">
		<h2 id="wind-h">Wind</h2>
		<strong class="when num" class:then={hour !== null}>{when}</strong>
	</div>
	<div class="where" title="{wind.name}, {wind.network}">
		<b>{shortName(wind.name, place)}</b>
		<span class="num"
			>{elevation(wind.elev_m, units)}{wind.group === 'near'
				? ` · ${distance(wind.km, units)}`
				: ''}</span
		>
	</div>
	<dl>
		<div>
			<dt><i class="sw gust"></i>Gust</dt>
			<dd class="num">{whole(read.gust)}<small>{c.speedUnit}</small></dd>
		</div>
		<div>
			<dt><i class="sw blow"></i>Wind</dt>
			<dd class="num">{whole(read.wind)}<small>{c.speedUnit}</small></dd>
		</div>
		<div>
			<dt>From</dt>
			<dd>{from}</dd>
		</div>
	</dl>
	<div
		class="chart"
		bind:clientWidth={width}
		style:height="{H}px"
		role="slider"
		tabindex="0"
		aria-label="Hour of wind"
		aria-valuemin="0"
		aria-valuemax={SLOTS - 1}
		aria-valuenow={hour ?? now}
		aria-valuetext="{when}: gust {whole(read.gust)}, wind {whole(
			read.wind
		)} {c.speedUnit}, from {from}"
		onpointermove={point}
		onpointerdown={point}
		onpointerleave={leave}
		onkeydown={key}
		onblur={() => onhour(null, 'key')}
	>
		<svg {width} height={H} aria-hidden="true">
			{#each scale.ticks as t (t)}
				<line class="grid" x1={L} x2={width - R} y1={y(t)} y2={y(t)} />
				<text class="tick num" x={L - 6} y={y(t) + 4}>{t}</text>
			{/each}
			{#each days as d (d)}
				{#if d}<line class="grid" x1={x(d * 24)} x2={x(d * 24)} y1="0" y2={H - 4} />{/if}
				<text class="dayname" class:today={d === today} x={L + (d + 0.5) * dayW} y={H - 8}
					>{d === today ? 'Today' : weekday(dates[d])}</text
				>
			{/each}
			{#each gusts as g, i (i)}
				{@const b = blows[i]}
				{#if g}<path
						class="gust"
						d={roundedTopBar(x(i * BAR_H) + 1, y(g), barW, foot - y(g), 3)}
					/>{/if}
				{#if b}<path
						class="blow"
						d={roundedTopBar(x(i * BAR_H) + 1, y(b), barW, foot - y(b), 3)}
					/>{/if}
			{/each}
			{#each tops as t (t.d)}
				<text class="cap num" x={t.at} y={y(t.v) - 5}>{Math.round(t.v)}</text>
			{/each}
			{#each arrows as a, i (i)}
				{#if a}
					<path
						class="arrow"
						transform="translate({a.x},{foot + 14}) rotate({a.to})"
						d="M0,-6L4,5L0,2.5L-4,5Z"
					/>
				{/if}
			{/each}
			{#if hour !== null}
				<line class="cursor" x1={x(hour)} x2={x(hour)} y1="0" y2={foot} />
			{/if}
		</svg>
	</div>
</section>

<style>
	.wind {
		display: grid;
		gap: 10px;
	}
	.top {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		height: 24px;
	}
	h2 {
		margin: 0;
	}
	.when {
		font-size: var(--fs-md);
		font-weight: 650;
		color: var(--text-2);
	}
	.when.then {
		color: var(--accent);
	}
	.where {
		height: 20px;
		margin-top: -6px;
		overflow: hidden;
		font-size: var(--fs-sm);
		line-height: 20px;
		text-overflow: ellipsis;
		white-space: nowrap;
		color: var(--text-2);
	}
	.where b {
		margin-right: 6px;
		font-weight: 650;
		color: var(--text);
	}
	dl {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 120px));
		gap: 8px;
		height: 46px;
		margin: 0;
	}
	dt {
		display: flex;
		align-items: center;
		gap: 6px;
		font-size: var(--fs-xs);
		line-height: 18px;
		color: var(--text-2);
	}
	dd {
		margin: 0;
		font-size: var(--fs-xl);
		font-weight: 700;
		line-height: 26px;
		white-space: nowrap;
	}
	dd small {
		margin-left: 4px;
		font-size: var(--fs-xs);
		font-weight: 500;
		color: var(--text-2);
	}
	.sw {
		width: 11px;
		height: 11px;
		border-radius: 3px;
	}
	.sw.gust {
		background: color-mix(in srgb, var(--wind) 42%, transparent);
	}
	.sw.blow {
		background: var(--wind);
	}
	.chart {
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
	.cap {
		font-size: var(--fs-sm);
		font-weight: 700;
	}
	path.gust {
		fill: color-mix(in srgb, var(--wind) 42%, transparent);
	}
	path.blow {
		fill: var(--wind);
	}
	.arrow {
		fill: var(--text-2);
	}
	.cursor {
		stroke: var(--text-2);
	}
</style>
