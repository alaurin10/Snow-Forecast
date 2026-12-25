<script lang="ts">
	import ErrorNote from '../../lib/components/ErrorNote.svelte';
	import { hscroll } from '../../lib/hscroll';
	import { resolve } from '$app/paths';
	import { forecasts } from '../../lib/forecasts.svelte';
	import { prefs } from '../../lib/prefs.svelte';
	import { converters, snow, snowNum } from '../../lib/units';
	import { bucket, EDGES_CM } from '../../lib/calendar';
	import { dayPairs } from '../../lib/daybars';
	import { stormCycles } from '../../lib/stormcycles';
	import { datesFrom, monthDay, weekday } from '../../lib/time';
	import { viewport } from '../../lib/viewport.svelte';
	import type { StormCycle } from '../../lib/stormcycles';
	import ElevationButton from '../../lib/components/ElevationButton.svelte';
	import LocationDaySheet from '../../lib/components/LocationDaySheet.svelte';
	import StormSheet from '../../lib/components/StormSheet.svelte';
	import { MANY, favourites, filterRows, groupRows } from '../../lib/locgroups.svelte';

	// Until the rows are in, last time's locations hold their places with blank days.
	const rows = $derived(forecasts.listed);
	const pending = $derived(!forecasts.rows);

	// The tiles fill in once, in a wave from the top left, as the grid first arrives.
	let filled = $state(false);
	$effect(() => {
		if (pending || filled) return;
		const t = setTimeout(() => (filled = true), 1400);
		return () => clearTimeout(t);
	});

	const c = $derived(converters(prefs.units));
	// In the order set on the Manage page.
	const shown = $derived(pending ? rows : rows.filter((r) => r.run_id != null));
	const DAYS = 16; // today and the next 15 (milestone 4B)
	// A day counts as rainy with at least 1 mm (0.04 in) of rain and almost no snow.
	const WET_MM = 1;

	const grid = $derived(
		shown.map((r) => {
			const periods = r.periods ?? [];
			const days = dayPairs(periods, DAYS).map((d) => {
				const rain = periods
					.filter((p) => p.date === d.date)
					.reduce((a, p) => a + (p.rain_mm ?? 0), 0);
				return {
					date: d.date,
					cm: d.total,
					rainy: d.total < EDGES_CM[0] && rain >= WET_MM,
					key: periods.find((p) => p.date === d.date)?.key ?? null
				};
			});
			return {
				r,
				days: new Map(days.map((d) => [d.date, d])),
				total: days.reduce((a, d) => a + d.cm, 0)
			};
		})
	);
	// Many locations: a filter, favourites (set on the Overview) first, then a group per
	// state or province.
	const many = $derived(shown.length >= MANY);
	let query = $state('');
	const groups = $derived(
		many
			? groupRows(
					filterRows(grid, query, (g) => g.r),
					favourites.set,
					(g) => g.r
				)
			: [{ label: '', rows: grid }]
	);
	const dates = $derived(
		pending
			? datesFrom(new Date(), DAYS)
			: [...new Set(grid.flatMap((g) => [...g.days.keys()]))].sort().slice(0, DAYS)
	);
	const today = $derived(
		shown.flatMap((r) => r.periods ?? []).find((p) => p.label === 'Today' || p.label === 'Tonight')
			?.date ?? null
	);
	const storms = $derived(
		stormCycles(shown).filter((s) => !dates.length || s.start <= dates.at(-1)!)
	);
	/** The storms' lists have room for as many as any elevation has (or had last time, until
	 *  the rows are in), so the calendar under them stays put. */
	const room = $derived(forecasts.stormRoom);
	const dayName = (d: string) => `${weekday(d)} ${monthDay(d)}`;
	const soon = (d: string) => {
		if (!today) return '';
		const n = Math.round((Date.parse(d) - Date.parse(today)) / 86400e3);
		return n <= 0 ? 'now' : n === 1 ? 'tomorrow' : `in ${n} days`;
	};
	const none = $derived(`No storms of ${snow(5, prefs.units)} or more in the next ${DAYS} days.`);
	const show = (cm: number) => Number(snowNum(cm, prefs.units)) > 0;
	// Phones fit ten days across; with more the card scrolls sideways (the dates with the
	// rows), each cell keeping the size ten would have.
	const PHONE_FIT = 10;
	const phoneWide = $derived(dates.length > PHONE_FIT);
	let gridW = $state(0);
	// The dates row is pinned to the screen as the page scrolls, so it can't sit inside
	// the sideways scroller (a box that scrolls sideways is the one a sticky row sticks
	// to); it follows the rows' sideways scroll instead.
	let datesEl = $state<HTMLElement | null>(null);
	const followDates = (e: Event) => {
		const x = (e.currentTarget as HTMLElement).scrollLeft;
		if (datesEl) datesEl.style.transform = x ? `translateX(${-x}px)` : '';
	};
	// A day or a storm opens in a popup over the calendar.
	let openDay = $state<{ id: string; name: string; date: string } | null>(null);
	let openStorm = $state<StormCycle | null>(null);
	// Desktop: the cell under the pointer (its row and day light up, details below).
	let hover = $state<{ id: string; d: string; text: string } | null>(null);
	const legend = $derived(
		[1, 2, 3, 4, 5].map((b) => {
			const lo = EDGES_CM[b - 1];
			const hi = EDGES_CM[b];
			const f = (cm: number) => (prefs.units === 'imperial' ? cm / 2.54 : cm).toFixed(0);
			return { b, text: hi ? `${b === 1 ? '<' : `${f(lo)}–`}${f(hi)}` : `${f(lo)}+` };
		})
	);
