<!--
  Last 7 days at the band picked at the top of the page (docs/OBSERVED-REDESIGN-PLAN.md,
  section 1): four totals, a readout, and snow, temperature, wind and sky on one time axis
  of seven whole days ending today, with the dates under it and a line at now. The rest of
  today is hatched. Every part has a fixed size: the band and the read hour change only
  what's inside.
-->
<script lang="ts">
	import type { BandOut, SnowpackOut } from '../types.gen';
	import { compass } from '../conditions';
	import { niceAxis } from '../charts/forecast';
	import { hourLabel, monthDay, weekday } from '../time';
	import {
		converters,
		elevation,
		snow as fmtSnow,
		speed,
		temperature,
		water,
		type UnitSystem
	} from '../units';
	import { bins, BIN, groundOf, runs, SLOTS, totals, weekOf } from './week';

	interface Props {
		band: BandOut;
		now: string;
		units: UnitSystem;
		/** The models' snow on the ground, for the fourth tile. */
		pack?: SnowpackOut | null;
		/** The slot read (0–167); bindable so a table below can move it. */
		read?: number | null;
	}

	let { band, now, units, pack = null, read = $bindable(null) }: Props = $props();
	const c = $derived(converters(units));
	const week = $derived(weekOf(band, now));
	const at = $derived(Math.min(week.now, Math.max(0, read ?? week.now)));
	const hour = $derived(week.hours[at] ?? null);

	const tiles = $derived.by(() => {
		const t = [
			['24 h', totals(week, 24)],
			['3 days', totals(week, 72)],
			['7 days', totals(week, SLOTS)]
		] as const;
		return t.map(([label, v]) => ({
			label,
			value: v.hours ? fmtSnow(v.snow, units) : '–',
			sub: v.rain >= 0.5 ? `${water(v.rain, units)} rain` : ''
		}));
	});
	const ground = $derived.by(() => {
		const g = groundOf(band, week.dates[0]);
		const fromPack =
			!g && pack && pack.now_cm !== null
				? {
						depth: pack.now_cm,
						change: ((then) => (then == null ? null : pack.now_cm! - then))(
							pack.depth_cm[pack.dates.indexOf(week.dates[0])]
						)
					}
				: null;
		const v = g ?? fromPack;
		if (!v) return { value: '–', sub: '' };
		const d = v.change;
		const sub =
			d === null || Math.abs(c.snow(d) ?? 0) < (units === 'imperial' ? 0.5 : 1)
				? ''
				: `${d > 0 ? '+' : '−'}${fmtSnow(Math.abs(d), units)}`;
		return { value: fmtSnow(v.depth, units), sub };
	});

	// The plot is 1680 × its lane's height in its own units, stretched to the width.
	const X = 10;
	const x = (k: number) => k * X;
	const SNOW_H = 96;
	const TEMP_H = 72;
	const WIND_H = 56;
	const SKY_H = 22;

	const snowBins = $derived(bins(week));
	const snowTop = $derived(
		niceAxis(0, Math.max(c.snow(1) ?? 1, ...snowBins.map((b) => c.snow(b.cum) ?? 0)), 2).max
	);
	const binTop = $derived(
		niceAxis(0, Math.max(c.snow(2) ?? 1, ...snowBins.map((b) => c.snow(b.snow) ?? 0)), 2).max
	);
	const rainTop = $derived(
		Math.max(c.water(2.5) ?? 0.1, ...snowBins.map((b) => c.water(b.rain) ?? 0))
	);
	const lastBin = $derived(Math.floor(week.now / BIN));
	const cumPath = $derived(
		snowBins
			.slice(0, lastBin + 1)
			.map(
				(b, i) =>
					`${i ? 'L' : 'M'}${x((i + 1) * BIN - BIN / 2)} ${SNOW_H - ((c.snow(b.cum) ?? 0) / snowTop) * SNOW_H}`
			)
			.join('')
	);

	function linePath(vals: (number | null)[], y: (v: number) => number): string {
		return runs(vals)
			.map(([a, b]) =>
				vals
					.slice(a, b + 1)
					.map((v, j) => `${j ? 'L' : 'M'}${x(a + j + 0.5)} ${y(v!).toFixed(1)}`)
					.join('')
			)
			.join('');
	}

	const temps = $derived(week.hours.map((h) => (h?.temp == null ? null : c.temp(h.temp))));
	const tAxis = $derived.by(() => {
		const v = temps.filter((t): t is number => t !== null);
		const lo = Math.min(c.freezing - (units === 'imperial' ? 8 : 4), ...v);
		const hi = Math.max(c.freezing + (units === 'imperial' ? 8 : 4), ...v);
		return niceAxis(lo, hi, 3);
	});
	const ty = (v: number) => TEMP_H - ((v - tAxis.min) / (tAxis.max - tAxis.min)) * TEMP_H;
	const tempPath = $derived(linePath(temps, ty));
	// Above freezing: the area between the line and the freezing line.
	const warmPath = $derived(
		runs(temps.map((t) => (t !== null && t > c.freezing ? t : null)))
			.map(
				([a, b]) =>
					`M${x(a)} ${ty(c.freezing)}` +
					temps
						.slice(a, b + 1)
						.map((t, j) => `L${x(a + j + 0.5)} ${ty(t!).toFixed(1)}`)
						.join('') +
					`L${x(b + 1)} ${ty(c.freezing)}Z`
			)
			.join('')
	);

	const winds = $derived(week.hours.map((h) => (h?.wind == null ? null : c.speed(h.wind))));
	const gusts = $derived(week.hours.map((h) => (h?.gust == null ? null : c.speed(h.gust))));
	const wTop = $derived(
		niceAxis(
			0,
			Math.max(
				units === 'imperial' ? 20 : 30,
				...gusts.map((g) => g ?? 0),
				...winds.map((w) => w ?? 0)
			),
			2
		).max
	);
	const wy = (v: number) => WIND_H - (v / wTop) * WIND_H;
	const windArea = $derived(
		runs(winds)
			.map(
				([a, b]) =>
					`M${x(a + 0.5)} ${WIND_H}` +
					winds
						.slice(a, b + 1)
						.map((v, j) => `L${x(a + j + 0.5)} ${wy(v!).toFixed(1)}`)
						.join('') +
					`L${x(b + 0.5)} ${WIND_H}Z`
			)
			.join('')
	);
	const gustPath = $derived(linePath(gusts, wy));
	// An arrow every 12 hours, pointing the way the wind blew.
	const arrows = $derived(
		Array.from({ length: SLOTS / 12 }, (_, i) => i * 12 + 6)
			.filter((k) => k <= week.now)
			.map((k) => ({ k, dir: week.hours[k]?.wdir ?? null }))
			.filter((a) => a.dir !== null)
	);

	// Sky: an hour's colour, from clear (sun by day, dark by night) to grey with cloud.
	const sky = $derived(
		week.hours.map((h, k) =>
			h ? { k, day: h.day, cloud: Math.max(0, Math.min(100, h.cloud ?? 0)) / 100 } : null
		)
	);

	const pct = (k: number) => `${((k / SLOTS) * 100).toFixed(3)}%`;
	const nowAt = $derived(pct(week.now + week.nowFrac));
	const readAt = $derived(pct(at + 0.5));
	const isToday = (i: number) => i === week.dates.length - 1;

	const readout = $derived.by(() => {
		if (!hour) return null;
		const snowy = hour.snow >= 0.05;
		const wet = hour.rain >= 0.05;
		const precip = snowy
			? `${fmtSnow(hour.snow, units)} snow${wet ? ` · ${water(hour.rain, units)} rain` : ''}`
			: wet
				? `${water(hour.rain, units)} rain`
				: 'Dry';
		const dir = hour.wdir !== null ? ` ${compass(hour.wdir)}` : '';
		return {
			when:
				at === week.now
					? `Now · ${hourLabel(hour.t)}`
					: `${weekday(hour.t.slice(0, 10))} ${monthDay(hour.t.slice(0, 10))} · ${hourLabel(hour.t)}`,
			parts: [
				precip,
				temperature(hour.temp, units),
				`${speed(hour.wind, units)}${dir}, gusts ${speed(hour.gust, units)}`,
				hour.cloud === null ? '–' : `${Math.round(hour.cloud)}% cloud`,
				hour.snowLevel === null ? '' : `Snow level ${elevation(hour.snowLevel, units)}`
			].filter(Boolean)
		};
	});

	let plotEl = $state<HTMLDivElement>();
	let dragging = false;
	function readFrom(e: PointerEvent) {
		if (!plotEl) return;
		const r = plotEl.getBoundingClientRect();
		const k = Math.floor(((e.clientX - r.left) / r.width) * SLOTS);
		read = Math.max(0, Math.min(week.now, k));
	}
	function down(e: PointerEvent) {
		dragging = true;
		(e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
		readFrom(e);
	}
	function move(e: PointerEvent) {
		if (dragging || e.pointerType === 'mouse') readFrom(e);
	}
	function up() {
		dragging = false;
	}
	function key(e: KeyboardEvent) {
		const step = e.shiftKey ? 24 : 1;
		if (e.key === 'ArrowLeft') read = Math.max(0, at - step);
		else if (e.key === 'ArrowRight') read = Math.min(week.now, at + step);
		else if (e.key === 'End') read = null;
		else return;
		e.preventDefault();
	}
</script>

<section class="card pw" aria-labelledby="pw-h">
	<div class="head">
		<h2 id="pw-h">Last 7 days</h2>
		<span class="muted small num">{band.label} · {elevation(band.elev_m, units)}</span>
	</div>

	<div class="tiles">
		{#each tiles as t (t.label)}
			<div class="tile">
				<span class="tl">{t.label}</span>
				<strong class="tv num">{t.value}</strong>
				<span class="ts num">{t.sub}</span>
			</div>
		{/each}
		<div class="tile">
			<span class="tl">Ground</span>
			<strong class="tv num">{ground.value}</strong>
			<span class="ts gs num">{ground.sub}</span>
		</div>
	</div>

	<div class="readout" aria-live="polite">
		<strong class="rwhen num">{readout?.when ?? '–'}</strong>
		<span class="rvals num">{readout?.parts.join(' · ') ?? ''}</span>
	</div>

	<div
		class="plot"
		bind:this={plotEl}
		role="slider"
		tabindex="0"
		aria-label="Hour read"
		aria-valuemin={0}
		aria-valuemax={week.now}
		aria-valuenow={at}
		aria-valuetext={readout?.when ?? ''}
		onpointerdown={down}
		onpointermove={move}
		onpointerup={up}
		onpointercancel={up}
		onkeydown={key}
	>
		<div class="lane snow" style:height="{SNOW_H}px">
			<span class="lname">Snow <span class="lmax num">{snowTop} {c.snowUnit}</span></span>
			<svg viewBox="0 0 {SLOTS * X} {SNOW_H}" preserveAspectRatio="none" aria-hidden="true">
				{#each snowBins as b, i (i)}
					{#if b.snow > 0}
						{@const h = ((c.snow(b.snow) ?? 0) / binTop) * SNOW_H * 0.7}
						<rect
							class="bar"
							class:heavy={b.snow >= 5}
							x={x(i * BIN) + 4}
							y={SNOW_H - h}
							width={BIN * X - 8}
							height={h}
						/>
					{/if}
					{#if b.rain >= 0.1}
						{@const h = Math.max(3, ((c.water(b.rain) ?? 0) / rainTop) * SNOW_H * 0.35)}
						<rect class="rain" x={x(i * BIN) + 16} y={SNOW_H - h} width={BIN * X - 32} height={h} />
					{/if}
				{/each}
				{#if snowBins.some((b) => b.cum > 0)}<path class="cum" d={cumPath} />{/if}
			</svg>
		</div>
		<div class="lane temp" style:height="{TEMP_H}px">
			<span class="lname">Temp <span class="lmax num">{tAxis.max}°</span></span>
			<svg viewBox="0 0 {SLOTS * X} {TEMP_H}" preserveAspectRatio="none" aria-hidden="true">
				<path class="warm" d={warmPath} />
				<line class="frz" x1="0" x2={SLOTS * X} y1={ty(c.freezing)} y2={ty(c.freezing)} />
				<path class="tline" d={tempPath} />
			</svg>
		</div>
		<div class="lane wind" style:height="{WIND_H}px">
			<span class="lname">Wind <span class="lmax num">{wTop} {c.speedUnit}</span></span>
			<svg viewBox="0 0 {SLOTS * X} {WIND_H}" preserveAspectRatio="none" aria-hidden="true">
				<path class="warea" d={windArea} />
				<path class="gline" d={gustPath} />
			</svg>
			{#each arrows as a (a.k)}
				<i class="arrow" style:left={pct(a.k + 0.5)} style:rotate="{a.dir! + 180}deg"></i>
			{/each}
		</div>
		<div class="lane sky" style:height="{SKY_H}px">
			<span class="lname">Sky</span>
			<svg viewBox="0 0 {SLOTS * X} {SKY_H}" preserveAspectRatio="none" aria-hidden="true">
				{#each sky as s, k (k)}
					{#if s}
						<rect class={s.day ? 'sday' : 'snight'} x={x(k)} y="0" width={X + 0.5} height={SKY_H} />
						<rect class="scloud" x={x(k)} y="0" width={X + 0.5} height={SKY_H} opacity={s.cloud} />
					{/if}
				{/each}
			</svg>
		</div>
		{#each [1, 2, 3, 4, 5, 6] as i (i)}
			<i class="dayline" style:left={pct(i * 24)}></i>
		{/each}
		<i class="future" style:left={nowAt}></i>
		<i class="nowline" style:left={nowAt}></i>
		<i class="readline" style:left={readAt}></i>
	</div>

	<div class="dates">
		{#each week.dates as d, i (d)}
			<span class:today={isToday(i)}
				>{isToday(i) ? 'Today' : weekday(d)} <b class="num">{Number(d.slice(8, 10))}</b></span
			>
		{/each}
	</div>
</section>

<style>
	.pw {
		display: grid;
		gap: 12px;
	}
	.head {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 8px;
		height: 1.6em;
	}
	.head h2 {
		margin: 0;
	}
	.small {
		font-size: var(--fs-sm);
	}
	.tiles {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 8px;
	}
	.tile {
		display: grid;
		grid-template-rows: 16px 30px 16px;
		align-items: center;
		padding: 8px 10px;
		border-radius: 10px;
		background: var(--surface-2, rgb(127 127 127 / 0.08));
		min-width: 0;
	}
	.tl,
	.ts {
		font-size: var(--fs-xs);
		color: var(--text-2);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.ts {
		color: var(--rain-ink, var(--rain));
	}
	.ts.gs {
		color: var(--text-2);
	}
	.tv {
		font-size: 1.35rem;
		line-height: 1;
		white-space: nowrap;
	}
	.readout {
		display: grid;
		grid-template-rows: 18px 36px;
		font-size: var(--fs-sm);
		min-width: 0;
	}
	.rvals {
		color: var(--text-2);
		line-height: 18px;
		overflow: hidden;
		display: -webkit-box;
		-webkit-box-orient: vertical;
		-webkit-line-clamp: 2;
		line-clamp: 2;
	}
	.plot {
		position: relative;
		display: grid;
		gap: 4px;
		touch-action: pan-y;
		cursor: crosshair;
		outline-offset: 4px;
	}
	.lane {
		position: relative;
		border-bottom: 1px solid var(--line, rgb(127 127 127 / 0.2));
	}
	.lane svg {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		display: block;
		overflow: visible;
	}
	.lane path,
	.lane line {
		vector-effect: non-scaling-stroke;
	}
	.lname {
		position: absolute;
		top: 0;
		z-index: 1;
		font-size: var(--fs-2xs, 0.7rem);
		color: var(--text-3);
		pointer-events: none;
	}
	.lname {
		left: 0;
		font-weight: 600;
	}
	.lmax {
		margin-left: 4px;
		font-weight: 400;
	}
	.bar {
		fill: var(--snow);
	}
	.bar.heavy {
		fill: color-mix(in srgb, var(--snow) 65%, #0b1f4d);
	}
	.rain {
		fill: var(--rain);
	}
	.cum {
		fill: none;
		stroke: color-mix(in srgb, var(--snow) 65%, #0b1f4d);
		stroke-width: 2;
	}
	.warm {
		fill: var(--temp);
		opacity: 0.25;
	}
	.frz {
		stroke: var(--text-3);
		stroke-dasharray: 4 4;
		stroke-width: 1;
	}
	.tline {
		fill: none;
		stroke: var(--temp);
		stroke-width: 2;
	}
	.warea {
		fill: var(--wind);
		opacity: 0.3;
	}
	.gline {
		fill: none;
		stroke: var(--wind);
		stroke-width: 1.5;
	}
	.arrow {
		position: absolute;
		top: 16px;
		width: 10px;
		height: 12px;
		margin-left: -5px;
		background: var(--wind);
		clip-path: polygon(50% 0, 100% 100%, 50% 75%, 0 100%);
		pointer-events: none;
	}
	.sday {
		fill: #f6c445;
		opacity: 0.55;
	}
	.snight {
		fill: var(--night);
	}
	.scloud {
		fill: rgb(var(--cloud));
	}
	.dayline,
	.nowline,
	.readline,
	.future {
		position: absolute;
		top: 0;
		bottom: 0;
		pointer-events: none;
	}
	.dayline {
		width: 1px;
		background: var(--line, rgb(127 127 127 / 0.2));
	}
	.future {
		right: 0;
		background: repeating-linear-gradient(
			135deg,
			rgb(127 127 127 / 0.14) 0 2px,
			transparent 2px 7px
		);
	}
	.nowline {
		width: 2px;
		margin-left: -1px;
		background: var(--accent);
	}
	.readline {
		width: 1px;
		background: var(--text);
		opacity: 0.6;
	}
	.dates {
		display: grid;
		grid-template-columns: repeat(7, minmax(0, 1fr));
		height: 18px;
		font-size: var(--fs-xs);
		color: var(--text-2);
		text-align: center;
		white-space: nowrap;
		margin-top: -6px;
	}
	.dates .today {
		color: var(--accent);
		font-weight: 600;
	}
	.dates b {
		font-weight: 600;
	}
	@media (max-width: 640px) {
		.tiles {
			gap: 6px;
		}
		.tile {
			padding: 6px 8px;
			grid-template-rows: 16px 24px 16px;
		}
		.tv {
			font-size: 1.05rem;
		}
		.dates span b {
			display: none;
		}
	}
</style>
