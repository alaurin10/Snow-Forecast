<!--
  The snow station's snowpack this season beside its median (swemedian.py): snow water
  from 1 Oct to today over the 1991-2020 median for every day to 31 Jul, with today's
  value, the median's and the share of it. Fixed size.
-->
<script lang="ts">
	import type { SnowSeason } from '../types.gen';
	import { converters, type UnitSystem } from '../units';

	interface Props {
		season: SnowSeason;
		name: string;
		units: UnitSystem;
	}

	let { season, name, units }: Props = $props();
	const c = $derived(converters(units));
	const H = 150;
	const M = { top: 8, right: 34, bottom: 20, left: 4 };
	let w = $state(0);
	const iw = $derived(Math.max(0, w - M.left - M.right));
	const ih = H - M.top - M.bottom;
	const n = $derived(season.median_mm.length);
	const v = (mm: number | null | undefined) => (mm == null ? null : (c.water(mm) ?? 0));
	const swe = $derived(season.swe_mm.map(v));
	const med = $derived(season.median_mm.map(v));
	const top = $derived(
		Math.max(units === 'imperial' ? 2 : 50, ...[...swe, ...med].map((x) => x ?? 0)) * 1.08
	);
	const x = (i: number) => M.left + (i / Math.max(1, n - 1)) * iw;
	const y = (val: number) => M.top + ih - (val / top) * ih;
	const path = (vals: (number | null)[]) => {
		let d = '';
		let pen = false;
		vals.forEach((val, i) => {
			if (val === null) {
				pen = false;
				return;
			}
			d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(val).toFixed(1)}`;
			pen = true;
		});
		return d;
	};
	const medArea = $derived.by(() => {
		const pts = med.map((val, i) =>
			val === null ? null : `${x(i).toFixed(1)},${y(val).toFixed(1)}`
		);
		const got = pts.filter(Boolean);
		return got.length ? `M${x(0)},${y(0)}L${got.join('L')}L${x(n - 1)},${y(0)}Z` : '';
	});
	const lastI = $derived(swe.findLastIndex((val) => val !== null));
	const now = $derived(lastI >= 0 ? swe[lastI] : null);
	const medNow = $derived(lastI >= 0 ? med[lastI] : null);
	const pct = $derived(
		now !== null && medNow !== null && medNow > 0 ? Math.round((now / medNow) * 100) : null
	);
	const fmt = (val: number | null) =>
		val === null ? '–' : `${val.toFixed(units === 'imperial' ? 1 : 0)} ${c.waterUnit}`;
	// A tick at the first of each month.
	const months = $derived.by(() => {
		const start = new Date(`${season.start}T12:00:00Z`);
		const out: { i: number; label: string }[] = [];
		for (let i = 0; i < n; i++) {
			const d = new Date(start.getTime() + i * 86400_000);
			if (d.getUTCDate() === 1)
				out.push({ i, label: d.toLocaleString('en', { month: 'short', timeZone: 'UTC' }) });
		}
		return out;
	});
	const yTicks = $derived([0, top / 2, top].map((t) => Math.round(t / 1.08)));
</script>

<section class="card ss" aria-labelledby="ss-h">
	<div class="head">
		<h2 id="ss-h">Snowpack</h2>
		<span class="nm">{name}</span>
	</div>
	<div class="figs">
		<div class="fig">
			<small>Now</small><strong class="num">{fmt(now)}</strong>
		</div>
		<div class="fig">
			<small>Median</small><strong class="num med">{fmt(medNow)}</strong>
		</div>
		<div class="fig">
			<small>Of median</small><strong class="num" class:low={pct !== null && pct < 90}
				>{pct === null ? '–' : `${pct}%`}</strong
			>
		</div>
	</div>
	<div class="plot" bind:clientWidth={w}>
		{#if w}
			<svg width={w} height={H} role="img" aria-label="Snow water this season against the median">
				{#each yTicks as t (t)}
					<line class="grid" x1={M.left} x2={M.left + iw} y1={y(t)} y2={y(t)} />
					<text class="tick" x={M.left + iw + 4} y={y(t) + 3.5}>{t}</text>
				{/each}
				{#each months as m (m.i)}
					<text class="tick" x={x(m.i)} y={H - 5}>{m.label}</text>
				{/each}
				<path class="medarea" d={medArea} />
				<path class="medline" d={path(med)} />
				<path class="sweline" d={path(swe)} />
				{#if now !== null}<circle class="dot" cx={x(lastI)} cy={y(now)} r="4" />{/if}
			</svg>
		{/if}
	</div>
	<div class="key" aria-hidden="true">
		<span><i class="sw this"></i>This season</span>
		<span><i class="sw med"></i>Median</span>
		<span class="unit">Snow water, {c.waterUnit}</span>
	</div>
</section>

<style>
	.ss {
		display: grid;
		gap: 10px;
	}
	.head {
		display: flex;
		align-items: baseline;
		gap: 10px;
		height: 1.6em;
		min-width: 0;
	}
	.head h2 {
		margin: 0;
	}
	.nm {
		font-size: var(--fs-xs);
		color: var(--text-2);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.figs {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 8px;
	}
	.fig {
		display: grid;
		gap: 2px;
	}
	.fig small {
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.fig strong {
		font-size: 1.35rem;
		line-height: 1.6rem;
		font-weight: 650;
	}
	.fig strong.med {
		color: var(--text-2);
	}
	.fig strong.low {
		color: var(--temp);
	}
	.plot {
		height: 150px;
	}
	svg {
		display: block;
	}
	.grid {
		stroke: var(--line, rgb(127 127 127 / 0.18));
	}
	.tick {
		fill: var(--text-3);
		font-size: 10.5px;
	}
	.medarea {
		fill: rgb(127 127 127 / 0.12);
	}
	.medline {
		fill: none;
		stroke: var(--text-3);
		stroke-width: 1.5;
		stroke-dasharray: 5 4;
	}
	.sweline {
		fill: none;
		stroke: var(--snow);
		stroke-width: 2.5;
		stroke-linejoin: round;
	}
	.dot {
		fill: var(--snow);
		stroke: var(--surface, #0b1020);
		stroke-width: 2;
	}
	.key {
		display: flex;
		gap: 14px;
		height: 16px;
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.key span {
		display: inline-flex;
		align-items: center;
		gap: 5px;
	}
	.unit {
		color: var(--text-3);
		margin-left: auto;
	}
	.sw {
		display: inline-block;
		width: 14px;
		height: 0;
	}
	.sw.this {
		border-top: 2.5px solid var(--snow);
	}
	.sw.med {
		border-top: 2px dashed var(--text-3);
	}
</style>