</script>

<svelte:head><title>Calendar · Snow Watch</title></svelte:head>

{#snippet name(r: { id: string; name: string })}
	{#if r.name}<a href={resolve('/location/[id]', { id: r.id })}>{r.name}</a>{:else}<span
			class="mp-skel"
		></span>{/if}
{/snippet}

<header class="head">
	<h1>Calendar</h1>
	<ElevationButton />
</header>

{#if forecasts.error}
	<ErrorNote message={forecasts.error} onretry={() => forecasts.retry()} />
{:else if !pending && !rows.some((r) => r.periods?.length)}
	<p class="card muted">
		{rows.length
			? 'No forecasts yet: the first run hasn’t finished.'
			: 'No locations yet. The owner can add them under Settings → Manage locations.'}
	</p>
{:else if viewport.phone}
	<!-- Phones: the storm cards scroll away with the page; only the dates stay pinned. Each
	     location's name sits above its row, so all ten days fit with no sideways scrolling. -->
	{#snippet still(when: string, what: string, first = false)}
		<li class:first>
			<div class="sbtn">
				<span class="ms-when">{when}</span>
				<span class="ms-top">{what}</span>
				<span class="ms-more">&nbsp;</span>
			</div>
		</li>
	{/snippet}
	{#if room}
		<ul class="mstorms" aria-label="Storms ahead" aria-hidden={pending}>
			{#if pending}
				{#each { length: forecasts.stormsLast || 1 }, k (k)}
					{@render still('\u00a0', '\u00a0', k === 0)}
				{/each}
			{/if}
			{#each storms as s, k (s.start + s.end)}
				<li class:first={k === 0}>
					<button class="sbtn" onclick={() => (openStorm = s)}>
						<span class="ms-when">
							{soon(s.start)} · {dayName(s.start)}{s.end !== s.start ? ` – ${dayName(s.end)}` : ''}
						</span>
						<span class="ms-top">
							{s.locations[0].name}
							<strong class="num">{snow(s.locations[0].total_cm, prefs.units)}</strong>
						</span>
						<span class="ms-more">
							{#each s.locations.slice(1, 3) as l, i (l.id)}{i ? ' · ' : ''}{l.name}
								{snowNum(l.total_cm, prefs.units)}{:else}&nbsp;{/each}{#if s.locations.length > 3}
								· +{s.locations.length - 3} more{/if}
						</span>
					</button>
				</li>
			{:else}
				{#if !pending}{@render still(`Next ${DAYS} days`, 'No storms')}{/if}
			{/each}
		</ul>
	{:else}
		<p class="muted mnone">
			{#if pending}&nbsp;{:else}{none}{/if}
		</p>
	{/if}
	{#if many}
		<div class="lfilter">
			<input
				type="search"
				aria-label="Filter locations"
				placeholder="Filter by name or region"
				bind:value={query}
			/>
		</div>
	{/if}
	<!-- The card scrolls with the page (no scroll box of its own to trap a swipe); its dates
	     row stays pinned at the top of the screen. With sixteen days the rows scroll sideways
	     and the dates follow them; the names stay in view on the left. -->
	<div
		class="mgrid"
		class:wide={phoneWide}
		style:--vw="{gridW}px"
		bind:clientWidth={gridW}
		aria-busy={pending}
	>
		<div class="mdates" aria-hidden="true">
			<div class="mdgrid" style:--n={dates.length} bind:this={datesEl}>
				{#each dates as d (d)}
					<span class:weekend={['Sat', 'Sun'].includes(weekday(d))} class:today={d === today}>
						{weekday(d).slice(0, 2)}<small>{Number(d.slice(8))}</small>
					</span>
				{/each}
			</div>
		</div>
		<div class="mbody" onscroll={followDates}>
			<ul class="mrows" class:filled>
				{#each groups as grp (grp.label)}
					{#if grp.label}<li class="ghead"><h2>{grp.label}</h2></li>{/if}
					{#each grp.rows as g, ri (g.r.id)}
						<li>
							<div class="mname">
								{@render name(g.r)}
								<span class="num">{pending ? '' : snow(g.total, prefs.units)}</span>
							</div>
							<div class="mcells" style:--n={dates.length}>
								{#each dates as d, j (d)}
									{@const day = g.days.get(d)}
									{#if pending}
										<span class="heat wait b0"></span>
									{:else if day}
										<button
											class="heat b{bucket(day.cm)}"
											style:--wave={Math.min(ri, 10) + j}
											class:rainy={day.rainy}
											onclick={() => (openDay = { id: g.r.id, name: g.r.name, date: d })}
											aria-label={`${g.r.name}, ${dayName(d)}: ${snow(day.cm, prefs.units)}${day.rainy ? ', rain' : ''}. Details`}
										>
											{#if show(day.cm)}{snowNum(day.cm, prefs.units)}{:else if day.rainy}<i
													class="drop"
													aria-hidden="true"
												></i>{/if}
										</button>
									{:else}
										<span></span>
									{/if}
								{/each}
							</div>
						</li>
					{/each}
				{/each}
			</ul>
		</div>
	</div>
	<div class="legend mlegend">
		{#each legend as l (l.b)}<span class="sw b{l.b}"></span><span>{l.text}</span>{/each}
		<span class="faint">{c.snowUnit} per day</span>
		<span class="sw b0 rainy"><i class="drop" aria-hidden="true"></i></span><span>rain</span>
	</div>
{:else}
	<section class="card storms">
		<h2>Storms ahead</h2>
		{#if room}
			<ul>
				{#each storms as s (s.start + s.end)}
					<li>
						<button class="srow" onclick={() => (openStorm = s)}>
							<span class="when">
								<strong>{dayName(s.start)}{s.end !== s.start ? ` – ${dayName(s.end)}` : ''}</strong>
								<span class="faint">{soon(s.start)}</span>
							</span>
							<span class="where">
								{#each s.locations.slice(0, 3) as l, i (l.id)}{i ? ' · ' : ''}{l.name}
									<strong class="num">
										{snow(l.total_cm, prefs.units)}
									</strong>{/each}{#if s.locations.length > 3}<span class="faint">
										· +{s.locations.length - 3} more
									</span>{/if}
							</span>
						</button>
					</li>
				{/each}
				{#if !pending && !storms.length}<li><p class="srow wait muted">{none}</p></li>{/if}
				{#each { length: room - (pending ? 0 : storms.length || 1) }, k (k)}
					<li class="blank" aria-hidden="true"><p class="srow wait">&nbsp;</p></li>
				{/each}
			</ul>
		{:else}
			<p class="muted">
				{#if pending}&nbsp;{:else}{none}{/if}
			</p>
		{/if}
	</section>

	<section class="card gridcard" aria-busy={pending}>
		{#if many}
			<div class="lfilter">
				<input
					type="search"
					aria-label="Filter locations"
					placeholder="Filter by name or region"
					bind:value={query}
				/>
			</div>
		{/if}
		<div class="scroller" use:hscroll>
			<table class="cal" class:filled>
				<thead>
					<tr>
						<th class="loc"><span class="sr">Location</span></th>
						{#each dates as d (d)}
							<th
								class="date"
								class:weekend={['Sat', 'Sun'].includes(weekday(d))}
								class:hot={hover?.d === d}
							>
								{d === today ? 'Today' : weekday(d)}<small>{Number(d.slice(8))}</small>
							</th>
						{/each}
						<th class="tot">Total</th>
					</tr>
				</thead>
				<tbody>
					{#each groups as grp (grp.label)}
						{#if grp.label}<tr class="ghead">
								<th colspan={dates.length + 2} scope="colgroup">{grp.label}</th>
							</tr>{/if}
						{#each grp.rows as g, ri (g.r.id)}
							<tr class:hot={hover?.id === g.r.id}>
								<th class="loc" scope="row">{@render name(g.r)}</th>
								{#each dates as d, j (d)}
									{@const day = g.days.get(d)}
									<td>
										{#if pending}
											<span class="tile wait b0"></span>
										{:else if day}
											<button
												class="tile b{bucket(day.cm)}"
												style:--wave={Math.min(ri, 10) + j}
												class:rainy={day.rainy}
												onclick={() => (openDay = { id: g.r.id, name: g.r.name, date: d })}
												aria-label={`${g.r.name}, ${dayName(d)}: ${snow(day.cm, prefs.units)}${day.rainy ? ', rain' : ''}. Details`}
												onpointerenter={() =>
													(hover = {
														id: g.r.id,
														d,
														text: `${g.r.name}, ${dayName(d)}: ${snow(day.cm, prefs.units)} of snow${day.rainy ? ', rain' : ''}`
													})}
												onpointerleave={() => (hover = null)}
												onfocus={() =>
													(hover = {
														id: g.r.id,
														d,
														text: `${g.r.name}, ${dayName(d)}: ${snow(day.cm, prefs.units)} of snow${day.rainy ? ', rain' : ''}`
													})}
												onblur={() => (hover = null)}
											>
												{#if show(day.cm)}{snowNum(day.cm, prefs.units)}{:else if day.rainy}<i
														class="drop"
														aria-hidden="true"
													></i>{/if}
											</button>
										{/if}
									</td>
								{/each}
								<td class="tot num">{pending ? '' : snowNum(g.total, prefs.units)}</td>
							</tr>
						{/each}
					{/each}
				</tbody>
			</table>
		</div>
		<div class="legend">
			{#each legend as l (l.b)}<span class="sw b{l.b}"></span><span>{l.text}</span>{/each}
			<span class="faint">{c.snowUnit} of snow per day</span>
			<span class="sw b0 rainy"><i class="drop" aria-hidden="true"></i></span><span>rain</span>
			<span class="detail" aria-live="polite">{hover ? hover.text : ''}</span>
		</div>
	</section>
{/if}

{#if openStorm}
	<StormSheet
		cycle={openStorm}
		rows={shown}
		units={prefs.units}
		onday={(id, name, date) => {
			openStorm = null;
			openDay = { id, name, date };
		}}
		onclose={() => (openStorm = null)}
	/>
{/if}
{#if openDay}
	<LocationDaySheet
		id={openDay.id}
		name={openDay.name}
		date={openDay.date}
		units={prefs.units}
		onclose={() => (openDay = null)}
	/>
{/if}

<style>
	.head {
		padding: 44px 4px 14px;
	}
	h1 {
		font-family: var(--font-num);
		font-size: var(--fs-4xl);
		font-weight: 700;
		letter-spacing: -0.03em;
		line-height: 1.05;
		margin: 0 0 10px;
	}
	/* Not (or not yet) a day or a storm to open. */
	.wait {
		pointer-events: none;
	}
	h2 {
		margin: 0 0 6px;
	}
	.storms {
		margin-bottom: 16px;
	}
	.storms ul {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: minmax(0, 1fr);
	}
	.storms li {
		border-top: 1px solid var(--grid);
	}
	/* The room other elevations' storms take: no lines, no hover. */
	.storms li.blank {
		border-top-color: transparent;
	}
	/* One line each, whatever the storm, so the list is as tall at every elevation. */
	.srow {
		width: calc(100% + 16px);
		display: flex;
		gap: 16px;
		padding: 10px 8px;
		margin: 0 -8px;
		border: 0;
		border-radius: 12px;
		background: none;
		text-align: left;
		font-size: var(--fs-sm);
		cursor: pointer;
		transition: background-color var(--ease);
	}
	.srow:hover,
	.srow:active {
		background: var(--hover);
	}
	.storms li:first-child {
		border-top: 0;
	}
	.when {
		flex: 0 0 auto;
		display: flex;
		gap: 8px;
		min-width: 230px;
	}
	.where {
		color: var(--text-2);
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.where strong {
		color: var(--text);
		font-weight: 600;
	}
	.storms p:not(.srow) {
		margin: 0;
		font-size: var(--fs-sm);
	}
	.gridcard {
		padding: 14px 6px 12px 14px;
	}
	.scroller {
		overflow-x: auto;
		-webkit-overflow-scrolling: touch;
	}
	.cal {
		border-collapse: separate;
		border-spacing: 3px;
		font-variant-numeric: tabular-nums;
	}
	.cal th,
	.cal td {
		padding: 0;
		text-align: center;
	}
	.loc {
		position: sticky;
		left: 0;
		z-index: 1;
		background: var(--surface);
		border-radius: 10px;
		text-align: left !important;
		padding-right: 10px !important;
		max-width: 170px;
	}
	tr.hot .loc a {
		color: var(--accent-ink);
	}
	.loc a {
		display: block;
		color: var(--text);
		font-weight: 600;
		font-size: var(--fs-sm);
		text-decoration: none;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.date {
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--text-2);
		padding-bottom: 4px !important;
	}
	.date small {
		display: block;
		font-weight: 400;
		color: var(--text-3);
	}
	.date.weekend {
		color: var(--accent-ink);
	}
	.date.hot {
		background: var(--sel);
		box-shadow: var(--sel-shadow);
		border-radius: 10px;
		color: var(--text);
	}
	.tile {
		border: 0;
		padding: 0;
		cursor: pointer;
		display: grid;
		place-items: center;
		width: 48px;
		height: 44px;
		border-radius: 12px;
		font-family: var(--font-num);
		font-size: var(--fs-md);
		font-weight: 700;
		text-decoration: none;
		transition:
			transform 220ms var(--ease-spring),
			box-shadow 160ms ease;
	}
	.tile:hover,
	.tile:focus-visible {
		transform: scale(1.06);
		box-shadow:
			0 0 0 2px var(--accent),
			0 4px 14px rgb(0 0 0 / 0.16);
	}
	.tile:active,
	.heat:active {
		transform: scale(0.92);
		transition-duration: 60ms;
	}
	/* Motion Full: the grid fills in as it arrives, a diagonal wave of tiles. */
	:global(:root:not([data-motion])) .cal:not(.filled) .tile:not(.wait),
	:global(:root:not([data-motion])) .mrows:not(.filled) .heat:not(.wait) {
		animation: tile-in 420ms var(--ease-out) backwards;
		animation-delay: calc(var(--wave, 0) * 22ms + 80ms);
	}
	@keyframes tile-in {
		from {
			opacity: 0;
			transform: scale(0.6);
		}
	}
	.tile.rainy {
		background: var(--rain-cell);
		color: var(--rain-cell-ink);
	}
	.b0 {
		background: var(--c0);
		color: var(--text-3);
	}
	.b1 {
		background: var(--c1);
		color: var(--c-ink-light);
	}
	.b2 {
		background: var(--c2);
		color: var(--c-ink-light);
	}
	.b3 {
		background: var(--c3);
		color: var(--c-ink-light);
	}
	:global(:root[data-mode='dark']) .b3 {
		color: var(--c-ink-dark);
	}
	.b4 {
		background: var(--c4);
		color: var(--c-ink-dark);
	}
	.b5 {
		background: var(--c5);
		color: var(--c-ink-dark);
	}
	.tot {
		box-sizing: border-box;
		min-width: 66px; /* the biggest totals, so the columns hold still */
		font-size: var(--fs-sm);
		font-weight: 600;
		padding: 0 12px !important;
	}
	th.tot {
		font-size: var(--fs-2xs);
		color: var(--text-3);
		vertical-align: bottom;
		padding-bottom: 4px !important;
	}
	.legend {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 6px;
		padding: 12px 12px 0 4px;
		font-size: var(--fs-2xs);
		color: var(--text-2);
	}
	.sw {
		width: 14px;
		height: 14px;
		border-radius: 4px;
	}
	.sw.rainy {
		display: inline-grid;
		place-items: center;
		margin-left: 10px;
		background: var(--rain-cell);
		color: var(--rain-cell-ink);
	}
	/* A rain day is a drop as well as a colour, so it never rests on colour alone. (mask
	   unprefixed only: the minifier adds the prefix, see theme.css on backdrop-filter.) */
	.drop {
		display: block;
		width: 8px;
		height: 11px;
		background: currentColor;
		mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 11'%3E%3Cpath d='M4 0C4 0 0 4.6 0 7a4 4 0 0 0 8 0C8 4.6 4 0 4 0z'/%3E%3C/svg%3E")
			center / contain no-repeat;
	}
	.sw .drop {
		width: 6px;
		height: 8px;
	}
	.detail {
		margin-left: auto;
		color: var(--text);
		font-weight: 500;
	}
	.sr {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0 0 0 0);
	}
	/* --- Phones --- */
	.mstorms {
		list-style: none;
		display: flex;
		gap: 8px;
		margin: -4px -16px -8px;
		padding: 4px 16px 14px;
		overflow-x: auto;
		scrollbar-width: none;
	}
	.mstorms li {
		flex: 0 0 172px;
		display: flex;
		min-width: 0;
	}
	.sbtn {
		width: 100%;
		text-align: left;
		font: inherit;
		color: inherit;
		cursor: pointer;
		display: grid;
		gap: 2px;
		padding: 10px 14px;
		border-radius: 20px;
		background: var(--glass);
		border: 1px solid var(--glass-border);
		box-shadow: var(--glass-shadow-sm);
		backdrop-filter: var(--blur-glass);
		min-width: 0;
		transition: transform 240ms var(--ease-spring);
	}
	.sbtn:active {
		transform: scale(0.97);
		transition-duration: 60ms;
	}
	.mstorms li.first .sbtn {
		background-image: linear-gradient(0deg, var(--accent-soft), var(--accent-soft));
	}
	.mstorms span {
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.ms-when {
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--accent-ink);
	}
	.ms-top {
		font-size: var(--fs-sm);
		font-weight: 600;
	}
	.ms-more {
		font-size: var(--fs-2xs);
		color: var(--text-2);
		min-height: 1em;
	}
	.mnone {
		margin: 0;
		font-size: var(--fs-sm);
	}
	.mdgrid,
	.mcells {
		display: grid;
		grid-template-columns: repeat(var(--n), minmax(0, 1fr));
		gap: 3px;
	}
	/* Sixteen days on a phone: cells as wide as ten would be (31 px at 380 px), the card
	   scrolling sideways with the dates in it. */
	.mgrid.wide .mdgrid,
	.mgrid.wide .mcells {
		grid-template-columns: repeat(var(--n), 31px);
		width: max-content;
	}
	.mgrid.wide li {
		width: max-content;
		min-width: 100%;
	}
	.mgrid.wide .mname,
	.mgrid.wide .ghead h2 {
		position: sticky;
		left: 0;
		width: calc(var(--vw) - 24px);
	}
	.mdates {
		position: sticky;
		top: env(safe-area-inset-top);
		z-index: 5;
		margin: 0 -12px;
		padding: 7px 12px 5px;
		overflow: hidden;
		border-radius: var(--radius) var(--radius) 0 0;
		background: var(--header-glass);
		backdrop-filter: var(--blur-glass);
		border-bottom: 1px solid var(--border);
		font-size: var(--fs-2xs);
		font-weight: 500;
		color: var(--text-2);
		text-align: center;
	}
	.mdates small {
		display: block;
		font-weight: 400;
		color: var(--text-3);
	}
	.mdates .weekend {
		color: var(--accent-ink);
	}
	.mdates .today,
	.mdates .today small {
		color: var(--text);
		font-weight: 600;
	}
	/* Compact rows, so more locations fit on one screen. */
	.mrows li {
		padding: 4px 0 5px;
	}
	.mname {
		display: flex;
		justify-content: space-between;
		align-items: baseline;
		gap: 10px;
		margin-bottom: 2px;
		line-height: 1.2;
	}
	.mname a {
		min-width: 0;
		color: var(--text);
		font-size: var(--fs-xs);
		font-weight: 600;
		text-decoration: none;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.mname span {
		flex: 0 0 auto;
		font-size: var(--fs-2xs);
		color: var(--text-2);
	}
	.mcells .heat {
		border: 0;
		padding: 0;
		cursor: pointer;
		transition: transform 220ms var(--ease-spring);
		height: 24px;
		border-radius: 8px;
		font-size: var(--fs-2xs);
	}
	.mcells .heat.rainy {
		background: var(--rain-cell);
		color: var(--rain-cell-ink);
	}
	.mlegend {
		padding: 8px 0 0;
	}
	/* The card: as tall as its rows, scrolling with the page. */
	.mgrid {
		margin: 8px 0 0;
		padding: 0 12px 6px;
		border-radius: var(--radius);
		background: var(--panel);
		border: 1px solid var(--panel-rim);
		box-shadow: var(--shadow);
		backdrop-filter: var(--blur-panel);
	}
	/* Only sideways, and only when sixteen days don't fit; the page does the up and down. */
	.mbody {
		margin: 0 -12px;
		padding: 0 12px;
		overflow-x: auto;
		overflow-y: hidden;
		overscroll-behavior-x: contain;
		scrollbar-width: none;
	}
	.mbody::-webkit-scrollbar {
		display: none;
	}
	.mrows {
		list-style: none;
		margin: 0;
		padding: 2px 0 0;
	}
	.mrows li + li {
		border-top: 1px solid var(--grid);
	}
	@media (max-width: 640px) {
		.head {
			padding-top: 6px;
		}
		h1 {
			font-size: var(--fs-3xl);
		}
	}
	/* Wide screens: the grid fills the card and full names fit. */
	@media (min-width: 900px) {
		.cal {
			width: 100%;
		}
		.loc {
			max-width: 240px;
			background: transparent;
		}
		.cal td:not(.tot) .tile {
			width: 100%;
			min-width: 48px;
		}
	}
	/* Phones: names wrap onto two lines rather than cut to a few letters. */
	@media (max-width: 640px) {
		.loc {
			max-width: 96px;
			min-width: 96px;
		}
		.loc a {
			white-space: normal;
			display: -webkit-box;
			-webkit-box-orient: vertical;
			-webkit-line-clamp: 2;
			line-clamp: 2;
			font-size: var(--fs-xs);
			line-height: 1.2;
		}
		.tile {
			width: 42px;
		}
	}
	.lfilter {
		padding: 0 0 8px;
	}
	.lfilter input {
		width: 100%;
		font: inherit;
		padding: 7px 10px;
		border-radius: 8px;
		border: 1px solid var(--border);
		background: var(--surface);
		color: var(--text);
	}
	.ghead h2,
	tr.ghead th {
		margin: 12px 0 2px;
		padding-top: 10px;
		text-align: left;
		font-size: var(--fs-xs);
		font-weight: 700;
		letter-spacing: 0.04em;
		text-transform: uppercase;
		color: var(--text-2);
	}
</style>
