<!-- Compare: every location against every metric over the days the chart shows, so the
     whole comparison reads at once without switching the chart six times. One row per
     line (its colour, name, band and elevation), worked out from the very steps the
     chart draws, so a row's snow and its line's end always agree. The chart's metric is
     the shaded column; a column's heading switches the chart to it. The best value where
     "better" is plain (most snow, least rain, lightest gusts, least cloud) is in bold.
     Pointing at a row, or tapping its name, picks out its line as the cards do. -->
<script lang="ts">
	import { hscroll } from '../hscroll';
	import {
		chartLines,
		summarizeSteps,
		summaryText,
		type CompareMetric,
		type Comparison,
		type Summary,
		type Timeline,
		type Win
	} from '../compare';
	import { converters, elevation, type UnitSystem } from '../units';
	import { ago } from '../time';

	interface Props {
		timeline: Timeline;
		cmp: Comparison;
		win: Win;
		units: UnitSystem;
		hl?: string | null;
		selected?: string | null;
		onhover?: (id: string | null) => void;
		onselect?: (id: string) => void;
		onmetric?: (m: CompareMetric) => void;
	}
	let {
		timeline,
		cmp,
		win,
		units,
		hl = null,
		selected = null,
		onhover,
		onselect,
		onmetric
	}: Props = $props();

	/** A forecast older than this is marked (runs are every 3 hours). */
	const STALE_H = 9;
	const c = $derived(converters(units));

	type Col = {
		key: string;
		label: string;
		unit: string;
		metric: CompareMetric | null;
		text: (s: Summary) => string;
		/** The value "better" is judged by, and which way, where it's plain. */
		best?: { of: (s: Summary) => number | null; high: boolean };
	};
	const cols = $derived<Col[]>([
		{
			key: 'snow',
			label: 'Snow',
			unit: c.snowUnit,
			metric: 'snow',
			text: (s) => (c.snow(s.snow) ?? 0).toFixed(c.snowDigits),
			best: { of: (s) => s.snow, high: true }
		},
		{
			key: 'rain',
			label: 'Rain',
			unit: c.waterUnit,
			metric: null,
			text: (s) => (c.water(s.rain) ?? 0).toFixed(c.waterDigits),
			best: { of: (s) => s.rain, high: false }
		},
		{
			key: 'temp',
			label: 'High / low',
			unit: c.tempUnit,
			metric: 'temp',
			text: (s) => summaryText(s, 'temp', units).replace('/', ' / ')
		},
		{
			key: 'wind',
			label: 'Gust',
			unit: c.speedUnit,
			metric: 'wind',
			text: (s) => summaryText(s, 'wind', units, true),
			best: { of: (s) => s.gust, high: false }
		},
		{
			key: 'cloud',
			label: 'Cloud',
			unit: '%',
			metric: 'cloud',
			text: (s) => summaryText(s, 'cloud', units).replace('%', ''),
			best: { of: (s) => s.cloud, high: false }
		},
		{
			key: 'fl',
			label: 'Snow level',
			unit: `lowest, ${c.heightUnit}`,
			metric: 'fl',
			text: (s) => summaryText(s, 'fl', units, true)
		},
		{
			key: 'slr',
			label: 'Ratio',
			unit: 'snowing',
			metric: 'slr',
			text: (s) => summaryText(s, 'slr', units)
		}
	]);

	const rows = $derived(
		chartLines(timeline, cmp).map(({ slot, track }) => {
			const s = summarizeSteps(track.steps.slice(win.off, win.off + win.n));
			const age = (Date.now() - Date.parse(track.generatedAt)) / 3600e3;
			return {
				slot,
				id: track.id,
				name: track.name,
				where: `${track.band.label} · ${elevation(track.band.elev_m, units)}`,
				stale: age > STALE_H ? ago(track.generatedAt) : null,
				s
			};
		})
	);
	/** Per column, the ids holding its best value: none when every row has the same, or
	 *  there's one row. A rounding step's worth counts as the same. */
	const best = $derived.by(() => {
		const out: Record<string, Set<string>> = {};
		for (const col of cols) {
			const b = col.best;
			if (!b || rows.length < 2) continue;
			const vals = rows
				.map((r) => ({ id: r.id, v: b.of(r.s), t: col.text(r.s) }))
				.filter((x): x is { id: string; v: number; t: string } => x.v !== null);
			if (vals.length < 2 || new Set(vals.map((x) => x.t)).size < 2) continue;
			const top = b.high ? Math.max(...vals.map((x) => x.v)) : Math.min(...vals.map((x) => x.v));
			const bestText = vals.find((x) => x.v === top)!.t;
			out[col.key] = new Set(vals.filter((x) => x.t === bestText).map((x) => x.id));
		}
		return out;
	});
	const mark = (e: PointerEvent, id: string | null) => {
		if (e.pointerType === 'mouse') onhover?.(id);
	};
</script>

