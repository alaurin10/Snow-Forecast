<!-- Compare: the locations you choose, on one board and the forecast's own chart
     (docs/COMPARE-PLAN.md). Nothing is picked for you. The open comparison lives in the URL (so a link opens it
     and Back undoes adding or removing a location); a group is a comparison saved under a
     name in this browser, kept up to date as you change it. One band for every location,
     with each one's real elevation shown; up to four locations, each one a line. -->
<script lang="ts">
	import { glide } from '../../lib/glide';
	import { rise } from '../../lib/motion';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { untrack } from 'svelte';
	import { getCompareDays, getSnapshot } from '../../lib/api';
	import { forecasts } from '../../lib/forecasts.svelte';
	import { prefs } from '../../lib/prefs.svelte';
	import { viewport } from '../../lib/viewport.svelte';
	import { snow } from '../../lib/units';
	import { stepHours } from '../../lib/charts/forecast';
	import type { CompareOut, Snapshot } from '../../lib/types.gen';
	import {
		addGroup,
		addLocation,
		BANDS,
		buildTimeline,
		clean,
		cleanName,
		emptyComparison,
		findGroup,
		fromQuery,
		MAX_GROUPS,
		MAX_LOCS,
		RANK,
		daysSummary,
		rankOrder,
		rankValue,
		summaryText,
		METRIC_NAMES,
		moveGroup,
		removeGroup,
		removeLocation,
		renameGroup,
		restoreGroup,
		toQuery,
		updateGroup,
		windowDays,
		windowFor,
		viewerOffset,
		type BandName,
		type Comparison,
		type Group
	} from '../../lib/compare';
	import ErrorNote from '../../lib/components/ErrorNote.svelte';
	import Popup from '../../lib/components/Popup.svelte';
	import CompareChart from '../../lib/charts/CompareChart.svelte';
	import CompareAdd, { type AddItem } from '../../lib/components/CompareAdd.svelte';
	import CompareGroups from '../../lib/components/CompareGroups.svelte';
	import ShareButton from '../../lib/share/ShareButton.svelte';
	import { paint, slug } from '../../lib/share/canvas';
	import { compareColors, drawCompareCard } from '../../lib/share/compareCard';

	const BAND_NAMES: Record<BandName, string> = { base: 'Base', mid: 'Mid', summit: 'Summit' };

	const rows = $derived(forecasts.rows);
	const nameOf = (id: string) => rows?.find((r) => r.id === id)?.name ?? id;

	// --- The open comparison: in the URL; with none there, the one open last -------------
	const parsed = $derived(fromQuery(page.url.searchParams));
	const cmp = $derived(parsed?.cmp ?? emptyComparison());
	const urlName = $derived(parsed?.name ?? null);
	const group = $derived(findGroup(prefs.compareGroups, urlName));

	function go(query: string, replace: boolean) {
		// A real navigation (so Back steps through it), keeping the scroll and the focus.
		void goto(resolve(`/compare?${query}`), { replace, reset: false });
	}
	$effect(() => {
		const saved = prefs.compareOpen;
		if (!page.url.searchParams.has('loc') && saved) untrack(() => go(saved, true));
	});
	$effect(() => {
		if (page.url.searchParams.has('loc')) prefs.setCompareOpen(page.url.searchParams.toString());
	});

	/** A change to the comparison: into the URL, and into the open group. Adding or removing
	 *  a location makes a new history entry (so Back undoes it); the rest replace it. */
	function commit(next: Comparison, push = false) {
		if (group) prefs.setCompareGroups(updateGroup(prefs.compareGroups, group.name, next));
		go(toQuery(next, group?.name ?? urlName), !push);
	}

	// Locations the owner has since removed drop out, with a note.
	$effect(() => {
		if (!rows || !parsed) return;
		const known = new Set(rows.map((r) => r.id));
		const gone = cmp.locs.filter((id) => !known.has(id));
		if (!gone.length) return;
		untrack(() => {
			commit(clean(cmp, known));
			toast(
				gone.length === 1
					? 'A location in this comparison is no longer on this site, so it was taken out.'
					: `${gone.length} locations in this comparison are no longer on this site, so they were taken out.`
			);
		});
	});

	// --- Each location's forecast ----------------------------------------------------------
	let snaps = $state.raw<Record<string, Snapshot | 'error'>>({});
	// Each is asked for once, then again when the overview says it has a newer forecast
	// (swapped in where the old one shows) or, after a failure, with the next check.
	// eslint-disable-next-line svelte/prefer-svelte-reactivity -- bookkeeping, never rendered
	const asking = new Set<string>();
	$effect(() => {
		void forecasts.checks;
		const locs = cmp.locs;
		untrack(() => {
			for (const id of locs) {
				const had = snaps[id];
				const run = typeof had === 'object' ? (had.run_id ?? 0) : 0;
				const newest = rows?.find((r) => r.id === id)?.run_id ?? 0;
				if (asking.has(id) || (run && newest <= run)) continue;
				asking.add(id);
				getSnapshot(id, { fresh: !!run })
					.then((s) => (snaps = { ...snaps, [id]: s }))
					.catch(() => run || (snaps = { ...snaps, [id]: 'error' }))
					.finally(() => asking.delete(id));
			}
		});
	});
	const loaded = $derived(
		cmp.locs.flatMap((id) => {
			const s = snaps[id];
			return s && s !== 'error' ? [{ id, name: nameOf(id), snap: s }] : [];
		})
	);
	// Days shown: the comparison's, or the strip's while it stretches the window (the
	// address changes once it settles, not on every frame of a drag).
	let liveRange = $state<number | null>(null);
	const range = $derived(liveRange ?? cmp.range);
	$effect(() => {
		if (liveRange !== null && cmp.range === liveRange) untrack(() => (liveRange = null));
	});
	/** A range with the same step size: the timeline is built again only when that changes. */
	const stepRange = $derived(
		({ 1: 1, 3: 3, 6: 5, 12: 10 } as Record<number, number>)[stepHours(range)]
	);
	// Times read on the viewer's own clock: the location there (or nearest it) sets them.
	const timeline = $derived(buildTimeline(loaded, cmp.band, stepRange, viewerOffset()));

	// --- The window the chart shows, moved with the timeline under it ------------------
	let startMs = $state<number | null>(null);
	let hoverT = $state<string | null>(null);
	// Picking out one location's line: pointing at it (a mouse, for as long as it's there)
	// or selecting it (a tap or click on its name; again to clear, another to switch).
	// What's pointed at wins; when the pointer leaves, the selection shows again.
	let hover = $state<string | null>(null);
	let selected = $state<string | null>(null);
	const drawn = (id: string | null) => id !== null && cmp.on.includes(id);
	const hl = $derived(drawn(hover) ? hover : drawn(selected) ? selected : null);
	const select = (id: string) => (selected = selected === id ? null : id);
	// A selection whose line goes away is cleared.
	$effect(() => {
		if (selected && !cmp.on.includes(selected)) untrack(() => (selected = null));
	});
	const win = $derived(windowFor(timeline.slots, range, startMs));
	const inView = $derived(windowDays(timeline.slots, win, timeline.dates));
	$effect(() => {
		if (prefs.showTimeline !== 'on') untrack(() => (startMs = null));
	});
	/** The strip moved or stretched the window: the address changes once it settles. */
	function onwindow(start: number | null, days: number, done: boolean) {
		startMs = start;
		liveRange = days;
		if (done && days !== cmp.range) commit({ ...cmp, range: days });
	}
	/** A range button: with the timeline the window keeps its start; without it, now. */
	function onrange(days: number) {
		liveRange = null;
		hoverT = null;
		if (prefs.showTimeline !== 'on') startMs = null;
		commit({ ...cmp, range: days });
	}

	// --- Locations without a line ---------------------------------------------------------
	/** A row for each location whose forecast hasn't come (or won't). */
	const others = $derived(
		cmp.locs.flatMap((id, i) => {
			const s = snaps[id];
			if (s && s !== 'error') return [];
			const ov = rows?.find((r) => r.id === id);
			const note = !s ? 'Loading…' : ov && ov.run_id == null ? 'No forecast yet' : 'Couldn’t load';
			const slot = cmp.on.indexOf(id);
			return [{ id, name: nameOf(id), slot: slot < 0 ? 10 + i : slot, note }];
		})
	);
	function pick(id: string) {
		if (cmp.locs.includes(id)) commit(removeLocation(cmp, id), true);
		else if (cmp.locs.length < MAX_LOCS) commit(addLocation(cmp, id), true);
	}

	// --- Adding locations ------------------------------------------------------------------
	let adding = $state(false);
	// A location page's Compare button: its location, with the Add list open to pick the rest.
	$effect(() => {
		if (!page.url.searchParams.has('add')) return;
		untrack(() => {
			adding = true;
			go(toQuery(cmp, urlName), true);
		});
	});
	// First visit (nothing in the comparison): tick several, then Compare.
	let draft = $state<string[]>([]);
	function pickDraft(id: string) {
		if (draft.includes(id)) draft = draft.filter((x) => x !== id);
		else if (draft.length < MAX_LOCS) draft = [...draft, id];
	}
	function startCompare() {
		let next = cmp;
		for (const id of draft) next = addLocation(next, id);
		draft = [];
		commit(next, true);
	}
	// Every location's days from the server, so the list can show and rank the metric
	// being compared, over the days the chart shows, at the chosen band.
	let allDays = $state.raw<CompareOut | null>(null);
	$effect(() => {
		void rows; // again when a forecast changes
		getCompareDays(untrack(() => !!allDays))
			.then((d) => (allDays = d))
			.catch(() => {});
	});
	let ranked = $state(false);
	const rankDates = $derived(
		cmp.locs.length && timeline.dates.length
			? timeline.dates.slice(inView.from, inView.to + 1)
			: null
	);
	const addSummary = (id: string) => {
		const b = allDays?.rows.find((r) => r.id === id)?.bands;
		const band = b?.find((x) => x.band === cmp.band) ?? b?.[1] ?? b?.[0];
		return band ? daysSummary(band.days, rankDates) : null;
	};
	const addStatTitle = $derived(
		`${{ snow: 'Snow', temp: 'High/low', wind: 'Top gust', cloud: 'Average cloud', fl: 'Lowest freezing level', slr: 'Average ratio' }[cmp.metric]}, ${rankDates ? 'the days the chart shows' : 'next 5 days'}, ${{ base: 'base', mid: 'mid', summit: 'summit' }[cmp.band]}`
	);
	const addItems = $derived.by<AddItem[]>(() => {
		const items = (rows ?? []).map((r) => {
			const s = addSummary(r.id);
			return {
				id: r.id,
				name: r.name,
				region: r.region,
				kind: r.kind,
				stat: s ? summaryText(s, cmp.metric, prefs.units) : snow(r.next5_cm, prefs.units),
				ready: r.run_id != null,
				score: rankValue(s, cmp.metric)
			};
		});
		return ranked ? rankOrder(items, (it) => it.score, cmp.metric) : items;
	});
	const addRank = $derived({
		label: RANK[cmp.metric].label,
		on: ranked,
		ontoggle: () => (ranked = !ranked)
	});

	// --- Groups ------------------------------------------------------------------------------
	let groupsOpen = $state(false);
	const same = (a: string, b: string) => a.toLocaleLowerCase() === b.toLocaleLowerCase();
	function openGroup(g: Group) {
		groupsOpen = false;
		startMs = null;
		hoverT = null;
		go(toQuery(g, g.name), false);
	}
	function newComparison() {
		groupsOpen = false;
		startMs = null;
		hoverT = null;
		go(toQuery(emptyComparison()), false);
	}
	function renameOne(from: string, to: string): string | null {
		const r = renameGroup(prefs.compareGroups, from, to);
		if (r.error)
			return r.error === 'exists' ? 'You already have a group with that name.' : 'Give it a name.';
		prefs.setCompareGroups(r.groups);
		if (group && same(group.name, from)) go(toQuery(cmp, r.name), true);
		return null;
	}
	function deleteOne(name: string) {
		const r = removeGroup(prefs.compareGroups, name);
		const removed = r.removed;
		if (!removed) return;
		const wasOpen = !!group && same(group.name, name);
		prefs.setCompareGroups(r.groups);
		if (wasOpen) go(toQuery(cmp, null), true);
		toast(`Deleted “${removed.group.name}”.`, {
			label: 'Undo',
			run: () => {
				prefs.setCompareGroups(restoreGroup(prefs.compareGroups, removed));
				if (wasOpen) go(toQuery(removed.group, removed.group.name), true);
			}
		});
	}

	let saving = $state(false);
	let saveName = $state('');
	let saveErr = $state<string | null>(null);
	function startSave() {
		saveName = urlName ?? '';
		saveErr = null;
		saving = true;
	}
	function doSave(e: SubmitEvent) {
		e.preventDefault();
		const r = addGroup(prefs.compareGroups, saveName, cmp);
		if (r.error) {
			saveErr = {
				name: 'Give the group a name.',
				exists: 'You already have a group with that name.',
				full: `This browser keeps ${MAX_GROUPS} groups at most. Delete one first.`
			}[r.error];
			return;
		}
		const n = cleanName(saveName);
		prefs.setCompareGroups(r.groups);
		saving = false;
		go(toQuery(cmp, n), true);
		toast(`Saved “${n}”.`);
	}

	// --- Share and Copy link ------------------------------------------------------------
	const shareTitle = $derived(group?.name ?? urlName ?? 'Compare');

	async function copyLink() {
		const url = `${location.origin}${resolve(`/compare?${toQuery(cmp, group?.name ?? urlName)}`)}`;
		try {
			if (viewport.phone && navigator.share) {
				await navigator.share({ title: `${group?.name ?? 'Compare'} · Snow Watch`, url });
				return;
			}
			await navigator.clipboard.writeText(url);
			toast('Link copied. Open it on another device to see this comparison there.');
		} catch (e) {
			if ((e as DOMException)?.name !== 'AbortError') toast('Couldn’t copy the link.');
		}
	}

	// --- A short note at the foot of the screen ------------------------------------------
	let note = $state<{ text: string; action?: { label: string; run: () => void } } | null>(null);
	let noteTimer: ReturnType<typeof setTimeout> | undefined;
	function toast(text: string, action?: { label: string; run: () => void }) {
		clearTimeout(noteTimer);
		note = { text, action };
		noteTimer = setTimeout(() => (note = null), action ? 7000 : 4000);
	}
	$effect(() => () => clearTimeout(noteTimer));
