<!-- Where the snow is: every location as a row (name, a week of daily snow bars, the
     total), with the storms ahead above. The same rows on every screen; desktops add the
     amounts under the bars, the avalanche rating and the next-5-days range. -->
<script lang="ts">
	import ErrorNote from '../lib/components/ErrorNote.svelte';
	import { resolve } from '$app/paths';
	import { ahead } from '../lib/ahead';
	import { forecasts } from '../lib/forecasts.svelte';
	import { skyState } from '../lib/skystate.svelte';
	import { prefs } from '../lib/prefs.svelte';
	import { converters, snow, snowNum } from '../lib/units';
	import { dangerWord } from '../lib/conditions';
	import { describeDays, dailyTotals, WEEK_DAYS } from '../lib/daybars';
	import type { OverviewRow } from '../lib/types.gen';
	import ShareButton from '../lib/share/ShareButton.svelte';
	import { paint } from '../lib/share/canvas';
	import { defaultShareIds, drawOverviewCard, OVERVIEW_MAX } from '../lib/share/overviewCard';
	import LocationPicker from '../lib/share/LocationPicker.svelte';
	import { viewport } from '../lib/viewport.svelte';
	import { stormCycles, type StormCycle } from '../lib/stormcycles';
	import ElevationButton from '../lib/components/ElevationButton.svelte';
	import LocationDaySheet from '../lib/components/LocationDaySheet.svelte';
	import StormSheet from '../lib/components/StormSheet.svelte';
	import { monthDay, weekday } from '../lib/time';
	import { forgetSpots, recentSpots, spotSearch, type RecentSpot } from '../lib/recentSpots';
	import { elevation } from '../lib/units';
	import { MANY, favourites, filterRows, groupRows } from '../lib/locgroups.svelte';
	import { reorder } from '../lib/motion';
	import Roll from '../lib/components/Roll.svelte';

	// Until the rows are in, last time's locations hold their places without their numbers.
	const rows = $derived(forecasts.listed);
	const pending = $derived(!forecasts.rows);
	// Spots opened lately in this browser (points tapped on the map for a full forecast).
	let spots = $derived<RecentSpot[]>(recentSpots());

	// The bars grow in once, as the list first arrives. After that they stay put: re-sorting
	// moves rows, and a moved row would otherwise start its bars over.
	let grown = $state(false);
	$effect(() => {
		if (pending || grown) return;
		const t = setTimeout(() => (grown = true), 1400);
		return () => clearTimeout(t);
	});

	const c = $derived(converters(prefs.units));
	// The row's total is the sum of its bars, so the two always cover the same days (the
	// desktop rail shows the same number: weekTotal in daybars.ts).
	const DAYS = WEEK_DAYS;
	/** How far ahead the storms are looked for: every period a row has. */
	const STORM_DAYS = 16;
	const href = (id: string) => resolve('/location/[id]', { id });
	const today = $derived(
		new Date(skyState.now).toLocaleDateString('en-US', {
			weekday: 'long',
			month: 'long',
			day: 'numeric'
		})
	);
	// The newest forecast run among the locations, for the share image's footer.
	const latest = $derived(
		rows
			.map((r) => r.generated_at ?? '')
			.sort()
			.at(-1) ?? ''
	);
	const rated = (r: OverviewRow) => r.danger?.status === 'current' && !!r.danger.level;
	const wide = $derived(!viewport.phone);

	const list = $derived.by(() => {
		const out = rows.map((r) => {
			const days = dailyTotals(r.periods ?? [], DAYS);
			const total = days.reduce((a, d) => a + d.cm, 0);
			return { r, days, total: pending ? forecasts.weekLast(r.id) : total };
		});
		// "My order" is the order set on the Manage page, which is how the rows arrive.
		return prefs.sort === 'snow' ? [...out].sort((a, b) => b.total - a.total) : out;
	});
	// Many locations: a filter, favourites first, then a group per state or province.
	const many = $derived(rows.length >= MANY);
	let query = $state('');
	const groups = $derived.by(() => {
		if (!many) return [{ label: '', rows: list }];
		return groupRows(
			filterRows(list, query, (x) => x.r),
			favourites.set,
			(x) => x.r
		);
	});
	// The locations in the share image: the snowiest that fit, until some are picked.
	let sharePick = $state<string[] | null>(null);
	const shareDefaults = $derived(defaultShareIds(rows, DAYS));
	const shareIds = $derived(new Set(sharePick ?? shareDefaults));
	const shareable = $derived(list.filter((x) => x.r.run_id != null));
	const shareRows = $derived(shareable.filter((x) => shareIds.has(x.r.id)).map((x) => x.r));
	// One scale for every row, so bars compare across locations.
	const barMax = $derived(Math.max(5, ...list.flatMap((x) => x.days.map((d) => d.cm))));
	// The avalanche column only when some location has a rating to show.
	const anyRated = $derived(list.some((x) => rated(x.r)));
	const dayLabels = $derived(list.find((x) => x.days.length)?.days ?? []);
	const barH = (cm: number, tall: number) =>
		cm > 0.1 ? Math.max(3, Math.round((cm / barMax) * tall)) : 0;
	// A storm, and a day picked from it, open in popups over the overview.
	let openStorm = $state<StormCycle | null>(null);
	let openDay = $state<{ id: string; name: string; date: string } | null>(null);
	/** The storms' cards stood in blank first: they stay where they are. */
	let held = $state(false);
	$effect(() => {
		if (pending) held = forecasts.stormRoom > 0;
	});
	const CARDS = 4;
	const storms = $derived.by(() => {
		const all = stormCycles(rows.filter((r) => r.run_id != null));
		const todayDate = rows.flatMap((r) => r.periods ?? [])[0]?.date ?? '';
		const day = (d: string) => `${weekday(d)} ${monthDay(d)}`;
		return all.slice(0, CARDS).map((s, k) => {
			const n = todayDate ? Math.round((Date.parse(s.start) - Date.parse(todayDate)) / 86400e3) : 0;
			return {
				key: s.start + s.end,
				cycle: s,
				first: k === 0,
				when: s.start === s.end ? day(s.start) : `${day(s.start)} – ${day(s.end)}`,
				soon: n <= 0 ? 'Now' : n === 1 ? 'Tomorrow' : `In ${n} days`,
				top: s.locations.slice(0, 2),
				more: Math.max(0, s.locations.length - 2)
			};
		});
	});
