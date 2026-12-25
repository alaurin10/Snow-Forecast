<!--
  "This spot": the map panel's content for the tapped spot itself, in three sections in a
  fixed order, one line per row (label left, value right). While the long range layer is
  on, its weeks and months come first, in the layer's view; otherwise they close section 2.
  1. Terrain: elevation, slope and the way it faces; when direct sun reaches it on the day
     in question; the likely wind effect there while the wind layer is on.
  2. Snow & weather, from the map's weather on the server: forecast snow for the next day,
     three days and week (at the spot's height, and for the model's area), at a few
     heights around it, the next two days hour by hour, the snow level, the pressure, the
     wind low, mid and high aloft and the gusts, snow on the ground and snow that fell.
     Beyond the map's area, the pressure and the wind aloft still (they cover the world).
  3. Avalanche, with the zones loaded: today's published rating for the spot's band and
     its zone; while the Avalanche layer is on, its class here and what's above.
  Rows keep their height while things load (skeletons), so nothing jumps when the numbers
  arrive; every caveat sits in one "About these numbers" at the foot.
-->
<script lang="ts">
	import type { UnitSystem } from '../units';
	import { elevation as fmtElevation } from '../units';
	import type { PointFacts } from './terrain/messages';
	import { FLAT_DEG, SLOPE_CLASSES, sectorOf, slopeClass } from './terrain/analysis';
	import { metresPerPixel } from './terrain/dem';
	import type { SunFacts } from './terrain/shade';
	import { windWord } from './terrain/wind';
	import { dangerWord } from '../conditions';
	import { BAND_WORDS, type AvyHere } from './avalanche';
	import { CONCERN_CLASSES, type ConcernProblem } from './terrain/concern';
	import type { AvySpot } from './terrain/avygrid';
	import type { PointOut } from '../types.gen';
	import { RAMPS, type PrecipKind } from '../radar';
	import { radarNow, type RadarNow } from './radarnow';
	import {
		pressure as fmtPressure,
		pressureChange,
		snow as fmtSnow,
		speed as fmtSpeed,
		temperature as fmtTemp
	} from '../units';
	import { aloftHeight, pressureAt, signed, tempAt, WIND_LEVELS } from './weather';
	import {
		cpcValues,
		daySpan,
		inkOn,
		LONG_CELL_CAPTION,
		longCell,
		longWeekWords,
		monthName,
		monthTick,
		weekSpan
	} from './longrange';
	import type { MapLongRange } from '../prefs.svelte';
	import { elevationLadder, snowAtElevation, TERRAIN_NOTE } from './layers/snowtiles';
	import { areaText } from './here';

	type Pending = 'loading' | 'ready' | 'none';

	interface Props {
		lat: number;
		facts: PointFacts | null;
		error: string | null;
		units: UnitSystem;
		/** Direct sun at the spot through a day. */
		sun?: SunFacts | null;
		sunState?: Pending;
		/** Wind effect at the spot (−1 stripped to 1 loaded) and the stretch of forecast it's for. */
		wind?: { value: number; window: string } | null;
		/** 'none' when the wind layer is off (no row). */
		windState?: Pending;
		/** Null while the zones load, or where there is no zone. */
		avy?: AvyHere | null;
		/** The Avalanche layer here, while it's on (false: it isn't): undefined until worked
		 *  out, null where it has nothing to say. */
		avalanche?: AvySpot | null | false;
		/** What the map's weather says here; null while it loads or if it couldn't be had. */
		point?: PointOut | null;
		pointState?: 'loading' | 'ready' | 'failed';
		onzone?: () => void;
		/** The glacier the spot is on (its whole area once known), and its own card. */
		glacier?: { name: string; area?: number | null } | null;
		onglacier?: () => void;
		/** The ATES rating mapped here. */
		ates?: { name: string; color?: string } | null;
		/** The full forecast for this spot (the spot page), when the server makes one. */
		forecastHref?: string | null;
		/** The long range layer's view while it's on; the weeks ahead follow it. */
		longView?: MapLongRange | null;
	}

	let {
		lat,
		facts,
		error,
		units,
		sun = null,
		sunState = 'loading',
		wind = null,
		windState = 'none',
		avy = null,
		avalanche = false,
		point = null,
		pointState = 'ready',
		onzone,
		glacier = null,
		onglacier,
		ates = null,
		forecastHref = null,
		longView = null
	}: Props = $props();
	const sign = (n: number) => (n > 0 ? `+${n}` : n < 0 ? `−${-n}` : '0');

	const SECTOR_WORDS: Record<string, string> = {
		N: 'north',
		NE: 'northeast',
		E: 'east',
		SE: 'southeast',
		S: 'south',
		SW: 'southwest',
		W: 'west',
		NW: 'northwest'
	};

	const cls = $derived(facts ? slopeClass(facts.slope) : -1);
	const flat = $derived(!!facts && facts.slope < FLAT_DEG);
	const sector = $derived(facts ? sectorOf(facts.aspect) : 'N');
	const land = $derived(!error && !facts?.sea);
	/** How fine the elevation behind the numbers is, in words. */
	const grid = $derived.by(() => {
		if (!facts) return '';
		const m = metresPerPixel(lat, facts.srcZ);
		const fine = m < 1.5 ? `${m.toFixed(1)} m` : `${Math.round(m)} m`;
		return units === 'imperial' ? `${Math.max(1, Math.round(m * 3.28084))} ft` : fine;
	});
	const slopeGrid = $derived(
		facts
			? units === 'imperial'
				? `${Math.round(facts.metresPerPixel * 3.28084)} ft`
				: `${Math.round(facts.metresPerPixel)} m`
			: ''
	);
	const clock = (ms: number) =>
		new Date(ms).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
	const zone = $derived(
		sun?.first != null
			? (new Date(sun.first)
					.toLocaleTimeString('en-US', { timeZoneName: 'short' })
					.split(' ')
					.pop() ?? '')
			: ''
	);
	/** "today", or "Dec 21" for another day. */
	const sunDay = $derived.by(() => {
		if (!sun) return '';
		const [y, m, d] = sun.date;
		const now = new Date();
		if (y === now.getFullYear() && m === now.getMonth() + 1 && d === now.getDate()) return 'today';
		return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-US', {
			month: 'short',
			day: 'numeric',
			timeZone: 'UTC'
		});
	});
	const sunHours = $derived(
		sun
			? sun.hours < 0.95
				? `${Math.round(sun.hours * 60)} min`
				: `${sun.hours.toFixed(1)} h`
			: ''
	);
	/** What the latest radar scan shows at the spot (inside the box, or the wide loop's
	 *  beyond it). */
	const radar = $derived(point ? radarNow(point.rates, (t) => clock(t * 1000)) : null);
	/** The wind low, mid and high aloft at the spot now (from the next frame on): these and
	 *  the pressure cover the world, so they're there beyond the map's box too. */
	const aloft = $derived.by(() => {
		if (!point) return [];
		const nowS = Date.now() / 1000;
		const names: Record<string, string> = {
			low: 'Wind low',
			ridge: 'Ridge wind',
			high: 'Jet stream'
		};
		return WIND_LEVELS.flatMap((l) => {
			const winds = point.aloft?.find((a) => a.hpa === l.hpa)?.winds ?? [];
			const w = winds.find((x) => x.t >= nowS - 1800 && x.kmh != null);
			if (!w || w.kmh == null) return [];
			return [
				{
					id: l.id,
					name: names[l.id],
					title: `The wind at ${aloftHeight(l.m, units)} (${l.hpa} hPa), in the open air`,
					kmh: w.kmh,
					dir: w.dir ?? null
				}
			];
		});
	});
	/** Sea-level pressure at the spot now and how it moves over the next day, for beyond
	 *  the map's box (inside it, `wx` has it with the spot's own height). */
	const farPressure = $derived.by(() => {
		if (!point || point.inside) return null;
		const nowS = Date.now() / 1000;
		const press = (point.pressure ?? []).filter((x) => x.msl != null);
		const now = press.find((x) => x.t >= nowS - 1800);
		if (!now || now.msl == null) return null;
		const day = press.find((x) => x.t >= now.t + 24 * 3600 - 1800);
		return { msl: now.msl, day: day?.msl != null ? day.msl - now.msl : null };
	});

	/** The sea's temperature, where the spot is water: at sea level by the elevation, or by
	 *  the coast's outline while there's none. */
	const sea = $derived.by(() => {
		const s = point?.sea;
		if (!s) return null;
		const water = facts ? facts.sea || facts.elevation < 0.5 : s.water;
		if (!water) return null;
		const day = (t: number) =>
			new Date(t * 1000).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
		return {
			c: s.c,
			day: day(s.t),
			// Against the usual, by its own day.
			anom:
				s.anom_c != null && s.anom_t != null
					? {
							text: `${signed(units === 'imperial' ? s.anom_c * 1.8 : s.anom_c)}°${units === 'imperial' ? 'F' : 'C'}`,
							day: day(s.anom_t)
						}
					: null
		};
	});

	/** The temperature at the spot's own height (the layer's sea-level value brought up the
	 *  same way), now and its range over the next three days: in the map's box and beyond. */
	const air = $derived.by(() => {
		const nowS = Date.now() / 1000;
		const lapse = point?.temp_lapse_c_per_km ?? 6.5;
		const spotM = facts ? (facts.sea ? 0 : facts.elevation) : null;
		const here = (x: { c: number | null; sea_c: number | null }) =>
			spotM != null && x.sea_c != null ? tempAt(x.sea_c, spotM, lapse) : x.c;
		const temps = (point?.temp ?? []).filter((x) => x.t >= nowS - 1800);
		const next = temps
			.filter((x) => x.t <= nowS + 72 * 3600)
			.map(here)
			.filter((v): v is number => v != null);
		return {
			now: temps.length ? here(temps[0]) : null,
			low: next.length ? Math.min(...next) : null,
			high: next.length ? Math.max(...next) : null,
			atSpot: spotM != null
		};
	});

	/** The weather numbers worth showing at the spot, or null outside the map's box. */
	const wx = $derived.by(() => {
		if (!point || !point.inside) return null;
		const nowS = Date.now() / 1000;
		const total = (w: number) => point.totals.find((t) => t.window === w)?.cm ?? null;
		const soon = <T extends { t: number }>(xs: T[]) => xs.find((x) => x.t >= nowS - 1800) ?? null;
		const level = soon(point.snow_level);
		const levels = point.snow_level
			.filter((x) => x.t <= nowS + 72 * 3600 && x.value != null)
			.map((x) => x.value!);
		const ridge = soon(point.ridge);
		const gust = soon(point.gust);
		// Air pressure: the layer's sea-level value, taken up to the spot's height through
		// the temperature there; and how the sea-level pressure moves over the next day.
		const press = (point.pressure ?? []).filter((x) => x.msl != null);
		const pNow = soon(press);
		const pDay = pNow ? press.find((x) => x.t >= pNow.t + 24 * 3600 - 1800) : undefined;
		// The next 48 hourly forecast frames, each a cell in its colour.
		const hours = point.rates.filter((r) => r.kind === 'forecast' && r.span_h <= 1).slice(0, 48);
		const strip = hours.map((r) => ({
			t: r.t,
			color: r.type
				? (RAMPS[r.type as PrecipKind].steps.find((s) => s.from === r.low)?.color ?? 'transparent')
				: 'transparent'
		}));
		const firstWet = hours.find((r) => r.type);
		// Snow by elevation: at the spot's own height, and three days' worth at a few
		// heights around it.
		const elevs = point.elevations ?? [];
		const spotM = facts ? (facts.sea ? 0 : facts.elevation) : null;
		const byElev = (w: number) => point.totals.find((t) => t.window === w)?.by_elevation;
		const at = (w: number, m: number | null) => snowAtElevation(byElev(w), elevs, m);
		const here = [at(24, spotM), at(72, spotM), at(168, spotM)] as const;
		const adjusted = here.some((v) => v != null);
		const ladderWindow = byElev(72) ? 72 : byElev(24) ? 24 : 0;
		const ladder =
			spotM != null && ladderWindow && !facts?.sea
				? elevationLadder(spotM, units === 'imperial').map((m) => ({
						m,
						cm: at(ladderWindow, m)
					}))
				: [];
		return {
			snow: here,
			area: [total(24), total(72), total(168)] as const,
			adjusted,
			ladder,
			ladderLabel: ladderWindow === 72 ? '3 days' : '24 h',
			hasTotals: point.totals.length > 0,
			level: level?.value ?? null,
			lowest: levels.length ? Math.min(...levels) : null,
			ridge,
			gust: gust?.value ?? null,
			msl: pNow?.msl ?? null,
			pressure: pNow?.msl != null && spotM != null ? pressureAt(pNow.msl, spotM, air.now) : null,
			pressureDay: pNow?.msl != null && pDay?.msl != null ? pDay.msl - pNow.msl : null,
			depth: point.depth?.cm ?? null,
			fell: point.observed.filter((o) => o.cm != null),
			strip,
			firstWet: firstWet
				? `${firstWet.type} from ${new Date((firstWet.t - 3600) * 1000)
						.toLocaleString('en-US', { weekday: 'short', hour: 'numeric' })
						.replace(',', '')}`
				: hours.length
					? 'Dry for the next two days'
					: ''
		};
	});
	/** ECMWF's weeks ahead (the long range layer's numbers), each week as the layer's view
	 *  shows it (snowfall against the usual when the layer is off), and the week where the
	 *  forecast ends in words. */
	const cellView = $derived(longView ?? 'snow');
	const cellOf = (w: Parameters<typeof longCell>[0]) => {
		const c = longCell(w, cellView, units);
		return {
			text: c.text,
			color: c.color ?? 'transparent',
			ink: c.color ? inkOn(c.color) : 'var(--text)'
		};
	};
	const longWeeks = $derived(
		(point?.long_range?.weeks ?? []).map((w) => ({
			start: w.start,
			...cellOf(w),
			title: `${weekSpan(w.start)}: ${longWeekWords(w, units)}`
		}))
	);
	/** And SEAS5's months after them, the same way. */
	const longMonths = $derived(
		(point?.long_range?.months ?? []).map((m) => ({
			start: m.start,
			tick: monthTick(m.start),
			...cellOf(m),
			title: `${monthName(m.start)}: ${longWeekWords(m, units)}`
		}))
	);
	/** NOAA's forecasters at a spot in the US: their outlooks and heavy-snow risk, as
	 *  short values (the dates in the row's title). */
	const cpcRows = $derived([
		...(point?.cpc?.outlooks ?? []).map((o) => ({
			key: o.kind,
			name: o.label,
			title: daySpan(o.start, o.end),
			value: cpcValues(o)
		})),
		...(point?.cpc?.heavy_snow ?? []).map((h, i) => ({
			key: `snow${i}`,
			name: 'Heavy snow',
			title: '',
			value: `${h.risk[0].toUpperCase()}${h.risk.slice(1)} · ${daySpan(h.start, h.end)}`
		}))
	]);
	const factors = $derived((avalanche && avalanche.factors) || null);
	const above = $derived((avalanche && avalanche.above) || null);
	const size = (n: number) => String(n);
	/** A listed problem in a line: its name, likelihood and sizes, as published. */
	const problemLine = (p: ConcernProblem) =>
		[p.name, p.likelihood, p.sizes && [...new Set(p.sizes)].map(size).join('–')]
			.filter(Boolean)
			.join(' · ');
	const avySection = $derived(land && (!!avy || !!ates || avalanche !== false));
