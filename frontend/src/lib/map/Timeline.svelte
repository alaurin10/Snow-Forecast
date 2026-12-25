<!--
  The weather layer's controls at the foot of the map (the layer itself is chosen in the
  row of types above it, or in Layers): for the loops,
  a player and a slider (radar from three hours ago, through the nowcast, to 16 days out,
  marked "Less certain" 10 days out; snow level and wind to three and a half days; clouds
  over the last three hours, then the forecast); for the snow total, a slider that stops at
  each window (12 hours to 16 days); for the others, a window picker; and the colour key
  for whichever is showing.
-->
<script lang="ts">
	import { glide } from '../glide';
	import { dragscroll } from '../dragscroll';
	import { elevation, type UnitSystem } from '../units';
	import { prefs, type MapWeather } from '../prefs.svelte';
	import { RAMPS, rampTop, type Frame } from '../radar';
	import {
		hoursAt,
		markTick,
		posAt,
		pressureCell,
		totalMarks,
		totalUntil,
		totalWords,
		MIX_BAND_M,
		OCEAN_CELL,
		OCEAN_RAMPS,
		SNOWLINE_KINDS,
		tempLabel,
		WIND_LEVELS,
		aloftHeight,
		isAverage,
		type Pick,
		type WeatherView
	} from './weather';
	import { TERRAIN_NOTE } from './layers/snowtiles';
	import { isMonth, LONG_VIEWS, longKey, monthTick, rampColor } from './longrange';
	import { tempColor } from './precip/totalgl';
	import { cellsKey, type WeatherLegend } from './legend';
	import LegendCard from './LegendCard.svelte';

	interface Props {
		view: WeatherView;
		weather: MapWeather;
		units: UnitSystem;
		/** The frame on the slider. */
		frame: number;
		/**
		 * Where the slider is, as a frame's index or between two (with `smooth`: the radar
		 * blends the frames either side, so the slider moves freely rather than in steps).
		 */
		pos?: number;
		smooth?: boolean;
		playing: boolean;
		/** The picked picture's window, in hours (0 for snow on the ground). */
		pickId: number;
		pick: Pick | undefined;
		current: Frame | undefined;
		/** The time on the slider and what it is; `about` says that in full (on hover). */
		label: { when: string; rel: string; about?: string } | null;
		/** The frame on the slider is still being decoded. */
		waiting: boolean;
		/** Frames downloaded so far (file names). */
		ready: Set<string>;
		loadError: string | null;
		/** The snow level draped on the terrain (zoomed in), metres; null when it isn't. */
		snowLine?: number | null;
		/** Where the temperature layer reaches 32 °F at the map's centre (zoomed in), metres;
		 *  null when it isn't shown. */
		freezeLine?: number | null;
		/** The snow total on screen is the terrain-adjusted one (zoomed in). */
		adjusted?: boolean;
		/** The snow total's slider is continuous (its steps are drawn as numbers). */
		continuous?: boolean;
		/** Where that slider is: hours from the totals' start. */
		totalHours?: number;
		/** The temperature or snow level's continuous slider (frames drawn as numbers): the first
		 *  frame's time, the frames' and the marks' hours from it, and the marks' ticks. */
		field?: {
			t0: number;
			hours: number[];
			marks: number[];
			ticks: string[];
			/** The 10-day mark's index, or -1. */
			stop?: number;
		} | null;
		/** Where that slider is: hours from the first frame. */
		fieldHours?: number;
		/** The long range's full key: with `onkey`, the key here is the button that pops it
		 *  up above the panel (`keyOpen`); `compactKey` on phones. */
		fullKey?: WeatherLegend | null;
		keyOpen?: boolean;
		onkey?: () => void;
		compactKey?: boolean;
	}

	let {
		view,
		weather,
		units,
		frame = $bindable(),
		pos = $bindable(0),
		smooth = false,
		playing = $bindable(),
		pickId = $bindable(),
		pick,
		current,
		label,
		waiting,
		ready,
		loadError,
		snowLine = null,
		freezeLine = null,
		adjusted = false,
		continuous = false,
		totalHours = $bindable(24),
		field = null,
		fieldHours = $bindable(0),
		fullKey = null,
		keyOpen = false,
		onkey,
		compactKey = false
	}: Props = $props();
	/** The time on the temperature slider, in words. */
	const fieldWhen = $derived(field ? tempLabel(field.t0 + fieldHours * 3600) : null);
	/** The continuous snow total slider's marks (hours), evenly spaced along it. */
	const marks = $derived(view.steps ? totalMarks(view.steps.hours) : []);

	const legendRamps = [RAMPS.snow, RAMPS.mix, RAMPS.rain];
	const rampGradient = (r: (typeof legendRamps)[number]) =>
		`linear-gradient(90deg, color-mix(in srgb, ${r.steps[0].color} 35%, transparent), ${r.steps
			.map((s) => s.color)
			.join(', ')})`;
	const frames = $derived(view.frames);
	const count = $derived(frames.length);
	const pct = (i: number) => (count > 1 ? (i / (count - 1)) * 100 : 0);
	/** The slider's width in pixels, so day names can be kept far enough apart to read. */
	let trackWidth = $state(300);
	/** A day name needs about this much room (a three-letter name and its tick mark). */
	const TICK_PX = 30;
	/** "Less certain →" at the ticks' size, and its tick mark. */
	const LC_PX = 80;
	/** The long range's week ticks ("Dec 21") need this much room each. */
	const WEEK_TICK_PX = 42;
	const weekTick = (t: number) =>
		new Date(t * 1000).toLocaleDateString('en-US', {
			month: 'short',
			day: 'numeric',
			timeZone: 'UTC'
		});
	/**
	 * The second "Less certain" mark, 10 days out (milestone 4B), like the forecast chart's:
	 * a tick, with its words after it where the slider has room for them (on a phone, the
	 * tick alone). Null when the loop stops before it.
	 */
	const lessCertain = $derived.by(() => {
		const p = view.lessCertain;
		if (p <= 0 || p >= count - 1) return null;
		const at = pct(p);
		return { at, after: ((100 - at) / 100) * trackWidth >= LC_PX };
	});
	// Under the slider: "Now" where the observations end, then each new day of the
	// forecast. Beyond two days a day is only a few frames wide, so names that would crowd
	// the one before, or the "Less certain" words, are left out.
	const ticks = $derived.by(() => {
		const out: { at: number; name: string; now?: boolean }[] = [];
		const nowAt = view.now;
		if (nowAt >= 0 && nowAt < count - 1) out.push({ at: pct(nowAt), name: 'Now', now: true });
		const px = (a: number, b: number) => ((b - a) / 100) * trackWidth;
		const lc = lessCertain;
		// A day's name is centred on its tick, so after the words it needs more than half a
		// name's room to start clear of the arrow.
		const clear = (at: number) =>
			!lc ||
			px(at, lc.at) >= TICK_PX / 2 ||
			px(lc.at, at) >= (lc.after ? LC_PX : 0) + TICK_PX * 0.75;
		if (weather === 'longrange') {
			// A week a frame, each Monday's date, then a month a frame, its name: as many as
			// fit, and always the first month.
			frames.forEach((f, i) => {
				const last = out[out.length - 1];
				const month = isMonth(f);
				const first = month && !isMonth(frames[i - 1] ?? f);
				if (first && last && px(last.at, pct(i)) < WEEK_TICK_PX) out.pop();
				const prev = out[out.length - 1];
				if ((!prev || px(prev.at, pct(i)) >= WEEK_TICK_PX) && clear(pct(i)))
					out.push({ at: pct(i), name: month ? monthTick(f.t) : weekTick(f.t) });
			});
			return out;
		}
		// A week out, the date rather than the weekday: the month's name on the first and
		// where the month turns ("Dec 17", then "19", "21" … "Jan 2").
		let prevDay = -1;
		let prevMonth = -1;
		const weekOut = Date.now() / 1000 + 7 * 24 * 3600;
		frames.forEach((f, i) => {
			if (f.kind !== 'forecast') return;
			const start = new Date((f.t - f.span_h * 3600) * 1000);
			const day = start.getDate();
			const newDay = prevDay >= 0 && day !== prevDay;
			prevDay = day;
			if (!newDay) return;
			const far = f.t - f.span_h * 3600 > weekOut;
			const name = !far
				? start.toLocaleDateString('en-US', { weekday: 'short' })
				: start.getMonth() !== prevMonth
					? start.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
					: String(day);
			const room = name.length > 3 ? WEEK_TICK_PX : TICK_PX;
			const last = out[out.length - 1];
			if (!(last && px(last.at, pct(i)) < room) && clear(pct(i))) {
				out.push({ at: pct(i), name });
				if (far) prevMonth = start.getMonth();
			}
		});
		return out;
	});
	/** On a narrow slider every other mark of the continuous sliders goes unnamed (its tick
	 *  stays), so their names don't run together. */
	const named = (i: number, n: number) =>
		n < 2 || i === 0 || i === n - 1 || trackWidth / (n - 1) >= 26 || i % 2 === 0;
	// The nowcast's stretch of the slider, between the radar and the forecast.
	const nowcastBand = $derived.by(() => {
		const from = view.now;
		const to = view.nowcastEnd;
		if (from < 0 || to <= from) return null;
		return { left: pct(from), width: pct(to) - pct(from) };
	});
	// The pressure's averages past the forecast (GEFS, then CFS): a stretch of their own.
	const averageBand = $derived.by(() => {
		const from = frames.findIndex(isAverage);
		if (from < 1 || count < 2) return null;
		const left = (pct(from - 1) + pct(from)) / 2;
		return { left, width: 100 - left };
	});
	// Beyond ~48 h: 3- and 6-hour averages, a coarser stretch of the slider (up to the
	// pressure's averages, where they start).
	const extendedBand = $derived.by(() => {
		const from = view.extendedFrom;
		if (from < 1 || count < 2) return null;
		const left = (pct(from - 1) + pct(from)) / 2;
		const right = averageBand?.left ?? 100;
		return right > left ? { left, width: right - left } : null;
	});
	// The slider track: downloaded frames shaded, like a video's buffered range.
	const buffered = $derived.by(() => {
		if (count < 2 || ready.size >= count) return 'none';
		const w = 100 / (count - 1);
		const stops: string[] = [];
		frames.forEach((f, i) => {
			const c = ready.has(f.file) ? 'var(--buffered)' : 'transparent';
			stops.push(`${c} ${Math.max(0, (i - 0.5) * w)}%`, `${c} ${Math.min(100, (i + 0.5) * w)}%`);
		});
		return `linear-gradient(90deg, ${stops.join(', ')})`;
	});
	/** The key for the layers drawn in cells: its steps, tick text and unit. */
	const cells = $derived(cellsKey(weather, units, prefs.mapWind, prefs.mapOcean));
	/** A temperature cell runs smoothly across its 2 °C, as the map does. */
	const rgb = (c: number[]) => `rgb(${c.join(', ')})`;
	const tempCell = (from: number) =>
		`linear-gradient(90deg, ${rgb(tempColor(from + 0.01))}, ${rgb(tempColor(from + 1.99))})`;
	/** The ocean's, across to the next cell's colour. */
	const oceanCell = (from: number) => {
		const ramp = OCEAN_RAMPS[prefs.mapOcean];
		const to = from + OCEAN_CELL[prefs.mapOcean];
		return `linear-gradient(90deg, ${rampColor(ramp, from)}, ${rampColor(ramp, to)})`;
	};
	/** A cell dark enough to need light text (relative luminance under ~0.3). */
	function darkCell(hex: string): boolean {
		const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
		return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.42;
	}
	/** Said when a layer has nothing to show yet. */
	const empty = $derived(
		weather === 'totals'
			? "Snow totals aren't drawn yet."
			: weather === 'snowfall'
				? "Observed snowfall isn't available yet."
				: weather === 'depth'
					? "Snow on the ground isn't available yet."
					: weather === 'radar'
						? 'Loading…'
						: "This layer isn't drawn yet."
	);
