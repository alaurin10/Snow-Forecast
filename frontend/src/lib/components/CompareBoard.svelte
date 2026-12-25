<!-- Compare's board: every location against every metric, over the days in view, at the time
     being read, or over a stretch held and dragged out (the line on top says which). It
     steers the chart under it: a column charts its metric (the raised one is charted), a
     name picks its location out, and the first free place adds one. The best value where
     "better" is plain (most snow, lightest gusts, least cloud) is in bold.
     Every row, column and slot has a fixed size, so nothing moves whatever it shows: there
     are always four rows, a location still loading holds its own, and the link to the
     picked location's forecast and the ✕ have places of their own. -->
<script lang="ts">
	import {
		heightShort,
		MAX_LOCS,
		METRIC_NAMES,
		METRICS,
		type BoardCell,
		type BoardRow,
		type CompareMetric
	} from '../compare';
	import { shortNames } from '../charts/frame';
	import { converters, type UnitSystem } from '../units';
	import { viewport } from '../viewport.svelte';

	interface Props {
		rows: BoardRow[];
		/** Locations with no line (yet), each holding its row and saying why. */
		others?: { id: string; name: string; slot: number; note: string }[];
		metric: CompareMetric;
		units: UnitSystem;
		/** What the figures are for: "Wed Nov 4 – Mon Nov 9", or the time read. */
		when: string;
		/** "Less certain", when the time read is that far out. */
		certainty?: string | null;
		/** A time or a stretch is being read: ✕ goes back to the days. */
		reading?: boolean;
		onclear?: () => void;
		/** Narrow columns and one line per figure (phones). */
		compact?: boolean;
		hl?: string | null;
		selected?: string | null;
		onmetric: (m: CompareMetric) => void;
		/** Pointing at a row with a mouse, or leaving it (null). */
		onhover?: (id: string | null) => void;
		onselect?: (id: string) => void;
		onadd?: () => void;
		/** The picked location's forecast page, and what to do on the way there. */
		href?: (id: string) => string;
		onopen?: () => void;
	}
	let {
		rows,
		others = [],
		metric,
		units,
		when,
		certainty = null,
		reading = false,
		onclear,
		compact = false,
		hl = null,
		selected = null,
		onmetric,
		onhover,
		onselect,
		onadd,
		href,
		onopen
	}: Props = $props();

	const c = $derived(converters(units));
	const unitOf = $derived<Record<CompareMetric, string>>({
		snow: c.snowUnit,
		temp: c.tempUnit,
		wind: c.speedUnit,
		cloud: '%',
		fl: c.heightUnit,
		slr: ''
	});
	/** In colour order: the charted locations, and those waiting for their forecasts. */
	const places = $derived(
		[
			...rows.map((r) => ({ slot: r.slot, id: r.id, name: r.name, row: r, note: '' })),
			...others.map((o) => ({ ...o, row: null as BoardRow | null }))
		].sort((a, b) => a.slot - b.slot)
	);
	/** Phones and tablets: short names, and the height alone under them. */
	const brief = $derived(compact || !viewport.desktop);
	const names = $derived(brief ? shortNames(places.map((p) => p.name)) : places.map((p) => p.name));
	const spare = $derived(Math.max(0, MAX_LOCS - places.length));
	const picked = $derived(rows.find((r) => r.id === selected) ?? null);
	const pickedName = $derived(
		picked ? shortNames(rows.map((r) => r.name))[rows.indexOf(picked)] : ''
	);

	const text = (m: CompareMetric, cell: BoardCell) => {
		if (!compact) return cell.v;
		if (m === 'temp' && cell.v.includes('/')) return cell.v.replaceAll('°', '');
		return m === 'fl' && units === 'imperial' ? heightShort(cell.v) : cell.v;
	};
	/** A click on a figure charts its column (the heading's button is the keyboard's way). */
	function onfigure(e: MouseEvent) {
		const td = (e.target as Element).closest('td[data-m]') as HTMLElement | null;
		if (td) onmetric(td.dataset.m as CompareMetric);
	}
	const mark = (e: PointerEvent, id: string | null) => {
		if (e.pointerType === 'mouse') onhover?.(id);
	};
</script>

