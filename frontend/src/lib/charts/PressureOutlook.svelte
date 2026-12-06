<!-- Air pressure day by day, as far ahead as there is any: the forecast's days (16), then
     NOAA's ensemble average (GEFS) to about 5 weeks, then its climate model (CFS, four runs
     averaged) to about 2 months, at any of the location's elevations or at sea level.
     Past the forecast the line is dashed (fainter for the long range), with the spread
     (one standard deviation either side) shaded: that far ahead it says only whether high
     or low pressure is favoured. One y scale, in the chosen unit. -->
<script lang="ts">
	import { scaleBand, scaleLinear } from 'd3-scale';
	import Frame from './Frame.svelte';
	import { bandIndex, bandPath, finite, linePath } from './geom';
	import { monthDay, weekday } from '../time';
	import type { BandOut, PressureOut } from '../types.gen';
	import { converters, elevation, type UnitSystem } from '../units';

	interface Props {
		pressure: PressureOut;
		bands: BandOut[];
		/** The elevation the page shows: the chart opens on it. */
		band: BandOut;
		units: UnitSystem;
		height?: number;
	}

	let { pressure, bands, band, units, height = 170 }: Props = $props();
	const c = $derived(converters(units));
	const SEA = -1;
	let picked = $state<number | null>(null);
	/** The band shown (its index), or SEA; the page's band until another is picked. */
	const level = $derived(
		picked ??
			Math.max(
				0,
				bands.findIndex((b) => b.band === band.band)
			)
	);
	const days = $derived(pressure.days);
	const dates = $derived(days.map((d) => d.date));
	const conv = (v: number | null | undefined) =>
		v === null || v === undefined ? null : c.pressure(v);
	const mid = $derived(days.map((d) => conv(level === SEA ? d.msl : d.bands[level])));
	const lo = $derived(
		days.map((d) =>
			d.source !== 'forecast' ? conv(level === SEA ? d.msl_lo : d.bands_lo?.[level]) : null
		)
	);
	const hi = $derived(
		days.map((d) =>
			d.source !== 'forecast' ? conv(level === SEA ? d.msl_hi : d.bands_hi?.[level]) : null
		)
	);
	/** The first day past the forecast, and the first long-range one (-1 without any). */
	const split = $derived(days.findIndex((d) => d.source !== 'forecast'));
	const longSplit = $derived(days.findIndex((d) => d.source === 'long'));
	const weeks = $derived(Math.round(days.length / 7));

	let measured = $state(0);
	let index = $state<number | null>(null);
	const W = $derived(measured);
	const M = $derived({ top: 18, right: 10, bottom: 22, left: c.pressureDigits ? 42 : 38 });
	const ih = $derived(height - M.top - M.bottom);
	const iw = $derived(Math.max(0, W - M.left - M.right));
	const x = $derived(scaleBand<string>().domain(dates).range([0, iw]).paddingInner(0.1));
	const all = $derived(finite([...mid, ...lo, ...hi]));
	const pad = $derived(c.pressure(1) ?? 1); // 1 hPa either side
	const y = $derived(
		scaleLinear()
			.domain(all.length ? [Math.min(...all) - pad, Math.max(...all) + pad] : [0, 1])
			.range([ih, 0])
			.nice(4)
	);
	const xs = $derived(dates.map((d) => (x(d) ?? 0) + x.bandwidth() / 2));
	const ys = (vs: (number | null)[]) => vs.map((v) => (v === null ? null : y(v)));
	// The forecast's line runs on to the first ensemble day so the two meet.
	const fore = $derived(ys(mid.map((v, i) => (split < 0 || i <= split ? v : null))));
	const longFrom = $derived(longSplit >= 0 ? longSplit : days.length);
	const ens = $derived(
		ys(mid.map((v, i) => (split >= 0 && i >= split && i <= longFrom ? v : null)))
	);
	const far = $derived(ys(mid.map((v, i) => (longSplit >= 0 && i >= longSplit ? v : null))));
	const between = (i: number) => (i > 0 ? (xs[i - 1] + xs[i]) / 2 : null);
	const splitX = $derived(between(split));
	const longX = $derived(between(longSplit));
	const fmt = (v: number | null) =>
		v === null ? '–' : `${v.toFixed(c.pressureDigits)} ${c.pressureUnit}`;
	const readout = $derived.by(() => {
		const i = index ?? 0;
		const d = days[i];
		if (!d) return 'no data';
		const when = `${weekday(d.date)} ${monthDay(d.date)}`;
		const spread =
			lo[i] !== null && hi[i] !== null
				? ` (${(lo[i] as number).toFixed(c.pressureDigits)}–${(hi[i] as number).toFixed(c.pressureDigits)})`
				: '';
		return `${when}: ${fmt(mid[i])}${spread}`;
	});
	const yFormat = (v: number) => v.toFixed(c.pressureDigits);
	/** A date under every week's start (and the first day). */
	const ticks = $derived(dates.map((d, i) => ({ d, i })).filter(({ i }) => i % 7 === 0));
	const levels = $derived([
		...bands.map((b, i) => ({ i, label: b.label, sub: elevation(b.elev_m, units) })),
		{ i: SEA, label: 'Sea level', sub: 'weather maps' }
	]);
