<!--
  What nearby stations measured on the chart's days, as themselves
  (docs/OBSERVED-REDESIGN-PLAN.md, section 3). One card per station: its name and its snow
  on the ground now; a chart of what it measured, hour by hour where it sends hours (its
  snow depth, its temperature) or day by day (its water), on a labelled scale of its own,
  each day over its column; then a table of each day: new snow (or the high and low, or
  the water), the location's estimate at its height for a station on or near the
  mountain, and how deep it was at the day's end. One switch for every card (Snow · Temp
  · Water). A day the station hasn't published is a dash. A card keeps its size whatever
  the switch shows.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { glide } from '../glide';
	import { safeHref } from '../links';
	import { dateOf, hourOf, weekday } from '../time';
	import { converters, distance, elevation, type UnitSystem } from '../units';
	import { median, niceScale, type Card, type CardDay } from './stations';

	type View = 'snow' | 'temp' | 'water';

	interface Props {
		cards: Card[];
		now: string;
		units: UnitSystem;
		/** Under the cards, when the snow station's own 30 days are open. */
		detail?: Snippet;
	}

	let { cards, now, units, detail }: Props = $props();
	let view = $state<View>('snow');
	let open = $state(false);
	const c = $derived(converters(units));
	const dates = $derived(cards[0]?.days.map((d) => d.date) ?? []);
	const today = $derived(dateOf(now));
	const imperial = $derived(units === 'imperial');

	// --- Values in the units shown ---
	const snowU = (cm: number | null) => (cm === null ? null : (c.snow(cm) ?? 0));
	const depthU = snowU;
	const waterU = (mm: number | null) => (mm === null ? null : (c.water(mm) ?? 0));
	const tempU = (t: number | null) => (t === null ? null : (c.temp(t) ?? 0));
	const snowTxt = (cm: number | null) => {
		const v = snowU(cm);
		return v === null ? '–' : v < (imperial ? 0.05 : 0.5) ? '0' : v.toFixed(c.snowDigits);
	};
	const waterTxt = (mm: number | null) => {
		const v = waterU(mm);
		return v === null ? '–' : v < (imperial ? 0.005 : 0.05) ? '0' : v.toFixed(c.waterDigits);
	};
	const tempTxt = (t: number | null) => {
		const v = tempU(t);
		return v === null ? '–' : String(Math.round(v));
	};
	const depthTxt = (cm: number | null) => {
		const v = depthU(cm);
		return v === null ? '–' : v.toFixed(0);
	};
	/** A day's value in the view (temp: its high). */
	const cell = (d: CardDay | undefined): string =>
		!d
			? '–'
			: view === 'temp'
				? tempTxt(d.hi)
				: view === 'snow'
					? snowTxt(d.snow)
					: waterTxt(d.water);
	/** The days together: a sum, or the warmest high. */
	const all = (rows: CardDay[] | null): string => {
		if (!rows) return '–';
		const v = rows
			.map((d) => (view === 'temp' ? d.hi : view === 'snow' ? d.snow : d.water))
			.filter((x): x is number => x !== null);
		if (!v.length) return '–';
		if (view === 'temp') return tempTxt(Math.max(...v));
		const sum = v.reduce((a, b) => a + b, 0);
		return view === 'snow' ? snowTxt(sum) : waterTxt(sum);
	};
	/** The second row: each day's low (temp), else how deep it was at the day's end. */
	const cell2 = (d: CardDay): string => (view === 'temp' ? tempTxt(d.lo) : depthTxt(d.depth));
	const all2 = (rows: CardDay[]): string => {
		if (view !== 'temp') return '';
		const v = rows.map((d) => d.lo).filter((x): x is number => x !== null);
		return v.length ? tempTxt(Math.min(...v)) : '–';
	};
	const rowLabel = $derived(view === 'snow' ? 'New snow' : view === 'temp' ? 'High' : 'Water');
	const unit = $derived(view === 'snow' ? c.snowUnit : view === 'water' ? c.waterUnit : c.tempUnit);

	// --- The chart: day i spans 100 units across, over its column of the table ---
	const PH = 96; // px
	const PT = 8; // room over the top line
	const PB = 4;
	const slotX = (k: number) => ((k + 0.5) / 24) * 100;
	const dayX = (i: number) => i * 100 + 50;
	/** Where a day's last reading sits: its end, or (today) now. */
	const endX = (i: number) =>
		dates[i] === today ? i * 100 + (hourOf(now) / 24) * 100 : (i + 1) * 100;
	/** A depth sensor's hours, each the middle of the five around it: an inch of jitter
	 * either way doesn't draw as snow falling and melting. */
	const steady = (xs: (number | null)[]) =>
		xs.map((v, j) => (v === null ? null : median(xs.slice(Math.max(0, j - 2), j + 3))));
	type Pt = { x: number; v: number | null };

	/** What the chart draws for a card in the view: a line (hours or days) or day bars. */
	function series(k: Card): { kind: 'line' | 'bars' | 'range'; pts: Pt[]; lo?: Pt[] } {
		if (view === 'water')
			return { kind: 'bars', pts: k.days.map((d, i) => ({ x: dayX(i), v: waterU(d.water) })) };
		const hrs = k.hourly ? (view === 'snow' ? k.hourly.depth : k.hourly.temp) : null;
		if (hrs && hrs.some((v) => v !== null))
			return {
				kind: 'line',
				pts: (view === 'snow' ? steady(hrs) : hrs).map((v, j) => ({
					x: slotX(j),
					v: view === 'snow' ? depthU(v) : tempU(v)
				}))
			};
		if (view === 'snow')
			return { kind: 'line', pts: k.days.map((d, i) => ({ x: endX(i), v: depthU(d.depth) })) };
		return {
			kind: 'range',
			pts: k.days.map((d, i) => ({ x: dayX(i), v: tempU(d.hi) })),
			lo: k.days.map((d, i) => ({ x: dayX(i), v: tempU(d.lo) }))
		};
	}
	const freezing = $derived(imperial ? 32 : 0);
	function scaleOf(k: Card, sr: ReturnType<typeof series>) {
		const vals = [...sr.pts, ...(sr.lo ?? [])]
			.map((p) => p.v)
			.filter((v): v is number => v !== null);
		if (view === 'water') return niceScale(0, Math.max(imperial ? 0.2 : 5, ...vals));
		if (view === 'temp') {
			const lo = Math.min(freezing, ...vals);
			const hi = Math.max(freezing, ...vals);
			return niceScale(lo, Math.max(hi, lo + (imperial ? 10 : 5)));
		}
		if (!vals.length) return niceScale(0, imperial ? 4 : 10);
		// Snow depth: at least 4 in (10 cm) of scale, so a sensor's inch of noise stays small.
		const span = imperial ? 4 : 10;
		const lo = Math.min(...vals);
		const hi = Math.max(...vals, lo + span);
		return niceScale(Math.max(0, lo - (hi - lo) * 0.15), hi);
	}
	const yOf = (v: number, sc: { lo: number; hi: number }) =>
		PT + ((sc.hi - v) / (sc.hi - sc.lo || 1)) * (PH - PT - PB);
	/** A line through the points, broken where there's no value. */
	function linePath(pts: Pt[], sc: { lo: number; hi: number }): string {
		let d = '';
		let pen = false;
		for (const p of pts) {
			if (p.v === null) {
				pen = false;
				continue;
			}
			d += `${pen ? 'L' : 'M'}${p.x.toFixed(1)} ${yOf(p.v, sc).toFixed(1)}`;
			pen = true;
		}
		return d;
	}
	/** The same line closed down to the bottom, piece by piece. */
	function areaPath(pts: Pt[], sc: { lo: number; hi: number }): string {
		const out: string[] = [];
		let run: Pt[] = [];
		const flush = () => {
			if (run.length > 1) {
				const top = run.map((p) => `${p.x.toFixed(1)} ${yOf(p.v!, sc).toFixed(1)}`).join('L');
				out.push(
					`M${run[0].x.toFixed(1)} ${PH - PB}L${top}L${run[run.length - 1].x.toFixed(1)} ${PH - PB}Z`
				);
			}
			run = [];
		};
		for (const p of pts) {
			if (p.v === null) flush();
			else run.push(p);
		}
		flush();
		return out.join('');
	}
	const lastPt = (pts: Pt[]) => [...pts].reverse().find((p) => p.v !== null);
	const tickTxt = (v: number) =>
		view === 'temp' ? `${Math.round(v)}°` : view === 'water' ? v.toFixed(c.waterDigits) : String(v);
