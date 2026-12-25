<!-- One forecast page: a saved location's (routes/location/[id]) or a spot's, a point
     tapped on the map (routes/spot). Desktop and tablet: the name on the sky with its
     conditions, then the sections' tabs and the elevation, the outlook card, and the
     section (Forecast, Confidence, Backcountry, Observed, and Webcams when it has any; keys
     1–5 switch them too). On every screen, once the elevation picker has scrolled away, a
     compact one (numbers only) stays at the top right, or stacked in the empty margin
     beside the page on wide windows. Phones: the name, a "now" pill and the elevation
     numbers, tabs, and the chart first. The sky behind shows this place's weather now.
     A spot (`snap.spot`) has no trend, scorecard or webcams, opens at its own band, and
     says so; the route mounts one per place (keyed), and passes loaders for the rest. -->
<script lang="ts">
	import { untrack, type Snippet } from 'svelte';
	import { safeHref } from '../links';
	import { resolve } from '$app/paths';
	import { prefs, type BandName } from '../prefs.svelte';
	import { crosshair } from '../crosshair.svelte';
	import type {
		AvalancheView,
		Flag,
		NearbyOut,
		PeriodOut,
		Snapshot,
		TrendOut,
		VerificationOut
	} from '../types.gen';
	import {
		converters,
		elevation,
		snow,
		snowNum,
		speed,
		temperature,
		type UnitSystem
	} from '../units';
	import { ENSEMBLE_NAMES } from '../models';
	import { dateOf, dayHour, weekday } from '../time';
	import ForecastChart from '../charts/ForecastChart.svelte';
	import type { Range } from '../charts/forecast';
	import PeriodGrid from './PeriodGrid.svelte';
	import PeriodSheet from '../charts/PeriodSheet.svelte';
	import BandTable from './BandTable.svelte';
	import PressureOutlook from '../charts/PressureOutlook.svelte';
	import BackcountryTab from '../backcountry/BackcountryTab.svelte';
	import ConfidenceTab from '../confidence/ConfidenceTab.svelte';
	import ObservedTab from '../observed/ObservedTab.svelte';
	import WebcamsTab from '../webcams/WebcamsTab.svelte';
	import { centerObservations } from '../webcams';
	import { flagText, flagTitle, isNew } from '../flags';
	import DangerPyramid from '../backcountry/DangerPyramid.svelte';
	import { compass, DANGER_WORDS } from '../conditions';
	import { nextStorm, periodName, startsIn, STORM_CM } from '../storm';
	import ShareButton from '../share/ShareButton.svelte';
	import { paint, slug } from '../share/canvas';
	import { drawDaysCard } from '../share/daysCard';
	import { viewport } from '../viewport.svelte';
	import { sections, SECTION_NAMES, type Section } from '../sections.svelte';
	import { skyState } from '../skystate.svelte';
	import { hourIndex, sceneIcon, skySource } from '../sky';
	import { luminance, skyPaint } from '../skypaint';
	import { colorMode } from '../mode.svelte';
	import Popup from './Popup.svelte';
	import WxIcon from './WxIcon.svelte';
	import DayList from './DayList.svelte';
	import DaySheet from '../charts/DaySheet.svelte';
	import type { LoadState } from '../load';
	import { getMeta } from '../api';
	import { forecasts } from '../forecasts.svelte';
	import { visibleInterval } from '../visibleInterval';
	import { glide } from '../glide';
	import { scrollIntoViewMotion, pop } from '../motion';
	import Roll from './Roll.svelte';
	import { spotTitle } from '../spotname';

	type Load<T> = (fresh: boolean) => Promise<T>;
	interface Props {
		/** The forecast; replaced in place when a newer one comes. */
		snap: Snapshot;
		/** The location's id, or the spot's (`spot-…`): the shell's keys and rail use it. */
		id: string;
		/** A newer copy of the forecast, once the clock runs past its hours. */
		refresh?: () => Promise<Snapshot>;
		/** Each loader is optional: a section without one is hidden or says there's none.
		 *  Asked again while the page is open, `fresh` wants the newest the server has. */
		loadTrend?: Load<TrendOut>;
		loadVerification?: Load<VerificationOut>;
		loadNearby?: Load<NearbyOut>;
		loadAvalanche?: Load<AvalancheView | null>;
		/** The page's loading shape was on screen: the cards take its place where they are,
		 *  rather than rise in. */
		still?: boolean;
		/** A period to open at once (a deep link from the Calendar). */
		openPeriod?: string | null;
		/** Where the map button goes, and the Compare button (none for a spot). */
		mapHref: string;
		compareHref?: string | null;
		/** Extra actions in the header (a spot's "Save as location"). */
		actions?: Snippet;
		/** Where the phone header's back arrow goes: the overview, or the map for a spot. */
		backHref?: string | null;
		backLabel?: string;
	}

	let {
		snap = $bindable(),
		id,
		refresh,
		loadTrend,
		loadVerification,
		loadNearby,
		loadAvalanche,
		still = false,
		openPeriod = null,
		mapHref,
		compareHref = null,
		actions,
		backHref = null,
		backLabel = 'All locations'
	}: Props = $props();
	const spot = $derived(snap.spot ?? null);
	let trend = $state<TrendOut | null>(null);
	let selected = $state<PeriodOut | null>(null);
	let range = $state<Range>(5);
	const phone = $derived(viewport.phone);
	// Phones: a day's hours open as a chart in a popup over the day list.
	let hourlyDay = $state<{ date: string; start: string } | null>(null);
	// Desktop: the day under the pointer in the table (shaded on the chart) and on the
	// chart (lit in the table).
	let tableDate = $state<string | null>(null);
	let chartDate = $state<string | null>(null);
	let avy = $state<AvalancheView | null>(null);
	let scores = $state<VerificationOut | null>(null);

	let nearby = $state<NearbyOut | null>(null);
	// Whether the app's own estimates show (the server's HAZARD_INDEX); on until it says not.
	let graded = $state(true);

	let avyLoad = $state<LoadState>('loading');
	let trendLoad = $state<LoadState>('loading');
	let scoresLoad = $state<LoadState>('loading');
	let nearbyLoad = $state<LoadState>('loading');
	$effect(() => {
		getMeta()
			.then((m) => (graded = m.hazard_index !== false))
			.catch(() => {});
	});

	// A period from the address opens at once (the route mounts a new view for another place).
	$effect(() => {
		const key = openPeriod;
		untrack(() => {
			crosshair.reset();
			if (!key) return;
			const b = snap.bands.find((x) => x.band === prefs.band) ?? snap.bands[1];
			selected = b.periods.find((x) => x.key === key) ?? null;
		});
	});

	// The rest of the page's data, loaded beside the forecast and again with each newer one
	// (`also`: and when this changes), once it's wanted (`when`). What's shown stays until the
	// answer is in, and stays if it fails; with nothing to show, a failure is tried again
	// with the next check of the forecasts. Answers that arrive after the page is gone, or
	// after a later ask, are dropped.
	const made = $derived(snap.generated_at);
	function beside<T>(
		loader: () => Load<T> | undefined,
		show: (v: T) => void,
		state: (s: LoadState) => void,
		{ also, when }: { also?: () => unknown; when?: () => boolean } = {}
	) {
		let have = false;
		let failed = false;
		let turn = 0;
		const ask = () => {
			const load = loader();
			if (!load) return state('ready');
			const mine = ++turn;
			failed = false;
			load(have).then(
				(v) => {
					if (mine !== turn) return;
					have = true;
					show(v);
					state('ready');
				},
				() => {
					if (mine !== turn || have) return;
					failed = true;
					state('error');
				}
			);
		};
		$effect(() => {
			void made;
			also?.();
			if (when && !when()) return;
			untrack(ask);
			return () => turn++;
		});
		$effect(() => {
			void forecasts.checks;
			if (failed) untrack(ask);
		});
	}
	// Stations report every hour, between forecasts too.
	let halfHours = $state(0);
	$effect(() => visibleInterval(() => halfHours++, 30 * 60_000));
	// The trend and the scorecard show only on Confidence, which most visits never open: they
	// load once it's opened, or its tab is pointed at.
	let confidence = $state(false);
	$effect(() => {
		if (sections.tab === 'confidence') confidence = true;
	});
	beside(
		() => loadTrend,
		(t) => (trend = t),
		(l) => (trendLoad = l),
		{ when: () => confidence }
	);
	beside(
		() => loadVerification,
		(v) => (scores = v),
		(l) => (scoresLoad = l),
		{ when: () => confidence }
	);
	beside(
		() => loadNearby,
		(n) => (nearby = n),
		(l) => (nearbyLoad = l),
		{ also: () => halfHours }
	);
	// A rating is hidden once it expires, so it's looked at again with every check.
	beside(
		() => loadAvalanche,
		(v) => (avy = v),
		(l) => (avyLoad = l),
		{ also: () => forecasts.checks }
	);

	// Webcams where the owner added some (on the Manage page), where recent field reports
	// nearby have photos, or where the avalanche center's observations are linked. The
	// forecast says which, so the tab is there from the start; one from before it did waits
	// for the reports and the bulletin. Never for a spot.
	const webcamsTab = $derived.by(() => {
		const at = snap.location;
		if (spot) return false;
		if (at.webcams?.length) return true;
		if (at.photos == null) return !!nearby?.photo_reports?.length || !!centerObservations(avy?.doc);
		return at.photos || !!centerObservations({ provider: 'nac', center_id: at.avy_center });
	});
	const tabs = $derived<Section[]>([
		...(snap.location.kind === 'backcountry'
			? (['forecast', 'backcountry', 'confidence', 'observed'] as const)
			: (['forecast', 'confidence', 'backcountry', 'observed'] as const)),
		...(webcamsTab ? (['webcams'] as const) : [])
	]);
	// Webcams open, then a location without any: back to its forecast.
	$effect(() => {
		if (!tabs.includes(sections.tab)) sections.tab = 'forecast';
	});
	// The rail shows this location's sections; the sky shows its weather now.
	$effect(() => {
		sections.id = id;
		sections.list = tabs;
		// Once the clock runs past the forecast's hours, quietly fetch a newer one.
		skyState.open(skySource(snap), () =>
			(refresh?.() ?? Promise.reject(new Error('no refresh')))
				.then((s) => (snap = s))
				.catch(() => {})
		);
	});
	$effect(() => () => {
		sections.id = null;
		sections.list = [];
		skyState.open(null);
	});
	const tab = $derived(sections.tab);
	/** Arrows, Home and End move along the sections' tabs, opening each. */
	function tabKey(e: KeyboardEvent & { currentTarget: HTMLElement }) {
		if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
		const at = tabs.indexOf(tab);
		const n = tabs.length;
		const to = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: n - 1 }[e.key];
		if (to === undefined) return;
		e.preventDefault();
		const next = (to + n) % n;
		sections.tab = tabs[next];
		(e.currentTarget.parentElement?.children[next] as HTMLElement | undefined)?.focus();
	}
	// Switching section (keys 1–5) from further down: back up to the tabs, so the new
	// section starts at its top rather than somewhere in its middle.
	let toolsEl = $state<HTMLElement>();
	let lastTab: Section | null = null;
	$effect(() => {
		const t = tab;
		if (lastTab && lastTab !== t && toolsEl && toolsEl.getBoundingClientRect().top < 0)
			scrollIntoViewMotion(toolsEl, { block: 'start' });
		lastTab = t;
	});
	const MAP_ICON = 'M9 4L3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14';
	// Two lines on a pair of axes, as on the Compare tab.
	const COMPARE_ICON = 'M4 4v16h16M7 15l4-5 3 3 5-6M7 9l4 3 3-2 5 5';
	// A spot shows only its own elevation, the band holding the point (the others are
	// still made, for the Backcountry outlook's snow up high and rain lower down); a
	// location, the band chosen for saved locations.
	const chosenBand = $derived(spot ? spot.band : prefs.band);
	const setBand = (b: string) => prefs.setBand(b as BandName);
	const band = $derived(snap.bands.find((b) => b.band === chosenBand) ?? snap.bands[1]);
	// The elevations the charts mark (the freezing-level view's lines): a spot's only.
	const chartBands = $derived(spot ? [band] : snap.bands);
	const units = $derived<UnitSystem>(prefs.units);
	// A spot's name words its distance from the peak in the viewer's units.
	const title = $derived(spot ? spotTitle(snap, units) : snap.location.name);
	const backcountry = $derived(snap?.location.kind === 'backcountry');
	const c = $derived(converters(units));
	const storm = $derived(band ? nextStorm(band.periods) : null);
	// The hour holding "now", for the current conditions: it follows the clock, like the sky.
	const nowAt = $derived(band && snap ? hourIndex(band.hourly, skyState.timeOf(snap)) : 0);
	const sky = $derived(skyState.current);
	// The pill's swatch: the backdrop's colours for this sky, with light lines when dark.
	const dotPaint = $derived(skyPaint(sky, colorMode.dark));
	const dotBg = $derived(`linear-gradient(180deg, ${dotPaint.k1}, ${dotPaint.k3})`);
	const dotLight = $derived(luminance(dotPaint.k2) < 0.2);
	// Open the period details for a time picked on the chart.
	const pickTime = (t: string) => {
		if (!band) return;
		const at = Date.parse(t);
		selected =
			band.periods.find(
				(p) => Date.parse(p.start) <= at && at < Date.parse(p.start) + p.hours * 3600e3
			) ?? null;
	};
	// Flags for "Heads up", plus avalanche danger 4+ while the center's rating is current.
	const headsUp = $derived.by(() => {
		const out: Flag[] = (snap?.flags ?? []).filter((f) => f.type !== 'best_day');
		if (avy?.status === 'current' && (avy.today_max ?? 0) >= 4)
			out.unshift({ type: 'avalanche_danger', severity: 'warning', value: avy.today_max });
		return out;
	});
	/** The open period as a newer forecast has it, once one has been swapped in. */
	const period = $derived(
		selected && (band.periods.find((p) => p.key === selected!.key) ?? selected)
	);
	const selectedDay = $derived(
		period?.kind === 'day' ? ((snap?.days ?? []).find((d) => d.date === period.date) ?? null) : null
	);
	// Day by day as an image: as many days as the chart shows (at least 3), up to the data.
	const SHARE_DAYS = [3, 5, 7, 10, 16] as const;
	const daysAvailable = $derived(new Set((band?.periods ?? []).map((p) => p.date)).size);
	const shareDayChoices = $derived(SHARE_DAYS.filter((n) => n <= Math.max(3, daysAvailable)));
	let shareDaysPick = $state<number | null>(null);
	const shareDays = $derived(
		shareDaysPick ??
			shareDayChoices.find((n) => n >= range) ??
			shareDayChoices[shareDayChoices.length - 1] ??
			5
	);
	// Elevation buttons on a phone: just the number, so long band names never crowd them.
	const elevNum = (m: number) => elevation(m, units).replace(/\s*(ft|m)$/, '');
	const place = $derived(
		snap ? { name: title, region: snap.location.region, generatedAt: snap.generated_at } : null
	);
	const updated = $derived(
		snap
			? new Date(snap.generated_at).toLocaleString('en-US', {
					weekday: 'short',
					hour: 'numeric',
					minute: '2-digit'
				})
			: ''
	);
	// Phones: the conditions pill is an icon and the temperature; a tap shows the words.
	const nowTemp = $derived(band ? temperature(band.hourly.temp_c[nowAt], units) : '');
	const wxLine = $derived(
		band ? `${sky.label} · ${nowTemp} · ${band.label} · updated ${updated}` : ''
	);
	let wxOpen = $state(false);
	let pillwrap = $state<HTMLElement>();
	$effect(() => {
		if (!wxOpen) return;
		const away = (e: PointerEvent) => {
			if (!pillwrap?.contains(e.target as Node)) wxOpen = false;
		};
		const esc = (e: KeyboardEvent) => e.key === 'Escape' && (wxOpen = false);
		window.addEventListener('pointerdown', away);
		window.addEventListener('keydown', esc);
		return () => {
			window.removeEventListener('pointerdown', away);
			window.removeEventListener('keydown', esc);
		};
	});
	// A spot: its coordinates, and which band holds it.
	const coords = $derived(
		spot
			? `${Math.abs(spot.lat).toFixed(3)}° ${spot.lat >= 0 ? 'N' : 'S'}, ${Math.abs(spot.lon).toFixed(3)}° ${spot.lon >= 0 ? 'E' : 'W'}`
			: ''
	);
	const placeLine = $derived(spot ? coords : snap.location.region);
	const avyRated = $derived(avy?.status === 'current' && !!avy.today_max);
	const avyCenter = $derived(avy?.doc?.center ?? null);
	const alerts = $derived(snap.alerts ?? []);
	const alertLead = $derived(alerts[0] ?? null);
	let alertsOpen = $state(false);
	const next5 = $derived(band?.windows['next5'] ?? null);

	/** The cards that take the loading shape's place don't rise in; other sections' still do. */
	function inPlace(node: HTMLElement) {
		if (still)
			for (const c of node.querySelectorAll<HTMLElement>('.card')) c.style.animation = 'none';
	}

	// Once the page's elevation picker has scrolled away, the compact one slides in.
	let stuck = $state(false);
	function watchStuck(node: HTMLElement, top = 0) {
		if (typeof IntersectionObserver === 'undefined') return;
		const io = new IntersectionObserver(([e]) => (stuck = !e.isIntersecting), {
			rootMargin: `-${top}px 0px 0px 0px`
		});
		io.observe(node);
		return { destroy: () => io.disconnect() };
	}
