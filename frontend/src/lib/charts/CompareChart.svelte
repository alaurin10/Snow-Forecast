<!-- Compare: the chosen locations on one chart, laid out as the forecast chart is
     (ForecastChart.svelte): the time being read, then a card per location (its value at
     that time), a key row naming what's drawn and its units, the plot with numbers only
     on its axes, the day row, and the strip under it that picks the days shown (drag it,
     stretch it or tap a day), then the range and the timeline switch. One solid line per
     location, in its own colour, for every metric. Every row has a fixed size, so
     switching the metric, the range or the time read never moves anything: there's
     always room for four cards, a location still loading holds its place, and a free
     place offers Add location. On a phone the reading sits on top and the controls under
     the thumb, as on the forecast chart. -->
<script lang="ts">
	import { glide } from '../glide';
	import {
		COMPARE_RANGES,
		LIFT_HOLD_KMH,
		METRICS,
		METRIC_NAMES,
		MAX_LOCS,
		chartAxis,
		chartLines,
		dayCells,
		hoursAhead,
		levelOf,
		levelSide,
		lineValues,
		tickText,
		type CompareMetric,
		type Comparison,
		type Timeline,
		type Track,
		type Win
	} from '../compare';
	import { availableRanges, buildSteps, stepHours, type Step } from './forecast';
	import { converters, elevation, speed, type UnitSystem } from '../units';
	import { compass } from '../conditions';
	import { dateOf, hourLabel, hourOf, monthDay, weekday } from '../time';
	import { viewport } from '../viewport.svelte';
	import { prefs } from '../prefs.svelte';
	import { scrubLock } from './scrub';
	import LensStrip, { type StripBin, type StripDay } from './LensStrip.svelte';

	interface Props {
		timeline: Timeline;
		cmp: Comparison;
		/** Days shown: the comparison's, or the strip's while it stretches the window. */
		range?: number;
		units: UnitSystem;
		/** The slots in view. */
		win: Win;
		/** The time being read (bindable, so it survives a change of metric or range). */
		hoverT?: string | null;
		onmetric: (m: CompareMetric) => void;
		/** A range button. */
		onrange?: (days: number) => void;
		/** The strip moved or stretched the window: where it starts (null: now) and how many
		 *  days it shows; `done` once it has settled. */
		onwindow?: (startMs: number | null, days: number, done: boolean) => void;
		/** Shown in the plot when no line is drawn. */
		empty?: string;
		/** The location that stands out: the one pointed at, or else the one selected. */
		hl?: string | null;
		/** The location selected (tapped or clicked), if any. */
		selected?: string | null;
		/** Pointing at a card with a mouse, or leaving it (null). */
		onhover?: (id: string | null) => void;
		/** Tapping or clicking a card: select it, or clear it if it's the one selected. */
		onselect?: (id: string) => void;
		/** Locations with no line (yet): a card each, holding its place and saying why. */
		others?: { id: string; name: string; slot: number; note: string }[];
		/** Add location, offered in the first free card. */
		onadd?: () => void;
	}

	let {
		timeline,
		cmp,
		range,
		units,
		win,
		hoverT = $bindable(null),
		onmetric,
		onrange,
		onwindow,
		empty = 'Loading…',
		hl = null,
		selected = null,
		onhover,
		onselect,
		others = [],
		onadd
	}: Props = $props();

	const phone = $derived(viewport.phone);
	const c = $derived(converters(units));
	const metric = $derived(cmp.metric);
	const H = 300;
	const ref = $derived(timeline.ref);
	const refT = $derived(ref?.band.hourly.t ?? []);
	const ranges = $derived<number[]>(
		refT.length ? availableRanges(refT.length) : [...COMPARE_RANGES]
	);
	const maxR = $derived(ranges[ranges.length - 1] ?? 15);
	const R = $derived(Math.max(1, Math.min(maxR, Math.round(range ?? cmp.range) || 1)));
	const showTimeline = $derived(prefs.showTimeline === 'on');
	const total = $derived(prefs.snowTotal);

	const steps = $derived(timeline.slots.slice(win.off, win.off + win.n));
	const N = $derived(Math.max(1, steps.length));
	const W = $derived(1000 / N);
	/** Hours per step: the slots' own. */
	const SH = $derived(steps[0]?.hours ?? stepHours(R));

	/** The charted locations: each line colour that holds a loaded location. */
	const lines = $derived(chartLines(timeline, cmp));
	/** Each charted location's values across the window, in display units. */
	const series = $derived(
		new Map(
			lines.map(({ track }) => [track.id, lineValues(track, metric, win, units, total)] as const)
		)
	);
	const valIn = (t: Track, k: number) => series.get(t.id)?.[k] ?? null;
	const axis = $derived(
		chartAxis(
			lines.map((l) => l.track),
			metric,
			win,
			units,
			total
		)
	);
	const y = (v: number) =>
		Math.min(H, Math.max(0, H - ((v - axis.min) / (axis.max - axis.min)) * H));
	const pct = (yy: number) => `${((yy / H) * 100).toFixed(2)}%`;
	const xAt = (k: number) => k * W + W / 2;

	const paths = $derived(
		lines.map(({ slot, track }) => {
			let d = '';
			let pen = false;
			for (let k = 0; k < N; k++) {
				const v = valIn(track, k);
				if (v === null) {
					pen = false;
					continue;
				}
				d += `${pen ? 'L' : 'M'}${xAt(k).toFixed(1)} ${y(v).toFixed(1)}`;
				pen = true;
			}
			return { slot, id: track.id, d };
		})
	);

	// Night shading helps where steps are hours; at 6 and 12 hours it just makes stripes.
	const showNight = $derived(SH < 6);
	const shade = $derived(
		showNight
			? steps
					.map((st, k) =>
						st.night ? `M${(k * W).toFixed(2)} 0h${W.toFixed(2)}v${H}h-${W.toFixed(2)}z` : ''
					)
					.join('')
			: ''
	);
	const grid = $derived(axis.ticks.map((v) => `M0 ${y(v).toFixed(1)}H1000`).join(''));

	// Days and hours along the bottom, on the reference location's clock.
	const span = $derived(N * SH);
	const i0 = $derived(steps[0]?.i0 ?? 0);
	const pos = (i: number) => (i - i0) / span;
	const dayEdges = $derived.by(() => {
		const out: number[] = [];
		for (let i = i0 + 1; i < i0 + span; i++) if (refT[i] && hourOf(refT[i]) === 0) out.push(pos(i));
		return out;
	});
	const midnights = $derived(dayEdges.map((f) => `M${(f * 1000).toFixed(1)} 0V${H}`).join(''));

	// Days 6 and on are less certain and days 11 and on only a rough trend, as on the
	// forecast chart: a light veil from 5 days out, a deeper one from 10, each with a tick.
	const veil = (h: number) => {
		const p = pos(h);
		return p > 0 && p < 1 ? `${(p * 100).toFixed(2)}%` : null;
	};
	const conf = $derived(veil(120));
	const conf2 = $derived(veil(240));
	const zoneOf = (st: Step) =>
		st.i0 >= 240 ? 'Rough trend' : st.i0 >= 120 ? 'Less certain' : null;

	// The step being read: the pointer's, or the window's end for snow (the totals) and its
	// start (now) for the rest.
	const hv = $derived.by(() => {
		if (!steps.length) return 0;
		const t = hoverT ? Date.parse(hoverT) : NaN;
		if (Number.isNaN(t)) return metric === 'snow' ? steps.length - 1 : 0;
		let k = steps.findIndex((s) => Date.parse(s.t) > t) - 1;
		if (k < 0) k = Date.parse(steps[0].t) > t ? 0 : steps.length - 1;
		return k;
	});
	const st = $derived<Step | undefined>(steps[hv]);
	const resolution: Record<number, string> = {
		1: 'Hourly',
		3: 'Every 3 hours',
		6: 'Every 6 hours',
		12: 'Day and night'
	};
	const when = (s: Step) => {
		const d = `${weekday(dateOf(s.t))} ${monthDay(dateOf(s.t))}`;
		if (s.hours === 1) return `${d} · ${hourLabel(s.t)}`;
		if (s.hours === 12) return `${d} · ${s.night ? 'night, 6 PM–6 AM' : 'day, 6 AM–6 PM'}`;
		const end = refT[s.i0 + s.hours];
		return `${d} · ${hourLabel(s.t)}–${end ? hourLabel(end) : ''}`;
	};
	const certainty = $derived(st ? zoneOf(st) : null);

	const LEVEL_WORDS = {
		snow: 'cold enough to snow',
		near: 'near the snow line',
		warm: 'too warm to snow'
	};
	const slrWord = (v: number) =>
		v < 9.5 ? 'heavy & wet' : v < 12.5 ? 'average' : v < 15.5 ? 'light' : 'dry powder';
	const pc = (v: number | null) => (v === null ? '–' : `${Math.round(v)}%`);
	/** A location's value at the step read, and a short detail. */
	function reading(s: Step | null | undefined, t: Track, k: number) {
		if (!s) return { value: '–', detail: 'no forecast here' };
		if (metric === 'snow') {
			const cum = valIn(t, k) ?? 0;
			const now = c.snow(s.snow) ?? 0;
			const digits = SH <= 3 ? c.snowDigits + 1 : c.snowDigits;
			return {
				value: `${cum.toFixed(c.snowDigits)} ${c.snowUnit}`,
				detail:
					now >= 0.5 * 10 ** -digits
						? `+${now.toFixed(digits)} ${c.snowUnit}${s.kind === 'mix' ? ', mixed' : ''}`
						: s.kind === 'rain'
							? 'rain'
							: 'no snow'
			};
		}
		if (metric === 'temp') {
			const v = c.temp(s.temp);
			return {
				value: v === null ? '–' : `${Math.round(v)}${c.tempUnit}`,
				detail:
					s.tempKind === 'high'
						? 'daytime high'
						: s.tempKind === 'low'
							? 'overnight low'
							: v === null
								? ''
								: v <= c.freezing
									? 'below freezing'
									: 'above freezing'
			};
		}
		if (metric === 'wind')
			return {
				value: speed(s.gust, units),
				detail: s.wind === null ? '' : `wind ${compass(s.dir)} ${speed(s.wind, units)}`
			};
		if (metric === 'cloud')
			return {
				value: pc(s.cloud),
				detail: `low ${pc(s.cloudLow)} · mid ${pc(s.cloudMid)} · high ${pc(s.cloudHigh)}`
			};
		if (metric === 'fl') {
			const lv = levelOf(s);
			const side = levelSide(lv, t.band.elev_m);
			return {
				value: lv === null ? '–' : elevation(lv, units),
				detail: side
					? `${elevation(Math.abs(side.diff), units)} ${side.diff <= 0 ? 'below' : 'above'} · ${LEVEL_WORDS[side.word]}`
					: ''
			};
		}
		if (s.kind === 'rain') return { value: 'Rain', detail: 'too warm for snow' };
		if (s.slr === null) return { value: '–', detail: 'too warm for snow' };
		return {
			value: `${Math.round(s.slr)}:1`,
			detail: `${slrWord(s.slr)}${s.snow > 0.05 ? '' : ' (if it snows)'}`
		};
	}
	/** "+1 h": a location whose clock is ahead of (or behind) the chart's. */
	const aheadOf = (t: Track) => {
		if (!ref || t.offset === ref.offset) return null;
		const h = hoursAhead(t.offset, ref.offset);
		return {
			text: `${h > 0 ? '+' : '−'}${Math.abs(h)} h`,
			title: `${t.name}: ${Math.abs(h)} h ${h > 0 ? 'ahead of' : 'behind'} ${ref.name}`
		};
	};
	const reads = $derived(
		lines.map(({ slot, track }) => ({
			slot,
			id: track.id,
			name: track.name,
			where: `${track.band.label} · ${elevation(track.band.elev_m, units)}`,
			ahead: aheadOf(track),
			...reading(track.steps[win.off + hv], track, hv)
		}))
	);
	/** The cards in colour order: lines, and locations waiting for theirs. */
	const cards = $derived(
		[
			...reads.map((r) => ({ ...r, note: null as string | null })),
			...others.map((o) => ({ ...o, value: '', detail: '', where: '', ahead: null }))
		].sort((a, b) => a.slot - b.slot)
	);
	/** Room for four cards, always: placeholders after the locations. */
	const spare = $derived(Math.max(0, MAX_LOCS - cards.length));

	// Reference lines: freezing on the temperature view, the lift-hold gust on wind. The key
	// row names them.
	const hold = $derived(c.speed(LIFT_HOLD_KMH) ?? 0);
	const refLine = $derived(
		metric === 'temp'
			? pct(y(c.freezing))
			: metric === 'wind' && hold <= axis.max
				? pct(y(hold))
				: null
	);
	/** The snow level view: each location's elevation, a tick in its colour by the plot. */
	const elevTicks = $derived(
		metric === 'fl'
			? lines.map(({ slot, track }) => ({
					slot,
					id: track.id,
					top: pct(y(c.height(track.band.elev_m) ?? 0)),
					title: `${track.name}: ${track.band.label}, ${elevation(track.band.elev_m, units)}`
				}))
			: []
	);
	// Snow ratio zones (the backend's bands: 8, 11, 14 and 17 to 1).
	const ZONES = [
		{ lo: 4, hi: 9.5, name: 'Heavy & wet', cls: 'z-wet' },
		{ lo: 9.5, hi: 12.5, name: 'Average', cls: 'z-avg' },
		{ lo: 12.5, hi: 15.5, name: 'Light', cls: 'z-light' },
		{ lo: 15.5, hi: 20, name: 'Dry powder', cls: 'z-dry' }
	];

	const dots = $derived(
		lines.flatMap(({ slot, track }) => {
			const v = valIn(track, hv);
			return v === null ? [] : [{ slot, id: track.id, top: pct(y(v)) }];
		})
	);

	// The key row above the plot names what's drawn and its units, so the axes carry only
	// numbers (as on the forecast chart). The lines' colours are the locations, named on
	// the cards.
	const keyItems = $derived.by(() => {
		const items: { sw: string; label: string }[] =
			metric === 'snow'
				? [{ sw: 'k-line', label: `Total (${c.snowUnit})` }]
				: metric === 'temp'
					? [
							{ sw: 'k-line', label: `Temp (${c.tempUnit})` },
							{ sw: 'k-dash', label: 'Freezing' }
						]
					: metric === 'wind'
						? [
								{ sw: 'k-line', label: `Gusts (${c.speedUnit})` },
								...(hold <= axis.max ? [{ sw: 'k-dash', label: 'Lift holds' }] : [])
							]
						: metric === 'cloud'
							? [{ sw: 'k-line', label: 'Cover (%)' }]
							: metric === 'fl'
								? [
										{ sw: 'k-line', label: `Snow level (${c.heightUnit})` },
										{ sw: 'k-tick', label: 'Elevations' }
									]
								: [{ sw: 'k-line', label: 'Snow ratio' }];
		if (showNight) items.push({ sw: 'k-night', label: 'Night' });
		// Only while some of the window lies 5 days out or more, where the veil is drawn.
		if (pos(120) < 1) items.push({ sw: 'k-veil', label: 'Less certain' });
		return items;
	});
	const axisTitle = $derived(
		{
			snow: `Snow ${total === 'window' ? 'in view' : 'from now'} (${c.snowUnit})`,
			temp: `Temperature (${c.tempUnit})`,
			wind: `Wind gusts (${c.speedUnit})`,
			cloud: 'Cloud cover (%)',
			fl: `Snow level (${c.heightUnit})`,
			slr: 'Snow ratio'
		}[metric]
	);

	// The day row under the plot, as on the forecast chart: each day's name at its left
	// edge, held at the plot's edge while the day runs on past it, dropped rather than
	// overlap its neighbour; every name the longest form that fits a whole day ("Thu 3",
	// "Th 3", "T 3" or "3"). On one day, hours fill in between.
	let plotW = $state(600);
	let plotEl = $state<HTMLElement | null>(null);
	const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
	let measureCtx: CanvasRenderingContext2D | null = null;
	// Canvas measures in a fallback face until the web fonts load: measure again then.
	let fontsIn = $state(false);
	$effect(() => {
		if (fontsIn || typeof document === 'undefined' || !document.fonts) return;
		let live = true;
		document.fonts.ready.then(() => live && (fontsIn = true));
		return () => (live = false);
	});
	const textW = (str: string, font: string, perChar: number) => {
		if (!str) return 0;
		if (!measureCtx && typeof document !== 'undefined')
			measureCtx = document.createElement('canvas').getContext('2d');
		if (!measureCtx) return str.length * perChar;
		measureCtx.font = font;
		return measureCtx.measureText(str).width;
	};
	const xplaced = $derived.by(() => {
		const out: { key: string; x: number; a: string; b: string; day: boolean }[] = [];
		const t = refT;
		if (!(plotW > 0) || !t.length || !steps.length) return out;
		void fontsIn;
		const size = 12; // as .xaxis span
		const wB = (str: string) =>
			textW(str, `600 ${size}px Inter, system-ui, sans-serif`, size * 0.62);
		const wR = (str: string) =>
			textW(str, `400 ${size}px Inter, system-ui, sans-serif`, size * 0.56);
		const px = (i: number) => pos(i) * plotW;
		const spans: { d: string; a: number; b: number }[] = [];
		for (let i = i0; i < i0 + span && i < t.length; i++) {
			const d = dateOf(t[i]);
			const at = spans[spans.length - 1];
			if (at && at.d === d) at.b = i + 1;
			else spans.push({ d, a: i, b: i + 1 });
		}
		const dayPx = (24 / span) * plotW;
		const letters = [3, 2, 1, 0].find(
			(n) =>
				n === 0 || Math.max(...WEEKDAYS.map((w) => wB(w.slice(0, n)))) + wR(' 28') + 12 <= dayPx
		)!;
		const form = (d: string): [string, string] =>
			letters
				? [weekday(d).slice(0, letters), ` ${Number(d.slice(8))}`]
				: ['', String(Number(d.slice(8)))];
		const placed: { x: number; w: number }[] = [];
		const fits = (x: number, w: number) =>
			x >= 0 && x + w <= plotW + 0.5 && placed.every((p) => x + w + 6 <= p.x || x >= p.x + p.w + 6);
		const todayDate = dateOf(t[0]);
		for (const sp of spans) {
			const [a, b] = sp.d === todayDate && letters === 3 ? ['Today', ''] : form(sp.d);
			const w = wB(a) + wR(b);
			const x = Math.min(Math.max(px(sp.a) + 5, 0), px(sp.b) - w - 5);
			if (!fits(x, w)) continue;
			placed.push({ x, w });
			out.push({ key: sp.d, x, a, b, day: true });
		}
		if (span <= 30) {
			const every = (3 / span) * plotW >= wR('10 AM') + 14 ? 3 : 6;
			for (let i = i0 + 1; i < i0 + span && i < t.length; i++) {
				const hr = hourOf(t[i]);
				if (hr === 0 || hr % every) continue;
				const lab = hourLabel(t[i]);
				const w = wR(lab);
				const x = px(i) - w / 2;
				if (!fits(x, w)) continue;
				placed.push({ x, w });
				out.push({ key: t[i], x, a: '', b: lab, day: false });
			}
		}
		return out;
	});
	const xlabels = $derived.by(() => {
		const cur = st ? dateOf(st.t) : '';
		return xplaced.map((l) => ({ ...l, cur: l.day && l.key === cur }));
	});

	// --- The strip under the chart (LensStrip.svelte): every forecast day in miniature, each
	// location's snow that day a bar in its colour, with a window over the days shown.
	// Positions are hours from today's midnight on the reference location's clock.
	const lead = $derived(refT.length ? hourOf(refT[0]) : 0);
	const stripEnd = $derived(refT.length + lead);
	const stripDays = $derived.by<StripDay[]>(() => {
		const out: StripDay[] = [];
		const today = dateOf(refT[0] ?? '');
		refT.forEach((x, i) => {
			if (i > 0 && dateOf(x) === dateOf(refT[i - 1])) return;
			const d = dateOf(x);
			const a = i === 0 ? 0 : i + lead;
			const prev = out[out.length - 1];
			if (prev) prev.b = a;
			out.push({
				a,
				b: stripEnd,
				letter: weekday(d).slice(0, 1),
				num: String(Number(d.slice(8))),
				amount: '',
				today: d === today
			});
		});
		return out;
	});
	const stripBins = $derived.by<StripBin[]>(() => {
		const dates = [...new Set(refT.map(dateOf))];
		const cells = lines.map(({ slot, track }) => ({
			slot,
			id: track.id,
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
	/** Every step at each step size, for where a window of each size may start and end. */
	const stepsBySize = $derived(
		ref
			? new Map([1, 3, 5, 10].map((r) => [stepHours(r), buildSteps(ref.band.hourly, r, true)]))
			: new Map<number, Step[]>()
	);
	const daysFor = (hrs: number) => Math.max(1, Math.min(maxR, Math.round(hrs / 24)));
	function stripBounds(hrs: number): [number, number] {
		const all = stepsBySize.get(stepHours(daysFor(hrs))) ?? [];
		if (!all.length) return [lead, stripEnd];
		const last = all[all.length - 1];
		return [all[0].i0 + lead, last.i0 + last.hours + lead];
	}
	const stripView = $derived.by(() => {
		const last = steps[steps.length - 1];
		return last
			? { a: steps[0].i0 + lead, b: last.i0 + last.hours + lead }
			: { a: lead, b: lead + 24 };
	});
	/** The strip moved the window: the chart follows, and a time being read keeps its place. */
	function fromStrip(a: number, hrs: number, done: boolean) {
		const f = steps.length ? (hv + 0.5) / steps.length : 0.25;
		const [lo, hi] = stripBounds(hrs);
		const days = hrs >= hi - lo - 12 ? maxR : daysFor(hrs);
		const i = Math.round(a - lead);
		onwindow?.(
			i <= 0 ? null : Date.parse(refT[Math.max(0, Math.min(i, refT.length - 1))]),
			days,
			done
		);
		const n = steps.length;
		if (n && hoverT !== null) hoverT = steps[Math.min(n - 1, Math.max(0, Math.floor(f * n)))].t;
	}
	/** Under the strip: the days shown and the size of each step. */
	const caption = $derived.by(() => {
		const first = steps[0];
		const last = steps[steps.length - 1];
		if (!first || !last) return null;
		const endT = refT[last.i0 + last.hours];
		const d0 = dateOf(first.t);
		const d1 = SH === 12 ? dateOf(last.t) : dateOf(refT[last.i0 + last.hours - 1] ?? last.t);
		const name = (d: string) => `${weekday(d)} ${monthDay(d)}`;
		const whole = SH === 12 || (hourOf(first.t) === 0 && (!endT || hourOf(endT) === 0));
		const label = whole
			? d0 === d1
				? name(d0)
				: `${name(d0)} – ${name(d1)}`
			: `${name(d0)}, ${hourLabel(first.t)} – ${endT ? `${weekday(dateOf(endT))} ${hourLabel(endT)}` : name(d1)}`;
		return { label, rest: `${SH === 1 ? 'hourly' : `${SH}-hour`} steps` };
	});
	const stripText = $derived(
		steps[0]
			? `From ${weekday(dateOf(steps[0].t))} ${monthDay(dateOf(steps[0].t))}, ${R} ${R === 1 ? 'day' : 'days'}`
			: ''
	);

	function stepAt(e: PointerEvent): number {
		const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
		return Math.max(0, Math.min(N - 1, Math.floor(((e.clientX - r.left) / r.width) * N)));
	}
	const setHover = (k: number) => {
		const s = steps[k];
		if (s && s.t !== hoverT) hoverT = s.t;
	};
	function onkey(e: KeyboardEvent) {
		if (e.key === 'ArrowRight') setHover(Math.min(N - 1, hv + 1));
		else if (e.key === 'ArrowLeft') setHover(Math.max(0, hv - 1));
		else return;
		e.preventDefault();
	}
	/** Pointing with a mouse marks a location; touch has no hover, so it doesn't. */
	const mark = (e: PointerEvent, id: string | null) => {
		if (e.pointerType === 'mouse') onhover?.(id);
	};
	const valueText = $derived(
		reads.length && st
			? `${when(st)}: ${reads.map((r) => `${r.name} ${r.value}`).join(', ')}`
			: empty
	);
</script>

<div class="cc" class:phone>
	<div class="seg metrics" role="group" aria-label="Chart metric" use:glide>
		{#each METRICS as m (m)}
			<button aria-pressed={metric === m} onclick={() => onmetric(m)}
				>{phone ? METRIC_NAMES[m].short : METRIC_NAMES[m].long}</button
			>
		{/each}
	</div>

	<div class="readout">
		<span class="res faint">{resolution[SH] ?? ''}</span>
		<strong class="when"
			>{#if reads.length && st}{when(st)}{#if certainty}<span class="zchip">{certainty}</span
					>{/if}{/if}</strong
		>
	</div>

	<div class="reads">
		{#each cards as r (r.id)}
			{#if r.note !== null}
				<div class="read idle s{r.slot}">
					<span class="who"><i class="ckey"></i><span class="rname">{r.name}</span></span>
					<span class="rv"><span class="rdet">{r.note}</span></span>
				</div>
			{:else}
				<button
					class="read s{r.slot}"
					class:hl={hl === r.id}
					class:on={selected === r.id}
					aria-pressed={selected === r.id}
					title={selected === r.id ? 'Selected: tap to clear' : 'Tap to pick out its line'}
					onclick={() => onselect?.(r.id)}
					onpointerenter={(e) => mark(e, r.id)}
					onpointerleave={(e) => mark(e, null)}
				>
					<span class="who"
						><i class="ckey"></i><span class="rname">{r.name}</span>{#if r.ahead}<span
								class="ahead"
								title={r.ahead.title}>{r.ahead.text}</span
							>{/if}</span
					>
					<span class="rv"
						><strong class="rval num">{r.value}</strong>{#if phone}<span class="rdet"
								>{r.detail.split(' · ')[0]}</span
							>{/if}</span
					>
					{#if !phone}
						<span class="rdet line">{r.detail}</span>
						<span class="where">{r.where}</span>
					{/if}
				</button>
			{/if}
		{/each}
		{#each { length: spare }, i (i)}
			{#if i === 0 && onadd}
				<button class="read spare add" onclick={onadd} aria-haspopup="dialog">
					<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"
						><path d="M12 5v14M5 12h14" /></svg
					>
					<span>Add location</span>
				</button>
			{:else}
				<div class="read spare" aria-hidden="true"></div>
			{/if}
		{/each}
	</div>

	<div class="key">
		{#if metric === 'snow' && showTimeline}
			<span class="seg viewseg" role="group" aria-label="Snow total" use:glide>
				<button aria-pressed={total === 'run'} onclick={() => prefs.setSnowTotal('run')}
					>From now</button
				>
				<button aria-pressed={total === 'window'} onclick={() => prefs.setSnowTotal('window')}
					>In view</button
				>
			</span>
		{/if}
		{#each keyItems as k (k.label)}<span class="kitem" aria-hidden="true"
				><i class="ksw {k.sw}"></i>{k.label}</span
			>{/each}
	</div>
	<div class="plotrow">
		<div class="yaxis left">
			{#each axis.ticks as v (v)}<span style:top={pct(y(v))}>{tickText(v, metric, units)}</span
				>{/each}
		</div>
		<div
			class="plot"
			bind:this={plotEl}
			bind:clientWidth={plotW}
			role="slider"
			tabindex="0"
			aria-label="Compare chart: {axisTitle}"
			aria-valuemin={0}
			aria-valuemax={N - 1}
			aria-valuenow={hv}
			aria-valuetext={valueText}
			onpointermove={(e) => setHover(stepAt(e))}
			onpointerdown={(e) => setHover(stepAt(e))}
			onkeydown={onkey}
			use:scrubLock
		>
			<svg viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true">
				<path d={shade} class="night" />
				{#if metric === 'slr'}
					{#each ZONES as z (z.cls)}<rect
							x="0"
							y={y(z.hi)}
							width="1000"
							height={y(z.lo) - y(z.hi)}
							class="zone {z.cls}"
						/>{/each}
				{/if}
				<path d={grid} class="grid" />
				<path d={midnights} class="grid" />
				{#each paths as p (p.id)}<path
						d={p.d}
						class="line s{p.slot}"
						class:faded={hl !== null && hl !== p.id}
						class:hl={hl === p.id}
					/>{/each}
			</svg>
			{#if metric === 'slr'}
				{#each ZONES as z (z.cls)}<span class="zonename" style:top={pct((y(z.hi) + y(z.lo)) / 2)}
						>{z.name}</span
					>{/each}
			{/if}
			{#if refLine}<div class="ref" style:top={refLine}></div>{/if}
			{#if conf}<div class="conf" style:left={conf}></div>{/if}
			{#if conf2}<div class="conf conf2" style:left={conf2}></div>{/if}
			{#if !lines.length}<p class="none">{empty}</p>{/if}
			{#if lines.length && steps.length}
				<div class="cursor" style:left="{((hv + 0.5) / N) * 100}%"></div>
				{#each dots as d (d.id)}<div
						class="dot s{d.slot}"
						class:faded={hl !== null && hl !== d.id}
						style:left="{((hv + 0.5) / N) * 100}%"
						style:top={d.top}
					></div>{/each}
			{/if}
		</div>
		<div class="yaxis right">
			{#each elevTicks as f (f.id)}<span class="eltick s{f.slot}" style:top={f.top} title={f.title}
				></span>{/each}
		</div>
	</div>
	<div class="xaxis" aria-hidden="true">
		<div class="yaxis left xspace"></div>
		<div class="xticks">
			{#each dayEdges as f (f)}<i class="xtick" style:left="{(f * 100).toFixed(2)}%"></i>{/each}
			{#each xlabels as x (x.key)}
				<span style:left="{x.x.toFixed(1)}px" class:cur={x.cur}
					>{#if x.a}<b>{x.a}</b>{/if}{x.b}</span
				>
			{/each}
		</div>
		<div class="yaxis right xspace"></div>
	</div>
	{#if showTimeline && steps.length && ref}
		<div class="tl">
			<LensStrip
				end={stripEnd}
				now={lead}
				bins={stripBins}
				days={stripDays}
				view={stripView}
				bounds={stripBounds}
				plot={plotEl}
				valuetext={stripText}
				onchange={fromStrip}
			/>
			{#if caption}<p class="scap"><strong>{caption.label}</strong> · {caption.rest}</p>{/if}
		</div>
	{/if}
	<div class="controls">
		<div class="seg range" role="group" use:glide aria-label="Time range">
			{#each ranges as r (r)}
				<button
					aria-pressed={R === r}
					aria-label="{r} {r === 1 ? 'day' : 'days'}"
					onclick={() => onrange?.(r)}
					>{phone ? `${r}d` : `${r} ${r === 1 ? 'day' : 'days'}`}</button
				>
			{/each}
		</div>
		<button
			class="tltoggle"
			aria-pressed={showTimeline}
			aria-label={showTimeline ? 'Hide the timeline' : 'Show the timeline'}
			title={showTimeline ? 'Hide the timeline' : 'Show the timeline'}
			onclick={() => prefs.setShowTimeline(!showTimeline)}
		>
			<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"
				><path d="M3 18h18M6 18v-4M10 18V9M14 18v-6M18 18V7" /></svg
			>
			<span>Timeline</span>
		</button>
	</div>
</div>

<style>
	.cc {
		display: grid;
		gap: 14px;
		min-width: 0;
		--plot-h: 280px;
		/* The scale columns either side of the plot, as on the forecast chart. */
		--gut-l: 40px;
		--gut-r: 30px;
	}

	/* The six metrics: the shared segmented control (3 + 3 on phones). */
	.metrics {
		display: grid;
		grid-template-columns: repeat(6, minmax(0, 1fr));
		border-radius: 18px;
		--glide-r: 15px;
	}
	.metrics button {
		min-width: 0;
		min-height: 36px;
		border-radius: 15px;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.metrics button[aria-pressed='true'] {
		color: var(--text);
	}

	/* Line colours, one per slot: identity, never a metric. */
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

	/* The time read: the step size on the left, the time on the right. */
	.readout {
		height: 20px;
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 12px;
		font-size: var(--fs-xs);
		white-space: nowrap;
		overflow: hidden;
	}
	.readout .res {
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.readout .when {
		font-weight: 600;
		font-variant-numeric: tabular-nums;
	}
	/* "Less certain" beside the time read, when the period is that far out. */
	.zchip {
		display: inline-block;
		margin-left: 7px;
		padding: 0 7px;
		border-radius: 999px;
		background: color-mix(in srgb, var(--text) 13%, transparent);
		color: var(--text);
		font-size: var(--fs-2xs);
		font-weight: 600;
		line-height: 16px;
		vertical-align: 1px;
	}

	/* A card per location, as the forecast chart's metric cards: its colour on the key and
	   down its edge, its value at the time read, the detail and its elevation. Fixed
	   heights, so scrubbing never moves the layout and four always have their room. The
	   selected one is raised. */
	.reads {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 8px;
	}
	.read {
		min-width: 0;
		height: 100px;
		box-sizing: border-box;
		overflow: hidden;
		display: flex;
		flex-direction: column;
		justify-content: flex-start;
		gap: 4px;
		padding: 10px 12px 10px 16px;
		border: 0;
		border-radius: 18px;
		background: var(--surface-2);
		box-shadow: inset 4px 0 0 var(--k);
		font: inherit;
		color: inherit;
		text-align: left;
		cursor: pointer;
		transition:
			background-color var(--ease),
			box-shadow var(--ease);
	}
	.read:hover,
	.read.hl {
		background: color-mix(in srgb, var(--k) 12%, var(--surface-2));
	}
	.read.on {
		background: var(--sel);
		box-shadow:
			inset 4px 0 0 var(--k),
			var(--sel-shadow);
	}
	.read.spare {
		background: transparent;
		box-shadow: none;
		padding: 10px 12px;
	}
	.read.idle {
		cursor: default;
	}
	.read.add {
		align-items: center;
		justify-content: center;
		flex-direction: row;
		gap: 6px;
		border: 1.5px dashed var(--border);
		color: var(--text-2);
		font-size: var(--fs-xs);
		font-weight: 600;
	}
	.read.add:hover {
		background: var(--hover);
		color: var(--text);
	}
	.read.add svg {
		flex: 0 0 auto;
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.who {
		display: flex;
		align-items: center;
		gap: 7px;
		min-width: 0;
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--text-2);
		white-space: nowrap;
	}
	/* The colour key: a short, thick stroke of the line's colour. */
	.ckey {
		flex: 0 0 auto;
		width: 18px;
		height: 5px;
		border-radius: 3px;
		background: var(--k);
	}
	.rname {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* A clock ahead of (or behind) the chart's: "+1 h". */
	.ahead {
		flex: none;
		margin-left: auto;
		padding: 0 6px;
		border-radius: 999px;
		background: color-mix(in srgb, var(--text) 10%, transparent);
		font-size: var(--fs-3xs);
		line-height: 15px;
		color: var(--text-2);
	}
	.rv {
		display: flex;
		align-items: baseline;
		gap: 6px;
		min-width: 0;
		white-space: nowrap;
	}
	.rval {
		flex: 0 0 auto;
		font-size: var(--fs-xl);
		font-weight: 600;
		line-height: 1.1;
	}
	.rdet,
	.where {
		min-width: 0;
		font-size: var(--fs-2xs);
		line-height: 1.25;
		color: var(--text-3);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.rdet.line {
		color: var(--text-2);
	}

	/* The key row above the plot: what's drawn and its units, so the axes carry only
	   numbers. The same height for every metric (the snow total switch is the tallest
	   item), so the plot never moves as you switch. */
	.key {
		display: flex;
		flex-wrap: nowrap;
		overflow: hidden;
		gap: 2px 14px;
		padding-left: calc(var(--gut-l) + 8px);
		font-size: var(--fs-2xs);
		font-weight: 500;
		line-height: 16px;
		color: var(--text-2);
		white-space: nowrap;
		margin-bottom: -4px;
		height: 28px;
		align-items: center;
	}
	.kitem {
		display: inline-flex;
		align-items: center;
		gap: 5px;
	}
	.ksw {
		flex: none;
		width: 13px;
		height: 10px;
		border-radius: 2px;
	}
	.k-line {
		height: 3px;
		background: var(--text-2);
	}
	.k-dash {
		height: 0;
		border-top: 2px dashed var(--text-2);
		border-radius: 0;
	}
	.k-tick {
		width: 10px;
		height: 4px;
		background: var(--text-2);
	}
	.k-veil {
		background: color-mix(in srgb, var(--surface) 70%, transparent);
		box-shadow: inset 0 0 0 1px var(--border);
	}
	.k-night {
		background: var(--night);
		box-shadow: inset 0 0 0 1px var(--border);
	}
	.key .viewseg {
		padding: 2px;
		flex: none;
	}
	.key .viewseg button {
		min-height: 24px;
		padding: 0 10px;
		font-size: var(--fs-2xs);
		font-weight: 600;
	}

	.plotrow {
		display: flex;
		gap: 8px;
	}
	.yaxis {
		position: relative;
		width: var(--gut-l);
		height: var(--plot-h);
		flex-shrink: 0;
		font-size: var(--fs-2xs);
		color: var(--text-3);
		font-variant-numeric: tabular-nums;
	}
	.yaxis span {
		position: absolute;
		transform: translateY(-50%);
		white-space: nowrap;
	}
	.yaxis.left span {
		right: 0;
		text-align: right;
	}
	.yaxis.right {
		width: var(--gut-r);
	}
	/* The snow level view: each location's elevation, a tick in its colour against the
	   plot's right edge. */
	.yaxis .eltick {
		left: -8px;
		width: 14px;
		height: 4px;
		border-radius: 0 2px 2px 0;
		background: var(--k);
	}
	.plot {
		position: relative;
		flex: 1;
		min-width: 0;
		height: var(--plot-h);
		border-bottom: 1px solid var(--border);
		cursor: crosshair;
		touch-action: pan-y;
		overflow: clip;
		overflow-clip-margin: 8px;
	}
	.plot svg {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		display: block;
	}
	.plot path {
		vector-effect: non-scaling-stroke;
	}
	.night {
		fill: var(--night);
	}
	.grid {
		fill: none;
		stroke: var(--grid);
	}
	.line {
		fill: none;
		stroke: var(--k);
		stroke-width: 2.5;
		stroke-linejoin: round;
		stroke-linecap: round;
		transition:
			opacity var(--ease),
			stroke-width var(--ease);
	}
	.line.hl {
		stroke-width: 4;
	}
	.line.faded,
	.dot.faded {
		opacity: 0.25;
	}
	/* Snow ratio zones: deeper blue for drier snow, named at the right. */
	.zone {
		stroke: none;
	}
	.z-wet {
		fill: color-mix(in srgb, var(--mix) 12%, transparent);
	}
	.z-avg {
		fill: color-mix(in srgb, var(--snow) 8%, transparent);
	}
	.z-light {
		fill: color-mix(in srgb, var(--snow) 16%, transparent);
	}
	.z-dry {
		fill: color-mix(in srgb, var(--snow) 26%, transparent);
	}
	.zonename {
		position: absolute;
		right: 8px;
		transform: translateY(-50%);
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--text-2);
		pointer-events: none;
		white-space: nowrap;
	}
	.ref {
		position: absolute;
		left: 0;
		right: 0;
		border-top: 1px dashed color-mix(in srgb, var(--text-2) 55%, transparent);
		pointer-events: none;
	}
	.conf {
		position: absolute;
		top: 0;
		bottom: 0;
		right: 0;
		background: color-mix(in srgb, var(--surface) 45%, transparent);
		pointer-events: none;
	}
	.conf2 {
		background: color-mix(in srgb, var(--surface) 35%, transparent);
	}
	.conf::before {
		content: '';
		position: absolute;
		top: 0;
		left: 0;
		height: 12px;
		border-left: 1.5px solid var(--text-2);
	}
	.none {
		position: absolute;
		inset: 0;
		display: grid;
		place-items: center;
		margin: 0;
		padding: 0 16px;
		text-align: center;
		font-size: var(--fs-sm);
		color: var(--text-3);
	}
	/* The cursor and the dots glide from step to step as a finger or the pointer reads. */
	.cursor {
		position: absolute;
		top: 0;
		bottom: 0;
		border-left: 1.5px solid var(--text);
		pointer-events: none;
		transition: left 90ms ease-out;
	}
	.dot {
		position: absolute;
		width: 12px;
		height: 12px;
		margin: -6px 0 0 -6px;
		box-sizing: border-box;
		border-radius: 50%;
		background: var(--surface);
		border: 3px solid var(--k);
		pointer-events: none;
		transition:
			left 90ms ease-out,
			top 90ms ease-out,
			opacity var(--ease);
	}
	@media (prefers-reduced-motion: reduce) {
		.cursor,
		.dot {
			transition: none;
		}
	}

	.xaxis {
		display: flex;
		gap: 8px;
		height: 20px;
		margin-top: -6px;
	}
	.yaxis.xspace {
		height: auto;
	}
	.xticks {
		position: relative;
		flex: 1;
		min-width: 0;
	}
	.xtick {
		position: absolute;
		top: 0;
		width: 1px;
		height: 6px;
		background: var(--border);
	}
	.xaxis span {
		position: absolute;
		top: 4px;
		font-size: 12px;
		line-height: 14px;
		color: var(--text-3);
		white-space: nowrap;
	}
	.xaxis b {
		font-weight: 600;
		color: var(--text);
	}
	.xaxis span.cur b {
		color: var(--accent-ink);
	}

	/* The strip and its caption. */
	.tl {
		display: grid;
		gap: 6px;
		min-width: 0;
	}
	.scap {
		margin: 0;
		text-align: center;
		font-size: var(--fs-xs);
		color: var(--text-3);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.scap strong {
		font-weight: 600;
		color: var(--text-2);
	}
	.controls {
		display: flex;
		align-items: center;
		justify-content: center;
		gap: 8px;
	}
	.controls .range button {
		min-height: 34px;
		padding: 0 14px;
	}
	.tltoggle {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		min-height: 34px;
		padding: 0 13px;
		border: 0;
		border-radius: 999px;
		background: var(--surface-2);
		color: var(--text-2);
		font-size: var(--fs-sm);
		font-weight: 500;
		cursor: pointer;
		transition:
			background-color var(--ease),
			box-shadow var(--ease);
	}
	/* A switch, not a choice: on is tinted with the accent. */
	.tltoggle[aria-pressed='true'] {
		background: var(--accent-soft);
		color: var(--accent-ink);
	}
	.tltoggle svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2.1;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	/* --- Phones: the reading on top, the plot, then the controls under the thumb, as on
	   the forecast chart. --- */
	.cc.phone {
		gap: 8px;
		--plot-h: 220px;
		--gut-l: 30px;
		--gut-r: 22px;
	}
	.phone .readout {
		order: 1;
	}
	.phone .readout .res {
		display: none;
	}
	.phone .readout .when {
		font-weight: 500;
		color: var(--accent-ink);
	}
	.phone .reads {
		order: 2;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 6px;
	}
	.phone .key {
		order: 3;
	}
	.phone .plotrow {
		order: 4;
	}
	.phone .xaxis {
		order: 5;
	}
	.phone .tl {
		order: 6;
	}
	.phone .metrics {
		order: 7;
		grid-template-columns: repeat(3, minmax(0, 1fr));
	}
	.phone .controls {
		order: 8;
	}
	.phone .read {
		height: 58px;
		padding: 7px 10px 7px 14px;
		gap: 2px;
		border-radius: 14px;
	}
	.phone .read.spare {
		padding: 7px 10px;
	}
	.phone .rval {
		font-size: var(--fs-md);
	}
	.phone .controls .range {
		flex: 1 1 auto;
		display: flex;
	}
	.phone .controls .range button {
		flex: 1 1 0;
		min-width: 0;
		min-height: 38px;
		padding: 0 4px;
	}
	.phone .tltoggle {
		flex: 0 0 44px;
		height: 44px;
		padding: 0;
		justify-content: center;
		border-radius: 50%;
	}
	.phone .tltoggle span {
		display: none;
	}
</style>