</script>

<div class="po">
	<div class="seg" role="group" aria-label="Pressure at">
		{#each levels as l (l.i)}
			<button
				aria-pressed={level === l.i}
				class:on={level === l.i}
				title={l.sub}
				onclick={() => (picked = l.i)}>{l.label}</button
			>
		{/each}
	</div>
	<div bind:clientWidth={measured}>
		<Frame
			title={`Daily average, ${weeks} weeks`}
			{readout}
			width={W}
			{height}
			margin={M}
			{y}
			yTicks={y.ticks(4)}
			{yFormat}
			label={`Air pressure, daily, ${c.pressureUnit}`}
			crossX={index === null ? null : xs[index]}
			onpointer={(px) => (index = bandIndex(x, dates.length, px))}
			onleave={() => (index = null)}
		>
			{#snippet children({ ih: plotH })}
				{#if all.length}
					{#if splitX !== null}
						<line class="split" x1={splitX} x2={splitX} y1={-12} y2={plotH} />
						<text class="part" x={splitX - 4} y={-4} text-anchor="end">Forecast</text>
						<text class="part" x={splitX + 4} y={-4}>Ensemble</text>
					{/if}
					{#if longX !== null}
						<line class="split" x1={longX} x2={longX} y1={-12} y2={plotH} />
						<text class="part" x={longX + 4} y={-4}>Long range</text>
					{/if}
					<path class="spread" d={bandPath(xs, ys(lo), ys(hi))} />
					<path class="line" d={linePath(xs, fore)} />
					<path class="line ens" d={linePath(xs, ens)} />
					<path class="line ens far" d={linePath(xs, far)} />
				{:else}
					<text class="empty" x="8" y={plotH / 2}>No pressure in this forecast.</text>
				{/if}
			{/snippet}
			{#snippet below()}
				{#each ticks as t (t.d)}
					<text class="tick" x={xs[t.i]} y={ih + 15} text-anchor={t.i ? 'middle' : 'start'}
						>{monthDay(t.d)}</text
					>
				{/each}
			{/snippet}
		</Frame>
	</div>
	<p class="faint small note">
		{#if split >= 0}
			Past the forecast: the average of NOAA’s ensemble (GEFS) of 31 runs, which smooths highs and
			lows away{#if longSplit >= 0}, then from 5 weeks NOAA’s climate model (CFS), its four newest
				runs averaged{/if}. Read it as a lean toward high or low pressure; the shading is the spread
			between runs.
		{:else}
			The forecast’s days; the ensemble outlook past them isn’t in yet.
		{/if}
	</p>
</div>

<style>
	.po {
		display: grid;
		gap: 10px;
	}
	.seg {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.seg button {
		border: 0;
		border-radius: 999px;
		padding: 6px 12px;
		min-height: 32px;
		background: var(--surface-2);
		color: var(--text-2);
		font-size: var(--fs-xs);
		font-weight: 600;
		cursor: pointer;
	}
	.seg button.on {
		background: var(--sel);
		color: var(--text);
		box-shadow: var(--sel-shadow);
	}
	.line {
		fill: none;
		stroke: var(--pressure);
		stroke-width: 2.25;
		stroke-linejoin: round;
	}
	.line.ens {
		stroke-dasharray: 6 4;
	}
	.line.far {
		stroke-dasharray: 2 4;
		opacity: 0.75;
	}
	.spread {
		fill: var(--pressure);
		opacity: 0.14;
	}
	.split {
		stroke: var(--text-3);
		stroke-width: 1;
		stroke-dasharray: 2 3;
	}
	.part {
		fill: var(--text-3);
		font-size: 10.5px;
		font-weight: 600;
	}
	.tick {
		fill: var(--text-3);
		font-size: 10.5px;
	}
	.empty {
		fill: var(--text-3);
		font-size: 12px;
	}
	.note {
		margin: 0;
	}
</style>
