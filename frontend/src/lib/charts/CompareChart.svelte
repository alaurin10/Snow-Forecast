<!-- Compare: the chosen locations on the forecast's own chart (its marks, frame, gestures
     and styles: marks.ts, frame.ts, plotgestures.ts, chart.css). On top the board
     (CompareBoard.svelte), which reads every metric at once and picks what's charted; then
     the plot, the days and the strip.
     Together, every location is on one plot in its own colour: snow as bars side by side
     with each running total over them, the rest a line each. Picking a location out adds
     what its own forecast chart shows (kinds of precipitation, the models' range, sustained
     wind, the freezing level) and fades the others. Stacked, each location has a plot of
     its own, one above another on one time axis and one scale, in the forecast's colours.
     Every part has a fixed size, and both views share one height: nothing here moves. -->
<script lang="ts">
	import './chart.css';
	import CompareChart from './CompareChart.svelte';
	import CompareBoard from '../components/CompareBoard.svelte';
	import { glide } from '../glide';
	import {
		boardRows,
		chartAxes,
		COMPARE_RANGES,
		dayCells,
		levelOf,
		LIFT_HOLD_KMH,
		lineValues,
		METRIC_NAMES,
		METRICS,
		shown,
		stepValue,
		tickText,
		type Axis,
		type CompareMetric,
		type CompareView,
		type Comparison,
		type Scope,
		type Timeline,
		type Track,
		type Win
	} from '../compare';
	import {
		availableRanges,
		clampWindow,
		nearest,
		pinchWindow,
		stepHours,
		stretch,
		windowStarts,
		type Step
	} from './forecast';
	import {
		coverBand,
		groupBars,
		linePath,
		nightPath,
		nightsShown,
		rainBars,
		rangeBand,
		ratioLines,
		snowBars,
		ZONES
	} from './marks';
	import {
		certaintyAt,
		dayEdges,
		dayName,
		LESS_CERTAIN_H,
		ROUGH_TREND_H,
		shortNames,
		stepWhen,
		stretchWhen,
		stripDaysOf,
		windowLimits,
		windowWhen
	} from './frame';
	import { converters, elevation, type UnitSystem } from '../units';
	import { dateOf, hourOf } from '../time';
	import { viewport } from '../viewport.svelte';
	import { prefs } from '../prefs.svelte';
	import { plotGestures } from './plotgestures';
	import ChartControls from './ChartControls.svelte';
	import DayRow from './DayRow.svelte';
	import FullChart from './FullChart.svelte';
	import { FullView } from './fullview.svelte';
	import LensStrip, { type StripBin } from './LensStrip.svelte';

	interface Props {
		timeline: Timeline;
		cmp: Comparison;
		/** Days shown: the comparison's, or the strip's while it stretches the window. */
		range?: number;
		units: UnitSystem;
		/** The slots in view. */
		win: Win;
		/** The time being read; null: the days in view (bindable, so it survives a change of
		 *  metric, and the full screen view shares it). */
		hoverT?: string | null;
		onmetric: (m: CompareMetric) => void;
		onview?: (v: CompareView) => void;
		/** A range button. */
		onrange?: (days: number) => void;
		/** The window moved or changed size: its start (ms; null: now), its days, and whether
		 *  it has settled. */
		onwindow?: (startMs: number | null, days: number, done: boolean) => void;
		/** Shown in the plot when no line is drawn. */
		empty?: string;
		/** The location that stands out: the one pointed at, or else the one picked. */
		hl?: string | null;
		/** The location picked (tapped or clicked), if any. */
		selected?: string | null;
		/** Pointing at a location with a mouse, or leaving it (null). */
		onhover?: (id: string | null) => void;
		/** Tapping or clicking a location: pick it, or clear it if it's the one picked. */
		onselect?: (id: string) => void;
		/** Locations with no line (yet): a row each, holding its place and saying why. */
		others?: { id: string; name: string; slot: number; note: string }[];
		/** Add location, offered in the first free row. */
		onadd?: () => void;
		/** The picked location's forecast page, and what to do on the way there. */
		href?: (id: string) => string;
		onopen?: () => void;
		/** For the full screen view's bar. */
		title?: string;
		sub?: string;
		/** Shown full screen; there, one lane of the "All" view (the first says the time, the
		 *  last has the days under it), or just its strip. */
		fullscreen?: boolean;
		lane?: boolean;
		first?: boolean;
		last?: boolean;
		tlonly?: boolean;
	}

	let {
		timeline,
		cmp,
		range,
		units,
		win,
		hoverT = $bindable(null),
		onmetric,
		onview,
		onrange,
		onwindow,
		empty = 'Loading…',
		hl = null,
		selected = null,
		onhover,
		onselect,
		others = [],
		onadd,
		href,
		onopen,
		title = 'Compare',
		sub = '',
		fullscreen = false,
		lane = false,
		first = false,
		last = false,
		tlonly = false
	}: Props = $props();

	const phone = $derived(viewport.phone);
	/** Phones: the scales' numbers stand inside the plot, which takes the full width. */
	const inside = $derived(phone && !lane && !tlonly);
	const c = $derived(converters(units));
	const metric = $derived(cmp.metric);
	const stacked = $derived(cmp.view === 'stacked' && !lane);
	const H = 300;
	const ref = $derived(timeline.ref);
	const refT = $derived(ref?.band.hourly.t ?? []);
	const ranges = $derived<number[]>(
		refT.length ? availableRanges(refT.length) : [...COMPARE_RANGES]
	);
	const maxR = $derived(ranges[ranges.length - 1] ?? 15);
	const R = $derived(Math.max(1, Math.min(maxR, Math.round(range ?? cmp.range) || 1)));
	const showTimeline = $derived(fullscreen ? !lane || tlonly : prefs.showTimeline === 'on');
	const total = $derived(prefs.snowTotal);

	const steps = $derived(timeline.slots.slice(win.off, win.off + win.n));
	const N = $derived(Math.max(1, steps.length));
	const W = $derived(1000 / N);
	/** Hours per step: the slots' own. */
	const SH = $derived(steps[0]?.hours ?? stepHours(R));

	/** Every place with a colour: its location, and its forecast once that's here. */
	const places = $derived(
		cmp.on.flatMap((id, slot) =>
			id ? [{ slot, id, track: timeline.tracks.find((t) => t.id === id) ?? null }] : []
		)
	);
	const lines = $derived(
		places.filter((p): p is { slot: number; id: string; track: Track } => p.track !== null)
	);
	const inWin = (t: Track) => t.steps.slice(win.off, win.off + win.n);
	const snowIn = (st: Step) => c.snow(st.snow) ?? 0;
	/** The picked location, drawn in full on the shared plot. */
	const detail = $derived(
		!stacked && !lane && lines.some((l) => l.id === selected) ? selected : null
	);
	const faded = (id: string) => hl !== null && hl !== id;

	// --- The plots: one for them all, or one each, one above another -----------------------
	interface Pane {
		y0: number;
		/** Its floor. */
		y1: number;
		place: (typeof places)[number] | null;
	}
	const GAP = 14;
	const panes = $derived.by<Pane[]>(() => {
		if (!stacked || !places.length) return [{ y0: 0, y1: H, place: null }];
		const n = places.length;
		const h = (H - GAP * (n - 1)) / n;
		return places.map((place, k) => ({ y0: k * (h + GAP), y1: k * (h + GAP) + h, place }));
	});
	const axes = $derived(
		chartAxes(
			lines.map((l) => l.track),
			metric,
			win,
			units,
			total
		)
	);
	/** A scale up a pane; snow's stops just short of its top, as the forecast's does. */
	const scale = (a: Axis, p: Pane) => {
		const h = p.y1 - p.y0 - (metric === 'snow' ? 4 : 0);
		return (v: number) =>
			Math.min(p.y1, Math.max(p.y0, p.y1 - ((v - a.min) / (a.max - a.min)) * h));
	};
	const pct = (yy: number) => `${((yy / H) * 100).toFixed(2)}%`;

	// --- What's drawn ----------------------------------------------------------------------
	type Mark = { d: string; cls: string };
	const RAIN_H = 0.12; // the tallest rain mark, of the plot's height
	const rainIn = (st: Step) => c.water(st.rain * 10) ?? 0;
	const rainMax = $derived(
		Math.max(
			units === 'imperial' ? 0.1 : 2.5,
			...lines.flatMap((l) => inWin(l.track).map((s) => (s ? rainIn(s) : 0)))
		)
	);
	const rainMarks = (st: (Step | null)[], p: Pane) =>
		rainBars(
			st,
			(s) =>
				s.kind === 'rain' && rainIn(s) >= (units === 'imperial' ? 0.01 : 0.2)
					? Math.max(3, (rainIn(s) / rainMax) * RAIN_H * (p.y1 - p.y0))
					: null,
			W,
			p.y1
		);
	/** The line a location has for the metric: snow's is its running total. */
	const mainLine = (t: Track, p: Pane) => {
		const y = scale(axes.right ?? axes.left, p);
		const vals = lineValues(t, metric, win, units, total);
		return linePath(inWin(t), (_, k) => vals[k], y, W);
	};
	/** A location drawn in full, as its own forecast chart draws it. */
	function inFull(t: Track, p: Pane): Mark[] {
		const st = inWin(t);
		const y = scale(axes.left, p);
		const line: Mark = {
			d: mainLine(t, p),
			cls: `line m-${metric === 'snow' ? 'precip' : metric}`
		};
		if (metric === 'snow') {
			const b = snowBars(st, snowIn, y, W, p.y1);
			return [
				{ d: b.snow, cls: 'b-snow' },
				{ d: b.heavy, cls: 'b-heavy' },
				{ d: b.mix, cls: 'b-mix' },
				{ d: rainMarks(st, p), cls: 'b-rain' },
				line
			];
		}
		if (metric === 'temp')
			return [
				{
					d: rangeBand(
						st,
						(s) => c.temp(s.tempLo),
						(s) => c.temp(s.tempHi),
						y,
						W
					),
					cls: 'band b-temp'
				},
				{ d: linePath(st, (s) => c.temp(s.wetbulb), y, W), cls: 'line2 m-temp' },
				line
			];
		if (metric === 'wind')
			return [{ d: linePath(st, (s) => c.speed(s.wind), y, W), cls: 'line2 m-wind' }, line];
		if (metric === 'fl')
			return [
				{
					d: rangeBand(
						st,
						(s) => c.height(s.flLo),
						(s) => c.height(s.flHi),
						y,
						W
					),
					cls: 'band b-fl'
				},
				{ d: linePath(st, (s) => c.height(s.fl), y, W), cls: 'line2 m-fl' },
				line
			];
		if (metric === 'slr') {
			const r = ratioLines(st, y, W);
			return [
				{ d: rainMarks(st, p), cls: 'b-rain' },
				{ d: r.dry, cls: 'line faint m-slr' },
				{ d: r.solid, cls: 'line m-slr' }
			];
		}
		if (!stacked) return [line];
		return lanesOf(p).map((l) => ({
			d: coverBand(st, (s) => s[l.key], l.y0, l.h, W),
			cls: 'cloudband'
		}));
	}
	/** Cloud by height in a location's own plot: three lanes, high on top. */
	const lanesOf = (p: Pane) => {
		const h = (p.y1 - p.y0) / 3;
		return (
			[
				['High', 'cloudHigh'],
				['Mid', 'cloudMid'],
				['Low', 'cloudLow']
			] as const
		).map(([name, key], k) => ({ name, key, y0: p.y0 + k * h, h }));
	};

	interface Drawn {
		id: string;
		slot: number;
		marks: Mark[];
		/** In the location's own colour (one plot), not the metric's (its own plot). */
		own: boolean;
	}
	const drawn = $derived.by<Drawn[]>(() => {
		if (stacked)
			return panes.flatMap((p) =>
				p.place?.track
					? [
							{
								id: p.place.id,
								slot: p.place.slot,
								marks: inFull(p.place.track, p),
								own: false
							}
						]
					: []
			);
		const p = panes[0];
		const y = scale(axes.left, p);
		const n = lines.length;
		const all = lines.map(({ id, slot, track }, i): Drawn => {
			if (id === detail) return { id, slot, own: true, marks: inFull(track, p) };
			const marks: Mark[] = [{ d: mainLine(track, p), cls: 'line' }];
			// With one location drawn in full, its bars have the plot's floor to themselves.
			if (metric === 'snow' && !detail)
				marks.unshift({ d: groupBars(inWin(track), snowIn, y, W, p.y1, i, n), cls: 'gbar' });
			return { id, slot, own: true, marks };
		});
		// Every bar under every line; the one standing out on top.
		return all.sort((a, b) => Number(a.id === hl) - Number(b.id === hl));
	});
	const under = (m: Mark) => !/^line/.test(m.cls);

	// --- The scales ------------------------------------------------------------------------
	let plotH = $state(300);
	let plotW = $state(600);
	let plotEl = $state<HTMLElement | null>(null);
	/** Inside the plot a number stands on its line; near the top, just under it. */
	const TOP_IN = 16;
	/** The ticks a plot this tall has room for: every one, or every second or third. */
	const thin = (a: Axis, p: Pane) => {
		const px = ((p.y1 - p.y0) * plotH) / H / Math.max(1, a.ticks.length - 1);
		const by = Math.max(1, Math.ceil((inside ? 30 : 17) / Math.max(1, px)));
		const kept = a.ticks.filter((_, k) => k % by === 0);
		return kept.length > 1 ? kept : [a.ticks[0], a.ticks[a.ticks.length - 1]];
	};
	interface Tick {
		key: string;
		y: number;
		label: string;
		under: boolean;
		zero: boolean;
		cls: string;
	}
	const ticksOf = (a: Axis, k: number): Tick[] => {
		const p = panes[k];
		const y = scale(a, p);
		return thin(a, p).map((v) => ({
			key: `${k}|${v}`,
			y: y(v),
			label: tickText(v, metric, units),
			under: ((y(v) - p.y0) * plotH) / H < TOP_IN,
			zero: v === 0 && y(v) > p.y1 - 2,
			cls: ''
		}));
	};
	const layers = $derived(stacked && metric === 'cloud');
	const left = $derived.by<Tick[]>(() => {
		if (!lines.length) return [];
		if (layers)
			return panes.flatMap((p, k) =>
				lanesOf(p).map((l) => ({
					key: `${k}|${l.name}`,
					y: inside ? l.y0 : l.y0 + l.h / 2,
					label: l.name,
					under: true,
					zero: false,
					cls: 'lname'
				}))
			);
		return panes.flatMap((_, k) => ticksOf(axes.left, k));
	});
	const right = $derived(
		lines.length && axes.right ? panes.flatMap((_, k) => ticksOf(axes.right!, k)) : []
	);
	const grid = $derived(
		layers
			? ''
			: panes
					.flatMap((p) =>
						thin(axes.left, p).map((v) => `M0 ${scale(axes.left, p)(v).toFixed(1)}H1000`)
					)
					.join('')
	);
	const floors = $derived(
		panes
			.slice(0, -1)
			.map((p) => `M0 ${p.y1.toFixed(1)}H1000`)
			.join('')
	);
	const shade = $derived(nightPath(steps, W, H));

	// Reference lines: freezing on the temperature, the gust that lifts often hold at, and
	// the elevation of the location whose plot it is.
	const hold = $derived(c.speed(LIFT_HOLD_KMH) ?? 0);
	const refs = $derived(
		!lines.length
			? []
			: panes.flatMap((p, k) => {
					const y = scale(axes.left, p);
					const v =
						metric === 'temp'
							? c.freezing
							: metric === 'wind' && hold <= axes.left.max
								? hold
								: metric === 'fl' && p.place?.track
									? c.height(p.place.track.band.elev_m)
									: null;
					return v === null ? [] : [{ key: k, top: pct(y(v)) }];
				})
	);
	/** One plot's snow level: each location's elevation, a tick in its colour at the edge. */
	const elevTicks = $derived(
		metric === 'fl' && !stacked
			? lines.map(({ slot, id, track }) => ({
					slot,
					id,
					top: pct(scale(axes.left, panes[0])(c.height(track.band.elev_m) ?? 0)),
					title: `${track.name}: ${track.band.label}, ${elevation(track.band.elev_m, units)}`
				}))
			: []
	);
	const tags = $derived.by(() => {
		if (!stacked) return [];
		const nameOf = (id: string) =>
			timeline.tracks.find((t) => t.id === id)?.name ?? others.find((o) => o.id === id)?.name ?? id;
		const names = shortNames(places.map((p) => nameOf(p.id)));
		return places.map((p, k) => ({
			id: p.id,
			slot: p.slot,
			name: names[k],
			top: pct(panes[k].y0)
		}));
	});

	// --- The days --------------------------------------------------------------------------
	const span = $derived(N * SH);
	const i0 = $derived(steps[0]?.i0 ?? 0);
	const edges = $derived(dayEdges(refT, i0, span));
	const midnights = $derived(edges.map((f) => `M${(f * 1000).toFixed(1)} 0V${H}`).join(''));
	// Days 6 and on are less certain and days 11 and on only a rough trend, as on the
	// forecast chart: a light veil from 5 days out, a deeper one from 10, each with a tick.
	const veil = (h: number) => {
		const p = (h - i0) / span;
		return p > 0 && p < 1 ? `${(p * 100).toFixed(2)}%` : null;
	};
	const conf = $derived(veil(LESS_CERTAIN_H));
	const conf2 = $derived(veil(ROUGH_TREND_H));
	const today = $derived(refT.length ? dateOf(refT[0]) : null);

	// --- What's being read: the days in view, a time, or a stretch held and dragged out ----
	/** The step read, or null (the days). */
	const hv = $derived.by(() => {
		if (!steps.length || hoverT === null) return null;
		const t = Date.parse(hoverT);
		if (Number.isNaN(t)) return null;
		let k = steps.findIndex((s) => Date.parse(s.t) > t) - 1;
		if (k < 0) k = Date.parse(steps[0].t) > t ? 0 : steps.length - 1;
		return k;
	});
	const st = $derived(hv === null ? null : steps[hv]);
	/** The stretch: its first and last steps' first hours, so it keeps its hours across
	 *  metrics and elevations, and goes with the days it was drawn on. */
	let held = $state<{ a: number; b: number } | null>(null);
	const sum = $derived.by(() => {
		if (!held) return null;
		const a = steps.findIndex((s) => s.i0 === held?.a);
		const b = steps.findIndex((s) => s.i0 === held?.b);
		return a < 0 || b < 0 ? null : stretch(steps, a, b);
	});
	const scope = $derived<Scope>(
		sum
			? { kind: 'stretch', a: sum.a, b: sum.b }
			: hv === null
				? { kind: 'days' }
				: { kind: 'time', k: hv }
	);
	const rows = $derived(boardRows(timeline, cmp, win, scope, units, total));
	const when = $derived(
		!lines.length
			? ''
			: sum
				? stretchWhen(steps[sum.a], steps[sum.b], refT)
				: st
					? stepWhen(st, refT)
					: (windowWhen(steps, refT) ?? '')
	);
	const certainty = $derived(st && !sum && lines.length ? certaintyAt(st.i0) : null);
	const dots = $derived(
		hv === null || layers
			? []
			: lines.flatMap(({ slot, id, track }) => {
					const v =
						metric === 'snow'
							? lineValues(track, metric, win, units, total)[hv]
							: shown(stepValue(inWin(track)[hv], metric), metric, units);
					const p = panes.find((q) => q.place?.id === id) ?? panes[0];
					return v === null ? [] : [{ slot, id, top: pct(scale(axes.right ?? axes.left, p)(v)) }];
				})
	);
	const valueText = $derived(
		rows.length ? `${when}: ${rows.map((r) => `${r.name} ${r.cells[metric].v}`).join(', ')}` : empty
	);

	function stepAt(x: number): number {
		const r = plotEl?.getBoundingClientRect();
		if (!r) return hv ?? 0;
		return Math.max(0, Math.min(N - 1, Math.floor(((x - r.left) / r.width) * N)));
	}
	const setHover = (k: number) => {
		const s = steps[k];
		if (s && s.t !== hoverT) hoverT = s.t;
	};
	function holdOut(from: number, to: number) {
		const a = steps[from];
		const b = steps[to];
		if (!a || !b) return;
		held = { a: a.i0, b: b.i0 };
		setHover(to);
	}
	/** A mouse is reading: leaving the plot goes back to the days, so there's no need of ✕. */
	let mouseOver = $state(false);
	function toDays() {
		held = null;
		hoverT = null;
	}
	function onkey(e: KeyboardEvent) {
		if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
			const by = e.key === 'ArrowRight' ? 1 : -1;
			const to = hv === null ? (by > 0 ? 0 : N - 1) : Math.max(0, Math.min(N - 1, hv + by));
			// With Shift, out from where it stands, as holding and dragging does.
			if (e.shiftKey && !lane && hv !== null) {
				holdOut(sum ? (sum.a === hv ? sum.b : sum.a) : hv, to);
			} else {
				held = null;
				setHover(to);
			}
		} else if (e.key === 'Escape' && (held || hoverT !== null)) {
			toDays();
			// Not the full screen view as well.
			e.stopPropagation();
		} else return;
		e.preventDefault();
	}

	// --- The strip, and moving the days shown ----------------------------------------------
	const lead = $derived(refT.length ? hourOf(refT[0]) : 0);
	const stripEnd = $derived(refT.length + lead);
	const stripDays = $derived(stripDaysOf(refT, today));
	/** Each location's snow by day, a bar in its colour. */
	const stripBins = $derived.by<StripBin[]>(() => {
		const dates = [...new Set(refT.map(dateOf))];
		const cells = lines.map(({ slot, id, track }) => ({
			slot,
			id,
			snow: dayCells(track.band, dates).map((d) => d.snow)
		}));
		// One scale for every bar, at least an inch, so a dusting stays small.
		const top = Math.max(2.54, ...cells.flatMap((l) => l.snow));
		return stripDays.map((d, k) => ({
			a: d.a,
			b: d.b,
			h: 0,
			kind: 'snow',
			parts: cells.map((l) => ({
				key: l.id,
				h: (l.snow[k] ?? 0) >= 0.25 ? (l.snow[k] ?? 0) / top : 0,
				color: `var(--cmp${l.slot + 1})`
			}))
		}));
	});
	const limits = $derived(windowLimits(ref?.band.hourly ?? null, maxR));
	const stripView = $derived.by(() => {
		const end = steps[steps.length - 1];
		return end
			? { a: steps[0].i0 + lead, b: end.i0 + end.hours + lead }
			: { a: lead, b: lead + 24 };
	});
	/** Where the window starts now (null: the forecast's start). */
	const startNow = () => (win.off === 0 || !steps.length ? null : Date.parse(steps[0].t));
	/** The window moved: the chart follows, and a time being read keeps its place in it. */
	function moveTo(a: number, hrs: number, done: boolean) {
		const f = steps.length && hv !== null ? (hv + 0.5) / steps.length : 0;
		const reading = hv !== null;
		const [lo, hi] = limits.bounds(hrs);
		const days = hrs >= hi - lo - 12 ? maxR : limits.daysFor(hrs);
		const i = Math.round(a - lead);
		onwindow?.(
			i <= 0 ? null : Date.parse(refT[Math.max(0, Math.min(i, refT.length - 1))]),
			days,
			done
		);
		const n = steps.length;
		if (n && reading) hoverT = steps[Math.min(n - 1, Math.max(0, Math.floor(f * n)))].t;
	}
	/** A range button: with the timeline the window keeps its start; without it, now. */
	function pickRange(days: number) {
		back = null;
		held = null;
		hoverT = null;
		// Full screen, the timeline is always there.
		if (full.open || fullscreen) onwindow?.(startNow(), days, true);
		else onrange?.(days);
	}

	/** The window as a pinch began, and as pinched so far (strip hours). */
	let pinchFrom: { a: number; s: number } | null = null;
	let pinched: { a: number; s: number } | null = null;
	function pinchStart() {
		back = null;
		pinched = null;
		pinchFrom = { a: stripView.a, s: stripView.b - stripView.a };
	}
	function pinchMove(by: number, f0: number, f1: number) {
		if (!pinchFrom) return;
		const w = pinchWindow(pinchFrom, by, f0, f1, maxR * 24);
		pinched = { a: clampWindow(w.a, w.s, limits.bounds(w.s)), s: w.s };
		moveTo(pinched.a, pinched.s, false);
	}
	/** Fingers up: whole days, from a midnight, as the strip settles. */
	function pinchEnd() {
		if (pinched) {
			const hrs = limits.daysFor(pinched.s) * 24;
			const lim = limits.bounds(hrs);
			const mids = stripDays.map((d) => d.a);
			moveTo(nearest(clampWindow(pinched.a, hrs, lim), windowStarts(lim, mids, hrs)), hrs, true);
		}
		pinchFrom = pinched = null;
	}

	/** The days shown before one was tapped, for the tap back. */
	let back: { range: number; startMs: number | null } | null = null;
	/** One day is showing, and it's this one. */
	const dayShown = $derived(R === 1 && steps.length ? dateOf(steps[0].t) : null);
	function tapDay(d: string) {
		toDays();
		if (d === dayShown) {
			// Again: the days there were (five from this one, if it was picked another way).
			const to = back ?? { range: Math.min(5, maxR), startMs: startNow() };
			back = null;
			onwindow?.(to.startMs, to.range, true);
			return;
		}
		back ??= { range: R, startMs: startNow() };
		const from = refT.findIndex((t) => dateOf(t) === d);
		// Today starts now, as the chart does.
		onwindow?.(from <= 0 ? null : Date.parse(refT[from]), 1, true);
	}

	const caption = $derived.by(() => {
		const label = windowWhen(steps, refT);
		return label ? { label, rest: `${SH === 1 ? 'hourly' : `${SH}-hour`} steps` } : null;
	});
	const stripText = $derived(
		steps[0] ? `From ${dayName(dateOf(steps[0].t))}, ${R} ${R === 1 ? 'day' : 'days'}` : ''
	);

	// --- The key row: what's drawn and its units, so the axes carry only numbers ------------
	const keyItems = $derived.by(() => {
		// A phone's board gives the units, right above.
		const u = (name: string, unit: string) => (phone && !lane ? name : `${name} (${unit})`);
		const full = stacked || detail !== null;
		const own = stacked ? '' : ' k-own';
		const items: { sw: string; label: string }[] = {
			snow: [
				{ sw: full ? 'k-bar' : 'k-bar k-own', label: u('Snow', c.snowUnit) },
				{ sw: `k-line${own}`, label: u('Total', c.snowUnit) }
			],
			temp: [
				{ sw: stacked ? 'k-line k-temp' : 'k-line k-own', label: u('Temp', c.tempUnit) },
				{ sw: 'k-ref', label: 'Freezing' }
			],
			wind: [
				{ sw: stacked ? 'k-line k-wind' : 'k-line k-own', label: u('Gusts', c.speedUnit) },
				...(full ? [{ sw: stacked ? 'k-dash k-wind' : 'k-dash', label: 'Wind' }] : [])
			],
			cloud: [
				stacked ? { sw: 'k-cloud', label: 'Cover' } : { sw: 'k-line k-own', label: u('Cover', '%') }
			],
			fl: [
				{ sw: stacked ? 'k-line k-fl' : 'k-line k-own', label: u('Snow level', c.heightUnit) },
				...(full ? [{ sw: stacked ? 'k-dash k-fl' : 'k-dash', label: 'Freezing' }] : [])
			],
			slr: [{ sw: stacked ? 'k-line k-slr' : 'k-line k-own', label: 'Snow ratio' }]
		}[metric];
		// The time read says it on a phone, where the row is short.
		if (!phone) items.push({ sw: 'k-veil', label: 'Less certain' });
		return items;
	});
	const axisTitle = $derived(
		{
			snow: `Snow (${c.snowUnit})`,
			temp: `Temperature (${c.tempUnit})`,
			wind: `Wind gusts (${c.speedUnit})`,
			cloud: 'Cloud cover (%)',
			fl: `Snow level (${c.heightUnit})`,
			slr: 'Snow ratio'
		}[metric]
	);

	// --- Full screen (phones and tablets) ---------------------------------------------------
	const full = new FullView();
	const canExpand = $derived(!viewport.desktop && !fullscreen);
	/** A phone on its side: little height, so the board stands beside the plot. */
	let beside = $state(false);
	$effect(() => {
		if (!fullscreen || lane || typeof matchMedia === 'undefined') return;
		const mq = matchMedia('(orientation: landscape) and (max-height: 500px)');
		beside = mq.matches;
		const on = (e: MediaQueryListEvent) => (beside = e.matches);
		mq.addEventListener('change', on);
		return () => mq.removeEventListener('change', on);
	});
	/** A lane's own readings: each location's, in its colour. */
	const laneVals = $derived(
		lane
			? rows.map((r) => ({
					id: r.id,
					slot: r.slot,
					v: r.cells[metric].v,
					rain: !!r.cells[metric].rain
				}))
			: []
	);
	const levelShown = $derived(
		metric === 'fl' && lines.some((l) => inWin(l.track).some((s) => s && levelOf(s) !== null))
	);
