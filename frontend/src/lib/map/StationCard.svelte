<!--
  A weather or snow station, tapped on the map (the map panel's content; its name is the
  panel's title). What it measures as six tiles, the same six in the same places for every
  station; the one picked fills the one large chart under them, over two days or five.
  Pointing at the chart (or the arrow keys on it) reads that hour in the tiles, so nothing
  moves.
-->
<script lang="ts" module>
	import type { StationDaysOut } from '../types.gen';

	// The stations opened lately, so going back to one doesn't wait again.
	// eslint-disable-next-line svelte/prefer-svelte-reactivity -- nothing is drawn from it
	const had = new Map<string, StationDaysOut>();
	let span = $state<2 | 5>(2);
</script>

<script lang="ts">
	import type { StationNow } from '../types.gen';
	import type { UnitSystem } from '../units';
	import { converters, elevation as fmtElevation } from '../units';
	import { getStationDays } from '../api';
	import { compass } from '../conditions';
	import { glide } from '../glide';
	import Swatch from '../charts/Swatch.svelte';
	import { safeHref } from '../links';
	import { prefs } from '../prefs.svelte';
	import { ago } from '../time';
	import { niceScale } from '../charts/geom';
	import {
		dayBefore,
		extremes,
		hourAt,
		hourTicks,
		linePath,
		measured,
		midnights,
		nearest,
		series,
		STATION_TILES,
		sums,
		type StationTile
	} from './stations';

	interface Props {
		station: StationNow;
		units: UnitSystem;
	}

	let { station, units }: Props = $props();

	// ---- Its hours ---------------------------------------------------------------------
	let days = $state.raw<StationDaysOut | null>(null);
	let failed = $state(false);
	$effect(() => {
		const { id, obs_time } = station;
		const key = `${id} ${obs_time}`;
		picked = null;
		failed = false;
		days = had.get(key) ?? null;
		if (days) return;
		let left = false;
		getStationDays(id).then(
			(d) => {
				if (had.size > 40) had.clear();
				had.set(key, d);
				if (!left) days = d;
			},
			() => {
				if (!left) failed = true;
			}
		);
		return () => {
			left = true;
		};
	});
	const s = $derived(days?.station ?? null);
	const from = $derived(days?.hours_from ?? station.obs_time);
	const tz = $derived(s?.tz ?? 'UTC');
	const N = 121; // the file's five days
	const c = $derived(converters(units));
	const v = $derived({
		temp: series(s, 'temp_c', N).map(c.temp),
		wind: series(s, 'wind_kmh', N).map(c.speed),
		gust: series(s, 'gust_kmh', N).map(c.speed),
		dir: series(s, 'wind_dir', N),
		humidity: series(s, 'humidity', N),
		depth: series(s, 'depth_cm', N).map(c.snow),
		swe: series(s, 'swe_mm', N).map(c.water),
		precip: series(s, 'precip_mm', N).map(c.water)
	});
	const has = $derived(measured(station, s));
	const tile = $derived<StationTile>(
		has.has(prefs.stationTile)
			? prefs.stationTile
			: (STATION_TILES.find((t) => has.has(t.id))?.id ?? 'temp')
	);

	// ---- The tiles ---------------------------------------------------------------------
	let picked = $state<number | null>(null);
	const at = $derived(picked ?? N - 1);
	const bucket = $derived(span === 2 ? 1 : 6);
	const fixed = (q: number | null, digits: number) =>
		q === null ? '–' : (Math.abs(q) < 0.5 * 10 ** -digits ? 0 : q).toFixed(digits);
	const signed = (q: number | null, digits: number, unit: string) => {
		if (q === null) return '';
		const t = fixed(Math.abs(q), digits);
		return `${Number(t) === 0 ? '±' : q > 0 ? '+' : '−'}${t} ${unit}, 24 h`;
	};
	const cells = $derived.by(() => {
		const i = picked;
		const now = <T,>(a: T | null | undefined, b: (T | null)[]) => (i === null ? (a ?? null) : b[i]);
		const day = extremes(v.temp.slice(Math.max(0, at - 24), at + 1));
		const wind = now(c.speed(station.wind_kmh), v.wind);
		const gust = now(c.speed(station.gust_kmh), v.gust);
		const dir = now(station.wind_dir, v.dir);
		const bar = i === null ? null : (rain.find((b) => i >= b.from && i <= b.to)?.v ?? null);
		return {
			temp: {
				v: fixed(now(c.temp(station.temp_c), v.temp), 0),
				unit: c.tempUnit,
				sub: day ? `${fixed(day.hi[1], 0)}° / ${fixed(day.lo[1], 0)}°` : ''
			},
			wind: {
				v: fixed(wind, 0),
				unit: c.speedUnit,
				sub: [
					dir !== null && wind ? compass(dir) : '',
					gust !== null ? `gusts ${fixed(gust, 0)}` : ''
				]
					.filter(Boolean)
					.join(', ')
			},
			humidity: { v: fixed(now(station.humidity, v.humidity), 0), unit: '%', sub: '' },
			depth: {
				v: fixed(now(c.snow(station.depth_cm), v.depth), 0),
				unit: c.snowUnit,
				sub: signed(dayBefore(v.depth, at), 0, c.snowUnit)
			},
			precip: {
				v: fixed(i === null ? c.water(station.precip24_mm) : bar, c.waterDigits),
				unit: c.waterUnit,
				sub: has.has('precip') ? `${i === null ? 24 : bucket} h` : ''
			},
			swe: {
				v: fixed(now(c.water(station.swe_mm), v.swe), units === 'imperial' ? 1 : 0),
				unit: c.waterUnit,
				sub: signed(dayBefore(v.swe, at), units === 'imperial' ? 1 : 0, c.waterUnit)
			}
		} satisfies Record<StationTile, { v: string; unit: string; sub: string }>;
	});
	const when = $derived(picked === null ? ago(station.obs_time) : hourAt(from, picked, tz));

	// ---- The chart ---------------------------------------------------------------------
	const H = 176;
	const LEFT = 36; // the scale's numbers
	const RIGHT = 8;
	const TOP = 20; // room for the highest one's number…
	const LOW = 20; // …and the lowest's, or the wind's arrows
	let width = $state(334);
	const first = $derived(N - 1 - span * 24);
	const x = $derived((i: number) => LEFT + ((i - first) / (span * 24)) * (width - LEFT - RIGHT));
	const seen = (q: (number | null)[]) => q.map((e, i) => (i < first ? null : e));
	const rain = $derived(sums(seen(v.precip), bucket).filter((b) => b.to > first));
	/** The lines, the strongest last (on top). */
	const lines = $derived(
		tile === 'wind'
			? [
					{ cls: 'gust', v: seen(v.gust) },
					{ cls: 'wind', v: seen(v.wind) }
				]
			: tile === 'precip'
				? []
				: [{ cls: tile as string, v: seen(v[tile]) }]
	);
	const got = $derived(
		(tile === 'precip' ? rain.map((b) => b.v) : lines.flatMap((l) => l.v)).filter(
			(q): q is number => q !== null
		)
	);
	const imperial = $derived(units === 'imperial');
	const scale = $derived.by(() => {
		if (tile === 'humidity') return { lo: 0, hi: 100, ticks: [0, 25, 50, 75, 100] };
		const lo = Math.min(...got);
		const hi = Math.max(...got);
		if (tile === 'wind') return niceScale(0, Math.max(imperial ? 10 : 15, hi), 5);
		if (tile === 'precip') return niceScale(0, Math.max(imperial ? 0.1 : 3, hi), 4);
		if (!got.length)
			return tile === 'temp' ? niceScale(c.freezing - 10, c.freezing + 10, 4) : niceScale(0, 10, 4);
		if (tile === 'temp') {
			// Freezing is in view when it's anywhere near.
			const room = imperial ? 12 : 6;
			const up = hi < c.freezing && c.freezing - hi <= room ? c.freezing + 1 : hi;
			const down = lo > c.freezing && lo - c.freezing <= room ? c.freezing - 1 : lo;
			return niceScale(down, up, 4);
		}
		// Snow on the ground changes by a little of a lot: close in, but no closer than this,
		// so a sensor's flutter stays flat.
		const least = tile === 'depth' ? (imperial ? 6 : 15) : imperial ? 1 : 25;
		const mid = (lo + hi) / 2;
		const half = Math.max(hi - lo, least) / 2;
		const down = Math.max(0, mid - half);
		return niceScale(down, Math.max(hi, down + 2 * half), 4);
	});
	const y = $derived(
		(q: number) => TOP + ((scale.hi - q) / (scale.hi - scale.lo || 1)) * (H - TOP - LOW)
	);
	const freezing = $derived(
		tile === 'temp' && scale.lo < c.freezing && scale.hi > c.freezing ? c.freezing : null
	);
	const bands = $derived.by(() => {
		if (!s) return [];
		const m = midnights(from, N, tz).filter((d) => d.i > first);
		const starts = [{ i: first, day: hourAt(from, first, tz).slice(0, 3) }, ...m];
		return starts.map((d, k) => ({
			...d,
			to: starts[k + 1]?.i ?? N - 1,
			odd: (starts.length - k) % 2 === 0
		}));
	});
	const ticks = $derived(
		s ? hourTicks(from, N, tz, span === 2 ? 6 : 12).filter((t) => t.i > first && t.i < N - 1) : []
	);
	/** The highest and lowest, numbered on the line itself. */
	const marks = $derived.by(() => {
		const digits = tile === 'precip' ? c.waterDigits : tile === 'swe' && imperial ? 1 : 0;
		const line =
			tile === 'precip'
				? null
				: tile === 'wind'
					? lines.find((l) => l.v.some((q) => q !== null))
					: lines[0];
		if (tile === 'precip') {
			const top = rain.reduce<(typeof rain)[number] | null>(
				(a, b) => ((b.v ?? 0) > (a?.v ?? 0) ? b : a),
				null
			);
			return top?.v ? [{ x: mid(top), y: y(top.v) - 6, t: fixed(top.v, digits), dot: null }] : [];
		}
		const e = extremes(line?.v ?? []);
		if (!e) return [];
		const mark = ([i, q]: [number, number], up: boolean) => ({
			x: x(i),
			y: y(q) + (up ? -7 : 16),
			t: `${fixed(q, digits)}${tile === 'temp' ? '°' : ''}`,
			dot: y(q)
		});
		// The lowest wind is a calm; and a line that never moved has one value to say.
		return tile === 'wind' || e.hi[1] === e.lo[1]
			? [mark(e.hi, true)]
			: [mark(e.hi, true), mark(e.lo, false)];
	});
	const mid = (b: { from: number; to: number }) => (x(b.from - 1) + x(b.to)) / 2;
	const inPlot = (q: number) => Math.min(width - RIGHT - 12, Math.max(LEFT + 12, q));
	/** Where the wind goes, every few hours along the bottom. */
	const arrows = $derived(
		tile === 'wind'
			? v.dir.flatMap((d, i) =>
					d !== null && i > first && (N - 1 - i) % (span === 2 ? 3 : 8) === 0 && v.wind[i]
						? [{ i, to: (d + 180) % 360 }]
						: []
				)
			: []
	);

	// ---- Reading an hour ---------------------------------------------------------------
	const heard = $derived(
		Array.from({ length: N }, (_, i) => i).filter((i) =>
			tile === 'precip' ? i > first && v.precip[i] !== null : lines.some((l) => l.v[i] !== null)
		)
	);
	function point(e: PointerEvent) {
		const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
		const f = (e.clientX - box.left - LEFT) / Math.max(1, box.width - LEFT - RIGHT);
		picked = nearest(heard, first + f * span * 24);
	}
	function key(e: KeyboardEvent) {
		if (e.key === 'Escape') {
			if (picked !== null) e.stopPropagation();
			picked = null;
			return;
		}
		const by = { ArrowLeft: -1, ArrowRight: 1, Home: -N, End: N }[e.key];
		if (by === undefined || !heard.length) return;
		e.preventDefault();
		const k = picked === null ? heard.length : heard.indexOf(nearest(heard, picked)!);
		picked = heard[Math.min(heard.length - 1, Math.max(0, k + by))];
	}
	const title = $derived(STATION_TILES.find((t) => t.id === tile)!.label);
	const spoken = $derived(
		`${when}: ${title} ${cells[tile].v} ${cells[tile].unit}${cells[tile].sub ? `, ${cells[tile].sub}` : ''}`
	);
	const page = $derived(safeHref(s?.url));
</script>

<div class="content">
	<div class="faint where">
		<span class="net">
			{#if page}
				<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
				<a href={page} target="_blank" rel="noopener noreferrer">{station.network}</a>
			{:else}{station.network}{/if}{station.elev_m != null
				? ` · ${fmtElevation(station.elev_m, units)}`
				: ''}
		</span>
		<span class="when">{when}</span>
	</div>
	<div class="mp-stats" style:--cols="3" role="group" aria-label="Measured">
		{#each STATION_TILES as t (t.id)}
			{@const q = cells[t.id]}
			<button
				class="mp-stat"
				aria-pressed={tile === t.id}
				disabled={!has.has(t.id)}
				onclick={() => prefs.setStationTile(t.id)}
			>
				<span class="eyebrow">{t.label}</span>
				<span class="v">
					{q.v}{#if q.v !== '–'}<small>{q.unit}</small>{/if}
				</span>
				<span class="sub">{q.sub}</span>
			</button>
		{/each}
	</div>
	<div class="head">
		<strong>{title}</strong>
		<span class="unit">{cells[tile].unit}</span>
		<span class="key" class:off={tile !== 'wind'}>
			<Swatch kind="line" color="color-mix(in srgb, var(--wind) 45%, transparent)" />Gusts
		</span>
		<div class="seg" role="group" aria-label="Days" use:glide>
			{#each [2, 5] as const as d (d)}
				<button aria-pressed={span === d} onclick={() => ((span = d), (picked = null))}>
					{d} days
				</button>
			{/each}
		</div>
	</div>
	<div
		class="plot"
		bind:clientWidth={width}
		role="slider"
		tabindex="0"
		aria-label="Hour"
		aria-valuemin={first}
		aria-valuemax={N - 1}
		aria-valuenow={at}
		aria-valuetext={spoken}
		onpointermove={point}
		onpointerdown={point}
		onpointerleave={() => (picked = null)}
		onpointercancel={() => (picked = null)}
		onblur={() => (picked = null)}
		onkeydown={key}
	>
		<svg {width} height={H + 38} aria-hidden="true">
			{#each bands as b (b.i)}
				{#if b.odd}
					<rect class="band" x={x(b.i)} width={Math.max(0, x(b.to) - x(b.i))} y="0" height={H} />
				{/if}
				{#if x(b.to) - x(b.i) > 30}
					<text class="day" x={(x(b.i) + x(b.to)) / 2} y={H + 34} text-anchor="middle">
						{b.day}
					</text>
				{/if}
			{/each}
			{#each scale.ticks as t (t)}
				<line class="grid" x1={LEFT} x2={width - RIGHT} y1={y(t)} y2={y(t)} />
				<text class="tick" x={LEFT - 6} y={y(t) + 4} text-anchor="end">
					{t}{tile === 'temp' ? '°' : ''}
				</text>
			{/each}
			{#each ticks as t (t.i)}
				<line class="grid" x1={x(t.i)} x2={x(t.i)} y1={H} y2={H + 4} />
				<text class="tick" x={x(t.i)} y={H + 17} text-anchor="middle">{t.label}</text>
			{/each}
			{#if freezing !== null}
				<line class="frz" x1={LEFT} x2={width - RIGHT} y1={y(freezing)} y2={y(freezing)} />
				<text class="frzt halo" x={width - RIGHT} y={y(freezing) - 4} text-anchor="end">
					{freezing}°
				</text>
			{/if}
			{#if tile === 'precip'}
				{#each rain as b (b.to)}
					{#if b.v}
						{@const w = Math.max(1.5, x(b.to) - x(b.from - 1) - 2)}
						<rect
							class="bar"
							class:dim={picked !== null && !(picked >= b.from && picked <= b.to)}
							x={Math.max(LEFT, mid(b) - w / 2)}
							width={w}
							y={y(b.v)}
							height={y(0) - y(b.v)}
							rx={Math.min(3, w / 3)}
						/>
					{/if}
				{/each}
			{:else}
				{#each lines as l (l.cls)}
					<path class="line {l.cls}" d={linePath(l.v, x, y)} />
				{/each}
			{/if}
			{#each arrows as a (a.i)}
				<path
					class="arrow"
					d="M0,-5.5L4,4.5L0,2.2L-4,4.5Z"
					transform="translate({x(a.i)},{H - 8}) rotate({a.to})"
				/>
			{/each}
			{#if picked === null}
				{#each marks as m, i (i)}
					{#if m.dot !== null}<circle class="mark" cx={m.x} cy={m.dot} r="2.5" />{/if}
					<text class="markt halo" x={inPlot(m.x)} y={m.y} text-anchor="middle">{m.t}</text>
				{/each}
			{:else}
				<line class="cursor" x1={x(picked)} x2={x(picked)} y1="0" y2={H} />
				{#each lines as l (l.cls)}
					{@const q = l.v[picked]}
					{#if q !== null}<circle class="dot {l.cls}" cx={x(picked)} cy={y(q)} r="5" />{/if}
				{/each}
			{/if}
			{#if (days || failed) && !got.length}
				<text class="tick" x={(LEFT + width - RIGHT) / 2} y={H / 2} text-anchor="middle">
					{failed ? 'Couldn’t load' : 'No readings'}
				</text>
			{/if}
		</svg>
	</div>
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
	.net a {
		color: inherit;
	}
	.when {
		flex: none;
		font-variant-numeric: tabular-nums;
	}
	button.mp-stat {
		border: 0;
		padding: 8px 10px;
		font: inherit;
		color: inherit;
		text-align: left;
		cursor: pointer;
		/* A ring inside, so picking one moves nothing. */
		box-shadow: inset 0 0 0 1.5px transparent;
		transition:
			background-color var(--ease),
			box-shadow var(--ease);
	}
	button.mp-stat:hover:enabled {
		background: color-mix(in srgb, var(--surface-2) 80%, var(--text) 8%);
	}
	button.mp-stat[aria-pressed='true'] {
		box-shadow: inset 0 0 0 1.5px var(--accent);
	}
	button.mp-stat:disabled {
		cursor: default;
		opacity: 0.5;
	}
	.mp-stat .eyebrow,
	.mp-stat .v,
	.mp-stat .sub {
		display: block;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.mp-stat .v small {
		margin-left: 3px;
	}
	/* A line of it even when there's none, so every row of tiles is as high. */
	.mp-stat .sub {
		height: 1.4em;
		color: var(--text-2);
		line-height: 1.4;
		font-variant-numeric: tabular-nums;
	}
	.head {
		display: flex;
		align-items: center;
		gap: 6px;
		height: 30px;
		font-size: var(--fs-sm);
	}
	.unit {
		color: var(--text-2);
		font-size: var(--fs-xs);
	}
	.key {
		display: inline-flex;
		align-items: center;
		gap: 5px;
		margin-left: 6px;
		font-size: var(--fs-2xs);
		font-weight: 500;
		color: var(--text-2);
	}
	.key.off {
		visibility: hidden;
	}
	.seg {
		margin-left: auto;
	}
	.seg button {
		padding: 3px 11px;
		font-size: var(--fs-xs);
	}
	.plot {
		min-width: 0;
		height: 214px;
		border-radius: 8px;
		cursor: crosshair;
		/* A finger across reads the hours; up and down still scrolls the panel. */
		touch-action: pan-y;
		user-select: none;
		overflow: hidden;
	}
	svg {
		display: block;
	}
	.band {
		fill: var(--text);
		opacity: 0.045;
	}
	.grid {
		stroke: var(--grid);
	}
	.tick,
	.day,
	.markt,
	.frzt {
		fill: var(--text-2);
		font-size: 12px;
		font-variant-numeric: tabular-nums;
	}
	.day {
		fill: var(--text);
		font-weight: 600;
	}
	.markt {
		fill: var(--text);
		font-size: 13px;
		font-weight: 700;
	}
	.halo {
		stroke: var(--surface);
		stroke-width: 3.5;
		stroke-linejoin: round;
		paint-order: stroke;
	}
	.frz {
		stroke: var(--snow);
		stroke-width: 1.5;
		stroke-dasharray: 5 4;
	}
	.cursor {
		stroke: var(--text-2);
	}
	.line {
		fill: none;
		stroke-width: 2.5;
		stroke-linejoin: round;
		stroke-linecap: round;
	}
	.temp {
		--k: var(--temp);
	}
	.wind,
	.gust {
		--k: var(--wind);
	}
	.humidity {
		--k: var(--accent);
	}
	.depth,
	.swe {
		--k: var(--snow);
	}
	.line {
		stroke: var(--k);
	}
	/* The same colour, fainter: the same wind at its strongest. */
	.line.gust {
		opacity: 0.45;
	}
	.bar {
		fill: var(--rain);
	}
	.bar.dim {
		opacity: 0.4;
	}
	.arrow {
		fill: var(--text-2);
	}
	.mark {
		fill: var(--text);
	}
	.dot {
		fill: var(--k);
		stroke: var(--surface);
		stroke-width: 2;
	}
</style>