</script>

<svelte:head><title>Snow Watch</title></svelte:head>

<header class="head">
	<div>
		<span class="date">{today}</span>
		<h1>Where the snow is</h1>
	</div>
	{#if !pending && rows.length}
		<ShareButton
			label="Share the overview"
			filename="snow-watch-overview"
			render={(shape) =>
				paint(shape, (ctx, p) =>
					drawOverviewCard(
						ctx,
						shape,
						{
							rows: shareRows,
							band: prefs.band,
							units: prefs.units,
							days: DAYS,
							generatedAt: latest
						},
						p
					)
				)}
		>
			{#snippet options()}
				{#if shareable.length > 1}
					<LocationPicker
						items={shareable.map((x) => ({
							id: x.r.id,
							name: x.r.name,
							total: `${snowNum(x.total, prefs.units)} ${c.snowUnit}`
						}))}
						picked={shareable.filter((x) => shareIds.has(x.r.id)).map((x) => x.r.id)}
						max={OVERVIEW_MAX}
						defaults={shareDefaults}
						defaultsLabel={shareable.length > OVERVIEW_MAX ? `Snowiest ${OVERVIEW_MAX}` : 'All'}
						onchange={(ids) => (sharePick = ids)}
					/>
				{/if}
			{/snippet}
		</ShareButton>
	{/if}
</header>

{#if forecasts.error}
	<ErrorNote message={forecasts.error} onretry={() => forecasts.retry()} />
{:else if !rows.length}
	<p class="card muted">
		No locations yet. The owner can add them under Settings → Manage locations.
	</p>
{:else}
	{#snippet still(when: string, what: string, i = 0)}
		<div class="storm glass" class:first={pending && i === 0} class:held={held || grown}>
			<span class="eyebrow">{when}</span>
			<!-- The blank amount keeps the line as tall as a storm's. -->
			<span class="slead">
				<span class="sname">{what}</span><b class="num">&nbsp;</b><small>&nbsp;</small>
			</span>
			<span class="where">&nbsp;</span>
		</div>
	{/snippet}
	{#if forecasts.stormRoom}
		<div
			class="storms"
			style:--n={Math.min(CARDS, forecasts.stormRoom)}
			aria-label="Storms ahead"
			aria-hidden={pending}
		>
			{#if pending}
				{#each { length: Math.min(CARDS, forecasts.stormsLast || 1) }, i (i)}
					{@render still('\u00a0', '', i)}
				{/each}
			{/if}
			{#each storms as s, i (s.key)}
				<button
					class="storm glass"
					class:first={s.first}
					class:held={held || grown}
					style:--i={i}
					onclick={() => (openStorm = s.cycle)}
				>
					<!-- The biggest amount leads, as a number; when, and who else, under it. -->
					<span class="eyebrow">{s.soon}</span>
					<span class="slead">
						<b class="num">{snowNum(s.top[0].total_cm, prefs.units)}</b><small>
							{c.snowUnit}
						</small><span class="sname">{s.top[0].name}</span>
					</span>
					<span class="where">
						{s.when}{#each s.top.slice(1) as l (l.id)}&ensp;·&ensp;{l.name}
							<b class="num">{snowNum(l.total_cm, prefs.units)}</b>{/each}{#if s.more}<span
								class="faint"
							>
								&ensp;·&ensp;+{s.more} more
							</span>{/if}
					</span>
				</button>
			{:else}
				{#if !pending}{@render still(`Next ${STORM_DAYS} days`, 'No storms')}{/if}
			{/each}
		</div>
	{/if}

	<section class="card listcard" aria-label="Locations" aria-busy={pending}>
		<div class="lhead">
			<button
				class="sortbtn"
				onclick={() => prefs.setSort(prefs.sort === 'mine' ? 'snow' : 'mine')}
				aria-label="Sort: {prefs.sort === 'mine' ? 'my order' : 'most snow first'}. Change."
			>
				<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
					<path d="M8 5v14M8 19l-3-3M8 19l3-3M16 19V5M16 5l-3 3M16 5l3 3" />
				</svg>
				{prefs.sort === 'mine' ? 'My order' : 'Most snow'}
			</button>
			{#if wide && anyRated}<span class="lavy"></span>{/if}
			<span class="ldays" aria-hidden="true">
				{#each dayLabels as d, i (d.date)}<span class:today={i === 0} class:weekend={d.weekend}>
						{wide ? d.label : weekday(d.date).slice(0, 1)}
					</span>{/each}
			</span>
			<span class="ltot"><ElevationButton unit="{DAYS} days, {c.snowUnit}" /></span>
			{#if wide}<span class="l5">Next 5 days</span><span class="l5 l16" title="A rough guide">
					Days 11–16
				</span>{/if}
			<!-- The rows' star column, so the day letters sit over their bars. -->
			{#if many}<span class="lstar"></span>{/if}
		</div>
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
		<ul class="list" class:grown>
			{#each groups as g (g.label)}
				{#if g.label}<li class="ghead"><h2>{g.label}</h2></li>{/if}
				{#each g.rows as { r, days, total }, row (r.id)}
					<li class:starred={many} animate:reorder>
						<a
							class="lrow"
							href={r.name ? href(r.id) : undefined}
							style:--row={Math.min(row, 8)}
							use:ahead={r.name ? r.id : null}
						>
							<span class="lname">
								<strong>
									{#if r.name}{r.name}{:else}<span class="mp-skel"></span>{/if}
								</strong>
								{#if r.alerts?.length}
									<small class="alert">{r.alerts[0]}</small>
								{:else}
									<small>
										{r.region}{r.kind === 'backcountry'
											? ' · Backcountry'
											: ''}{#if rated(r) && !wide}
											· Avalanche {r.danger?.level}{/if}
									</small>
								{/if}
							</span>
							{#if wide && anyRated}
								<span class="lavy">
									{#if rated(r)}<span class="danger d{r.danger?.level}">
											{r.danger?.level} · {dangerWord(r.danger?.level)}
										</span>{/if}
								</span>
							{/if}
							{#if pending}
								<span class="lbars"></span>
								<span class="ltotal"><span class="mp-skel"></span></span>
								{#if wide}<span class="l5"></span><span class="l5 l16"></span>{/if}
							{:else if r.run_id == null}
								<small class="none">No forecast yet</small>
							{:else}
								<span
									class="lbars"
									role="img"
									aria-label={`${r.name}, snow by day: ${describeDays(days, (cm) => snow(cm, prefs.units))}`}
								>
									{#each days as d, j (d.date)}<span class="bar">
											<i
												class={d.kind}
												style:height="{barH(d.cm, wide ? 40 : 34)}px"
												style:--col={j}
											></i>{#if wide}<small class="num" class:zero={d.cm < 0.1}>
													{d.cm >= 0.1 ? snowNum(d.cm, prefs.units) : '–'}
												</small>{/if}
										</span>{/each}
								</span>
								<span class="ltotal num" class:zero={Number(snowNum(total, prefs.units)) === 0}>
									<Roll
										value={total}
										format={(v) => snowNum(v, prefs.units)}
										fromZero
										delay={Math.min(row, 8) * 35 + 60}
									/>
								</span>
								{#if wide}
									<span class="l5 num">
										<b>
											{snowNum(r.next5_cm, prefs.units)}
											{c.snowUnit}
										</b>{#if r.next5_p90_cm}<small>
												{snowNum(r.next5_p10_cm, prefs.units)}–{snowNum(
													r.next5_p90_cm,
													prefs.units
												)} likely
											</small>{/if}
									</span>
									<!-- Days 11–16 (milestone 4B): a rough guide, so shown on wide screens
									     only, as the ensembles' likely range. -->
									<span class="l5 l16 num">
										{#if r.d11_16_cm != null}<b>
												{snowNum(r.d11_16_cm, prefs.units)}
												{c.snowUnit}
											</b>{#if r.d11_16_p90_cm}<small>
													{snowNum(r.d11_16_p10_cm, prefs.units)}–{snowNum(
														r.d11_16_p90_cm,
														prefs.units
													)} likely
												</small>{/if}{:else}<small>–</small>{/if}
									</span>
								{/if}
							{/if}
						</a>
						{#if many}
							<button
								class="star"
								class:on={favourites.has(r.id)}
								aria-pressed={favourites.has(r.id)}
								aria-label="Favorite: {r.name}"
								onclick={() => favourites.toggle(r.id)}
							>
								{favourites.has(r.id) ? '★' : '☆'}
							</button>
						{/if}
					</li>
				{/each}
			{:else}
				<li class="nomatch muted small">No location matches “{query}”.</li>
			{/each}
		</ul>
	</section>
	<div class="legend">
		<span><i style:background="var(--snow)"></i>Snow</span>
		<span>
			<i style:background="var(--snow-heavy)"></i>{c.snowUnit === 'in' ? '6 in' : '15 cm'} or more in
			a day
		</span>
		<span><i style:background="var(--mix)"></i>Mixed</span>
		<span><i style:background="var(--rain)"></i>Rain</span>
	</div>
{/if}

{#if spots.length}
	<section class="card spots" aria-labelledby="spots-h">
		<div class="spotshead">
			<h2 id="spots-h">Recent spots</h2>
			<button
				class="btn small"
				onclick={() => {
					forgetSpots();
					spots = [];
				}}
			>
				Clear
			</button>
		</div>
		<ul>
			{#each spots as sp (`${sp.lat},${sp.lon}`)}
				<li>
					<a href="{resolve('/spot')}{spotSearch(sp.lat, sp.lon)}">
						<strong>{sp.name}</strong>
						<span class="faint num">{elevation(sp.elev_m, prefs.units)}</span>
					</a>
				</li>
			{/each}
		</ul>
	</section>
{/if}

{#if openStorm}
	<StormSheet
		cycle={openStorm}
		rows={rows.filter((r) => r.run_id != null)}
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
		display: flex;
		justify-content: space-between;
		align-items: flex-end;
		gap: 12px;
		/* A taller band of sky above the heading, so the weather shows. */
		padding: 44px 4px 14px;
	}
	.date {
		font-size: var(--fs-sm);
		font-weight: 600;
	}
	h1 {
		font-family: var(--font-num);
		font-size: var(--fs-4xl);
		font-weight: 700;
		letter-spacing: -0.03em;
		line-height: 1.05;
		margin: 2px 0 0;
	}
	/* As many places as the elevation with the most storms fills. */
	.storms {
		display: grid;
		grid-auto-flow: column;
		grid-template-columns: repeat(var(--n), minmax(200px, 1fr));
		gap: 10px;
		/* Room for the cards' shadow, which the scrolling row would otherwise clip. */
		margin: -4px -12px 2px;
		padding: 4px 12px 14px;
		scroll-padding-inline: 12px;
		overflow-x: auto;
		scroll-snap-type: x mandatory;
		scrollbar-width: none;
	}
	.storms::-webkit-scrollbar {
		display: none;
	}
	.storm {
		border: 1px solid var(--glass-border);
		font: inherit;
		text-align: left;
		cursor: pointer;
		scroll-snap-align: start;
		box-shadow: var(--glass-shadow-sm);
		display: grid;
		gap: 2px;
		padding: 11px 16px;
		border-radius: 22px;
		color: var(--text);
		text-decoration: none;
		font-size: var(--fs-sm);
		min-width: 0;
	}
	/* The storms arrive one after another, lift a little under a pointer, and give under a
	   tap. */
	.storm {
		animation: card-in 480ms var(--ease-out) backwards;
		animation-delay: calc(var(--i, 0) * 60ms);
		transition:
			transform 280ms var(--ease-spring),
			box-shadow 280ms ease;
	}
	@media (hover: hover) {
		button.storm:hover {
			transform: translateY(-2px);
			box-shadow: var(--glass-shadow);
		}
	}
	.storm.held {
		animation: none;
	}
	button.storm:active {
		transform: scale(0.97);
		transition-duration: 80ms;
	}
	.storm.first {
		background-image: linear-gradient(0deg, var(--accent-soft), var(--accent-soft));
	}
	.storm.first .eyebrow {
		color: var(--accent-ink);
	}
	.slead {
		display: flex;
		align-items: baseline;
		gap: 4px;
		min-width: 0;
	}
	.slead b {
		font-family: var(--font-num);
		font-size: var(--fs-xl);
		font-weight: 700;
		letter-spacing: -0.02em;
		line-height: 1.15;
	}
	.slead small {
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.sname {
		margin-left: 6px;
		font-weight: 600;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.sname:first-child {
		margin-left: 0;
	}
	.where {
		font-size: var(--fs-xs);
		color: var(--text-2);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.where b {
		color: var(--text);
		font-weight: 700;
	}
	.listcard {
		padding: 4px 10px 6px;
	}
	.lhead,
	.lrow {
		display: flex;
		align-items: center;
		gap: 14px;
	}
	.lhead {
		padding: 0 8px;
		font-size: var(--fs-2xs);
		color: var(--text-2);
	}
	/* A quiet one-tap sort: small type, but a full-height touch target. */
	.sortbtn {
		flex: 1 1 auto;
		display: flex;
		align-items: center;
		gap: 6px;
		height: 44px;
		padding: 0;
		border: 0;
		background: none;
		color: var(--text);
		font-size: var(--fs-sm);
		font-weight: 600;
		text-align: left;
		cursor: pointer;
	}
	.sortbtn svg {
		fill: none;
		stroke: var(--accent);
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.ldays,
	.lbars {
		flex: 0 0 112px;
		display: grid;
		grid-template-columns: repeat(7, minmax(0, 1fr));
	}
	.ldays span {
		text-align: center;
	}
	.ldays .weekend {
		color: var(--accent-ink);
	}
	.ldays .today {
		color: var(--text);
		font-weight: 700;
	}
	.ltot,
	.ltotal {
		flex: 0 0 56px;
		text-align: right;
	}
	/* The longest elevation reaches into the gap beside it rather than widening the column,
	   so the day letters sit over their bars. */
	.ltot {
		min-width: 0;
	}
	.list {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	.list li {
		border-top: 1px solid var(--grid);
	}
	.lrow {
		min-height: 64px;
		padding: 0 8px;
		border-radius: 16px;
		color: inherit;
		text-decoration: none;
		transition:
			background-color var(--ease),
			transform 240ms var(--ease-spring);
	}
	.lrow:hover {
		background: var(--hover);
	}
	.lrow:active {
		background: var(--hover);
		transform: scale(0.99);
	}
	.lname {
		flex: 1 1 auto;
		min-width: 0;
		display: grid;
		gap: 1px;
	}
	.lname strong,
	.lname small {
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.lname strong {
		font-size: var(--fs-md);
		font-weight: 600;
	}
	.list small {
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.list small.alert {
		font-weight: 600;
		color: var(--warn-ink);
	}
	.lbars {
		height: 38px;
		align-items: end;
		border-bottom: 1px solid var(--border);
	}
	.bar {
		display: grid;
		align-items: end;
		height: 100%;
	}
	.bar i {
		margin: 0 2px;
		border-radius: 3px 3px 0 0;
		background: var(--snow);
		transform-origin: 50% 100%;
	}
	/* Motion Full: the bars grow up from the baseline as the page arrives, a wave across
	   each row and down the list (the totals count up with them). */
	:global(:root:not([data-motion])) .list:not(.grown) .bar i {
		animation: bar-grow 640ms var(--ease-out) backwards;
		animation-delay: calc(var(--row, 0) * 35ms + var(--col, 0) * 30ms + 60ms);
	}
	@keyframes bar-grow {
		from {
			transform: scaleY(0);
		}
	}
	.bar i.heavy {
		background: var(--snow-heavy);
	}
	.bar i.mix {
		background: var(--mix);
	}
	.bar i.rain {
		background: var(--rain);
	}
	.ltotal {
		font-size: var(--fs-2xl);
		font-weight: 600;
		letter-spacing: -0.02em;
	}
	.ltotal.zero {
		color: var(--text-3);
	}
	.ltotal .mp-skel {
		width: 2.2rem;
	}
	.lname .mp-skel {
		width: 9rem;
		max-width: 100%;
	}
	.none {
		flex: 0 0 auto;
	}
	.legend {
		display: flex;
		flex-wrap: wrap;
		gap: 6px 16px;
		margin: 12px 8px 0;
		font-size: var(--fs-xs);
		font-weight: 500;
		color: var(--text);
	}
	.legend span {
		display: inline-flex;
		align-items: center;
		gap: 6px;
	}
	.legend i {
		width: 10px;
		height: 10px;
		border-radius: 3px;
	}

	/* Tablets and desktops: wider bars with the amounts under them, the avalanche rating
	   and the next-5-days range. */
	@media (min-width: 641px) {
		.lrow {
			min-height: 76px;
		}
		.ldays,
		.lbars {
			flex: 0 0 clamp(300px, 36vw, 460px);
			gap: 6px;
		}
		.lbars {
			height: 62px;
			border-bottom: 0;
		}
		.bar {
			grid-template-rows: 1fr auto;
			gap: 3px;
		}
		.bar i {
			margin: 0 22%;
			align-self: end;
		}
		.bar small {
			text-align: center;
			font-size: var(--fs-xs);
			font-weight: 600;
			color: var(--text);
		}
		.bar small.zero {
			color: var(--text-3);
			font-weight: 400;
		}
		.lavy {
			flex: 0 0 140px;
		}
		.l5 {
			flex: 0 0 120px;
			text-align: right;
			display: grid;
		}
		.l5 b {
			font-weight: 600;
		}
		/* Days 11–16 are a rough guide: quieter than the next 5 days beside them. */
		.l16 b {
			font-weight: 500;
			color: var(--text-2);
		}
		.lhead .l16 {
			color: var(--text-3);
		}
		.l5 small {
			font-size: var(--fs-2xs);
			color: var(--text-2);
		}
		.ltotal {
			font-size: var(--fs-2xl);
		}
	}
	@media (max-width: 1099px) and (min-width: 641px) {
		.lavy {
			display: none;
		}
	}
	@media (max-width: 1279px) {
		.l16 {
			display: none !important;
		}
	}
	/* Beside the rail: narrower bars, so long names have room. */
	@media (min-width: 1100px) {
		.ldays,
		.lbars {
			flex-basis: clamp(280px, calc(30vw - 40px), 440px);
		}
	}
	@media (max-width: 640px) {
		/* The name is what you scan for: a little less room for the bars and gaps, and a
		   long name takes a second line rather than being cut short. */
		.lhead,
		.lrow {
			gap: 10px;
		}
		.ldays,
		.lbars {
			flex-basis: 100px;
		}
		.ltot {
			white-space: nowrap;
		}
		.lrow {
			padding-block: 8px;
		}
		.lname strong {
			white-space: normal;
			line-height: 1.2;
			display: -webkit-box;
			-webkit-box-orient: vertical;
			-webkit-line-clamp: 2;
			line-clamp: 2;
		}
		.head {
			padding-top: 6px;
		}
		h1 {
			font-size: var(--fs-3xl);
		}
		.storms {
			grid-template-columns: none;
			grid-auto-columns: 78%;
			margin: -4px -16px 0;
			padding: 4px 16px 14px;
			scroll-padding-inline: 16px;
		}
	}
	.spots {
		margin-top: 16px;
	}
	.spotshead {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 12px;
	}
	.spots h2 {
		margin: 0 0 6px;
		font-size: var(--fs-md);
	}
	.spots ul {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		gap: 2px;
	}
	.spots a {
		display: flex;
		justify-content: space-between;
		gap: 12px;
		padding: 8px 6px;
		border-radius: 10px;
		color: var(--text);
		text-decoration: none;
		min-width: 0;
	}
	.spots a strong {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.spots a:hover {
		background: var(--hover);
	}
	.lfilter {
		padding: 0 4px 8px;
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
	.ghead h2 {
		margin: 12px 4px 2px;
		font-size: var(--fs-xs);
		font-weight: 700;
		letter-spacing: 0.04em;
		text-transform: uppercase;
		color: var(--text-2);
	}
	.list li.starred {
		display: flex;
		align-items: center;
	}
	.list li.starred .lrow {
		flex: 1;
		min-width: 0;
	}
	/* Over the rows' star (32 px, outside the row's gap). */
	.lstar {
		flex: 0 0 32px;
		margin-left: -14px;
	}
	.star {
		flex: none;
		border: 0;
		background: none;
		color: var(--text-2);
		font-size: var(--fs-lg);
		width: 32px;
		height: 32px;
		cursor: pointer;
	}
	.star.on {
		color: var(--accent);
		animation: star-pop 420ms var(--ease-spring);
	}
	@keyframes star-pop {
		40% {
			transform: scale(1.35) rotate(-12deg);
		}
	}
	.nomatch {
		padding: 10px 4px;
	}
</style>