{#snippet drop()}<svg class="drop" viewBox="0 0 10 12" width="7" height="8" aria-hidden="true">
		<path d="M5 .8C6.6 3.4 8.6 5.4 8.6 7.6a3.6 3.6 0 0 1-7.2 0C1.4 5.4 3.4 3.4 5 .8z" />
	</svg><span class="sr-only">rain </span>{/snippet}

<div class="board" class:compact style:--rows={places.length}>
	<div class="rl" class:linked={!!picked}>
		<strong class="when" aria-live="off">
			<span class="wtxt">{when}</span>{#if certainty}<span class="zchip">{certainty}</span>{/if}
		</strong>
		{#if picked && href}
			<!-- eslint-disable svelte/no-navigation-without-resolve -- the page resolves it -->
			<a
				class="open s{picked.slot}"
				href={href(picked.id)}
				onclick={onopen}
				title="Open its forecast"
			>
				<span>{pickedName}</span><svg viewBox="0 0 12 12" width="11" height="11" aria-hidden="true">
					<path d="M4 1.5L8.5 6 4 10.5" />
				</svg>
			</a>
			<!-- eslint-enable svelte/no-navigation-without-resolve -->
		{/if}
		<button
			class="clr"
			class:off={!reading}
			onclick={onclear}
			aria-label="Back to the days in view"
		>
			<svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">
				<path d="M2.5 2.5l7 7M9.5 2.5l-7 7" />
			</svg>
		</button>
	</div>
	<table>
		<colgroup>
			<col class="cwho" />
			{#each METRICS as m (m)}<col class="c-{m}" />{/each}
		</colgroup>
		<thead>
			<tr>
				<th scope="col"><span class="sr-only">Location</span></th>
				{#each METRICS as m (m)}
					<th scope="col" class:cur={m === metric}>
						<button
							class="col"
							aria-pressed={m === metric}
							aria-label={METRIC_NAMES[m].long}
							onclick={() => onmetric(m)}
						>
							{METRIC_NAMES[m].short}<small>{unitOf[m]}&#8203;</small>
						</button>
					</th>
				{/each}
			</tr>
		</thead>
		<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
		<tbody onclick={onfigure}>
			{#each places as p, i (p.id)}
				{#if p.row}
					{@const r = p.row}
					<tr
						class="loc s{p.slot}"
						class:hl={hl === p.id}
						class:on={selected === p.id}
						onpointerenter={(e) => mark(e, p.id)}
						onpointerleave={(e) => mark(e, null)}
					>
						<th scope="row">
							<button class="who" aria-pressed={selected === p.id} onclick={() => onselect?.(p.id)}>
								<i class="ckey"></i>
								<span class="nm">{names[i]}</span>
								<small class="wh">
									{#if !(compact && (r.stale || r.ahead))}<span class="wt">
											{brief ? r.elev : r.where}
										</span>{/if}{#if r.ahead}<span class="chip" title={r.ahead.title}>
											{r.ahead.text}
										</span>{/if}{#if r.stale && !(compact && r.ahead)}<span
											class="chip old"
											title="Forecast updated {r.stale}"
										>
											{r.stale}
										</span>{/if}
								</small>
							</button>
						</th>
						{#each METRICS as m (m)}
							{@const cell = r.cells[m]}
							<td data-m={m} class:cur={m === metric} class:best={cell.best}>
								<span class="v" class:rain={cell.rain}>
									{#if cell.rain}{@render drop()}{/if}{text(m, cell)}
								</span>
								{#if m === 'snow'}
									<!-- On a phone there's room for one: the rain, else the total by then. -->
									{@const wet = r.rain !== null && !cell.rain}
									<small>
										{#if r.by !== null && !(compact && wet)}<span>
												{r.by}
												{compact ? 'tot' : 'total'}
											</span>{/if}{#if wet}<span class="rain">{@render drop()}{r.rain}</span>{/if}
									</small>
								{:else if !compact}<small>{cell.sub}</small>{/if}
							</td>
						{/each}
					</tr>
				{:else}
					<tr class="idle s{p.slot}">
						<th scope="row">
							<span class="who"><i class="ckey"></i><span class="nm">{names[i]}</span></span>
						</th>
						<td colspan="6" class="note">{p.note}</td>
					</tr>
				{/if}
			{/each}
			{#each { length: spare }, i (i)}
				<tr class="spare" aria-hidden={i > 0 || !onadd}>
					<td colspan="7">
						{#if i === 0 && onadd}<button class="add" onclick={onadd} aria-haspopup="dialog">
								<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
									<path d="M12 5v14M5 12h14" />
								</svg>Add location
							</button>{/if}
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
</div>

<style>
	.board {
		--hh: 38px;
		--rh: 46px;
		min-width: 0;
	}
	.board.compact {
		--hh: 32px;
		--rh: 39px;
	}

	/* The line on top: what the figures are for, the picked location's page, and ✕. */
	.rl {
		display: flex;
		align-items: center;
		gap: 6px;
		height: 32px;
		margin-bottom: 4px;
	}
	.compact .rl {
		height: 30px;
		margin-bottom: 0;
	}
	.when {
		flex: 1 1 0;
		min-width: 0;
		display: flex;
		align-items: center;
		font-size: var(--fs-md);
		font-weight: 600;
		font-variant-numeric: tabular-nums;
		white-space: nowrap;
	}
	.compact .when {
		font-size: var(--fs-xs);
	}
	.wtxt {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.when .zchip {
		flex: none;
	}
	.compact .rl.linked .zchip {
		display: none;
	}
	.open {
		flex: 0 1 auto;
		min-width: 0;
		max-width: 45%;
		display: inline-flex;
		align-items: center;
		gap: 4px;
		height: 30px;
		box-sizing: border-box;
		padding: 0 10px 0 12px;
		border-radius: 999px;
		background: color-mix(in srgb, var(--k) 14%, var(--surface-2));
		color: var(--text);
		font-size: var(--fs-sm);
		font-weight: 600;
		text-decoration: none;
		white-space: nowrap;
	}
	.open span {
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.open svg,
	.clr svg,
	.add svg {
		flex: none;
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.clr {
		flex: none;
		display: grid;
		place-items: center;
		width: 30px;
		height: 30px;
		padding: 0;
		border: 0;
		border-radius: 999px;
		background: var(--surface-2);
		color: var(--text-2);
		cursor: pointer;
	}
	.clr svg {
		stroke-width: 1.8;
	}
	.clr.off {
		visibility: hidden;
	}

	table {
		width: 100%;
		border-collapse: collapse;
		table-layout: fixed;
		font-variant-numeric: tabular-nums;
	}
	.cwho {
		width: auto;
	}
	col:not(.cwho) {
		width: 12.4%;
	}
	.compact .c-snow {
		width: 13.6%;
	}
	.compact .c-temp {
		width: 14.8%;
	}
	.compact .c-wind,
	.compact .c-cloud {
		width: 11.8%;
	}
	.compact .c-fl {
		width: 13%;
	}
	.compact .c-slr {
		width: 12.2%;
	}
	th,
	td {
		position: relative;
		box-sizing: border-box;
		padding: 0;
		text-align: right;
		font-weight: 400;
	}
	thead tr {
		height: var(--hh);
	}
	tbody tr {
		height: var(--rh);
	}
	tbody tr > * {
		border-top: 1px solid var(--grid);
	}

	/* The charted column: one raised card, heading to last location, as the forecast's chosen metric. */
	thead th.cur::before {
		content: '';
		position: absolute;
		inset: 0 1px auto;
		height: calc(var(--hh) + var(--rows) * var(--rh));
		border-radius: 12px;
		background: var(--sel);
		box-shadow: var(--sel-shadow);
	}
	.col {
		position: relative;
		z-index: 1;
		display: block;
		width: 100%;
		height: var(--hh);
		padding: 0 20px 0 0;
		border: 0;
		border-radius: 12px;
		background: none;
		font: inherit;
		font-size: var(--fs-xs);
		font-weight: 600;
		line-height: 1.2;
		text-align: right;
		color: var(--text-2);
		cursor: pointer;
	}
	.compact .col {
		padding-right: 5px;
		font-size: var(--fs-2xs);
	}
	.col:hover,
	.col[aria-pressed='true'] {
		color: var(--text);
	}
	.col small {
		display: block;
		min-height: 1.2em;
		font-size: var(--fs-3xs);
		font-weight: 400;
		color: var(--text-3);
	}

	td {
		z-index: 1;
		padding-right: 20px;
		line-height: 1.2;
		white-space: nowrap;
		cursor: pointer;
	}
	.compact td {
		padding-right: 5px;
	}
	.v {
		display: block;
		font-family: var(--font-num);
		font-size: var(--fs-lg);
		font-weight: 500;
		color: var(--text);
	}
	.compact .v {
		font-size: var(--fs-sm);
		letter-spacing: -0.02em;
	}
	td.best .v {
		font-weight: 800;
	}
	td small {
		display: block;
		min-height: 1.2em;
		font-size: var(--fs-2xs);
		color: var(--text-3);
	}
	.compact td small {
		font-size: var(--fs-3xs);
		letter-spacing: -0.02em;
	}
	.rain {
		color: var(--rain-ink);
	}
	td small span + .rain {
		margin-left: 5px;
	}
	.drop {
		margin-right: 2px;
		fill: currentColor;
	}

	/* A location: its colour, name and height. */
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
	tbody th {
		text-align: left;
	}
	.who {
		position: relative;
		z-index: 1;
		display: grid;
		align-content: center;
		width: 100%;
		height: calc(var(--rh) - 1px);
		box-sizing: border-box;
		padding: 0 6px 0 14px;
		border: 0;
		background: none;
		font: inherit;
		color: var(--text);
		text-align: left;
		cursor: pointer;
	}
	.compact .who {
		padding: 0 0 0 8px;
	}
	.ckey {
		position: absolute;
		left: 0;
		top: 8px;
		bottom: 8px;
		width: 5px;
		border-radius: 3px;
		background: var(--k);
	}
	.compact .ckey {
		top: 6px;
		bottom: 6px;
		width: 4px;
	}
	.nm {
		font-size: var(--fs-md);
		font-weight: 600;
		line-height: 1.2;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* A long name takes two lines rather than lose its end. */
	.compact .nm {
		display: -webkit-box;
		-webkit-box-orient: vertical;
		-webkit-line-clamp: 2;
		line-clamp: 2;
		white-space: normal;
		font-size: var(--fs-xs);
		line-height: 1.05;
		letter-spacing: -0.02em;
	}
	/* The narrowest phones: a size down before a name is cut. */
	@media (max-width: 380px) {
		.compact .nm {
			font-size: var(--fs-2xs);
		}
	}
	.wh {
		display: flex;
		align-items: center;
		gap: 6px;
		min-width: 0;
		font-size: var(--fs-2xs);
		line-height: 1.25;
		color: var(--text-3);
		white-space: nowrap;
	}
	.compact .wh {
		font-size: var(--fs-3xs);
	}
	.wt {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* A clock ahead of (or behind) the chart's, or an old forecast (its last run failed). */
	.chip {
		flex: none;
		padding: 0 6px;
		border-radius: 999px;
		background: color-mix(in srgb, var(--text) 10%, transparent);
		font-size: var(--fs-3xs);
		line-height: 13px;
		color: var(--text-2);
	}
	.compact .chip {
		padding: 0 5px;
		line-height: 12px;
	}
	.chip.old {
		background: color-mix(in srgb, var(--warn-ink, #b45309) 14%, transparent);
		color: var(--warn-ink, #b45309);
	}
	tr.loc {
		transition: background-color var(--ease);
	}
	tr.hl {
		background: color-mix(in srgb, var(--k) 10%, transparent);
	}
	tr.on {
		background: color-mix(in srgb, var(--k) 16%, transparent);
	}
	tr.idle .who,
	tr.idle td {
		cursor: default;
	}
	.note {
		font-size: var(--fs-xs);
		color: var(--text-3);
	}
	tr.spare td {
		cursor: default;
		padding: 0;
	}
	.add {
		display: flex;
		align-items: center;
		gap: 7px;
		width: 100%;
		height: calc(var(--rh) - 1px);
		padding: 0;
		border: 0;
		background: none;
		font: inherit;
		font-size: var(--fs-sm);
		font-weight: 600;
		color: var(--accent-ink);
		cursor: pointer;
	}
</style>