</script>

{#snippet spotNote()}
	{#if spot && phone}
		<p class="spotnote">
			<span class="num">{coords}</span>
		</p>
	{/if}
{/snippet}

{#snippet shareDaysBtn()}
	{#if place && band}
		<ShareButton
			iconOnly
			label="Share day by day"
			filename={slug(`${place.name} day by day ${shareDays} days`)}
			render={(shape) =>
				paint(shape, (ctx, p) =>
					drawDaysCard(ctx, shape, { ...place, band, units, days: shareDays }, p)
				)}
		>
			{#snippet options()}
				<div class="seg" role="group" aria-label="Days to share" use:glide>
					{#each shareDayChoices as n (n)}
						<button aria-pressed={shareDays === n} onclick={() => (shareDaysPick = n)}>
							{n} days
						</button>
					{/each}
				</div>
			{/snippet}
		</ShareButton>
	{/if}
{/snippet}

{#snippet headsUpCard()}
	{#if snap && headsUp.length}
		<section class="card heads">
			<h2>Heads up</h2>
			<ul>
				{#each headsUp as f, i (i)}
					<li class={f.severity}>
						<span>
							<strong>{flagTitle(f)}</strong>{#if isNew(f, snap.run_id)}<span class="new">
									New
								</span>{/if}
						</span>
						<span class="muted">{flagText(f, units)}</span>
					</li>
				{/each}
			</ul>
		</section>
	{/if}
{/snippet}

<!-- Desktop and tablet: the next days, the next storm, now and the avalanche danger. -->
{#snippet outlookCard()}
	{#if band}
		<section class="card outlook" aria-label="Outlook">
			<div>
				<span class="eyebrow">Next 5 days</span>
				<span class="big num">
					<Roll value={next5?.snow_cm} format={(v) => snowNum(v, units)} fromZero /><small>
						{c.snowUnit}
					</small>
				</span>
				{#if next5?.ens}
					<span class="small muted">
						{snowNum(next5.ens.p10, units)}–{snowNum(next5.ens.p90, units)}
						{c.snowUnit} likely{next5.ens.estimated ? ' (est.)' : ''}
					</span>
				{/if}
				<span class="small muted">
					<span class="nw">Days 6–10: {snow(band.windows['d6_10'].snow_cm, units)}</span> ·
					<span class="nw">last 24 h: {snow(band.stats.last24_cm, units)}</span>
				</span>
			</div>
			<div class="stormcell">
				<span class="eyebrow">Next storm</span>
				{#if storm}
					<span class="big num">
						<Roll value={storm.total_cm} format={(v) => snowNum(v, units)} fromZero /><small>
							{c.snowUnit}
						</small>
					</span>
					<span
						class="small"
						title="{periodName(storm.first)}{storm.periods > 1
							? ` → ${periodName(storm.last)}`
							: ''} · {startsIn(dateOf(snap.now), storm.first)}"
					>
						<strong>
							<span class="nw">
								{periodName(storm.first)}
							</span>{#if storm.periods > 1}&#32;→&#32;<span class="nw">
									{periodName(storm.last)}
								</span>{/if}
						</strong>
						· <span class="nw">{startsIn(dateOf(snap.now), storm.first)}</span>
					</span>
					<span
						class="small muted"
						title="Heaviest {periodName(storm.peak)}: {snow(
							storm.peak.snow_cm,
							units
						)}{storm.snow_level_min_m !== null
							? ` · snow level ${elevation(storm.snow_level_min_m, units)}`
							: ''}"
					>
						<span class="nw">
							Heaviest {periodName(storm.peak)}: {snow(storm.peak.snow_cm, units)}
						</span>{#if storm.snow_level_min_m !== null}&nbsp;·&#32;<span class="nw">
								snow level {elevation(storm.snow_level_min_m, units)}
							</span>{/if}
					</span>
				{:else}
					<span class="big quiet">Quiet</span>
					<span class="small muted">No storm of {snow(STORM_CM, units)}+ in sight</span>
				{/if}
			</div>
			<div>
				<span class="eyebrow">Now</span>
				<span class="big num">{temperature(band.hourly.temp_c[nowAt], units)}</span>
				<span class="small muted">
					{compass(band.hourly.wdir[nowAt])}
					{speed(band.hourly.wind_kmh[nowAt], units)}, gusts {speed(
						band.hourly.gust_kmh[nowAt],
						units
					)}
				</span>
				<span class="small muted">Freezing level {elevation(band.hourly.fl_m[nowAt], units)}</span>
			</div>
			<div>
				<span class="eyebrow">Avalanche</span>
				{#if avyLoad === 'loading'}
					<span class="big faint">…</span>
				{:else if avyRated && avy?.today_max}
					<span class="avyval">
						<span class="danger d{avy.today_max}">
							{avy.today_max} · {DANGER_WORDS[avy.today_max] ?? ''}
						</span>
					</span>
					<span class="small muted">{avyCenter ?? 'Avalanche center'} · today’s highest</span>
				{:else}
					<span class="big quiet">No rating</span>
					<span class="small muted">
						{avyCenter
							? `${avyCenter}${avy?.doc?.off_season ? ' · off season' : ''}`
							: 'None published right now'}
					</span>
				{/if}
			</div>
		</section>
	{/if}
{/snippet}

{#snippet elevationsCard()}
	{#if !spot}
		<section class="card">
			<h2>Base, mid and summit</h2>
			<BandTable bands={snap.bands} {units} />
		</section>
	{/if}
{/snippet}

{#snippet pressureCard()}
	{#if snap?.pressure?.days.length && band}
		<section class="card" aria-label="Air pressure">
			<h2>Air pressure</h2>
			<PressureOutlook pressure={snap.pressure} bands={snap.bands} {band} {units} />
		</section>
	{/if}
{/snippet}

{#snippet aboutCard()}
	{#if snap && band}
		<section class="card about">
			<h2>About this forecast</h2>
			<dl class="facts">
				<div>
					<dt>Models</dt>
					<dd class="num">{snap.models.length}</dd>
				</div>
				<div>
					<dt>Ensemble runs</dt>
					<dd class="num">{Object.values(snap.ensembles).reduce((a, n) => a + n, 0)}</dd>
				</div>
				<div>
					<dt>Snow ratio</dt>
					<dd>{snap.depth_method === 'slr' ? 'By temp' : '7:1'}</dd>
				</div>
			</dl>
			<details class="how">
				<summary>How it's made</summary>
				<p>
					Snow is the median of {snap.models.length} weather models, switching to the ensemble mean
					{#if snap.basis_switch}from {weekday(dateOf(snap.basis_switch))}{/if}
					when fewer than three models still run. Ranges come from
					{Object.entries(snap.ensembles)
						.map(([s, n]) => `${ENSEMBLE_NAMES[s] ?? s} (${n})`)
						.join(', ') || 'no ensembles'}.
				</p>
				{#if snap.depth_method === 'slr'}
					<p>
						Snow totals turn the models' snow water into depth with a ratio from the temperature
						while it snows (8:1 near freezing, up to 17:1 in the cold), so a cold storm reads deeper
						than the models' own 7:1 snowfall{#if band.windows['next5'].snow_cm_raw !== null && band.windows['next5'].snow_cm_raw !== band.windows['next5'].snow_cm}
							(next 5 days at 7:1: {snow(band.windows['next5'].snow_cm_raw, units)}){/if}.
					</p>
				{:else}
					<p>Snow totals are the models' own snowfall, at a fixed 7:1 snow-to-water ratio.</p>
				{/if}
			</details>
			{#if Object.keys(snap.location.links).length}
				<h3>Links</h3>
				<ul class="links">
					{#each Object.entries(snap.location.links) as [name, url] (name)}
						<!-- External site: resolve() is only for routes in this app. -->
						<li>
							<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
							<a href={safeHref(url)} rel="noopener noreferrer" target="_blank">{name}</a>
						</li>
					{/each}
				</ul>
			{/if}
		</section>
	{/if}
{/snippet}

{#if band}
	{#if phone}
		<!-- The map and Compare links come resolved from the route. -->
		<!-- eslint-disable svelte/no-navigation-without-resolve -->
		<header class="mhead">
			<a class="mback glass" href={backHref ?? resolve('/')} aria-label={backLabel}>
				<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
					<path d="M15 5l-7 7 7 7" />
				</svg>
			</a>
			<h1 class:long={!!spot}>{title}</h1>
			<a
				class="mmap glass"
				href={mapHref}
				aria-label="View {title} on the map"
				title="View on the map"
			>
				<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
					<path d={MAP_ICON} />
				</svg>
			</a>
			{#if compareHref}
				<a
					class="mmap glass"
					href={compareHref}
					aria-label="Compare {title} with other locations"
					title="Compare with other locations"
				>
					<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
						<path d={COMPARE_ICON} />
					</svg>
				</a>
			{/if}
		</header>
		<!-- eslint-enable svelte/no-navigation-without-resolve -->
		{@render spotNote()}
		{#if actions}<div class="mactions">{@render actions()}</div>{/if}
		<div class="mrow">
			<span class="pillwrap" bind:this={pillwrap}>
				<button
					class="pill glass wxpill"
					aria-label={wxLine}
					aria-expanded={wxOpen}
					aria-controls="wxpop"
					title={wxLine}
					onclick={() => (wxOpen = !wxOpen)}
				>
					<span
						class="skydot"
						class:inklight={dotLight}
						style:background={dotBg}
						data-weather={sky.weather}
					>
						<WxIcon icon={sceneIcon(sky)} size={15} label={sky.label} />
					</span>
					<span class="ptemp num">{nowTemp}</span>
				</button>
				{#if wxOpen}
					<span
						class="wxpop glass"
						id="wxpop"
						role="status"
						transition:pop={{ origin: 'top left', y: -4, scale: 0.9 }}
					>
						{wxLine}
					</span>
				{/if}
			</span>
			{#if spot}
				<p class="glass spotelev small" title="The terrain's elevation where you tapped">
					<span class="bn">This spot</span><span class="be num">
						{elevation(band.elev_m, units)}
					</span>
				</p>
			{:else}
				<div class="seg glass elevs" role="group" use:glide aria-label="Elevation, {c.heightUnit}">
					{#each snap.bands as b (b.band)}
						<button
							class="num"
							aria-pressed={band.band === b.band}
							aria-label="{b.label}, {elevation(b.elev_m, units)}"
							onclick={() => setBand(b.band)}
						>
							{elevNum(b.elev_m)}
						</button>
					{/each}
				</div>
			{/if}
		</div>
		{#if !spot}{@render elevBand()}{/if}
	{:else}
		<!-- eslint-disable svelte/no-navigation-without-resolve -->
		<header class="lhead">
			<div class="title">
				<!-- Tablets have no rail: a back button beside the name, as on phones. -->
				<div class="titlerow">
					{#if viewport.tablet}
						<a class="mback glass" href={backHref ?? resolve('/')} aria-label={backLabel}>
							<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
								<path d="M15 5l-7 7 7 7" />
							</svg>
						</a>
					{/if}
					<h1>{title}</h1>
				</div>
				<div class="pills">
					<span class="pill glass" title="{placeLine} · {sky.label} now">
						<span
							class="skydot"
							class:inklight={dotLight}
							style:background={dotBg}
							data-weather={sky.weather}
							aria-hidden="true"
						>
							<WxIcon icon={sceneIcon(sky)} size={14} label={sky.label} />
						</span>
						<span class="ptxt">{placeLine} · {sky.label} now</span>
					</span>
					<span class="pill glass faintpill" title="Updated {updated}">
						<span class="ptxt">Updated {updated}</span>
					</span>
					<a
						class="pill glass maplink"
						href={mapHref}
						aria-label="View {title} on the map"
						title="View on the map"
					>
						<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
							<path d={MAP_ICON} />
						</svg>
						Map
					</a>
					{#if compareHref}
						<a
							class="pill glass maplink"
							href={compareHref}
							aria-label="Compare {title} with other locations"
							title="Compare with other locations"
						>
							<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
								<path d={COMPARE_ICON} />
							</svg>
							Compare
						</a>
					{/if}
					{@render actions?.()}
				</div>
				{@render spotNote()}
			</div>
		</header>
		<!-- eslint-enable svelte/no-navigation-without-resolve -->
		<!-- Which section and which elevation: two pills that scroll with the page. -->
		<div class="ltools" class:place={!spot} bind:this={toolsEl}>
			{@render sectionTabs()}
			{#if spot}
				<p class="glass spotelev" title="The terrain's elevation where you tapped">
					<span class="bn">This spot</span><span class="be num">
						{elevation(band.elev_m, units)}
					</span>
				</p>
			{:else}
				<div class="seg glass elev" role="group" aria-label="Elevation" use:glide>
					{#each snap.bands as b (b.band)}
						<button aria-pressed={band.band === b.band} onclick={() => setBand(b.band)}>
							<span class="bn">{b.label}</span><span class="be num">
								{elevation(b.elev_m, units)}
							</span>
						</button>
					{/each}
				</div>
			{/if}
		</div>
		{#if !spot}{@render elevBand()}{/if}
	{/if}

	<!-- One line whatever is in force; a tap has the words. -->
	{#if alertLead}
		<button class="alert" onclick={() => (alertsOpen = true)}>
			<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
				<path d="M12 4L2.5 20h19L12 4zM12 10v4.5M12 17.4v.1" />
			</svg>
			<span class="atxt">
				<strong>{alertLead.event ?? alertLead.headline}</strong>{#if alertLead.ends}<span>
						&nbsp;· until {dayHour(alertLead.ends)}
					</span>{/if}
			</span>
			{#if alerts.length > 1}<span class="amore num">+{alerts.length - 1}</span>{/if}
			<svg class="ago" viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
				<path d="M9 5l7 7-7 7" />
			</svg>
		</button>
	{/if}

	<!-- The compact elevation picker (numbers only), once the page's own has scrolled away:
	     at the top right of the page, or stacked in the empty margin on wide windows. It
	     takes no room in the page; only the pill itself takes clicks. -->
	{#snippet elevBand()}
		<div class="stuckmark" use:watchStuck aria-hidden="true"></div>
		<div class="bandwrap">
			<div class="band" class:shown={stuck} inert={!stuck}>
				<div class="seg glass elevs" role="group" use:glide aria-label="Elevation, {c.heightUnit}">
					{#each snap!.bands as b (b.band)}
						<button
							class="num"
							aria-pressed={band!.band === b.band}
							aria-label="{b.label}, {elevation(b.elev_m, units)}"
							title="{b.label}, {elevation(b.elev_m, units)}"
							onclick={() => setBand(b.band)}
						>
							{elevNum(b.elev_m)}
						</button>
					{/each}
				</div>
			</div>
		</div>
	{/snippet}
	{#snippet sectionTabs()}
		<div
			class="tabs"
			class:under={phone}
			role="tablist"
			aria-label="Sections"
			use:glide={phone ? 'line' : 'pill'}
		>
			{#each tabs as t, i (t)}
				<button
					role="tab"
					id="tab-{t}"
					aria-controls="section"
					aria-selected={tab === t}
					tabindex={tab === t ? 0 : -1}
					onkeydown={tabKey}
					title={phone ? undefined : `${SECTION_NAMES[t]} (${i + 1})`}
					onpointerenter={() => (confidence ||= t === 'confidence')}
					onclick={() => (sections.tab = t)}
				>
					{SECTION_NAMES[t]}
				</button>
			{/each}
		</div>
	{/snippet}
	<!-- Phones: the tabs sit above the section (desktops and tablets have them in the
	     toolbar under the name). -->
	{#if phone}{@render sectionTabs()}{/if}

	<!-- The alert's row, for the charts' height (ForecastChart's --plot-h). -->
	<div
		class="tabbody"
		id="section"
		role="tabpanel"
		aria-labelledby="tab-{tab}"
		style:--alert-h={alertLead ? 'var(--alert-row)' : '0px'}
		use:inPlace
	>
		{#if tab === 'forecast'}
			<div class="stackcol">
				{#if phone}
					<section class="card chartcard">
						<ForecastChart
							{band}
							bands={chartBands}
							{units}
							bind:range
							place={place ?? undefined}
							sky={snap.sky}
							skyBands={snap.bands}
						/>
					</section>
					{#if backcountry}
						<section class="card thin">
							<DangerPyramid
								view={avy}
								tz={snap.location.tz}
								today={dateOf(snap.now)}
								load={avyLoad}
								compact
							/>
						</section>
					{/if}
					<section class="card mout" aria-label="Outlook">
						<div>
							<span class="eyebrow">Next 5 days</span>
							<span class="mnum num">
								<Roll value={next5?.snow_cm} format={(v) => snowNum(v, units)} fromZero /><small>
									{c.snowUnit}
								</small>
							</span>
							{#if next5?.ens}
								<span class="faint msub">
									{snowNum(next5.ens.p10, units)}–{snowNum(next5.ens.p90, units)} likely{next5.ens
										.estimated
										? ' (est.)'
										: ''}
								</span>
							{/if}
						</div>
						<div class="mstorm">
							<span class="eyebrow">Next storm</span>
							{#if storm}
								<span class="mnum num">
									<Roll value={storm.total_cm} format={(v) => snowNum(v, units)} fromZero /><small>
										{c.snowUnit}
									</small>
								</span>
								<span class="msub">{startsIn(dateOf(snap.now), storm.first)}</span>
							{:else}
								<span class="mnum quiet">Quiet</span>
								<span class="faint msub">none in sight</span>
							{/if}
						</div>
						<div>
							<span class="eyebrow">Now</span>
							<span class="mnum num">{temperature(band.hourly.temp_c[nowAt], units)}</span>
							<span class="faint msub">
								{compass(band.hourly.wdir[nowAt])}
								{speed(band.hourly.wind_kmh[nowAt], units)}
							</span>
						</div>
					</section>
					<section class="card">
						<div class="cardhead">
							<h2>Day by day</h2>
							{@render shareDaysBtn()}
						</div>
						<DayList
							periods={band.periods}
							hourly={band.hourly}
							{units}
							onperiod={(p) => (selected = p)}
							onhourly={(date, start) => (hourlyDay = { date, start })}
						/>
					</section>
					{@render elevationsCard()}
					{@render pressureCard()}
					{@render headsUpCard()}
					{@render aboutCard()}
				{:else}
					{#if backcountry}
						<section class="card thin">
							<DangerPyramid
								view={avy}
								tz={snap.location.tz}
								today={dateOf(snap.now)}
								load={avyLoad}
								compact
							/>
						</section>
					{/if}
					<section class="card chartcard">
						<ForecastChart
							{band}
							bands={chartBands}
							{units}
							sky={snap.sky}
							skyBands={snap.bands}
							onpick={pickTime}
							bind:range
							place={place ?? undefined}
							shadeDate={tableDate}
							onhoverdate={(d) => (chartDate = d)}
						/>
					</section>
					{@render outlookCard()}
					<section class="card">
						<div class="cardhead">
							<h2>Day by day</h2>
							{@render shareDaysBtn()}
						</div>
						<PeriodGrid
							periods={band.periods}
							hourly={band.hourly}
							days={snap.days ?? []}
							{units}
							onselect={(p) => (selected = p)}
							focusDate={chartDate}
							onhoverdate={(d) => (tableDate = d)}
						/>
					</section>
					{@render elevationsCard()}
					{@render pressureCard()}
					<div class="extras">
						{@render headsUpCard()}
						{@render aboutCard()}
					</div>
				{/if}
			</div>
		{:else if tab === 'confidence'}
			<ConfidenceTab
				{snap}
				{band}
				{trend}
				{trendLoad}
				{scores}
				{scoresLoad}
				{units}
				history={!spot}
			/>
		{:else if tab === 'backcountry'}
			<BackcountryTab {snap} {avy} {units} {avyLoad} {graded} {nearby} {nearbyLoad} />
		{:else if tab === 'webcams'}
			<WebcamsTab
				cams={snap.location.webcams ?? []}
				{nearby}
				{units}
				tz={snap.location.tz}
				avy={avy?.doc ?? null}
				name={title}
			/>
		{:else}
			<ObservedTab
				{snap}
				{band}
				{nearby}
				waiting={nearbyLoad === 'loading'}
				{units}
				spot={!!spot}
			/>
		{/if}
	</div>

	{#if alertsOpen && alertLead}
		<Popup title={alerts.length > 1 ? 'Alerts' : 'Alert'} onclose={() => (alertsOpen = false)}>
			<ul class="alerts">
				{#each alerts as a, i (i)}
					<li>
						<strong>{a.event ?? a.headline}</strong>
						{#if a.event && a.headline}<span>{a.headline}</span>{/if}
						{#if a.url}
							<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
							<a href={safeHref(a.url)} rel="noopener noreferrer" target="_blank">Full alert</a>
						{/if}
					</li>
				{/each}
			</ul>
		</Popup>
	{/if}
	{#if hourlyDay}
		<DaySheet
			{band}
			bands={chartBands}
			sky={snap.sky}
			skyBands={snap.bands}
			{units}
			date={hourlyDay.date}
			start={hourlyDay.start}
			onclose={() => (hourlyDay = null)}
		/>
	{/if}
	{#if period}
		<PeriodSheet
			{period}
			bandLabel={band.label}
			{units}
			day={selectedDay}
			depthMethod={snap?.depth_method}
			onclose={() => (selected = null)}
		/>
	{/if}
{/if}

<style>
	h1 {
		margin: 0;
		font-family: var(--font-num);
		font-weight: 700;
		letter-spacing: -0.03em;
		line-height: 1.05;
	}
	.pill {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		padding: 6px 14px 6px 7px;
		border-radius: 999px;
		font-size: var(--fs-sm);
		font-weight: 500;
		white-space: nowrap;
		max-width: 100%;
		min-width: 0;
	}
	/* Ellipsis works on a block, not on the flex pill itself: the words shrink and end in
	   "…", the temperature beside them never does. */
	.ptxt {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* A swatch of the sky (the backdrop's own colours, set inline), with the weather's
	   icon on it: dark lines on a light sky, light lines on a dark one. */
	.skydot {
		flex: 0 0 20px;
		height: 20px;
		display: grid;
		place-items: center;
		border-radius: 50%;
		background: linear-gradient(180deg, #62a8ea, #e6f1fa);
		box-shadow: inset 0 0 0 1px var(--glass-border);
		transition: background 900ms ease;
		--text-2: #22324d;
		--snow: #2f5fae;
		--rain: #1f6f5a;
	}
	.skydot.inklight {
		--text-2: #f2f4ff;
		--snow: #a8c8ff;
		--rain: #8fd6c0;
	}

	/* --- Desktop and tablet --- */
	/* A taller band of sky above the name, so the weather shows before the panels start. */
	.lhead {
		padding: 44px 4px 12px;
	}
	.lhead h1 {
		font-size: var(--fs-4xl);
		margin-bottom: 10px;
	}
	.title {
		min-width: 0;
		max-width: 100%;
	}
	.titlerow {
		display: flex;
		align-items: center;
		gap: 14px;
		margin-bottom: 10px;
	}
	.titlerow h1 {
		margin-bottom: 0;
	}
	.pills {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		min-width: 0;
	}
	/* Map and Compare are buttons: raised, with the accent on the icon, so they don't read as
	   one more status pill beside the region and "Updated". */
	.maplink {
		flex: 0 0 auto;
		padding-left: 12px;
		color: var(--text);
		font-weight: 600;
		text-decoration: none;
		background: var(--sel);
		border-color: transparent;
		box-shadow: var(--sel-shadow);
	}
	.maplink svg {
		color: var(--accent);
	}
	.maplink:hover {
		background: color-mix(in srgb, var(--sel) 88%, var(--accent) 12%);
	}
	.maplink svg,
	.mmap svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 1.9;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.faintpill {
		padding-left: 14px;
		color: var(--text-2);
		font-weight: 400;
	}
	/* Tabs on the left, elevation on the right: two separate pills, both 52 px tall. */
	.ltools {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 8px 16px;
		margin: 0 0 16px;
		scroll-margin-top: 14px;
	}
	/* A zero-height sticky holder, so the pill follows the column and takes no room; it
	   slides down into view once the page's picker is gone. */
	.bandwrap {
		position: sticky;
		top: 14px;
		z-index: 30;
		height: 0;
	}
	.band {
		position: absolute;
		top: 0;
		left: 0;
		right: 0;
		display: flex;
		justify-content: flex-end;
		/* Only the pill takes clicks; the rest is the page. */
		pointer-events: none;
		opacity: 0;
		transform: translateY(-8px);
		visibility: hidden;
		transition:
			opacity var(--ease),
			transform var(--ease),
			visibility 0s 200ms;
	}
	.band.shown {
		opacity: 1;
		transform: none;
		visibility: visible;
		transition:
			opacity var(--ease),
			transform var(--ease),
			visibility 0s;
	}
	/* Small, so it covers little; dense, so its numbers read over anything and what's under
	   it is cleanly hidden (blurred) rather than showing through. */
	.band .seg.elevs {
		flex: 0 0 auto;
		height: 40px;
		box-sizing: border-box;
		padding: 3px;
		pointer-events: auto;
		background: color-mix(in srgb, var(--surface) 88%, transparent);
	}
	.band .seg.elevs button {
		min-width: 56px;
		padding: 6px 8px;
		font-size: var(--fs-sm);
	}
	/* Phones: just under the status bar, where the page's picker was. */
	@media (max-width: 640px) {
		.bandwrap {
			top: calc(env(safe-area-inset-top) + 8px);
		}
	}
	/* Wide windows have an empty margin right of the page: the pill stands there,
	   stacked, beside the page rather than over it. */
	@media (min-width: 1620px) {
		.band {
			left: calc(100% + 16px);
			right: auto;
		}
		.band .seg.elevs {
			flex-direction: column;
			height: auto;
			border-radius: 24px;
		}
		.band .seg.elevs button {
			min-width: 64px;
			padding: 9px 8px;
		}
	}
	.ltools .tabs {
		margin: 0;
		height: 52px;
		box-sizing: border-box;
		align-items: stretch;
	}
	.ltools .tabs button {
		display: grid;
		place-items: center;
		padding: 0 20px;
	}
	.seg.elev {
		height: 52px;
		box-sizing: border-box;
		padding: 4px;
		border-radius: 999px;
	}
	.seg.elev button {
		display: grid;
		align-content: center;
		justify-items: center;
		gap: 0;
		padding: 0 16px;
		border-radius: 999px;
		min-width: 104px;
		line-height: 1.2;
	}
	/* Narrower windows: a little tighter, so the tabs and the elevation share one row. */
	@media (max-width: 1279px) {
		.ltools .tabs button {
			padding: 0 14px;
		}
		.seg.elev button {
			min-width: 86px;
			padding: 0 10px;
		}
	}
	/* The narrowest with the rail beside the page: tighter again. */
	@media (min-width: 1100px) and (max-width: 1179px) {
		.ltools .tabs button {
			padding: 0 8px;
		}
		.seg.elev button {
			min-width: 76px;
			padding: 0 8px;
		}
	}
	/* Upright tablets have no room for five tabs beside three elevations: a row each, for
	   every location, however many tabs or whatever its elevations are called. */
	@media (max-width: 899px) and (orientation: portrait) {
		.ltools.place {
			flex-direction: column;
			align-items: flex-start;
		}
	}
	.bn {
		font-size: var(--fs-sm);
	}
	.be {
		font-size: var(--fs-2xs);
		font-weight: 500;
		color: var(--text-2);
	}
	.outlook {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		padding: 0;
		overflow: hidden;
	}
	.outlook > div {
		display: grid;
		align-content: start;
		gap: 3px;
		padding: 16px 20px;
		min-width: 0;
	}
	.outlook > div + div {
		border-left: 1px solid var(--grid);
	}
	/* One line each, cut short rather than wrapped, so the card keeps its height whichever
	   elevation or storm it shows. */
	.outlook .small {
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.stormcell {
		background: var(--accent-soft);
	}
	.stormcell .eyebrow {
		color: var(--accent-ink);
	}
	.big {
		font-family: var(--font-num);
		font-size: var(--fs-3xl);
		font-weight: 600;
		line-height: 1.1;
		letter-spacing: -0.03em;
	}
	/* A word where a number would be ("No rating", "Quiet"): smaller and quieter than the
	   numbers beside it, on the same line height so the cells stay level. */
	.big.quiet {
		font-size: var(--fs-xl);
		line-height: calc(var(--fs-3xl) * 1.1);
		letter-spacing: -0.01em;
		color: var(--text-2);
	}
	.mnum.quiet {
		font-size: var(--fs-md);
		line-height: calc(var(--fs-xl) * 1.15);
		color: var(--text-2);
	}
	.big small,
	.mnum small {
		font-family: var(--font-ui);
		font-size: var(--fs-xs);
		font-weight: 500;
		letter-spacing: 0;
		margin-left: 3px;
		color: var(--text-2);
	}
	.avyval {
		display: flex;
		align-items: center;
		min-height: 2.1rem;
	}
	.avyval .danger {
		font-size: var(--fs-md);
		padding: 3px 12px;
	}
	@media (max-width: 1099px) {
		.outlook {
			grid-template-columns: repeat(2, minmax(0, 1fr));
		}
		.outlook > div:nth-child(3) {
			border-left: 0;
		}
		.outlook > div:nth-child(n + 3) {
			border-top: 1px solid var(--grid);
		}
	}
	.nw {
		white-space: nowrap;
	}
	.small {
		font-size: var(--fs-sm);
	}
	.tabbody {
		--alert-row: 48px;
	}
	.alert {
		display: flex;
		align-items: center;
		gap: 8px;
		width: 100%;
		height: 36px;
		box-sizing: border-box;
		margin: 0 0 12px;
		padding: 0 12px;
		border: 1px solid var(--warn-border);
		border-radius: 999px;
		background: var(--warn-bg);
		color: var(--warn-ink);
		font-size: var(--fs-sm);
		text-align: left;
		cursor: pointer;
	}
	.alert svg {
		flex: none;
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.atxt {
		flex: 1;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.amore {
		flex: none;
		font-weight: 600;
	}
	.alerts {
		display: grid;
		gap: 16px;
		margin: 0;
		padding: 0;
		list-style: none;
		font-size: var(--fs-sm);
	}
	.alerts li {
		display: grid;
		gap: 4px;
	}
	.tabs {
		display: inline-flex;
		gap: 2px;
		padding: 4px;
		margin: 0 0 16px;
		border-radius: 999px;
		background: var(--glass);
		border: 1px solid var(--glass-border);
		box-shadow: var(--glass-shadow);
		backdrop-filter: var(--blur-glass);
		max-width: 100%;
		overflow-x: auto;
	}
	.tabs button {
		border: 0;
		background: none;
		padding: 8px 18px;
		cursor: pointer;
		color: var(--text-2);
		border-radius: 999px;
		white-space: nowrap;
		font-size: var(--fs-sm);
		font-weight: 500;
		transition:
			background-color var(--ease),
			box-shadow var(--ease);
	}
	/* Colour and background only: bold would widen the chosen tab and shift the others. */
	.tabs button[aria-selected='true'] {
		color: var(--text);
		background: var(--sel);
		box-shadow: var(--sel-shadow);
	}
	.stackcol {
		display: grid;
		gap: 16px;
	}
	.chartcard {
		padding: 18px 20px 16px;
	}
	.cardhead {
		display: flex;
		justify-content: space-between;
		align-items: flex-start;
		gap: 10px;
		margin-bottom: 10px;
	}
	.cardhead h2 {
		margin: 0;
	}
	.hint {
		margin: 2px 0 0;
	}
	.extras {
		display: grid;
		gap: 16px;
		grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr));
		align-items: start;
	}
	.heads h2 {
		margin: 0 0 8px;
	}
	.heads ul {
		margin: 0;
		padding: 0;
		list-style: none;
		display: grid;
		gap: 10px;
		font-size: var(--fs-sm);
	}
	.heads li {
		display: grid;
		gap: 1px;
		padding-left: 18px;
		position: relative;
	}
	.heads li::before {
		content: '';
		position: absolute;
		left: 0;
		top: 7px;
		width: 8px;
		height: 8px;
		border-radius: 50%;
		background: var(--text-3);
	}
	.heads li.notice::before {
		background: var(--snow);
	}
	.heads li.warning::before {
		background: var(--warn);
	}
	.heads .new {
		margin-left: 6px;
		font-size: var(--fs-2xs);
		font-weight: 700;
		letter-spacing: 0.04em;
		text-transform: uppercase;
		color: var(--accent-ink);
	}
	/* The forecast's makings as figures; the words fold away below them. */
	.facts {
		display: flex;
		flex-wrap: wrap;
		gap: 8px 24px;
		margin: 0;
	}
	.facts div {
		display: grid;
		gap: 2px;
	}
	.facts dt {
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--text-3);
	}
	.facts dd {
		margin: 0;
		font-size: var(--fs-xl);
		font-weight: 600;
	}
	.about h3 {
		margin: 14px 0 6px;
		font-size: var(--fs-sm);
	}
	.links {
		margin: 0;
		padding: 0;
		list-style: none;
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		font-size: var(--fs-sm);
	}
	.links a {
		display: inline-flex;
		align-items: center;
		min-height: 32px;
		padding: 0 12px;
		border-radius: 999px;
		background: var(--surface-2);
		color: var(--text);
		text-decoration: none;
	}
	.links a:hover {
		text-decoration: underline;
	}
	.thin {
		padding-top: 8px;
		padding-bottom: 8px;
	}

	/* --- Phones --- */
	.mhead {
		display: flex;
		align-items: center;
		gap: 10px;
		margin: 0 0 4px;
	}
	.mhead h1 {
		flex: 1 1 auto;
		min-width: 0;
		font-size: var(--fs-2xl);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* A spot's name ("3.5 mi E of Mount Sproatt") is longer: two lines rather than cut. */
	.mhead h1.long {
		white-space: normal;
		font-size: var(--fs-xl);
		line-height: 1.08; /* two lines within the buttons' 44px */
		display: -webkit-box;
		-webkit-line-clamp: 2;
		line-clamp: 2;
		-webkit-box-orient: vertical;
	}
	.mback,
	.mmap {
		flex: 0 0 44px;
		height: 44px;
		border-radius: 50%;
		display: grid;
		place-items: center;
		color: var(--text);
	}
	/* Round buttons and the weather pill give a little under a tap. */
	.mback,
	.mmap,
	.wxpill {
		transition: transform 200ms var(--ease-spring);
	}
	.mback:active,
	.mmap:active,
	.wxpill:active {
		transform: scale(0.92);
		transition-duration: 60ms;
	}
	.maplink {
		transition:
			transform 200ms var(--ease-spring),
			background-color var(--ease);
	}
	.maplink:active {
		transform: scale(0.96);
		transition-duration: 60ms;
	}
	.mback svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	/* Conditions and elevation: stays at the top of the screen while you scroll, so the
	   elevation can be changed from anywhere on the page. */
	.stuckmark {
		height: 1px;
		margin-bottom: -1px;
	}
	/* The conditions and the elevation (it scrolls with the page; the compact picker
	   takes over at the top once it's gone). */
	.mrow {
		position: relative;
		z-index: 30;
		display: flex;
		flex-wrap: nowrap;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		margin: -6px -16px 0;
		padding: 6px 16px;
	}
	/* One row, always. The conditions are an icon
	   and the temperature, with room for "−10°F", so the pill is the same width whatever
	   the weather; a tap shows the words under it. */
	.pillwrap {
		position: relative;
		flex: 0 0 auto;
	}
	.wxpill {
		border-color: var(--glass-border);
		color: var(--text);
		font: inherit;
		font-size: var(--fs-sm);
		font-weight: 500;
		padding: 5px 12px 5px 5px;
		cursor: pointer;
	}
	.wxpill .skydot {
		flex-basis: 26px;
		height: 26px;
	}
	.wxpill .ptemp {
		min-width: 4.6ch;
		font-variant-numeric: tabular-nums;
		text-align: left;
	}
	.wxpop {
		position: absolute;
		top: calc(100% + 6px);
		left: 0;
		z-index: 5;
		width: max-content;
		max-width: calc(100vw - 32px);
		padding: 8px 12px;
		border-radius: 14px;
		font-size: var(--fs-xs);
		font-weight: 500;
		white-space: normal;
		background-color: color-mix(in srgb, var(--surface) 94%, transparent);
	}
	.seg.elevs {
		flex: 0 0 auto;
		margin-left: auto;
		padding: 3px;
	}
	.seg.elevs button {
		min-width: 52px;
		padding: 8px 6px;
		font-size: var(--fs-sm);
	}
	.tabs.under {
		display: flex;
		width: auto;
		max-width: none; /* edge to edge, past the page's own margins */
		margin: 0 -16px 12px;
		padding: 0 6px;
		border: 0;
		border-bottom: 1px solid var(--grid);
		border-radius: 0;
		background: none;
		box-shadow: none;
		backdrop-filter: none;
	}
	/* Never narrower than the name: with five tabs on a small phone, the row scrolls. */
	.tabs.under button {
		flex: 1 0 auto;
		border-radius: 0;
		padding: 12px 6px;
		font-size: var(--fs-sm);
	}
	.tabs.under button[aria-selected='true'] {
		background: none;
		box-shadow: inset 0 -2px 0 var(--accent);
	}
	.mout {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		padding: 0;
	}
	.mout > div {
		display: grid;
		align-content: start;
		gap: 2px;
		padding: 11px 12px;
		min-width: 0;
	}
	.mout > div + div {
		border-left: 1px solid var(--grid);
	}
	.mout .eyebrow {
		font-size: var(--fs-2xs);
	}
	.mstorm .eyebrow {
		color: var(--accent-ink);
	}
	.mnum {
		font-family: var(--font-num);
		font-size: var(--fs-xl);
		font-weight: 600;
		line-height: 1.15;
		letter-spacing: -0.02em;
	}
	.msub {
		font-size: var(--fs-2xs);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	@media (max-width: 640px) {
		.chartcard {
			padding: 12px 10px;
		}
		.stackcol {
			gap: 12px;
		}
	}

	/* --- A spot --- */
	.spotnote {
		margin: 8px 2px 0;
		font-size: var(--fs-sm);
		color: var(--text-2);
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		gap: 2px 12px;
	}
	.mhead + .spotnote {
		margin: 2px 6px 6px;
		font-size: var(--fs-xs);
	}
	/* A spot's one elevation, where a location's elevation picker is. */
	.spotelev {
		display: grid;
		align-content: center;
		justify-items: center;
		margin: 0;
		height: 52px;
		box-sizing: border-box;
		padding: 0 22px;
		border-radius: 999px;
		line-height: 1.2;
	}
	.spotelev .be {
		font-size: var(--fs-md);
		font-weight: 600;
		color: var(--text);
	}
	.spotelev.small {
		height: auto;
		margin-left: auto;
		padding: 6px 16px;
	}
	.mactions {
		display: flex;
		justify-content: flex-end;
		margin: 0 6px 6px;
	}
</style>