</script>

<div
	class="fchart cc"
	class:phone
	class:inside
	class:fullscreen
	class:beside
	class:lane
	class:last
	class:tlonly
	class:stacked
>
	{#if lane && !tlonly}
		<div class="lanehead">
			<span class="lname">{METRIC_NAMES[metric].long}</span>
			{#if first}<span class="ltime">{when}</span>{/if}
			<span class="lvals num"
				>{#each laneVals as v (v.id)}<span class="s{v.slot}" class:rain={v.rain}><i></i>{v.v}</span
					>{/each}</span
			>
		</div>
	{:else if !tlonly}
		<div class="boardrow">
			<CompareBoard
				{rows}
				{others}
				{metric}
				{units}
				{when}
				{certainty}
				reading={lines.length > 0 && (sum !== null || (hv !== null && !mouseOver))}
				onclear={toDays}
				compact={phone || beside}
				{hl}
				{selected}
				{onmetric}
				{onhover}
				{onselect}
				{onadd}
				{href}
				{onopen}
			/>
		</div>
	{/if}

	<div class="key">
		<span class="seg viewseg" role="group" aria-label="View" use:glide>
			<button aria-pressed={!stacked} onclick={() => onview?.('together')}>Together</button>
			<button aria-pressed={stacked} onclick={() => onview?.('stacked')}>Stacked</button>
		</span>
		{#each keyItems as k (k.label)}<span aria-hidden="true"
				><i class="ksw {k.sw}"></i>{k.label}</span
			>{/each}
	</div>
	<div class="plotrow">
		<div class="yaxis left" class:tint={metric === 'snow' && (stacked || detail !== null)}>
			{#each left as t (t.key)}<span
					class={t.cls}
					class:under={t.under}
					class:zero={t.zero}
					style:top={pct(t.y)}>{t.label}</span
				>{/each}
		</div>
		<!-- A mouse leaving the plot goes back to the days; a finger lifted keeps its place. -->
		<div
			class="plot"
			bind:this={plotEl}
			bind:clientWidth={plotW}
			bind:clientHeight={plotH}
			role="slider"
			tabindex="0"
			aria-label="Compare chart: {axisTitle}"
			aria-valuemin={0}
			aria-valuemax={N - 1}
			aria-valuenow={hv ?? 0}
			aria-valuetext={valueText}
			onkeydown={onkey}
			onpointerenter={(e) => (mouseOver = e.pointerType === 'mouse')}
			onpointerleave={(e) => {
				mouseOver = false;
				if (e.pointerType === 'mouse' && !e.buttons) hoverT = null;
			}}
			use:plotGestures={{
				enabled: !lane,
				zoom: !lane && !tlonly,
				onread: (x) => setHover(stepAt(x)),
				onstretch: (from, to) => holdOut(stepAt(from), stepAt(to)),
				onclear: () => (held = null),
				onpinchstart: pinchStart,
				onpinch: pinchMove,
				onpinchend: pinchEnd
			}}
		>
			{#if sum}<div
					class="held"
					style:left="{(sum.a / N) * 100}%"
					style:width="{((sum.b - sum.a + 1) / N) * 100}%"
				></div>{/if}
			<svg viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true">
				<path d={shade} class="night" />
				{#if metric === 'slr'}
					{#each panes as p (p.y0)}{@const y = scale(axes.left, p)}{#each ZONES as z (z.cls)}<rect
								x="0"
								y={y(z.hi)}
								width="1000"
								height={y(z.lo) - y(z.hi)}
								class="zone {z.cls}"
							/>{/each}{/each}
				{/if}
				<path d={grid} class="grid" />
				<path d={midnights} class="midnight" />
				<path d={floors} class="floor" />
				{#each drawn as w (w.id)}<g class="s{w.slot}" class:own={w.own} class:faded={faded(w.id)}
						>{#each w.marks.filter(under) as m, j (j)}<path d={m.d} class={m.cls} />{/each}</g
					>{/each}
				{#each drawn as w (w.id)}<g
						class="lines s{w.slot}"
						class:own={w.own}
						class:faded={faded(w.id)}
						class:hl={hl === w.id}
						>{#if metric === 'snow'}<path
								d={w.marks[w.marks.length - 1].d}
								class="halo"
							/>{/if}{#each w.marks.filter((m) => !under(m)) as m, j (j)}<path
								d={m.d}
								class={m.cls}
							/>{/each}</g
					>{/each}
			</svg>
			{#if metric === 'slr' && !stacked && !lane}
				{#each ZONES as z (z.cls)}{@const y = scale(axes.left, panes[0])}<span
						class="zonename"
						style:top={pct((y(z.hi) + y(z.lo)) / 2)}>{z.name}</span
					>{/each}
			{/if}
			{#each refs as r (r.key)}<div class="ref" style:top={r.top}></div>{/each}
			{#if conf}<div class="conf" style:left={conf}></div>{/if}
			{#if conf2}<div class="conf conf2" style:left={conf2}></div>{/if}
			{#each tags as t (t.id)}<span
					class="tag s{t.slot}"
					class:faded={faded(t.id)}
					class:laned={layers}
					style:top={t.top}><i></i>{t.name}</span
				>{/each}
			{#if !lines.length}<p class="none">{empty}</p>{/if}
			{#if hv !== null && lines.length}
				<div class="cursor" style:left="{((hv + 0.5) / N) * 100}%"></div>
				{#each dots as d (d.id)}<div
						class="dot s{d.slot} {stacked ? `m-${metric}` : 'own'}"
						class:faded={faded(d.id)}
						style:left="{((hv + 0.5) / N) * 100}%"
						style:top={d.top}
					></div>{/each}
			{/if}
		</div>
		<div class="yaxis right">
			{#each right as t (t.key)}<span class:under={t.under} class:zero={t.zero} style:top={pct(t.y)}
					>{t.label}</span
				>{/each}
			{#each elevTicks as f (f.id)}<i class="eltick s{f.slot}" style:top={f.top} title={f.title}
				></i>{/each}
		</div>
	</div>
	<DayRow
		t={refT}
		{i0}
		{span}
		{plotW}
		{edges}
		{today}
		current={st ? dateOf(st.t) : null}
		shown={dayShown}
		ontap={onwindow && !lane && !tlonly ? tapDay : undefined}
	/>
	{#if showTimeline && steps.length && ref}
		<div class="tl">
			<LensStrip
				end={stripEnd}
				now={lead}
				bins={stripBins}
				days={stripDays}
				view={stripView}
				bounds={limits.bounds}
				plot={tlonly ? null : plotEl}
				valuetext={stripText}
				onchange={(a, hrs, done) => {
					back = null;
					held = null;
					moveTo(a, hrs, done);
				}}
			/>
			{#if caption}<p class="scap"><strong>{caption.label}</strong> · {caption.rest}</p>{/if}
		</div>
	{/if}
	{#if !fullscreen}
		<ChartControls {ranges} range={R} onrange={pickRange} timeline={showTimeline}>
			{#if canExpand}<button
					class="expand"
					onclick={full.enter}
					aria-label="Full screen chart"
					title="Full screen"
					><svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"
						><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" /></svg
					></button
				>{/if}
		</ChartControls>
		<!-- What the key above the plot doesn't already name, the same height on every metric. -->
		<div class="legend">
			{#if nightsShown(SH)}<span><i class="sw night"></i>Night</span>{/if}
			{#if metric === 'snow' && (stacked || detail)}
				<span><i class="sw" style:background="var(--snow-heavy)"></i>Heavy</span>
				<span><i class="sw" style:background="var(--mix)"></i>Mixed</span>
				<span><i class="sw" style:background="var(--rain)"></i>Rain</span>
			{:else if metric === 'temp' && (stacked || detail)}
				<span><i class="sw dot-sw"></i>Wet-bulb</span>
				<span><i class="sw range-sw"></i>Model range</span>
			{:else if metric === 'wind' && hold <= axes.left.max}
				<span><i class="sw ref-sw"></i>Lift holds</span>
			{:else if levelShown}
				<span><i class="sw {stacked ? 'ref-sw' : 'el-sw'}"></i>Elevations</span>
				{#if stacked || detail}<span><i class="sw range-sw"></i>Model range</span>{/if}
			{:else if metric === 'slr'}
				{#if stacked}
					<span><i class="sw z-dry-sw"></i>Dry</span>
					<span><i class="sw z-light-sw"></i>Light</span>
					<span><i class="sw z-avg-sw"></i>Average</span>
					<span><i class="sw z-wet-sw"></i>Wet</span>
				{/if}
				{#if stacked || detail}<span><i class="sw" style:background="var(--rain)"></i>Rain</span
					>{/if}
			{/if}
		</div>
	{/if}
</div>

{#if full.open}
	<FullChart
		{title}
		{sub}
		label="Compare chart, full screen"
		{full}
		{ranges}
		range={R}
		onrange={pickRange}
	>
		{#snippet children(view, sideways)}
			{#if view === 'chart'}
				<CompareChart
					{timeline}
					{cmp}
					{range}
					{units}
					{win}
					bind:hoverT
					{onmetric}
					{onview}
					{onwindow}
					{hl}
					{selected}
					{onhover}
					{onselect}
					{others}
					fullscreen
				/>
			{:else}
				{#each METRICS as m, i (m)}
					<CompareChart
						{timeline}
						cmp={{ ...cmp, metric: m }}
						{range}
						{units}
						{win}
						bind:hoverT
						{onmetric}
						fullscreen
						lane
						first={i === 0}
						last={sideways ? i >= 3 : i === METRICS.length - 1}
					/>
				{/each}
				<CompareChart
					{timeline}
					{cmp}
					{range}
					{units}
					{win}
					bind:hoverT
					{onmetric}
					{onwindow}
					fullscreen
					lane
					tlonly
				/>
			{/if}
		{/snippet}
	</FullChart>
{/if}

<style>
	/* The frame is the forecast chart's (chart.css); here, what only Compare has. */
	.boardrow {
		min-width: 0;
	}
	.fchart.phone .boardrow {
		order: 1;
	}
	.fchart.phone > :global(.controls) {
		order: 7;
	}
	/* Room for the board, whatever it shows. */
	.fchart.cc {
		--chrome: 600px;
	}
	.fchart.cc.fullscreen:not(.lane) .plotrow {
		max-height: 640px;
	}

	/* One colour per location: identity, never a metric. */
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
	.gbar {
		fill: var(--k);
	}
	.own .line,
	.own .line2 {
		stroke: var(--k);
	}
	.own .band {
		fill: var(--k);
	}
	.dot.own {
		border-color: var(--k);
	}
	.lines.hl.own .line:not(.faint) {
		stroke-width: 3.5;
	}
	/* A total crosses bars, sometimes in its own colour: an edge keeps it apart. */
	.halo {
		fill: none;
		stroke: var(--surface);
		stroke-width: 5.5;
		stroke-linejoin: round;
		opacity: 0.75;
	}
	g {
		transition: opacity var(--ease);
	}
	g.faded,
	.dot.faded {
		opacity: 0.22;
	}
	.floor {
		fill: none;
		stroke: var(--border);
	}
	/* Whose plot it is, in its corner. */
	.tag {
		position: absolute;
		left: 6px;
		display: inline-flex;
		align-items: center;
		gap: 5px;
		max-width: 60%;
		margin-top: 1px;
		padding: 0 6px 0 4px;
		border-radius: 6px;
		background: color-mix(in srgb, var(--surface) 72%, transparent);
		font-size: var(--fs-2xs);
		font-weight: 600;
		line-height: 16px;
		color: var(--text);
		white-space: nowrap;
		pointer-events: none;
	}
	.fchart.inside .tag {
		left: 30px;
	}
	.fchart.inside .tag.laned {
		left: 36px;
	}
	.tag i {
		width: 4px;
		height: 11px;
		border-radius: 2px;
		background: var(--k);
	}
	.tag.faded {
		opacity: 0.55;
	}
	.none {
		position: absolute;
		inset: 0;
		display: grid;
		place-items: center;
		margin: 0;
		color: var(--text-3);
		font-size: var(--fs-sm);
	}
	/* One plot's snow level: each location's elevation, a tick against the right edge. */
	.eltick {
		position: absolute;
		left: -8px;
		width: 14px;
		height: 4px;
		transform: translateY(-50%);
		border-radius: 0 2px 2px 0;
		background: var(--k);
	}
	.fchart.inside .eltick {
		left: auto;
		right: 0;
		border-radius: 2px 0 0 2px;
	}
	.yaxis.left.tint span {
		color: color-mix(in srgb, var(--snow) 60%, var(--text-2));
	}
	.yaxis span.lname {
		font-weight: 600;
		color: var(--text-2);
	}

	/* The key: a location's mark in no one's colour, or the metric's own. */
	.ksw.k-own {
		background: var(--text-3);
	}
	.ksw.k-ref {
		height: 0;
		border-top: 1px dashed var(--text-2);
		border-radius: 0;
	}
	.k-temp {
		background: var(--temp);
	}
	.k-wind {
		background: var(--wind);
		border-color: var(--wind);
	}
	.k-fl {
		background: var(--level);
		border-color: var(--level);
	}
	.k-dash.k-wind,
	.k-dash.k-fl {
		background: none;
	}
	.k-slr {
		background: var(--ratio);
	}
	.k-cloud {
		background: rgb(var(--cloud) / 0.6);
	}
	.key .viewseg {
		flex: none;
	}
	.sw {
		width: 10px;
		height: 10px;
		border-radius: 2px;
	}
	.sw.night {
		width: 14px;
		background: var(--night);
		border: 1px solid var(--border);
	}
	.sw.dot-sw,
	.sw.ref-sw {
		width: 14px;
		height: 0;
		border-radius: 0;
		border-top: 2px dotted var(--text-2);
	}
	.sw.ref-sw {
		border-top: 1px dashed var(--text-2);
	}
	.sw.el-sw {
		height: 4px;
		background: var(--text-3);
	}
	.sw.range-sw {
		background: color-mix(in srgb, var(--text-2) 22%, transparent);
	}

	.expand {
		flex: none;
		display: grid;
		place-items: center;
		width: 34px;
		height: 34px;
		border: 0;
		border-radius: 999px;
		background: var(--surface-2);
		color: var(--text-2);
		cursor: pointer;
	}
	.fchart.phone .expand {
		width: 44px;
		height: 44px;
	}
	.expand svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	/* A lane of the full screen "All" view: its metric, and each location's reading. */
	.lanehead {
		display: flex;
		align-items: baseline;
		gap: 8px;
		min-width: 0;
		font-size: var(--fs-xs);
		white-space: nowrap;
	}
	.lanehead > .lname {
		font-weight: 600;
		color: var(--text-2);
	}
	.ltime {
		flex: 1;
		min-width: 0;
		color: var(--text-3);
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.lvals {
		margin-left: auto;
		display: flex;
		gap: 10px;
		font-size: var(--fs-sm);
		font-weight: 600;
	}
	.lvals span {
		display: inline-flex;
		align-items: center;
		gap: 4px;
	}
	.lvals i {
		width: 4px;
		height: 12px;
		border-radius: 2px;
		background: var(--k);
	}
	.lvals .rain {
		color: var(--rain-ink);
	}

	/* A phone on its side: the board beside the plot. */
	.fchart.cc.beside {
		display: grid;
		grid-template-columns: 330px minmax(0, 1fr);
		grid-template-rows: auto minmax(0, 1fr) auto auto;
		column-gap: 14px;
	}
	.beside .boardrow {
		grid-row: 1 / -1;
	}
	.beside > :not(.boardrow) {
		grid-column: 2;
	}

	/* Tablets: the tab bar over the page's foot. */
	@media (min-width: 641px) and (max-width: 1099px) {
		.fchart.cc {
			--chrome: 680px;
		}
	}
	@media (max-width: 640px) {
		.fchart.cc {
			--chrome: calc(574px - var(--short));
			--plot-h: clamp(186px, calc(var(--room) - var(--chrome)), 420px);
		}
		.fchart.cc:not(.fullscreen) {
			--short: clamp(0px, 794px - var(--room), 20px);
		}
	}
</style>
