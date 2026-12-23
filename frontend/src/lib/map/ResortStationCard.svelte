<!--
  A ski area's or avalanche center's weather station, tapped on the map (the map panel's
  content; its name is the panel's title): temperature, humidity, wind and gusts now, and
  the last 48 hours as two plots. Pointing at a plot (or the arrow keys on it) reads that
  hour in the same four figures, so nothing moves.
-->
<script lang="ts">
	import type { ResortStation } from '../types.gen';
	import type { UnitSystem } from '../units';
	import { converters, elevation as fmtElevation, speed, temperature } from '../units';
	import { compass } from '../conditions';
	import { ago } from '../time';
	import { safeHref } from '../links';
	import { niceScale } from '../observed/stations';
	import { hourAt, linePath, midnights, nearest, readings } from './resort';

	interface Props {
		station: ResortStation;
		/** The first hour of the station's hourly readings (UTC, ISO). */
		from: string;
		units: UnitSystem;
	}

	let { station, from, units }: Props = $props();
	const H = 58;
	const PAD = 5; // above and below the lines, inside the plot
	const LEFT = 26; // the scale's numbers
	const RIGHT = 6;
	let width = $state(320);
	const n = $derived(station.hourly.temp_c.length);
	const x = $derived((i: number) => LEFT + (i / Math.max(1, n - 1)) * (width - LEFT - RIGHT));
	const c = $derived(converters(units));
	const days = $derived(midnights(from, n, station.tz));

	interface Line {
		cls: string;
		name: string;
		v: (number | null)[];
	}
	const plots = $derived(
		(
			[
				{
					title: `Temperature, ${c.tempUnit}`,
					lines: [{ cls: 'temp', name: '', v: station.hourly.temp_c.map(c.temp) }],
					zero: false
				},
				{
					title: `Wind, ${c.speedUnit}`,
					lines: [
						{ cls: 'gust', name: 'Gusts', v: station.hourly.gust_kmh.map(c.speed) },
						{ cls: 'wind', name: 'Wind', v: station.hourly.wind_kmh.map(c.speed) }
					],
					zero: true
				}
			] as { title: string; lines: Line[]; zero: boolean }[]
		).map((p) => {
			const got = p.lines.flatMap((l) => l.v).filter((v): v is number => v !== null);
			const s = got.length
				? niceScale(
						p.zero ? 0 : Math.min(...got),
						Math.max(...got, p.zero ? 10 : -Infinity),
						p.zero ? 4 : 3
					)
				: null;
			const y = (v: number) => (s ? PAD + (1 - (v - s.lo) / (s.hi - s.lo)) * (H - 2 * PAD) : H / 2);
			const freezing = !p.zero && s && s.lo < c.freezing && s.hi > c.freezing ? c.freezing : null;
			return { ...p, y, s, freezing };
		})
	);

	/** The hours with a reading of anything: the only ones a plot can be read at. */
	const heard = $derived(
		Array.from({ length: n }, (_, i) => i).filter((i) =>
			plots.some((p) => p.lines.some((l) => l.v[i] !== null))
		)
	);

	let picked = $state<number | null>(null);
	// Another station's hours are another reading.
	$effect(() => {
		void station.id;
		picked = null;
	});
	const now = $derived(readings(station, picked));
	const when = $derived(picked === null ? ago(station.obs_time) : hourAt(from, picked, station.tz));

	function point(e: PointerEvent) {
		const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
		const f = (e.clientX - box.left - LEFT) / Math.max(1, box.width - LEFT - RIGHT);
		picked = nearest(heard, f * (n - 1));
	}
	function key(e: KeyboardEvent) {
		if (e.key === 'Escape') {
			if (picked !== null) e.stopPropagation();
			picked = null;
			return;
		}
		const step = { ArrowLeft: -1, ArrowRight: 1, Home: -n, End: n }[e.key];
		if (step === undefined || !heard.length) return;
		e.preventDefault();
		const at = picked === null ? heard.length : heard.indexOf(picked);
		picked = heard[Math.min(heard.length - 1, Math.max(0, at + step))];
	}
</script>

<div class="content">
	<div class="faint where">
		<span class="net">
			{station.network}{station.elev_m != null ? ` · ${fmtElevation(station.elev_m, units)}` : ''}
		</span>
		<span class="when">{when}</span>
	</div>
	<dl class="mp-stats" style:--cols="2">
		<div class="mp-stat">
			<dt class="eyebrow">Temperature</dt>
			<dd class="v">{temperature(now.temp_c, units)}</dd>
		</div>
		<div class="mp-stat">
			<dt class="eyebrow">Humidity</dt>
			<dd class="v">{now.humidity === null ? '–' : `${Math.round(now.humidity)}%`}</dd>
		</div>
		<div class="mp-stat">
			<dt class="eyebrow">Wind</dt>
			<dd class="v">
				{speed(now.wind_kmh, units)}
				{#if now.wind_dir !== null && now.wind_kmh}<small>{compass(now.wind_dir)}</small>{/if}
			</dd>
		</div>
		<div class="mp-stat">
			<dt class="eyebrow">Gusts</dt>
			<dd class="v">{speed(now.gust_kmh, units)}</dd>
		</div>
	</dl>
	<div
		class="plots"
		bind:clientWidth={width}
		role="slider"
		tabindex="0"
		aria-label="Last 48 hours"
		aria-valuemin="0"
		aria-valuemax={n - 1}
		aria-valuenow={picked ?? n - 1}
		aria-valuetext="{when}: {temperature(now.temp_c, units)}, wind {speed(
			now.wind_kmh,
			units
		)}, gusts {speed(now.gust_kmh, units)}"
		onpointermove={point}
		onpointerdown={point}
		onpointerleave={() => (picked = null)}
		onpointercancel={() => (picked = null)}
		onblur={() => (picked = null)}
		onkeydown={key}
	>
		{#each plots as p (p.zero)}
			<div class="head">
				<span class="eyebrow">{p.title}</span>
				{#each p.lines.filter((l) => l.name) as l (l.name)}
					<span class="key"><i class={l.cls}></i>{l.name}</span>
				{/each}
			</div>
			<svg {width} height={H} aria-hidden="true">
				{#each days as d (d.i)}
					<line class="grid" x1={x(d.i)} x2={x(d.i)} y1="0" y2={H} />
				{/each}
				{#if p.s}
					{#each p.s.ticks as t (t)}
						<line class="grid" x1={LEFT} x2={width - RIGHT} y1={p.y(t)} y2={p.y(t)} />
						<text class="tick" x={LEFT - 5} y={p.y(t) + 3.5} text-anchor="end">{t}</text>
					{/each}
				{:else}
					<line class="grid" x1={LEFT} x2={width - RIGHT} y1={H / 2} y2={H / 2} />
					<text class="tick" x={LEFT - 5} y={H / 2 + 3.5} text-anchor="end">–</text>
				{/if}
				{#if p.freezing !== null}
					<line
						class="freezing"
						x1={LEFT}
						x2={width - RIGHT}
						y1={p.y(p.freezing)}
						y2={p.y(p.freezing)}
					/>
				{/if}
				{#each p.lines as l (l.cls)}
					<path class="line {l.cls}" d={linePath(l.v, x, p.y)} />
				{/each}
				{#if picked !== null}
					<line class="cursor" x1={x(picked)} x2={x(picked)} y1="0" y2={H} />
					{#each p.lines as l (l.cls)}
						{@const v = l.v[picked]}
						{#if v !== null}<circle class={l.cls} cx={x(picked)} cy={p.y(v)} r="4" />{/if}
					{/each}
				{/if}
			</svg>
		{/each}
		<svg {width} height="14" aria-hidden="true">
			{#each days as d (d.i)}
				<text
					class="tick"
					x={Math.min(x(d.i), width - RIGHT - 10)}
					y="11"
					text-anchor={d.i === 0 ? 'start' : 'middle'}>{d.day}</text
				>
			{/each}
		</svg>
	</div>
	{#if safeHref(station.url)}
		<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
		<a class="page" href={safeHref(station.url)} target="_blank" rel="noopener noreferrer"
			>Station page</a
		>
	{/if}
</div>

<style>
	.content {
		display: grid;
		gap: 10px;
	}
	.where {
		display: flex;
		gap: 10px;
		font-size: var(--fs-xs);
	}
	.net {
		flex: 1;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.when {
		flex: none;
		font-variant-numeric: tabular-nums;
	}
	dl,
	dd {
		margin: 0;
	}
	.plots {
		min-width: 0;
		border-radius: 8px;
		cursor: crosshair;
		/* A finger across reads the hours; up and down still scrolls the panel. */
		touch-action: pan-y;
		user-select: none;
	}
	.head {
		display: flex;
		align-items: center;
		gap: 10px;
		margin-bottom: 4px;
	}
	svg + .head {
		margin-top: 10px;
	}
	.head .eyebrow {
		flex: 1;
	}
	.key {
		display: inline-flex;
		align-items: center;
		gap: 5px;
		font-size: var(--fs-2xs);
		color: var(--text-2);
	}
	.key i {
		width: 12px;
		height: 2px;
		border-radius: 1px;
		background: var(--wind);
	}
	svg {
		display: block;
	}
	.grid {
		stroke: var(--grid);
	}
	.freezing {
		stroke: var(--text-3);
		stroke-dasharray: 3 3;
		opacity: 0.7;
	}
	.cursor {
		stroke: var(--text-3);
	}
	.line {
		fill: none;
		stroke-width: 2;
		stroke-linejoin: round;
		stroke-linecap: round;
	}
	path.temp {
		stroke: var(--temp);
	}
	path.wind,
	path.gust {
		stroke: var(--wind);
	}
	circle {
		stroke: var(--surface);
		stroke-width: 2;
	}
	circle.temp {
		fill: var(--temp);
	}
	circle.wind,
	circle.gust {
		fill: var(--wind);
	}
	/* The same colour, fainter: the same wind at its strongest. */
	.gust {
		opacity: 0.45;
	}
	.tick {
		fill: var(--text-3);
		font-size: 10.5px;
		font-variant-numeric: tabular-nums;
	}
	.page {
		font-size: var(--fs-2xs);
		justify-self: start;
	}
</style>