<div class="table-wrap" use:hscroll>
	<table class="data cs">
		<colgroup>
			<col class="cwho" />
			{#each cols as col (col.key)}<col class="cnum" />{/each}
		</colgroup>
		<thead>
			<tr>
				<th scope="col">Location</th>
				{#each cols as col (col.key)}
					<th scope="col" class:cur={col.metric === cmp.metric}>
						{#if col.metric && onmetric}
							<button
								class="colbtn"
								aria-pressed={col.metric === cmp.metric}
								onclick={() => col.metric && onmetric?.(col.metric)}>{col.label}</button
							>
						{:else}
							<span class="collbl">{col.label}</span>
						{/if}
						<small>{col.unit}</small>
					</th>
				{/each}
			</tr>
		</thead>
		<tbody>
			{#each rows as r (r.id)}
				<tr
					class="s{r.slot}"
					class:hl={hl === r.id}
					onpointerenter={(e) => mark(e, r.id)}
					onpointerleave={(e) => mark(e, null)}
				>
					<th scope="row">
						<button class="who" aria-pressed={selected === r.id} onclick={() => onselect?.(r.id)}>
							<span class="nm"><i class="ckey"></i><span class="nmtxt">{r.name}</span></span>
							<small
								><span class="wt">{r.where}</span>{#if r.stale}<span
										class="old"
										title="Forecast updated {r.stale}">{r.stale}</span
									>{/if}</small
							>
						</button>
					</th>
					{#each cols as col (col.key)}
						<td class:cur={col.metric === cmp.metric} class:best={best[col.key]?.has(r.id)}
							>{col.text(r.s)}</td
						>
					{/each}
				</tr>
			{/each}
		</tbody>
	</table>
</div>

<style>
	/* Fixed column widths, so values changing as the window moves never shift a column. */
	.cs {
		table-layout: fixed;
		min-width: 660px;
	}
	.cwho {
		width: auto;
	}
	.cnum {
		width: 84px;
	}
	.cs thead th {
		vertical-align: bottom;
		line-height: 1.15;
	}
	.cs th small {
		display: block;
		font-size: var(--fs-3xs);
		font-weight: 400;
		color: var(--text-3);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.colbtn,
	.collbl {
		display: inline-block;
		padding: 0;
		border: 0;
		background: none;
		font: inherit;
		font-weight: 600;
		color: var(--text-2);
		white-space: nowrap;
	}
	.colbtn {
		cursor: pointer;
		text-underline-offset: 3px;
	}
	.colbtn:hover,
	.colbtn[aria-pressed='true'] {
		color: var(--text);
	}
	.colbtn:hover:not([aria-pressed='true']) {
		text-decoration: underline;
	}
	/* The chart's metric: a soft column. */
	.cs .cur {
		background: color-mix(in srgb, var(--accent) 7%, transparent);
	}
	.cs td.best {
		font-weight: 700;
		color: var(--text);
	}
	.cs td {
		color: var(--text-2);
		height: 44px;
	}
	.cs tbody th {
		padding-top: 4px;
		padding-bottom: 4px;
		font-weight: 400;
	}
	/* Line colours, one per slot. */
	.s0 {
		--k: var(--cmp1);
	}
	.s1 {
		--k: var(--cmp2);
	}
	.s2 {
		--k: var(--cmp3);
	}
	.s3 {
		--k: var(--cmp4);
	}
	tr.hl > * {
		background: color-mix(in srgb, var(--k) 10%, transparent);
	}
	.who {
		display: grid;
		gap: 1px;
		width: 100%;
		min-width: 0;
		padding: 2px 6px 2px 0;
		border: 0;
		border-radius: 8px;
		background: none;
		font: inherit;
		text-align: left;
		cursor: pointer;
	}
	.nm {
		display: flex;
		align-items: center;
		gap: 7px;
		min-width: 0;
		font-weight: 600;
		color: var(--text);
	}
	.who[aria-pressed='true'] .nmtxt {
		text-decoration: underline;
		text-decoration-color: var(--k);
		text-decoration-thickness: 2px;
		text-underline-offset: 3px;
	}
	.nmtxt {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.ckey {
		flex: 0 0 auto;
		width: 18px;
		height: 5px;
		border-radius: 3px;
		background: var(--k);
	}
	.cs .who small {
		display: flex;
		gap: 6px;
		padding-left: 25px;
		min-width: 0;
		font-size: var(--fs-2xs);
		color: var(--text-3);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.wt {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* An old forecast (its last run failed). */
	.old {
		flex: none;
		padding: 0 6px;
		border-radius: 999px;
		background: color-mix(in srgb, var(--warn-ink, #b45309) 14%, transparent);
		color: var(--warn-ink, #b45309);
		font-size: var(--fs-3xs);
		line-height: 15px;
	}
	@media (max-width: 640px) {
		.cs {
			min-width: 600px;
		}
		.cnum {
			width: 66px;
		}
		.cs colgroup .cwho {
			width: 150px;
		}
		/* A long name takes two lines rather than lose its end. */
		.nm {
			align-items: flex-start;
		}
		.nm .ckey {
			margin-top: 0.5em;
		}
		.nmtxt {
			display: -webkit-box;
			-webkit-box-orient: vertical;
			-webkit-line-clamp: 2;
			line-clamp: 2;
			white-space: normal;
			line-height: 1.2;
		}
	}
</style>