</script>

<section class="controls glass" aria-label="Precipitation">
	{#if fullKey && keyOpen && onkey}
		<!-- Over the map just above the panel, out of the flow: nothing moves. -->
		<div class="keypop" class:compact={compactKey}>
			<LegendCard legend={fullKey} onclose={onkey} compact={compactKey} />
		</div>
	{/if}
	<!-- Fixed rows, so the box keeps its size whatever it shows. -->
	<div class="main">
		{#if view.mode === 'pick'}
			{#if continuous && weather === 'totals' && view.steps && marks.length > 1}
				{@const steps = view.steps}
				{@const last = marks.length - 1}
				{@const at = posAt(totalHours, marks)}
				<div class="player">
					<div class="track" bind:clientWidth={trackWidth}>
						<input
							type="range"
							min="0"
							max={last}
							step="0.01"
							value={at}
							oninput={(e) => (totalHours = hoursAt(Number(e.currentTarget.value), marks))}
							onkeydown={(e) => {
								// The keys move from mark to mark, however finely the slider slides.
								const d = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
								if (!d) return;
								e.preventDefault();
								const next = d > 0 ? Math.floor(at + 1e-6) + 1 : Math.ceil(at - 1e-6) - 1;
								totalHours = marks[Math.min(last, Math.max(0, next))];
							}}
							aria-label="Snow total window"
							aria-valuetext="{totalWords(totalHours)}, {totalUntil(steps.start, totalHours)}"
						/>
						<div class="ticks" aria-hidden="true">
							{#each marks as h, i (h)}
								<span class:now={Math.abs(at - i) < 0.05} style:left="{(i / last) * 100}%">
									{named(i, marks.length) || Math.abs(at - i) < 0.05 ? markTick(h) : ''}
								</span>
							{/each}
						</div>
					</div>
					<div
						class="time"
						title={adjusted ? `${TERRAIN_NOTE} ${pick?.sources ?? ''}` : pick?.sources}
					>
						<strong class="num">
							{#if waiting}<i class="spin" aria-label="Loading"></i>{/if}{totalWords(totalHours)}
						</strong>
						<span>{totalUntil(steps.start, totalHours)}</span>
						{#if adjusted}<span class="adj">adjusted to terrain</span>{/if}
					</div>
				</div>
			{:else if pick && weather === 'totals' && view.picks.length > 1}
				{@const at = Math.max(
					0,
					view.picks.findIndex((p) => p.id === pick.id)
				)}
				{@const last = view.picks.length - 1}
				<div class="player">
					<div class="track">
						<input
							type="range"
							min="0"
							max={last}
							step="1"
							value={at}
							oninput={(e) => (pickId = view.picks[Number(e.currentTarget.value)].id)}
							aria-label="Snow total window"
							aria-valuetext="{pick.name}, {pick.span}"
						/>
						<div class="ticks" aria-hidden="true">
							{#each view.picks as p, i (p.id)}
								<span class:now={i === at} style:left="{(i / last) * 100}%">{p.tick}</span>
							{/each}
						</div>
					</div>
					<div class="time" title={adjusted ? `${TERRAIN_NOTE} ${pick.sources}` : pick.sources}>
						<strong class="num">
							{#if waiting}<i class="spin" aria-label="Loading"></i>{/if}{pick.name}
						</strong>
						<span>{pick.until ?? pick.span}</span>
						{#if adjusted}<span class="adj">adjusted to terrain</span>{/if}
					</div>
				</div>
			{:else if pick}
				<div class="totals">
					{#if view.picks.length > 1}
						<div class="seg sideways" role="group" use:glide use:dragscroll aria-label="Window">
							{#each view.picks as p (p.id)}
								<button
									aria-pressed={p.id === pick.id}
									aria-label={p.name}
									onclick={() => (pickId = p.id)}
								>
									{p.label}
								</button>
							{/each}
						</div>
					{:else}
						<strong class="one">{pick.name}</strong>
					{/if}
					<span
						class="span faint"
						title={adjusted ? `${TERRAIN_NOTE} ${pick.sources}` : pick.sources}
					>
						{#if waiting}<i class="spin" aria-label="Loading"
							></i>{/if}{pick.span}{#if adjusted}<span class="adj">
								&nbsp;· adjusted to terrain
							</span>{/if}
					</span>
				</div>
			{:else if loadError}
				<p class="note">{loadError}</p>
			{:else}
				<p class="note">{empty}</p>
			{/if}
		{:else if field && (weather === 'temp' || weather === 'snowlevel') && fieldWhen}
			{@const last = field.marks.length - 1}
			{@const at = posAt(fieldHours, field.marks)}
			<div class="player">
				<button
					class="play"
					onclick={() => (playing = !playing)}
					aria-label={playing ? 'Pause' : 'Play'}
				>
					<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
						{#if playing}<path d="M8 5v14M16 5v14" />{:else}<path d="M7 5l12 7-12 7z" />{/if}
					</svg>
				</button>
				<div class="track" bind:clientWidth={trackWidth}>
					<input
						type="range"
						min="0"
						max={last}
						step="0.01"
						value={at}
						oninput={(e) => {
							playing = false;
							fieldHours = hoursAt(Number(e.currentTarget.value), field.marks);
						}}
						onkeydown={(e) => {
							// The keys move from frame to frame, however finely the slider slides.
							const d = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
							if (!d) return;
							e.preventDefault();
							playing = false;
							const hs = field.hours;
							const next =
								d > 0
									? (hs.find((h) => h > fieldHours + 1e-6) ?? hs[hs.length - 1])
									: (hs.findLast((h) => h < fieldHours - 1e-6) ?? hs[0]);
							fieldHours = next;
						}}
						aria-label="Time"
						aria-valuetext={`${fieldWhen.when}, ${fieldWhen.rel}`}
					/>
					<div class="ticks" aria-hidden="true">
						{#each field.marks as h, i (h)}
							<span
								class:now={Math.abs(at - i) < 0.05}
								class:firm={i === field.stop}
								style:left="{(i / last) * 100}%"
								title={i === field.stop ? 'Less certain after 10 days' : undefined}
							>
								{named(i, field.marks.length) || Math.abs(at - i) < 0.05 ? field.ticks[i] : ''}
							</span>
						{/each}
					</div>
				</div>
				<div
					class="time"
					aria-live="off"
					title={adjusted ? 'Adjusted to the terrain: each spot at its own height' : undefined}
				>
					<strong class="num">{fieldWhen.when}</strong>
					<span class="fc">
						{#if waiting}<i class="spin" aria-label="Loading"></i>{/if}{fieldWhen.rel}
					</span>
					{#if adjusted}<span class="adj">adjusted to terrain</span>{/if}
				</div>
			</div>
		{:else if count && label && current}
			<div class="player">
				<button
					class="play"
					onclick={() => (playing = !playing)}
					aria-label={playing ? 'Pause' : 'Play'}
				>
					<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
						{#if playing}<path d="M8 5v14M16 5v14" />{:else}<path d="M7 5l12 7-12 7z" />{/if}
					</svg>
				</button>
				<div class="track" bind:clientWidth={trackWidth}>
					<input
						type="range"
						min="0"
						max={Math.max(0, count - 1)}
						step={smooth ? 0.02 : 1}
						value={smooth ? pos : frame}
						oninput={(e) => {
							const v = Number(e.currentTarget.value);
							playing = false;
							pos = v;
							frame = Math.round(v);
						}}
						onkeydown={(e) => {
							// The keys move a whole frame, however finely the slider slides.
							const d = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
							if (!smooth || !d) return;
							e.preventDefault();
							playing = false;
							frame = Math.min(Math.max(0, count - 1), Math.max(0, Math.round(pos) + d));
							pos = frame;
						}}
						aria-label="Time"
						aria-valuetext={`${label.when}, ${label.rel}`}
						style:--buffer={buffered}
					/>
					{#if nowcastBand || extendedBand || averageBand}
						<div class="bands" aria-hidden="true">
							{#if nowcastBand}
								<span
									class="nowband"
									title="Nowcast"
									style:left="{nowcastBand.left}%"
									style:width="{nowcastBand.width}%"
								></span>
							{/if}
							{#if extendedBand}
								<span
									class="extband"
									title="3- and 6-hour averages"
									style:left="{extendedBand.left}%"
									style:width="{extendedBand.width}%"
								></span>
							{/if}
							{#if averageBand}
								<span
									class="avgband"
									title="Average"
									style:left="{averageBand.left}%"
									style:width="{averageBand.width}%"
								></span>
							{/if}
						</div>
					{/if}
					<div class="ticks" aria-hidden="true">
						{#each ticks as d (d.at)}
							<span class:now={d.now} style:left="{d.at}%">{d.name}</span>
						{/each}
						{#if lessCertain}
							<span class="lc" style:left="{lessCertain.at}%" title="Less certain after 10 days">
								{lessCertain.after ? 'Less certain →' : ''}
							</span>
						{/if}
					</div>
				</div>
				<div class="time" aria-live="off">
					<strong class="num">{label.when}</strong>
					<span
						class:fc={current.kind === 'forecast'}
						class:nc={current.kind === 'nowcast'}
						title={label.about}
					>
						{#if waiting}<i class="spin" aria-label="Loading"></i>{/if}{label.rel}
					</span>
					{#if adjusted && weather === 'clouds'}<span
							class="adj"
							title="Summits above the cloud's top show through. Cloud tops from NOAA's National Blend of Models: an estimate."
						>
							at cloud height
						</span>{/if}
				</div>
			</div>
		{:else if loadError}
			<p class="note">{loadError}</p>
		{:else}
			<p class="note">{empty}</p>
		{/if}
	</div>
	<div class="foot">
		{#if weather === 'wind'}
			<div class="seg sideways sub" role="group" use:glide aria-label="Wind">
				<button
					aria-pressed={prefs.mapWind === 'gust'}
					onclick={() => prefs.setMapWind('gust')}
					title="Gusts near the ground"
				>
					Gusts
				</button>
				{#each WIND_LEVELS as l (l.id)}
					<button
						aria-pressed={prefs.mapWind === l.id}
						onclick={() => prefs.setMapWind(l.id)}
						title={`The wind at ${aloftHeight(l.m, units)} (${l.hpa} hPa), round the world`}
					>
						{l.label}
					</button>
				{/each}
			</div>
		{/if}
		{#if weather === 'ocean'}
			<div class="seg sideways sub" role="group" use:glide aria-label="Ocean temperature">
				<button
					aria-pressed={prefs.mapOcean === 'actual'}
					onclick={() => prefs.setMapOcean('actual')}
				>
					Actual
				</button>
				<button
					aria-pressed={prefs.mapOcean === 'anomaly'}
					onclick={() => prefs.setMapOcean('anomaly')}
					title="Against the day's average, 1991–2020"
				>
					vs average
				</button>
			</div>
		{/if}
		{#if weather === 'longrange'}
			<div class="seg sideways sub" role="group" use:glide aria-label="Long range view">
				{#each LONG_VIEWS as v (v.id)}
					<button
						aria-pressed={prefs.mapLongRange === v.id}
						onclick={() => prefs.setMapLongRange(v.id)}
						title={v.title}
					>
						{v.label}
					</button>
				{/each}
			</div>
		{/if}
		{#snippet keys()}
			{#if weather === 'longrange'}
				<!-- The view's colours in one row beside its buttons; every colour in words is on
			     the map's legend card. -->
				{@const lk = longKey(prefs.mapLongRange, units)}
				<span class="key long-key" aria-label="Key, {lk.title}" title={lk.title}>
					{#if lk.pattern}
						<span class="end">Colder</span>
						<span class="pgrid" aria-hidden="true">
							{#each lk.pattern as row, r (r)}
								{#each row as c (c.label)}
									<i
										class:clear={!c.color}
										style:background={c.color ?? 'transparent'}
										title={c.label}
									></i>
								{/each}
							{/each}
						</span>
						<span class="end">Milder</span>
						<span class="wetdry"><small>Wet</small><small>Dry</small></span>
					{:else if lk.ramp}
						<span class="end num">{lk.ramp.lo}</span>
						<span class="lramp" aria-hidden="true" style:background={lk.ramp.gradient}></span>
						<span class="end num">{lk.ramp.hi}</span>
					{/if}
				</span>
			{:else if weather === 'snowlevel'}
				<!-- What falls at the ground: three colours, the same as the radar's. Zoomed in, the
			     height where snow starts at the map's centre. -->
				<span class="key line-key" aria-label="Key">
					{#each [...SNOWLINE_KINDS].reverse() as k (k.kind)}
						<span class="kind">
							<i class="sw" style:background={k.color} aria-hidden="true"></i>{`${k.label} `}
						</span>
					{/each}
					<!-- Where snow starts at the map's centre; its slot stays at every zoom. -->
					<span class="frz num" title="Snow line at the map's centre">
						Snow line {snowLine == null ? '–' : elevation(snowLine + MIX_BAND_M, units)}
					</span>
				</span>
			{:else if cells}
				<span class="key total-key" aria-label="Key, {cells.unit}">
					<span class="name">{cells.unit}</span>
					<span class="ticks-ramp">
						{#each cells.steps as s (s.from)}
							<span
								class="cell"
								class:dark={darkCell(s.color)}
								style:background={weather === 'temp' && field
									? tempCell(s.from)
									: weather === 'ocean'
										? oceanCell(s.from)
										: weather === 'pressure'
											? pressureCell(s.from)
											: s.color}
							>
								{cells.tick(s.from)}
							</span>
						{/each}
					</span>
					{#if weather === 'temp'}
						<!-- The colours' freezing line as a height at the map's centre, to read beside
					     the snow level (usually lower); its slot stays at every zoom. -->
						<span class="frz num" title="At the map's centre">
							{units === 'imperial' ? '32°F' : '0°C'}
							{freezeLine == null ? '–' : elevation(Math.max(0, freezeLine), units)}
						</span>
					{/if}
				</span>
			{:else if weather === 'clouds'}
				{#if current?.past}
					<span
						class="key"
						aria-label="Key"
						title="GOES-West: true colour by day, infrared at night"
					>
						<span class="name">Satellite</span>
					</span>
				{:else}
					<!-- The pictures' greys, clear to overcast (cloudgl.ts coverColor). -->
					<span class="key cloud-key" aria-label="Key, cloud cover">
						<span class="end">Clear</span>
						<span class="cramp" aria-hidden="true"></span>
						<span class="end">Overcast</span>
					</span>
				{/if}
			{:else}
				<span class="key">
					{#each legendRamps as r (r.kind)}
						<span class="kind">
							<span class="name">{r.label}</span>
							<!-- The pictures run smoothly between these colours, so the key does too
						     (fading in from the lightest rates). -->
							<span
								class="ramp"
								aria-hidden="true"
								style:width="{r.steps.length * 9}px"
								style:background={rampGradient(r)}
							></span>
							<span class="top">{rampTop(r, units)}</span>
						</span>
					{/each}
					{#if prefs.mapRadarGaps === 'on' && current?.kind !== 'forecast'}
						<span class="kind" title="Where no radar sees, the forecast fills in">
							<i class="sw gapsw" aria-hidden="true"></i>no radar
						</span>
					{/if}
				</span>
			{/if}
		{/snippet}
		{#if onkey}
			<!-- The key pops up the full one above the panel; its chevron's slot is always there,
			     so opening it moves nothing. -->
			<button
				class="keybtn"
				aria-expanded={keyOpen}
				title={keyOpen ? 'Close the key' : 'Show the key'}
				onclick={onkey}
			>
				{@render keys()}<svg
					class="chev"
					viewBox="0 0 24 24"
					width="14"
					height="14"
					aria-hidden="true"
				>
					<path d={keyOpen ? 'M7 10l5 5 5-5' : 'M7 14l5-5 5 5'} />
				</svg>
			</button>
		{:else}
			{@render keys()}
		{/if}
	</div>
</section>

<style>
	.controls {
		--buffered: color-mix(in srgb, var(--accent) 28%, transparent);
	}
	/* A note inside the controls sits in the flow, not over the map. */
	.controls .note {
		position: static;
		max-width: none;
		margin: 0;
		padding: 0 4px;
		color: var(--text-2);
		font-weight: 500;
		cursor: default;
	}
	/* Placed by the map's dock (MapView), under the terrain controls when both show. */
	.controls {
		position: relative;
		display: grid;
		gap: 6px;
		padding: 8px 12px 8px 8px;
		border-radius: 18px;
		font-size: var(--fs-sm);
	}
	/* A layer's views: 24 px buttons, scrolling sideways when they don't all fit. */
	.foot .sub {
		flex: 0 1 auto;
		min-width: 0;
		max-width: 100%;
		margin-right: 6px;
		padding: 2px;
		overflow-x: auto;
		scrollbar-width: none;
	}
	.foot .sub::-webkit-scrollbar {
		display: none;
	}
	.foot .sub button {
		flex: 0 0 auto;
		min-height: 24px;
		font-size: var(--fs-2xs);
		font-weight: 600;
		padding: 0 10px;
	}
	.totals .one {
		font-size: var(--fs-xs);
	}
	.ticks-ramp .cell.dark {
		color: #fff;
	}
	.line-key {
		gap: 5px;
	}
	.cloud-key {
		gap: 5px;
		align-items: center;
	}
	.cloud-key .end {
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--text-2);
	}
	.cramp {
		width: 72px;
		height: 10px;
		border-radius: 3px;
		box-shadow: inset 0 0 0 1px rgb(0 0 0 / 0.15);
		background: linear-gradient(90deg, #eef1f5, #8e97a7);
	}
	.sw {
		display: inline-block;
		width: 10px;
		height: 10px;
		border-radius: 3px;
		box-shadow: inset 0 0 0 1px rgb(0 0 0 / 0.2);
	}
	/* The map's hatching for what the forecast filled in where radar is blind. */
	.sw.gapsw {
		background: repeating-linear-gradient(
			-45deg,
			rgb(120 170 230 / 0.85) 0 2px,
			rgb(120 170 230 / 0.4) 2px 4px
		);
	}
	/* Two fixed rows under the mode switch, so the box never changes size: the player
	   (or the total's window), then one line of key. */
	.main {
		height: 50px;
		display: flex;
		align-items: center;
		min-width: 0;
	}
	.main > * {
		flex: 1;
		min-width: 0;
	}
	.main .note {
		display: -webkit-box;
		-webkit-box-orient: vertical;
		-webkit-line-clamp: 2;
		line-clamp: 2;
		overflow: hidden;
		font-size: var(--fs-xs);
		line-height: 1.3;
	}
	.foot {
		height: 28px;
		display: flex;
		align-items: center;
		min-width: 0;
		overflow: hidden;
	}
	/* Only beside the long range's views: its whole width, always; the views scroll
	   instead. */
	.keybtn {
		flex: 0 0 auto;
		gap: 4px;
		display: flex;
		align-items: center;
		min-width: 0;
		height: 100%;
		padding: 0 4px;
		/* No overhang on the right: the row hides overflow, and focusing a button that
		   sticks out scrolls the row to show it. */
		margin: 0 0 0 -4px;
		border: 0;
		border-radius: 8px;
		background: none;
		color: inherit;
		font: inherit;
		text-align: left;
		cursor: pointer;
	}
	.keybtn:hover {
		background: var(--hover);
	}
	.chev {
		flex-shrink: 0;
		fill: none;
		stroke: var(--text-2);
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.keypop {
		position: absolute;
		right: 0;
		bottom: calc(100% + 8px);
		z-index: 2;
		max-width: 100%;
	}
	.foot .key {
		flex: 1;
		min-width: 0;
		flex-wrap: nowrap;
		white-space: nowrap;
		overflow: hidden;
	}
	/* The window picker scrolls sideways on a phone; the dates sit under it. */
	.totals {
		display: flex;
		flex-direction: column;
		align-items: stretch;
		gap: 3px;
	}
	.totals .seg {
		flex: 0 0 auto;
		display: flex;
		overflow-x: auto;
		scrollbar-width: none;
		-webkit-overflow-scrolling: touch;
	}
	.totals .seg::-webkit-scrollbar {
		display: none;
	}
	.totals .span {
		min-width: 0;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.totals .seg button {
		font-size: var(--fs-xs);
		padding: 3px 9px;
	}
	.totals .span {
		font-size: var(--fs-2xs);
	}
	.totals .seg button {
		min-width: 44px;
		flex: 0 0 auto;
		white-space: nowrap;
	}
	.total-key {
		gap: 6px;
	}
	/* The long range's key beside its views: a bar with its ends, or the pattern's grid. */
	.long-key {
		flex: 0 0 auto;
		gap: 5px;
		align-items: center;
	}
	.long-key .end {
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--text-2);
	}
	.lramp {
		width: 72px;
		height: 10px;
		border-radius: 3px;
		box-shadow: inset 0 0 0 1px var(--border);
	}
	.pgrid {
		display: grid;
		grid-template-columns: repeat(3, 9px);
		grid-auto-rows: 6px;
		gap: 1px;
	}
	.pgrid i {
		border-radius: 1px;
	}
	.pgrid i.clear {
		box-shadow: inset 0 0 0 1px var(--border);
	}
	.wetdry {
		display: grid;
		line-height: 1;
		font-size: var(--fs-3xs);
		color: var(--text-3);
	}
	.frz {
		flex: 0 0 auto;
		/* Room for "32°F 18,500 ft" (the tropics) from the start, so the colours beside it
		   keep their width as it fills in. */
		min-width: 14ch;
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--text-2);
	}
	.ticks-ramp {
		display: flex;
		flex: 1;
		min-width: 0;
		border-radius: 4px;
		overflow: hidden;
	}
	.ticks-ramp .cell {
		flex: 1;
		text-align: center;
		font: 600 0.62rem/1.6 var(--font-num, sans-serif);
		color: var(--d-ink); /* dark ink on the fixed light colour */
	}
	.player {
		display: flex;
		align-items: center;
		gap: 10px;
	}
	.play {
		width: 38px;
		height: 38px;
		flex-shrink: 0;
		display: grid;
		place-items: center;
		border: 0;
		border-radius: 999px;
		background: var(--accent);
		color: var(--on-accent);
		cursor: pointer;
	}
	.play svg {
		fill: currentColor;
		stroke: currentColor;
		stroke-width: 2.4;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.track {
		flex: 1;
		min-width: 0;
		position: relative;
	}
	.track input {
		width: 100%;
		margin: 0;
		accent-color: var(--accent);
		background: var(--buffer, none);
		border-radius: 999px;
	}
	.ticks {
		position: relative;
		height: 13px;
		margin: 0 8px;
	}
	.ticks span {
		position: absolute;
		top: 0;
		transform: translateX(-50%);
		font-size: var(--fs-2xs);
		color: var(--text-2);
		border-left: 1px solid var(--border);
		padding-left: 3px;
		line-height: 1;
		white-space: nowrap;
	}
	.ticks span.now {
		color: var(--accent-ink);
		font-weight: 600;
		border-left-color: var(--accent);
	}
	/* The "Less certain" mark (10 days out): its tick at the spot and the words after it.
	   A firmer tick than a day's, also on the temperature's slider. */
	.ticks span.lc {
		transform: none;
		min-height: 13px;
		border-left-color: var(--text-2);
	}
	.ticks span.firm {
		border-left-color: var(--text-2);
	}
	/* One width whatever it says, so the slider beside it never changes size while it's
	   being dragged. Wide enough for the longest labels ("Tue 11 PM–12 AM",
	   "6-hour avg · in 15 days", "radar · 2 h 48 min ago"). */
	.time {
		display: grid;
		text-align: right;
		flex: 0 0 8.1rem;
		width: 8.1rem;
		line-height: 1.25;
		font-variant-numeric: tabular-nums;
	}
	.time strong {
		color: var(--text);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.time span {
		position: relative;
		color: var(--text-2);
		font-size: var(--fs-2xs);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.time span.fc {
		color: var(--accent-ink);
	}
	.time span.nc {
		color: var(--text);
	}
	/* The nowcast's stretch: a thin bar just above the slider, inset like the ticks. */
	.bands {
		position: absolute;
		top: -3px;
		left: 8px;
		right: 8px;
		height: 3px;
		pointer-events: none;
	}
	.nowband {
		position: absolute;
		top: 0;
		height: 100%;
		border-radius: 2px;
		background: color-mix(in srgb, var(--accent) 60%, transparent);
	}
	/* The 3- and 6-hour stretch: dashed, to read as coarser. */
	.extband {
		position: absolute;
		top: 0;
		height: 100%;
		border-radius: 2px;
		background: repeating-linear-gradient(
			90deg,
			color-mix(in srgb, var(--text-2) 55%, transparent) 0 4px,
			transparent 4px 7px
		);
	}
	/* The pressure's averages: dotted, coarser again. */
	.avgband {
		position: absolute;
		top: 0;
		height: 100%;
		border-radius: 2px;
		background: repeating-linear-gradient(
			90deg,
			color-mix(in srgb, var(--text-2) 55%, transparent) 0 2px,
			transparent 2px 6px
		);
	}
	.spin {
		display: inline-block;
		width: 9px;
		height: 9px;
		margin-right: 5px;
		border: 2px solid currentColor;
		border-right-color: transparent;
		border-radius: 50%;
		vertical-align: -1px;
		animation: spin 0.8s linear infinite;
	}
	@keyframes spin {
		to {
			transform: rotate(360deg);
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.spin {
			animation-duration: 3s;
		}
	}
	.note {
		margin: 4px 6px;
		color: var(--text-2);
	}
	.key {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 4px 12px;
		font-size: var(--fs-2xs);
		color: var(--text-2);
		padding-left: 4px;
	}
	.kind {
		display: inline-flex;
		align-items: center;
		gap: 5px;
	}
	.kind .name {
		font-weight: 600;
		color: var(--text);
	}
	.ramp {
		display: inline-flex;
		height: 9px;
		border-radius: 3px;
		overflow: hidden;
		box-shadow: inset 0 0 0 1px rgb(0 0 0 / 0.08);
	}
	/* Phones: keep the key to one line; the amounts are in the info panel. */
	@media (max-width: 640px) {
		.key .top {
			display: none;
		}
	}
</style>