</script>

{#if cards.length}
	<section class="card st" aria-labelledby="st-h">
		<div class="head">
			<h2 id="st-h">Snow stations</h2>
			<div class="seg" role="group" aria-label="Station view" use:glide>
				<button aria-pressed={view === 'snow'} onclick={() => (view = 'snow')}>Snow</button>
				<button aria-pressed={view === 'temp'} onclick={() => (view = 'temp')}>Temp</button>
				<button aria-pressed={view === 'water'} onclick={() => (view = 'water')}>Water</button>
			</div>
		</div>
		<div class="cards">
			{#each cards as k (k.id)}
				{@const sr = series(k)}
				{@const sc = scaleOf(k, sr)}
				{@const W = dates.length * 100}
				<article class="sc" aria-label={k.name}>
					<div class="top">
						<div class="who">
							<strong class="nm">
								{#if safeHref(k.url)}
									<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
									<a href={safeHref(k.url)} target="_blank" rel="noopener noreferrer">{k.name}</a>
								{:else}{k.name}{/if}
							</strong>
							<span class="where num"
								>{k.kind} · {elevation(k.elev_m, units)}{k.distance_km !== null
									? ` · ${distance(k.distance_km, units)}`
									: ''}</span
							>
						</div>
						<div class="now">
							<span>Depth</span>
							<strong class="num"
								>{depthTxt(k.depthNow)}{#if k.depthNow !== null}<small>
										{c.snowUnit}</small
									>{/if}</strong
							>
						</div>
					</div>
					<div class="plotrow" aria-hidden="true">
						<div class="ticks">
							{#each sc.ticks as t (t)}
								<span class="num" style:top="{yOf(t, sc)}px">{tickTxt(t)}</span>
							{/each}
						</div>
						<div class="plot">
							<svg viewBox="0 0 {W} {PH}" preserveAspectRatio="none">
								{#each sc.ticks as t (t)}
									<line class="grid" x1="0" x2={W} y1={yOf(t, sc)} y2={yOf(t, sc)} />
								{/each}
								{#each dates.slice(1) as d, i (d)}
									<line class="sep" x1={(i + 1) * 100} x2={(i + 1) * 100} y1={PT} y2={PH - PB} />
								{/each}
								{#if dates.indexOf(today) >= 0}
									<rect
										class="todaybg"
										x={dates.indexOf(today) * 100}
										width="100"
										y={PT}
										height={PH - PT - PB}
									/>
								{/if}
								{#if view === 'temp'}
									<line class="frz" x1="0" x2={W} y1={yOf(freezing, sc)} y2={yOf(freezing, sc)} />
								{/if}
								{#if sr.kind === 'bars'}
									{#each sr.pts as p, i (i)}
										{#if p.v !== null && p.v > 0}
											<rect
												class="bar water"
												x={p.x - 18}
												width="36"
												y={yOf(p.v, sc)}
												height={Math.max(1.5, PH - PB - yOf(p.v, sc))}
												rx="3"
											/>
										{/if}
									{/each}
								{:else if sr.kind === 'range'}
									{#each sr.pts as p, i (i)}
										{@const lo = sr.lo?.[i]?.v ?? null}
										{#if p.v !== null && lo !== null}
											<rect
												class="bar temp"
												x={p.x - 12}
												width="24"
												y={yOf(p.v, sc)}
												height={Math.max(2, yOf(lo, sc) - yOf(p.v, sc))}
												rx="3"
											/>
										{/if}
									{/each}
								{:else}
									{#if view === 'snow'}<path class="area" d={areaPath(sr.pts, sc)} />{/if}
									<path class="ln {view}" d={linePath(sr.pts, sc)} />
								{/if}
							</svg>
							{#if sr.kind === 'line' && lastPt(sr.pts)}
								{@const p = lastPt(sr.pts)!}
								<i class="dot {view}" style:left="{(p.x / W) * 100}%" style:top="{yOf(p.v!, sc)}px"
								></i>
							{/if}
						</div>
					</div>
					<div class="tbl" role="table" aria-label="{k.name} by day">
						<div class="tr th" role="row">
							<span class="rl num" role="columnheader">{unit}</span>
							{#each dates as d (d)}
								<span role="columnheader" class:today={d === today}
									>{d === today ? 'Today' : weekday(d)}</span
								>
							{/each}
							<span role="columnheader" class="all">{dates.length} days</span>
						</div>
						<div class="tr meas" role="row">
							<span class="rl" role="rowheader">{rowLabel}</span>
							{#each k.days as d (d.date)}<span class="num" role="cell">{cell(d)}</span>{/each}
							<span class="num all" role="cell">{all(k.days)}</span>
						</div>
						{#if k.est}
							<div class="tr est" role="row">
								<span class="rl" role="rowheader">Estimate</span>
								{#each dates as d, i (d)}<span class="num" role="cell">{cell(k.est[i])}</span
									>{/each}
								<span class="num all" role="cell">{all(k.est)}</span>
							</div>
						{/if}
						<div class="tr dep" role="row">
							<span class="rl" role="rowheader">{view === 'temp' ? 'Low' : 'Depth'}</span>
							{#each k.days as d (d.date)}<span class="num" role="cell">{cell2(d)}</span>{/each}
							<span class="num all" role="cell">{all2(k.days)}</span>
						</div>
					</div>
					{#if k.snotel && detail}
						<button class="more" aria-expanded={open} onclick={() => (open = !open)}
							>{open ? 'Hide 30 days' : '30 days'}</button
						>
					{/if}
				</article>
			{/each}
		</div>
		{#if open && detail}{@render detail()}{/if}
	</section>
{/if}

<style>
	.st {
		display: grid;
		gap: 12px;
	}
	.head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		height: 34px;
	}
	.head h2 {
		margin: 0;
	}
	.cards {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
		gap: 10px;
	}
	.sc {
		display: grid;
		align-content: start;
		gap: 8px;
		padding: 12px 14px;
		border: 1px solid var(--line, rgb(127 127 127 / 0.18));
		border-radius: 12px;
		min-width: 0;
	}
	.top {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 10px;
		height: 42px;
		min-width: 0;
	}
	.who {
		display: grid;
		gap: 2px;
		min-width: 0;
	}
	.nm {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		font-size: var(--fs-sm);
	}
	.nm a {
		color: inherit;
		text-decoration: none;
	}
	.nm a:hover {
		text-decoration: underline;
	}
	.where {
		font-size: var(--fs-xs);
		color: var(--text-2);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.now {
		display: grid;
		justify-items: end;
		flex: none;
		line-height: 1.1;
	}
	.now span {
		font-size: var(--fs-2xs, 0.7rem);
		color: var(--text-3);
	}
	.now strong {
		font-size: var(--fs-lg, 1.25rem);
	}
	.now small {
		font-size: var(--fs-xs);
		font-weight: 500;
		color: var(--text-2);
	}
	.more {
		justify-self: start;
		height: 28px;
		padding: 0 12px;
		border: 1px solid var(--line, rgb(127 127 127 / 0.3));
		border-radius: 999px;
		font: inherit;
		font-size: var(--fs-xs);
		color: var(--text-2);
		background: transparent;
		cursor: pointer;
	}
	.more[aria-expanded='true'] {
		color: var(--accent);
		border-color: var(--accent);
	}
	.tr,
	.plotrow {
		display: grid;
		grid-template-columns: 74px repeat(5, minmax(0, 1fr)) minmax(0, 1.3fr);
	}
	.plotrow {
		position: relative;
		height: 96px;
	}
	.plot {
		position: relative;
		grid-column: 2 / span 5;
		grid-row: 1;
	}
	.plot svg {
		display: block;
		width: 100%;
		height: 96px;
		overflow: visible;
	}
	.ticks {
		position: relative;
		grid-column: 1;
		grid-row: 1;
	}
	.ticks span {
		position: absolute;
		right: 8px;
		transform: translateY(-50%);
		font-size: var(--fs-2xs, 0.7rem);
		color: var(--text-3);
		line-height: 1;
	}
	.plot .dot {
		position: absolute;
		width: 8px;
		height: 8px;
		margin: -4px 0 0 -4px;
		border-radius: 50%;
		border: 2px solid var(--surface, #fff);
		pointer-events: none;
	}
	line.grid {
		stroke: var(--grid, rgb(127 127 127 / 0.18));
		vector-effect: non-scaling-stroke;
	}
	line.sep {
		stroke: var(--grid, rgb(127 127 127 / 0.18));
		stroke-dasharray: 2 3;
		vector-effect: non-scaling-stroke;
	}
	.todaybg {
		fill: color-mix(in srgb, var(--accent) 6%, transparent);
	}
	line.frz {
		stroke: var(--text-3);
		stroke-dasharray: 5 4;
		vector-effect: non-scaling-stroke;
	}
	path.area {
		fill: color-mix(in srgb, var(--snow) 22%, transparent);
	}
	path.ln {
		fill: none;
		stroke-width: 2.25;
		vector-effect: non-scaling-stroke;
		stroke-linejoin: round;
		stroke-linecap: round;
	}
	path.ln.snow {
		stroke: var(--snow);
	}
	path.ln.temp {
		stroke: var(--temp);
	}
	.dot.snow {
		background: var(--snow);
	}
	.dot.temp {
		background: var(--temp);
	}
	.bar.water {
		fill: var(--rain);
	}
	.bar.temp {
		fill: var(--temp);
		opacity: 0.8;
	}
	.tbl {
		display: grid;
	}
	.tr {
		align-items: center;
		height: 26px;
		font-size: var(--fs-sm);
		text-align: center;
	}
	.tr > span {
		white-space: nowrap;
		overflow: hidden;
	}
	.tr .rl {
		text-align: left;
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.th {
		height: 20px;
		font-size: var(--fs-xs);
		color: var(--text-3);
	}
	.th .rl {
		color: var(--text-3);
	}
	.th .today {
		color: var(--accent);
		font-weight: 600;
	}
	.meas {
		font-weight: 600;
		border-top: 1px solid var(--line, rgb(127 127 127 / 0.18));
	}
	.est,
	.dep {
		color: var(--text-2);
	}
	.dep {
		border-top: 1px dashed var(--line, rgb(127 127 127 / 0.18));
	}
	.all {
		font-weight: 600;
	}
	.th .all {
		font-weight: 400;
	}
	@media (max-width: 640px) {
		.cards {
			grid-template-columns: 1fr;
		}
		.tr,
		.plotrow {
			grid-template-columns: 62px repeat(5, minmax(0, 1fr)) minmax(0, 1.3fr);
		}
		.tr {
			font-size: var(--fs-xs);
		}
	}
</style>