</script>

<svelte:head><title>Compare · Snow Watch</title></svelte:head>

<header class="head">
	<h1>
		<button class="gpill" onclick={() => (groupsOpen = true)} aria-haspopup="dialog" title="Groups">
			<span class="gname">{shareTitle}</span>
			<svg class="chev" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"
				><path d="M6 9l6 6 6-6" /></svg
			>
		</button>
	</h1>
	{#if cmp.locs.length}
		<div class="acts">
			<!-- Saved, it opens the groups, where it can be renamed or deleted. -->
			<button
				class="act glass"
				class:saved={!!group}
				onclick={() => (group ? (groupsOpen = true) : startSave())}
				aria-label={group ? 'Saved group' : urlName ? 'Save group' : 'Save as group'}
				title={group ? 'Saved' : 'Save'}
			>
				<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"
					><path d="M7 4h10a1 1 0 0 1 1 1v15l-6-4.5L6 20V5a1 1 0 0 1 1-1z" /></svg
				>
				<span>{group ? 'Saved' : 'Save'}</span>
			</button>
			<button
				class="act glass"
				onclick={() => (adding = true)}
				aria-label="Change locations"
				aria-haspopup="dialog"
				title="Locations"
			>
				<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"
					><path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z" /><circle
						cx="12"
						cy="10"
						r="2.2"
					/></svg
				>
				<span>Locations</span>
			</button>
			<ShareButton
				label="Share this comparison"
				filename={slug(`${shareTitle} ${METRIC_NAMES[cmp.metric].long} ${cmp.range} day`)}
				options={linkOption}
				render={(shape) =>
					paint(shape, (ctx, p) =>
						drawCompareCard(
							ctx,
							shape,
							{
								title: shareTitle,
								timeline,
								cmp,
								win,
								units: prefs.units,
								selected: drawn(selected) ? selected : null,
								colors: compareColors(),
								total: prefs.snowTotal,
								range
							},
							p
						)
					)}
			/>
		</div>
	{/if}
	<div class="seg glass bands" role="group" use:glide aria-label="Elevation">
		{#each BANDS as b (b)}
			<button aria-pressed={cmp.band === b} onclick={() => commit({ ...cmp, band: b })}
				>{BAND_NAMES[b]}</button
			>
		{/each}
	</div>
</header>

{#snippet linkOption()}
	<button class="btn" onclick={copyLink} aria-label="Copy a link to this comparison">
		<svg class="lk" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"
			><path
				d="M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1"
			/></svg
		>
		Copy link
	</button>
{/snippet}

{#if forecasts.error}
	<ErrorNote message={forecasts.error} onretry={() => forecasts.retry()} />
{:else if !rows}
	<p class="loading glass" aria-live="polite">Loading…</p>
{:else if !cmp.locs.length}
	<section class="card pick">
		<h2>Choose locations to compare</h2>
		<p class="muted">Up to {MAX_LOCS}</p>
		<CompareAdd
			items={addItems}
			picked={draft}
			ontoggle={pickDraft}
			statTitle={addStatTitle}
			rank={addRank}
		/>
		<div class="go">
			<button class="btn" disabled={!draft.length} onclick={startCompare}
				>{draft.length
					? `Compare ${draft.length} ${draft.length === 1 ? 'location' : 'locations'}`
					: 'Compare'}</button
			>
		</div>
	</section>
{:else}
	<section class="card chartcard" aria-label="Comparison">
		<CompareChart
			{timeline}
			{cmp}
			{range}
			units={prefs.units}
			{win}
			bind:hoverT
			{hl}
			{selected}
			onhover={(id) => (hover = id)}
			onselect={select}
			onmetric={(m) => commit({ ...cmp, metric: m })}
			onview={(view) => commit({ ...cmp, view })}
			{onrange}
			{onwindow}
			{others}
			onadd={cmp.locs.length < MAX_LOCS ? () => (adding = true) : undefined}
			href={(id) => resolve('/location/[id]', { id })}
			onopen={() => prefs.setBand(cmp.band)}
			title={shareTitle}
			sub={BAND_NAMES[cmp.band]}
		/>
	</section>
{/if}

{#if adding}
	<Popup title="Locations" sub="Up to {MAX_LOCS}" onclose={() => (adding = false)}>
		<CompareAdd
			items={addItems}
			picked={cmp.locs}
			ontoggle={pick}
			statTitle={addStatTitle}
			rank={addRank}
		/>
		<button class="btn done" onclick={() => (adding = false)}>Done</button>
	</Popup>
{/if}

{#if groupsOpen}
	<Popup title="Groups" onclose={() => (groupsOpen = false)}>
		<CompareGroups
			groups={prefs.compareGroups}
			current={group?.name ?? null}
			{nameOf}
			onopen={openGroup}
			onnew={newComparison}
			onrename={renameOne}
			onmove={(name, by) => prefs.setCompareGroups(moveGroup(prefs.compareGroups, name, by))}
			ondelete={deleteOne}
		/>
	</Popup>
{/if}

{#if saving}
	<Popup title="Save as group" onclose={() => (saving = false)}>
		<form class="saveform" onsubmit={doSave}>
			<label for="group-name">Name</label>
			<!-- svelte-ignore a11y_autofocus -->
			<input
				id="group-name"
				bind:value={saveName}
				maxlength="40"
				placeholder="e.g. Washington touring"
				aria-invalid={saveErr ? 'true' : undefined}
				autofocus
			/>
			<!-- One line, whichever it says, so an error moves nothing. -->
			<p class={saveErr ? 'err' : 'faint'} role={saveErr ? 'alert' : undefined}>
				{saveErr ?? 'This browser only'}
			</p>
			<button class="btn" type="submit">Save</button>
		</form>
	</Popup>
{/if}

{#if note}
	<div class="toast glass" role="status" transition:rise={{ y: 16, base: 'translateX(-50%)' }}>
		<span>{note.text}</span>
		{#if note.action}
			<button
				class="btn small"
				onclick={() => {
					note?.action?.run();
					note = null;
				}}>{note.action.label}</button
			>
		{/if}
	</div>
{/if}

<style>
	/* The comparison's name (a button to the groups), its buttons, and the elevation, all on
	   one row; phones put the elevation on a second. */
	.head {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 26px 4px 12px;
	}
	h1 {
		flex: 1 1 0;
		min-width: 0;
		margin: 0;
		font-size: var(--fs-4xl);
		line-height: 1.15;
	}
	.gpill {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		max-width: 100%;
		padding: 0;
		border: 0;
		background: none;
		font-family: var(--font-num);
		font-size: inherit;
		font-weight: 700;
		letter-spacing: -0.03em;
		line-height: inherit;
		color: var(--text);
		cursor: pointer;
	}
	.gname {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.chev,
	.act svg,
	.lk {
		flex: 0 0 auto;
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.chev {
		color: var(--text-2);
	}
	.acts {
		order: 2;
		display: flex;
		align-items: center;
		gap: 8px;
		flex: none;
	}
	.act,
	.acts :global(.share) {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		gap: 7px;
		height: 40px;
		padding: 0 14px 0 12px;
		border-radius: 999px;
		font-size: var(--fs-sm);
		font-weight: 600;
		color: var(--text);
		white-space: nowrap;
		cursor: pointer;
	}
	.acts :global(.share) {
		border: 1px solid var(--glass-border);
		background: var(--glass);
		box-shadow: var(--glass-shadow);
	}
	/* "Saved" and "Save" take the same room. */
	.act:first-child span {
		min-width: 2.9em;
		text-align: left;
	}
	.act.saved svg {
		fill: currentColor;
		color: var(--accent-ink);
	}
	.bands {
		order: 1;
		flex: none;
	}
	.bands button {
		min-height: 34px;
	}
	.loading {
		display: inline-block;
		padding: 8px 16px;
		border-radius: 999px;
		color: var(--text-2);
	}
	.pick {
		display: grid;
		gap: 4px;
	}
	.pick h2 {
		margin: 0;
	}
	.pick p {
		margin: 0 0 6px;
		font-size: var(--fs-sm);
	}
	/* The Compare button stays in reach while the list scrolls. */
	.go {
		position: sticky;
		bottom: calc(84px + env(safe-area-inset-bottom));
		display: flex;
		justify-content: flex-end;
		padding-top: 8px;
	}
	@media (min-width: 1100px) {
		.go {
			bottom: 16px;
		}
	}
	.go .btn {
		min-height: 44px;
		padding: 0 22px;
	}
	/* The chart's card, padded as the forecast chart's on a location page. */
	.chartcard {
		padding: 18px 20px 16px;
	}
	.done {
		justify-self: end;
	}
	.saveform {
		display: grid;
		gap: 8px;
	}
	.saveform label {
		font-size: var(--fs-sm);
		font-weight: 600;
	}
	.saveform input {
		min-height: 44px;
		padding: 0 14px;
		border: 1px solid var(--border);
		border-radius: 999px;
		background: var(--surface);
		color: var(--text);
		font: inherit;
	}
	.saveform p {
		margin: 0;
		font-size: var(--fs-xs);
	}
	.saveform .btn {
		justify-self: end;
	}
	.err {
		color: var(--warn-ink);
	}
	.toast {
		position: fixed;
		left: 50%;
		bottom: calc(92px + env(safe-area-inset-bottom));
		transform: translateX(-50%);
		z-index: 45;
		width: max-content;
		max-width: calc(100vw - 32px);
		box-sizing: border-box;
		display: flex;
		align-items: center;
		gap: 12px;
		padding: 10px 12px 10px 16px;
		border-radius: 18px;
		font-size: var(--fs-sm);
	}
	@media (min-width: 1100px) {
		.toast {
			bottom: 24px;
		}
	}
	/* Phones: a smaller heading and icon buttons, the band switch on its own line. */
	@media (max-width: 1099px) {
		.act span,
		.acts :global(.share span) {
			display: none;
		}
		.act,
		.acts :global(.share) {
			width: 40px;
			padding: 0;
		}
	}
	@media (max-width: 640px) {
		.head {
			flex-wrap: wrap;
			gap: 6px 8px;
			padding: 0 0 8px;
		}
		h1 {
			font-size: var(--fs-2xl);
		}
		.acts {
			order: 0;
			gap: 6px;
		}
		.bands {
			flex: 1 0 100%;
			box-sizing: border-box;
		}
		.bands button {
			flex: 1 1 0;
		}
		.chartcard {
			padding: 6px 8px 10px;
		}
	}
</style>