</script>

{#snippet aloftRows()}
	{#each aloft as a (a.id)}
		<div>
			<dt title={a.title}>{a.name}</dt>
			<dd>
				{a.dir != null ? `${sectorOf(a.dir)} ` : ''}{fmtSpeed(a.kmh, units)}
				<span class="faint">{aloftHeight(WIND_LEVELS.find((l) => l.id === a.id)!.m, units)}</span>
			</dd>
		</div>
	{/each}
{/snippet}

{#snippet seaRow()}
	{#if sea}
		<div>
			<dt>Sea temperature</dt>
			<dd>{fmtTemp(sea.c, units)} <span class="faint">· {sea.day}</span></dd>
		</div>
		{#if sea.anom}
			<div>
				<dt>Sea vs average</dt>
				<dd>{sea.anom.text} <span class="faint">· {sea.anom.day}</span></dd>
			</div>
		{/if}
	{/if}
{/snippet}

{#snippet airRow()}
	{#if air.now != null}
		<div>
			<dt title={air.atSpot ? "At this spot's height" : undefined}>Temperature</dt>
			<dd>
				{fmtTemp(air.now, units)}
				{#if air.low != null && air.high != null}
					<span class="faint">
						· {fmtTemp(air.low, units)} to {fmtTemp(air.high, units)} in 3 days
					</span>
				{/if}
			</dd>
		</div>
	{/if}
{/snippet}

{#snippet farRows()}
	{@render seaRow()}
	{@render airRow()}
	{#if farPressure}
		<div>
			<dt>Pressure</dt>
			<dd>
				{fmtPressure(farPressure.msl, units)} <span class="faint">at sea level</span>
				{#if farPressure.day != null}<span class="faint">
						· {pressureChange(farPressure.day, units)} in 24 h
					</span>{/if}
			</dd>
		</div>
	{/if}
	{@render aloftRows()}
{/snippet}

{#snippet longRows()}
	{#if longWeeks.length}
		<div class="next long">
			<div class="cap">
				<span>Weeks ahead · ECMWF</span>
				<span class="faint">{LONG_CELL_CAPTION[cellView]}</span>
			</div>
			<span class="weeks" role="list" aria-label="Weeks ahead">
				{#each longWeeks as w (w.start)}
					<b
						role="listitem"
						style:background={w.color}
						style:color={w.ink}
						title={w.title}
						aria-label={w.title}
					>
						{w.text}
					</b>
				{/each}
			</span>
		</div>
	{/if}
	{#if longMonths.length}
		<div class="next long">
			<div class="cap">
				<span>Months ahead · ECMWF seasonal</span>
				<span class="faint">{LONG_CELL_CAPTION[cellView]}</span>
			</div>
			<span class="weeks months" role="list" aria-label="Months ahead">
				{#each longMonths as m (m.start)}
					<b
						role="listitem"
						style:background={m.color}
						style:color={m.ink}
						title={m.title}
						aria-label={m.title}
					>
						<small>{m.tick}</small>{m.text}
					</b>
				{/each}
			</span>
		</div>
	{/if}
{/snippet}

{#snippet cpcBlock()}
	{#if cpcRows.length}
		<div class="next long">
			<div class="cap"><span>NOAA CPC</span></div>
			<dl class="mp-kv">
				{#each cpcRows as r (r.key)}
					<div>
						<dt title={r.title || undefined}>{r.name}</dt>
						<dd>{r.value}</dd>
					</div>
				{/each}
			</dl>
		</div>
	{/if}
{/snippet}

{#snippet longSkel()}
	{#each ['Weeks ahead', 'Months ahead'] as k (k)}
		<div class="next long">
			<div class="cap"><span>{k}</span></div>
			<span class="weeks skel-weeks" class:months={k === 'Months ahead'}><b></b></span>
		</div>
	{/each}
{/snippet}

{#snippet radarRow(r: RadarNow)}
	<div>
		<dt>Radar now</dt>
		<dd>
			{r.now}{#if r.filled}<span class="faint" title="No radar sees the ground well here">
					· from the forecast
				</span>{/if}{#if r.change}<span class="faint"> · {r.change}</span>{/if}
		</dd>
	</div>
{/snippet}

<div class="insp">
	{#if longView && pointState !== 'failed'}
		<section aria-label="Long range">
			<h3 class="eyebrow">Long range</h3>
			{#if pointState === 'loading'}{@render longSkel()}{:else}{@render longRows()}{/if}
		</section>
	{/if}
	<section aria-label="Terrain">
		<h3 class="eyebrow">Terrain</h3>
		{#if error}
			<p class="faint msg">{error}</p>
		{:else if facts?.sea}
			<p class="msg">Water, at sea level.</p>
		{:else}
			<dl class="mp-stats">
				<div class="mp-stat">
					<dt class="eyebrow">Elevation</dt>
					<dd class="v">
						{#if facts}{fmtElevation(facts.elevation, units)}{:else}<span class="mp-skel"
							></span>{/if}
					</dd>
				</div>
				<div class="mp-stat">
					<dt class="eyebrow">Slope</dt>
					<dd class="v">
						{#if facts}
							{Math.round(facts.slope)}°{#if cls >= 0}<i
									class="sw"
									style:background={SLOPE_CLASSES[cls].color}
									title={SLOPE_CLASSES[cls].label}
									aria-hidden="true"
								></i>{/if}
						{:else}<span class="mp-skel short"></span>{/if}
					</dd>
				</div>
				<div class="mp-stat">
					<dt class="eyebrow">Faces</dt>
					<dd class="v">
						{#if !facts}<span class="mp-skel short"></span>
						{:else if flat}
							<small>flat</small>
						{:else}
							<span title={SECTOR_WORDS[sector]}>{sector}</span>
							<small>{Math.round(facts.aspect)}°</small>
						{/if}
					</dd>
				</div>
			</dl>
			<dl class="mp-kv">
				<div>
					<dt>Sun {sunDay}</dt>
					<dd>
						{#if !facts || sunState === 'loading'}<span class="mp-skel"></span>
						{:else if !sun}<span class="faint">–</span>
						{:else if sun.first != null && sun.last != null}
							{clock(sun.first)} – {clock(sun.last)}
							<span class="faint">{zone} · {sunHours}</span>
						{:else if sun.sunrise == null}
							<span class="faint">no sunrise or sunset</span>
						{:else}
							No direct sun
						{/if}
					</dd>
				</div>
				{#if windState !== 'none'}
					<div>
						<dt>Wind effect</dt>
						<dd title={wind?.window}>
							{#if windState === 'loading' || !facts}<span class="mp-skel"></span>
							{:else if wind}{windWord(wind.value)}
								<span class="faint">· {wind.window.toLowerCase()}</span>
							{:else}<span class="faint">–</span>{/if}
						</dd>
					</div>
				{/if}
				{#if glacier}
					<div>
						<dt>On a glacier</dt>
						<dd>
							<button class="link" onclick={() => onglacier?.()} title={glacier.name}>
								{glacier.name}{glacier.area ? ` · ${areaText(glacier.area, units)}` : ''} ›
							</button>
						</dd>
					</div>
				{/if}
			</dl>
		{/if}
	</section>

	<section aria-label="Snow and weather">
		<h3 class="eyebrow">Forecast snow</h3>
		{#if forecastHref && land}
			<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved by the map -->
			<a class="btn primary fullfc" href={forecastHref}>
				Full forecast here
				<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
					<path d="M9 6l6 6-6 6" />
				</svg>
			</a>
		{/if}
		{#if pointState === 'loading'}
			<dl class="mp-stats" aria-busy="true" aria-label="Loading the weather here">
				{#each ['Next 24 h', '3 days', '7 days'] as k (k)}
					<div class="mp-stat">
						<dt class="eyebrow">{k}</dt>
						<dd class="v"><span class="mp-skel short"></span></dd>
						<dd class="sub">&nbsp;</dd>
					</div>
				{/each}
			</dl>
			<div class="next">
				<div class="cap"><span>Next 48 h</span></div>
				<span class="strip skel-strip"></span>
			</div>
			<dl class="mp-kv">
				{#each ['Snow level', 'Ridge wind', 'On the ground'] as k (k)}
					<div>
						<dt>{k}</dt>
						<dd><span class="mp-skel"></span></dd>
					</div>
				{/each}
			</dl>
			{#if !longView}{@render longSkel()}{/if}
		{:else if pointState === 'failed'}
			<p class="faint msg">The weather here couldn't be loaded.</p>
		{:else if !wx && point?.wide && radar}
			<dl class="mp-kv">
				{@render radarRow(radar)}
				{@render farRows()}
			</dl>
			{#if !longView}{@render longRows()}{/if}{@render cpcBlock()}
		{:else if !wx && (sea || air.now != null || farPressure || aloft.length)}
			<dl class="mp-kv">
				{@render farRows()}
			</dl>
			{#if !longView}{@render longRows()}{/if}{@render cpcBlock()}
		{:else if !wx}
			<p class="faint msg">–</p>
			{#if !longView}{@render longRows()}{/if}{@render cpcBlock()}
		{:else}
			{#if wx.hasTotals}
				<dl class="mp-stats" aria-label="Forecast snow">
					{#each ['Next 24 h', '3 days', '7 days'] as k, i (k)}
						<div class="mp-stat">
							<dt class="eyebrow">{k}</dt>
							<dd class="v" class:zero={!(wx.adjusted ? wx.snow[i] : wx.area[i])}>
								{fmtSnow(wx.adjusted ? wx.snow[i] : wx.area[i], units)}
							</dd>
							<dd class="sub" title={wx.adjusted ? TERRAIN_NOTE : undefined}>
								{wx.adjusted ? `area ${fmtSnow(wx.area[i], units)}` : 'for the area'}
							</dd>
						</div>
					{/each}
				</dl>
				{#if wx.ladder.length}
					{@const top = Math.max(1, ...wx.ladder.map((r) => r.cm ?? 0))}
					<figure class="ladder" aria-label="Snow by height, {wx.ladderLabel}">
						<figcaption>By height · {wx.ladderLabel}</figcaption>
						<div class="bars">
							{#each wx.ladder as r (r.m)}
								<div class="col">
									<span class="val num" class:zero={!r.cm}>{fmtSnow(r.cm, units)}</span>
									<i style:height="{r.cm ? Math.max(3, Math.round((r.cm / top) * 34)) : 0}px"></i>
									<span class="el num">{fmtElevation(r.m, units)}</span>
								</div>
							{/each}
						</div>
					</figure>
				{/if}
			{/if}
			{#if wx.strip.length}
				<div class="next">
					<div class="cap">
						<span>Next 48 h</span>
						<span class="faint" title={wx.firstWet}>{wx.firstWet}</span>
					</div>
					<span class="strip" role="img" aria-label={wx.firstWet}>
						{#each wx.strip as c (c.t)}<b style:background={c.color}></b>{/each}
					</span>
				</div>
			{/if}
			<dl class="mp-kv">
				{#if radar}{@render radarRow(radar)}{/if}
				{#if wx.level != null}
					<div>
						<dt>Snow level</dt>
						<dd>
							{fmtElevation(wx.level, units)}
							{#if wx.lowest != null && wx.lowest < wx.level - 100}
								<span class="faint">· lowest {fmtElevation(wx.lowest, units)}</span>
							{/if}
						</dd>
					</div>
				{/if}
				{@render seaRow()}
				{@render airRow()}
				{#if wx.msl != null}
					<div>
						<dt title="At this spot's height, from the sea-level pressure and the temperature">
							Pressure
						</dt>
						<dd>
							{#if wx.pressure != null}{fmtPressure(wx.pressure, units)}
								<span class="faint">· sea level {fmtPressure(wx.msl, units)}</span>
							{:else}{fmtPressure(wx.msl, units)} <span class="faint">at sea level</span>{/if}
							{#if wx.pressureDay != null}<span class="faint">
									· {pressureChange(wx.pressureDay, units)} in 24 h
								</span>{/if}
						</dd>
					</div>
				{/if}
				{#if aloft.length}
					{@render aloftRows()}
				{:else if wx.ridge?.kmh != null}
					<div>
						<dt>Ridge wind</dt>
						<dd>
							{wx.ridge.dir != null ? `${sectorOf(wx.ridge.dir)} ` : ''}{fmtSpeed(
								wx.ridge.kmh,
								units
							)}
						</dd>
					</div>
				{/if}
				{#if wx.gust != null}
					<div>
						<dt>Gusts</dt>
						<dd>
							{fmtSpeed(wx.gust, units)} <span class="faint">near the ground</span>
						</dd>
					</div>
				{/if}
				{#if wx.depth != null}
					<div>
						<dt>On the ground</dt>
						<dd>{fmtSnow(wx.depth, units)}</dd>
					</div>
				{/if}
				{#if wx.fell.length}
					<div>
						<dt>Fell</dt>
						<dd>
							{#each wx.fell as o, i (o.hours)}{i ? ' · ' : ''}{fmtSnow(o.cm, units)}
								<span class="faint">{o.hours} h</span>{/each}
						</dd>
					</div>
				{/if}
			</dl>
			{#if !longView}{@render longRows()}{/if}{@render cpcBlock()}
		{/if}
	</section>

	{#if avySection}
		<section aria-label="Avalanche">
			<h3 class="eyebrow">Avalanche</h3>
			<dl class="mp-kv">
				{#if avy}
					<div>
						<dt>{BAND_WORDS[avy.band]} {avy.day}</dt>
						<dd>
							{#if avy.level}
								<span class="danger d{avy.level}">{avy.level} · {dangerWord(avy.level)}</span>
							{:else}
								<span class="danger d0">{avy.status ?? 'No rating'}</span>
							{/if}
						</dd>
					</div>
					<div>
						<dt>Zone</dt>
						<dd>
							<button class="link" onclick={() => onzone?.()} title={avy.zone}>{avy.zone} ›</button>
						</dd>
					</div>
				{/if}
				{#if ates}
					<div>
						<dt>ATES</dt>
						<dd>
							{#if ates.color}<i class="sw" style:background={ates.color} aria-hidden="true"
								></i>{/if}
							{ates.name}
						</dd>
					</div>
				{/if}
				{#if avalanche !== false}
					<div>
						<dt>Start zone <span class="beta">beta</span></dt>
						<dd>
							{#if factors && factors.cls >= 0}
								<i
									class="sw"
									style:background={CONCERN_CLASSES[factors.cls].color}
									aria-hidden="true"
								></i>
								{CONCERN_CLASSES[factors.cls].label}
							{:else}
								<span class="faint">{avalanche === undefined ? '…' : factors ? 'No' : '–'}</span>
							{/if}
						</dd>
					</div>
					<div>
						<dt>Problem</dt>
						<dd class="line">
							{#if factors?.problem}
								{problemLine(factors.problem)}
							{:else}
								<span class="faint">{avalanche === undefined ? '…' : factors ? 'None' : '–'}</span>
							{/if}
						</dd>
					</div>
					<div>
						<dt>Above</dt>
						<dd class="line">
							{#if above}
								{`${above.problem ?? 'Slide'} ${size(above.size)} · ${fmtElevation(above.up, units)} up`}
							{:else}
								<span class="faint">
									{avalanche === undefined ? '…' : avalanche ? 'None' : '–'}
								</span>
							{/if}
						</dd>
					</div>
				{/if}
			</dl>
			{#if avalanche !== false}
				<details class="how">
					<summary>How?</summary>
					<p class="faint num">
						{#if factors?.base != null}
							({factors.base} danger {sign(factors.wind)} wind {sign(factors.sun)} sun) × {factors.slope.toFixed(
								2
							)} slope × {factors.match.toFixed(2)}
							{factors.problem?.name ?? 'match'} = {factors.score.toFixed(1)}
						{:else}–{/if}
					</p>
				</details>
			{/if}
		</section>
	{/if}

	<details class="about">
		<summary>About these numbers</summary>
		<div class="faint">
			{#if facts && !facts.sea}
				<p>
					Elevation grid {grid}{facts.fallback ? ' (backup source)' : ''}; slope over {slopeGrid}.
					Sun and wind effect come from the shape of the terrain alone: estimates.
				</p>
			{/if}
			{#if wx}
				<p>
					{#if wx.adjusted}
						From the map's weather: models 2.5–15 km across. “Here” is worked out for this spot's
						height (the model's precipitation, as snow above its snow level); “Area” and the rest
						are for the model's area, not this slope. {TERRAIN_NOTE}
					{:else}
						From the map's weather: models 2.5–15 km across, so numbers for the area, not this
						slope.
					{/if}
				</p>
			{/if}
			{#if avy}
				<p>
					Band from treeline taken as {fmtElevation(avy.treeline.band[0], units)}–{fmtElevation(
						avy.treeline.band[1],
						units
					)}{avy.treeline.own ? ` (your numbers for ${avy.treeline.name})` : ' (approximate)'}.
					Ratings exactly as published; they don't rate any one slope.
				</p>
			{/if}
			{#if avalanche !== false}<p>
					Start zones and what's above: this app's experimental arithmetic, not a forecast.
				</p>{/if}
		</div>
	</details>
</div>

<style>
	.insp {
		display: grid;
		gap: 18px;
	}
	section {
		display: grid;
		gap: 8px;
	}
	h3 {
		margin: 0 0 0 2px;
	}
	p {
		margin: 0;
	}
	.msg {
		font-size: var(--fs-xs);
	}
	dl,
	dd {
		margin: 0;
	}
	.mp-skel.short {
		width: 2.6rem;
	}
	/* A colour swatch beside a number: the slope's class, an ATES rating, the concern. */
	.sw {
		display: inline-block;
		flex: none;
		width: 10px;
		height: 10px;
		border-radius: 3px;
		box-shadow: inset 0 0 0 1px rgb(0 0 0 / 0.15);
		vertical-align: baseline;
	}
	.mp-kv dd .sw {
		margin-right: 5px;
	}
	.v.zero {
		color: var(--text-3);
	}
	.link {
		border: 0;
		background: transparent;
		color: var(--accent-ink, var(--accent));
		font: inherit;
		font-weight: 600;
		padding: 0;
		cursor: pointer;
		max-width: 100%;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	/* Snow at a few heights round the spot: little bars, like the overview's days. */
	.ladder {
		margin: 0;
		padding: 8px 12px 6px;
		border-radius: 14px;
		background: var(--surface-2);
	}
	figcaption {
		font-size: var(--fs-2xs);
		color: var(--text-3);
		margin-bottom: 4px;
	}
	.bars {
		display: grid;
		grid-auto-flow: column;
		grid-auto-columns: minmax(0, 1fr);
		gap: 8px;
		align-items: end;
	}
	.col {
		display: grid;
		justify-items: center;
		align-content: end;
		gap: 3px;
		height: 74px;
	}
	.col i {
		width: 44%;
		max-width: 26px;
		border-radius: 3px 3px 0 0;
		background: var(--snow);
	}
	.val {
		font-size: var(--fs-xs);
		font-weight: 650;
	}
	.val.zero {
		color: var(--text-3);
		font-weight: 500;
	}
	.el {
		width: 100%;
		text-align: center;
		border-top: 1px solid var(--border);
		padding-top: 3px;
		font-size: var(--fs-2xs);
		color: var(--text-2);
		white-space: nowrap;
	}
	.next {
		display: grid;
		gap: 4px;
		padding: 2px 2px 0;
	}
	.cap {
		display: flex;
		justify-content: space-between;
		gap: 8px;
		font-size: var(--fs-2xs);
		color: var(--text-2);
		min-height: 1.1rem;
	}
	.cap .faint {
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.strip {
		display: flex;
		height: 12px;
		width: 100%;
		border-radius: 4px;
		overflow: hidden;
		box-shadow: inset 0 0 0 1px var(--border);
	}
	.strip b {
		flex: 1;
	}
	.skel-strip {
		background: var(--grid);
	}
	.weeks {
		display: flex;
		gap: 2px;
		width: 100%;
	}
	.weeks b {
		flex: 1;
		min-width: 0;
		height: 20px;
		padding: 0 2px;
		border-radius: 4px;
		text-align: center;
		font-size: var(--fs-2xs);
		line-height: 20px;
		font-weight: 600;
		font-variant-numeric: tabular-nums;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
		color: var(--text);
		box-shadow: inset 0 0 0 1px var(--border);
	}
	.months b {
		height: 32px;
		line-height: 16px;
	}
	.months b small {
		display: block;
		font-size: var(--fs-3xs);
		font-weight: 500;
		opacity: 0.8;
	}
	.skel-weeks b {
		background: var(--grid);
		box-shadow: none;
	}
	.beta {
		font-size: var(--fs-3xs);
		font-weight: 700;
		text-transform: uppercase;
		letter-spacing: 0.04em;
		padding: 1px 4px;
		border-radius: 4px;
		background: var(--accent-soft);
		color: var(--accent-ink);
		vertical-align: 1px;
	}
	details summary {
		cursor: pointer;
		font-size: var(--fs-xs);
		font-weight: 600;
		color: var(--accent-ink, var(--accent));
		width: max-content;
	}
	.how p {
		/* Two lines, whether the sum takes one or both. */
		min-height: 2lh;
		margin-top: 4px;
		font-size: var(--fs-2xs);
	}
	.about {
		border-top: 1px solid var(--border);
		padding-top: 10px;
	}
	.about div {
		display: grid;
		gap: 6px;
		margin-top: 6px;
		font-size: var(--fs-2xs);
	}
	.fullfc {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		gap: 4px;
		text-decoration: none;
	}
	.fullfc svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
</style>
