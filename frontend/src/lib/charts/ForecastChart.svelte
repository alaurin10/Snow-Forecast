<!-- One chart for every metric. Cards above it switch the metric and show each value at
     the hovered step; the range picker sets both the span and the step size. Every
     piece of text has a fixed size so sweeping across the chart never moves the layout,
     and none sits on the data: a key row above the plot names what's drawn and its units,
     the axes beside it carry only numbers, and the day names have their own row.
     Precipitation keeps snow (inches of snow) apart from rain (inches of water) because
     the two kinds of inch are not comparable: rain is a small green bar from the
     baseline on its own scale, labelled with its amount, never on the snow scale.
     Under the chart, the strip (LensStrip.svelte) picks the days shown: every forecast
     day in miniature with a window over them, to drag, stretch or tap. The chart only
     reads them: dragging on it moves the reading line, never the days. -->
<script lang="ts">
	import { contours } from 'd3-contour';
	import { curveCatmullRomClosed, line as d3line } from 'd3-shape';
	import { glide } from '../glide';
	import { untrack } from 'svelte';
	import { modal } from '../modal';
	import { pop } from '../motion';
	import { portal } from '../portal';
	import ForecastChart from './ForecastChart.svelte';
	import type { BandOut, SkyOut } from '../types.gen';
	import { cloudAt, skyIndex } from '../visibility';
	import { converters, elevation, speed, type UnitSystem } from '../units';
	import { compass } from '../conditions';
	import { dateOf, hourLabel, hourOf, monthDay, weekday } from '../time';
	import {
		availableRanges,
		buildSteps,
		clampWindow,
		cloudAxis,
		firstHours,
		fitAxis,
		joinHourly,
		lowestSource,
		nearest,
		niceAxis,
		pairedAxes,
		pinchWindow,
		SOURCE_WORDS,
		stepHours,
		stretch,
		windowStarts,
		type Metric,
		type Range,
		type Step
	} from './forecast';
	import ShareButton from '../share/ShareButton.svelte';
	import { paint, slug } from '../share/canvas';
	import { cardTitle, drawForecastCard, spanWords } from '../share/forecastCard';
	import { viewport } from '../viewport.svelte';
	import { prefs } from '../prefs.svelte';
	import { plotGestures } from './plotgestures';
	import LensStrip, { type StripBin, type StripDay } from './LensStrip.svelte';
	import { metricDrag } from './metricdrag';

	interface Props {
		band: BandOut;
		/** All bands, for the base, mid and summit lines on the freezing-level view. */
		bands: BandOut[];
		units: UnitSystem;
		/** Click on a step: the time of its first hour. */
		onpick?: (t: string) => void;
		/** Days shown; bindable so the page header can change it too. */
		range?: Range;
		/** The location, for sharing the chart as an image; no share button without it. */
		place?: { name: string; region: string; generatedAt: string };
		/** Where the window starts (a local ISO time); the start of the forecast if not given. */
		start?: string;
		/** Inside a popup: just the readout, the plot and the metric chips. */
		embedded?: boolean;
		/** A day (YYYY-MM-DD) to shade, e.g. the row the pointer is on in the day table. */
		shadeDate?: string | null;
		/** The day under the pointer, or null when it leaves the chart. */
		onhoverdate?: (date: string | null) => void;
		/** Shown full screen: the plot fills the space, and a finger scrubs. */
		fullscreen?: boolean;
		/** The metric shown, the step read and where the window starts: bindable, so the
		 *  full screen view and its lanes share them with the chart in the page. */
		metric?: Metric;
		hoverT?: string | null;
		startMs?: number | null;
		/** One lane of the full screen "All" view: a heading with its value, and the plot. */
		lane?: boolean;
		/** The lane at the foot: the days under it, and the strip. */
		last?: boolean;
		/** The lane at the top: the time being read. */
		first?: boolean;
		/** Just the strip (under the lanes of the "All" view). */
		tlonly?: boolean;
		/** The Observed tab's chart: the band's past days and the rest of today, with the
		 *  forecast's own ranges and timeline over them (docs/OBSERVED-REDESIGN-PLAN.md). */
		pastDays?: boolean;
		/** How well you'll see on the mountain (the snapshot's `sky`): the cloud view
		 *  becomes a cross-section through the mountain's heights. */
		sky?: SkyOut | null;
		/** The location's bands for that cross-section (base first); `bands` if not given. */
		skyBands?: BandOut[];
	}

	let {
		band,
		bands,
		units,
		onpick,
		range = $bindable(5),
		place,
		start,
		embedded = false,
		shadeDate = null,
		onhoverdate,
		fullscreen = false,
		metric = $bindable('precip'),
		hoverT = $bindable(null),
		startMs = $bindable(null),
		lane = false,
		last = false,
		first = false,
		tlonly = false,
		pastDays = false,
		sky = null,
		skyBands
	}: Props = $props();
	const phone = $derived(viewport.phone);
	const c = $derived(converters(units));
	// A second metric over the first (a card dragged onto the plot): one mark in its own
	// colour on the right-hand scale, in the snow total's place. Not in a popup or the "All"
	// view's lanes, which show one metric each.
	const canOverlay = $derived(!embedded && !lane && !tlonly);
	/** Phones: the scales' numbers stand inside the plot, which takes the full width. */
	const inside = $derived(phone && !lane && !tlonly);
	const overlay = $derived<Metric | null>(
		canOverlay && prefs.chartOverlay !== 'none' && prefs.chartOverlay !== metric
			? prefs.chartOverlay
			: null
	);
	// The Observed tab's view (docs/OBSERVED-REDESIGN-PLAN.md): the past days in front of
	// the rest of today, as one series; "now" is then an index into it (H0). The forecast
	// chart never shows them.
	const past = $derived(pastDays && band.past?.t.length ? band.past : null);
	const H0 = $derived(past ? past.t.length : 0);
	const restOfToday = $derived.by(() => {
		const today = dateOf(band.hourly.t[0] ?? '');
		const n = band.hourly.t.findIndex((t) => dateOf(t) !== today);
		return firstHours(band.hourly, n < 0 ? band.hourly.t.length : n);
	});
	const hourly = $derived(past ? joinHourly(past, restOfToday) : band.hourly);
	const ranges = $derived(availableRanges(hourly.t.length));
	// Any whole number of days up to the longest the data fills (the strip under the chart
	// can stretch to any of them); the buttons are the usual ones.
	const maxR = $derived<number>(ranges[ranges.length - 1] ?? 1);
	const R = $derived<Range>(Math.max(1, Math.min(maxR, Math.round(range) || 1)));
	/** Hours per step. */
	const SH = $derived(stepHours(R));
	// Every step to the end of the data; the chart shows a window of them. It starts now
	// (the past view: ends at the end of today) and moves with the timeline under it.
	const allSteps = $derived(buildSteps(hourly, R, true));
	/** The first step at or after now: where the chart opens. */
	const nowStep = $derived.by(() => {
		const k = allSteps.findIndex((st) => st.i0 >= H0);
		return k < 0 ? 0 : k;
	});
	const nWin = $derived(Math.min((R * 24) / SH, allSteps.length));
	const maxOff = $derived(Math.max(0, allSteps.length - nWin));
	const off = $derived.by(() => {
		const t = startMs ?? (start ? Date.parse(start) : null);
		if (t === null) return pastDays ? maxOff : Math.min(maxOff, nowStep);
		const k = allSteps.findIndex((st) => Date.parse(st.t) >= t);
		return k < 0 ? maxOff : Math.min(maxOff, k);
	});
	/** The window reaches back before now: its totals count from its own first step. */
	const intoPast = $derived(pastDays || off < nowStep);
	// The running total "from now" leaves out the snow before now.
	const preNow = $derived(nowStep > 0 ? (allSteps[nowStep - 1]?.cum ?? 0) : 0);
	const steps = $derived.by(() => {
		const win = allSteps.slice(off, off + nWin);
		// A popup's running total starts at its own first step, and so does the chart's when
		// snow totals are set to start at the first day shown (Settings), or when it shows
		// the past.
		const fromStart = embedded || prefs.snowTotal === 'window' || intoPast;
		const base = fromStart && win.length ? win[0].cum - win[0].snow : preNow;
		return base ? win.map((st) => ({ ...st, cum: st.cum - base })) : win;
	});
	// The scales fit the window in view: as it moves, the axes re-fit to what it shows.
	const axSteps = $derived(steps);
	// No snow anywhere in the window: the plot says so, rather than leave an empty chart on
	// a 0–0.2 in axis to be read (any rain still shows, on its own small scale).
	const noSnow = $derived(
		metric === 'precip' &&
			overlay === null &&
			steps.length > 0 &&
			steps.every((st) => st.snow < 0.05)
	);
	const noSnowRain = $derived(noSnow && steps.some((st) => st.rain > 0.005));
	/** Where a past step's values came from, for its readout (null for the forecast). */
	const sourceOf = (st: Step, m: Metric): string | null => {
		const src = band.past_src;
		if (!past || !src || st.i0 >= H0) return null;
		const group =
			m === 'precip' || m === 'slr'
				? src.water
				: m === 'temp'
					? src.temp
					: m === 'wind'
						? src.wind
						: m === 'cloud'
							? src.cloud
							: null;
		const idx = Array.from({ length: st.hours }, (_, j) => st.i0 + j).filter((i) => i < H0);
		const code = group ? lowestSource(idx.map((i) => group[i])) : 'mdl';
		// The models' own estimate is what the whole past is: only a step from anything
		// else says so.
		return code && code !== 'mdl' ? `Past, ${SOURCE_WORDS[code]}` : null;
	};
	const N = $derived(Math.max(1, steps.length));
	const W = $derived(1000 / N);
	const H = 300;

	// The hovered step keeps its time across range changes.
	const hv = $derived.by(() => {
		if (!steps.length) return 0;
		const t = hoverT ? Date.parse(hoverT) : NaN;
		// The past view opens on the newest step before now.
		if (Number.isNaN(t))
			return pastDays
				? Math.max(0, Math.min(steps.length - 1, nowStep - 1 - off))
				: Math.min(steps.length - 1, Math.floor(steps.length / 4));
		let k = steps.findIndex((s) => Date.parse(s.t) > t) - 1;
		if (k < 0) k = Date.parse(steps[0].t) > t ? 0 : steps.length - 1;
		return k;
	});
	const s = $derived<Step | undefined>(steps[hv]);

	const per: Record<number, string> = { 1: 'per hour', 3: 'per 3 h', 6: 'per 6 h', 12: 'per 12 h' };
	const resolution: Record<number, string> = {
		1: 'Hourly',
		3: 'Every 3 hours',
		6: 'Every 6 hours',
		12: 'Day and night'
	};

	const elevs = $derived(bands.map((b) => ({ label: b.label, m: b.elev_m })));
	const toPct = (yy: number) => `${((yy / H) * 100).toFixed(2)}%`;

	// --- The detailed cloud view (with `sky`): one cross-section from below the base up
	// through the mid and high cloud. The mountain's own heights take most of the height;
	// above them the scale compresses. The cloud is drawn as soft shapes, hour by hour and
	// height by height: layers at rising cover stacked, so denser cloud draws darker, as
	// it will look on the mountain. Each band is a dotted line at its elevation.
	// Only on the Cloud metric: the cross-section (smoothing, contours at 9 levels, curves)
	// is built for nothing on the other metrics, and once per lane in the "All" view.
	const mountain = $derived(
		metric === 'cloud' && !!sky && !past && sky.cloud.length > 0 && prefs.cloudView === 'mountain'
	);
	const sBands = $derived(skyBands ?? bands);
	/** Where the chart's band sits in the sky's bands. */
	const myBand = $derived(
		Math.max(
			0,
			sBands.findIndex((b) => b.band === band.band)
		)
	);
	/** The sky's hour for the first hourly index. */
	const skyOff = $derived(sky && hourly.t.length ? skyIndex(sky, hourly.t[0]) : 0);
	const SEC_TOP = 3;
	const ABOVE_SUMMIT_M = 800; // how far above the summit the closer scale runs
	const SEC_BOT = H - 2;
	const zLo = $derived(sky?.z_m[0] ?? 0);
	const zHi = $derived(sky?.z_m.at(-1) ?? 1);
	/** The top of the mountain's own heights: the highest band and a little more. */
	const split = $derived(Math.max(zLo + 1, ...sBands.map((b) => b.elev_m + ABOVE_SUMMIT_M)));
	/** Whether the section reaches up through the sky (older forecasts stop lower, and are
	 *  drawn at one scale to their top). */
	const tall = $derived(zHi > split + 2000);
	const zSplit = $derived(tall ? split : zHi);
	/** The share of the height the mountain's own heights take; the rest, above, is the
	 *  mid and high cloud, compressed. */
	const lowFrac = $derived(tall ? 0.72 : 1);
	const ySplit = $derived(SEC_BOT - lowFrac * (SEC_BOT - SEC_TOP));
	const ySec = (z: number) =>
		z <= zSplit
			? SEC_BOT - ((z - zLo) / Math.max(1, zSplit - zLo)) * (SEC_BOT - ySplit)
			: ySplit - ((z - zSplit) / Math.max(1, zHi - zSplit)) * (ySplit - SEC_TOP);
	const RIBBON = 6; // the dotted line's height (its labels keep clear of it), chart units
	/** The cover (%) at which the cloud's layers are traced, thin to dense. */
	const CLOUD_LEVELS = [10, 20, 30, 40, 50, 60, 70, 80, 90];
	const ringPath = d3line<[number, number]>().curve(curveCatmullRomClosed.alpha(0.5));
	type Shapes = { shapes: { level: number; d: string }[]; end: number } | null;
	/** Shapes already traced, per sky and range: dragging the day strip back over a range
	 *  costs nothing. A few dozen ranges per forecast at most. */
	const traced = new WeakMap<object, Map<string, Shapes>>();
	const section = $derived.by(() => {
		if (!mountain || !sky || !steps.length) return null;
		const lines = sBands.map((b, i) => ({ key: b.band, y: ySec(b.elev_m), mine: i === myBand }));
		const key = [steps[0].i0, steps.at(-1)!.i0, steps.length, N, skyOff, zLo, zSplit, zHi].join(
			'|'
		);
		let memo = traced.get(sky);
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- a cache, not state
		if (!memo) traced.set(sky, (memo = new Map()));
		if (!memo.has(key)) {
			if (memo.size >= 48) memo.delete(memo.keys().next().value!);
			memo.set(key, trace(sky));
		}
		const got = memo.get(key);
		return got ? { ...got, lines } : null;
	});
	function trace(sky: SkyOut): Shapes {
		const z = sky.z_m;
		const nz = z.length;
		// Every hour across the steps shown, at its own x: the cloud's columns.
		const xs: number[] = [];
		const cols: number[][] = [];
		let end = 0; // where the data ends (chart x)
		steps.forEach((st, k) => {
			for (let j = 0; j < st.hours; j++) {
				const col = cloudAt(sky, st.i0 + j + skyOff);
				if (col?.length === nz) end = k * W + ((j + 1) / st.hours) * W;
				xs.push(k * W + ((j + 0.5) / st.hours) * W);
				cols.push(col?.length === nz ? col : new Array(nz).fill(0));
			}
		});
		// Many models' upper air is 3-hourly, repeated each hour: a run of equal hours is one
		// reading at the run's middle, and the hours between readings blend from one to the
		// next, so the cloud thickens and thins smoothly instead of in steps.
		const same = (a: number[], b: number[]) => a.every((v, j) => v === b[j]);
		const knots: { at: number; col: number[] }[] = [];
		for (let i = 0; i < cols.length;) {
			let j = i;
			while (j + 1 < cols.length && same(cols[j + 1], cols[i])) j++;
			knots.push({ at: (i + j) / 2, col: cols[i] });
			i = j + 1;
		}
		if (knots.length > 1)
			for (let i = 0, q = 0; i < cols.length; i++) {
				while (q + 1 < knots.length - 1 && knots[q + 1].at <= i) q++;
				const a = knots[q];
				const b = knots[q + 1];
				const f = Math.min(1, Math.max(0, (i - a.at) / (b.at - a.at)));
				cols[i] = a.col.map((v, r) => v + (b.col[r] - v) * f);
			}
		// Then a gentle smoothing, over a few hours and the next heights: the models can't
		// place a gap in the cloud to the hour or to 100 m, so it isn't drawn that sharply.
		const KT = [1, 2, 3, 2, 1];
		const KZ = [1, 2, 1];
		const smooth = cols.map((_, i) =>
			cols[0].map((_, r) => {
				let sum = 0;
				let wsum = 0;
				KT.forEach((wt, a) => {
					const c = cols[i + a - 2];
					if (!c) return;
					KZ.forEach((wz, b) => {
						const v = c[r + b - 1];
						if (v === undefined) return;
						sum += wt * wz * v;
						wsum += wt * wz;
					});
				});
				return sum / wsum;
			})
		);
		cols.splice(0, cols.length, ...smooth);
		const nc = cols.length;
		const xEnd = steps.length * W;
		// A finer grid for smooth shapes: straight lines between the hours and heights.
		const fx = Math.max(1, Math.ceil(160 / nc));
		const fz = 4;
		const n = (nc - 1) * fx + 1;
		const m = (nz - 1) * fz + 1;
		const values = new Array<number>(n * m);
		for (let j = 0; j < m; j++) {
			// Row 0 is the top (the highest height), as on the chart.
			const r = (m - 1 - j) / fz;
			const r0 = Math.floor(r);
			const r1 = Math.min(nz - 1, r0 + 1);
			const fr = r - r0;
			for (let i = 0; i < n; i++) {
				const c = i / fx;
				const c0 = Math.floor(c);
				const c1 = Math.min(nc - 1, c0 + 1);
				const fc = c - c0;
				const a = cols[c0][r0] * (1 - fr) + cols[c0][r1] * fr;
				const b2 = cols[c1][r0] * (1 - fr) + cols[c1][r1] * fr;
				values[i + j * n] = a * (1 - fc) + b2 * fc;
			}
		}
		if (n < 2 || m < 2) return null;
		const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
		// A grid point i sits at i + 0.5 in the contours' coordinates.
		const toX = (gx: number) => {
			const c = (gx - 0.5) / fx;
			const c0 = clamp(Math.floor(c), 0, nc - 2);
			const x =
				nc > 1 ? xs[c0] + (xs[c0 + 1] - xs[c0]) * (c - c0) : xs[0] + (c * W) / steps[0].hours;
			return clamp(x, 0, xEnd);
		};
		// The heights needn't be evenly spaced (closer through the mountain's own).
		const toY = (gy: number) => {
			const r = clamp((m - 1 - (gy - 0.5)) / fz, 0, nz - 1);
			const r0 = Math.min(nz - 2, Math.floor(r));
			const zz = z[r0] + (z[r0 + 1] - z[r0]) * (r - r0);
			return clamp(ySec(zz), SEC_TOP, SEC_BOT);
		};
		const shapes = contours()
			.size([n, m])
			.thresholds(CLOUD_LEVELS)(values)
			.map((g) => ({
				level: g.value,
				d: g.coordinates
					.flatMap((poly) =>
						poly.map((ring) => {
							const pts = ring
								.slice(0, -1)
								.map(([gx, gy]) => [toX(gx), toY(gy)] as [number, number]);
							return pts.length > 2 ? (ringPath(pts) ?? '') : '';
						})
					)
					.join('')
			}))
			.filter((g) => g.d);
		return { shapes, end: end / xEnd };
	}

	// Precipitation: snow owns the scale (inches of snow). Rain is never put on it: it shows
	// as small marks along the bottom, labelled with the real inches of water.
	const snowIn = (st: Step) => c.snow(st.snow) ?? 0;
	const rainIn = (st: Step) => c.water(st.rain * 10) ?? 0;
	// The snow per step (left) and the running total (right) share gridlines, and each
	// is fitted as tightly as round numbers allow.
	const axes = $derived(
		pairedAxes(
			Math.max(units === 'imperial' ? 0.2 : 0.5, ...axSteps.map(snowIn)),
			Math.max(units === 'imperial' ? 1 : 2, ...steps.map((st) => c.snow(st.cum) ?? 0))
		)
	);
	const pAx = $derived(axes[0]);
	const RAIN_H = 36; // tallest rain mark, in chart units (out of 300)
	const rainy = (st: Step) => rainIn(st) >= (units === 'imperial' ? 0.01 : 0.2);
	// Only all-rain steps get a green mark; snow and mixed steps show just their snow.
	const rainOnly = (st: Step) => st.kind === 'rain' && rainy(st);
	const rainMax = $derived(Math.max(units === 'imperial' ? 0.1 : 2.5, ...axSteps.map(rainIn)));
	const rainH = (st: Step) => Math.max(3, (rainIn(st) / rainMax) * RAIN_H);
	const showRain = $derived(metric === 'precip' || metric === 'slr' || overlay === 'precip');
	const rainBox = (_st: Step, k: number) => {
		const rw = W * 0.5;
		return { x: k * W + (W - rw) / 2, rw };
	};
	const rainMarks = $derived(
		showRain
			? steps
					.map((st, k) => ({ st, k }))
					.filter(({ st }) => rainOnly(st))
					.map(({ st, k }) => ({
						left: `${(((rainBox(st, k).x + rainBox(st, k).rw / 2) / 1000) * 100).toFixed(2)}%`,
						top: toPct(H - rainH(st)),
						label: rainIn(st).toFixed(c.waterDigits)
					}))
			: []
	);
	const hasWetbulb = $derived(steps.some((st) => st.wetbulb !== null));
	// Snow ratio zones (the backend's bands: 8, 11, 14 and 17 to 1).
	const ZONES = [
		{ lo: 4, hi: 9.5, name: 'Heavy & wet', cls: 'z-wet' },
		{ lo: 9.5, hi: 12.5, name: 'Average', cls: 'z-avg' },
		{ lo: 12.5, hi: 15.5, name: 'Light', cls: 'z-light' },
		{ lo: 15.5, hi: 20, name: 'Dry powder', cls: 'z-dry' }
	];
	const slrWord = (v: number) =>
		v < 9.5 ? 'heavy & wet' : v < 12.5 ? 'average' : v < 15.5 ? 'light' : 'dry powder';
	const yP = (v: number) => H - (v / pAx.max) * (H - 4);
	const cumAxis = $derived(axes[1]);
	const yCum = (v: number) => H - (v / cumAxis.max) * (H - 4);

	/** A metric's value at a step, in display units. */
	const valueOf =
		(m: Metric) =>
		(st: Step): number | null => {
			if (m === 'precip') return snowIn(st);
			if (m === 'slr') return st.slr;
			if (m === 'temp') return c.temp(st.temp);
			if (m === 'wind') return c.speed(st.wind);
			if (m === 'cloud') return st.cloud;
			// The snow level view: the snow level leads, the freezing level is the dashed line.
			return c.height(st.snowLevel ?? st.fl);
		};
	// Scale for the other metrics, in display units.
	const view = $derived.by(() => {
		const val = valueOf(metric);
		const vals = axSteps.map(val).filter((v): v is number => v !== null);
		let axis;
		if (metric === 'temp') {
			const spread = axSteps
				.flatMap((st) => [c.temp(st.tempLo), c.temp(st.tempHi), c.temp(st.wetbulb)])
				.filter((v): v is number => v !== null);
			const lo = Math.min(c.freezing, ...vals, ...spread);
			const hi = Math.max(c.freezing, ...vals, ...spread);
			axis = niceAxis(lo - 2, hi + 2, 4);
		} else if (metric === 'wind') {
			const g = axSteps.map((st) => c.speed(st.gust)).filter((v): v is number => v !== null);
			axis = niceAxis(0, Math.max(10, ...vals, ...g), 4);
		} else if (metric === 'fl') {
			const e = elevs.map((x) => c.height(x.m) ?? 0);
			for (const st of axSteps)
				for (const v of [c.height(st.flLo), c.height(st.flHi), c.height(st.fl)])
					if (v !== null) e.push(v);
			axis = niceAxis(Math.min(...vals, ...e) * 0.9, Math.max(...vals, ...e) * 1.05, 4);
		} else if (metric === 'slr') axis = { min: 4, max: 20, ticks: [5, 8, 11, 14, 17, 20] };
		else axis = { min: 0, max: 100, ticks: [0, 25, 50, 75, 100] };
		return { val, axis };
	});
	const y = (v: number) => H - ((v - view.axis.min) / (view.axis.max - view.axis.min)) * H;

	// --- A second metric over the first (a card dragged onto the plot): its scale and mark.
	const MCOLOR: Record<Metric, string> = {
		precip: 'var(--snow)',
		temp: 'var(--temp)',
		wind: 'var(--wind)',
		cloud: 'rgb(var(--cloud))',
		fl: 'var(--level)',
		slr: 'var(--ratio)'
	};
	/** The left scale's steps, when its gridlines are evenly spaced from bottom to top, so
	 *  the right scale's numbers can sit on them; else four. */
	const leftSteps = $derived(
		metric === 'precip'
			? pAx.ticks.length - 1
			: metric === 'cloud' || metric === 'slr'
				? 4
				: view.axis.ticks.length - 1
	);
	/** Where the right scale's top sits: the snow scale stops just short of the plot's top. */
	const ovTop = $derived(metric === 'precip' ? 4 : 0);
	const ov = $derived.by(() => {
		if (!overlay) return null;
		const m = overlay;
		const val = valueOf(m);
		const vals = axSteps.map(val).filter((v): v is number => v !== null);
		const n = leftSteps;
		let axis;
		if (m === 'precip')
			axis = fitAxis(0, Math.max(units === 'imperial' ? 0.2 : 0.5, ...vals), n, true);
		else if (m === 'temp')
			// Whole degrees only.
			axis = fitAxis(
				Math.min(c.freezing, ...vals) - 2,
				Math.max(c.freezing, ...vals) + 2,
				n,
				false,
				[1, 2, 3, 4, 5, 6, 8]
			);
		else if (m === 'wind') axis = fitAxis(0, Math.max(10, ...vals), n, true);
		else if (m === 'cloud') axis = cloudAxis(n);
		// The snow ratio keeps its own view's scale (its zones' edges): ratios read as
		// themselves, not fitted to the left's gridlines.
		else if (m === 'slr') axis = { min: 4, max: 20, ticks: [5, 8, 11, 14, 17, 20] };
		else {
			// The snow level: its elevations in view too (its guides), as on its own chart.
			const e = [...vals, ...elevs.map((x) => c.height(x.m) ?? 0)];
			axis = e.length
				? fitAxis(Math.min(...e) * 0.95, Math.max(...e) * 1.03, n)
				: fitAxis(0, 1000, n, true);
		}
		return { m, val, axis, color: MCOLOR[m] };
	});
	const yOv = (v: number) =>
		ov ? H - ((v - ov.axis.min) / (ov.axis.max - ov.axis.min)) * (H - ovTop) : H;
	/** Whose guides the plot shows (the ratio's zones, the elevations, the freezing line):
	 *  one set at a time. A second metric with guides of its own brings them, and the
	 *  chart's own step aside; without (snow, wind, cloud) the chart keeps its own. */
	const guideSide = $derived<'left' | 'right'>(
		ov && (ov.m === 'slr' || ov.m === 'fl' || ov.m === 'temp') ? 'right' : 'left'
	);
	const guideMetric = $derived<Metric>(guideSide === 'right' && ov ? ov.m : metric);
	const yGuide = (v: number) => (guideSide === 'right' ? yOv(v) : y(v));
	/** The right scale's numbers: bare (the key row names the unit), heights in thousands. */
	const ovTick = (v: number) => {
		if (!ov) return '';
		if (ov.m === 'temp') return `${v}°`;
		if (ov.m === 'slr') return `${v}:1`;
		if (ov.m === 'fl' && Math.abs(v) >= 1000) return `${Math.round(v / 100) / 10}k`;
		return `${v}`;
	};
	/** Put a metric on the right-hand scale (dropped onto the plot): not the chart's own. */
	function addOverlay(m: Metric) {
		if (canOverlay && m !== metric) prefs.setChartOverlay(m);
	}
	/** A card dragged and where it is (the chip under the pointer), while it is. */
	let drag = $state<{ id: Metric; x: number; y: number; over: boolean } | null>(null);
	const tickLabel = (v: number) => {
		if (metric === 'temp') return `${v}°`;
		if (metric === 'slr') return `${v}:1`;
		if (metric === 'fl')
			return units === 'imperial'
				? v === 0
					? '0'
					: `${(v / 1000).toLocaleString('en-US')}k`
				: v.toLocaleString('en-US');
		return `${v}`;
	};
	const axisTitle = $derived(
		{
			precip: `Snow ${per[SH]} (${c.snowUnit})`,
			slr: 'Snow ratio (inches of snow from an inch of water)',
			temp: `Temperature (${c.tempUnit})`,
			wind: `Wind (${c.speedUnit})`,
			cloud: mountain ? `Cloud by height, detailed (${c.heightUnit})` : 'Cloud by height',
			fl: `Snow level (${c.heightUnit})`
		}[metric]
	);

	// Cloud by height: three lanes (high on top); each band's thickness is its cover. The
	// detailed view draws all three heights in its cross-section instead.
	type Lane = {
		name: string;
		sub: string;
		key: 'cloudHigh' | 'cloudMid' | 'cloudLow';
		y0: number;
		h: number;
	};
	const LANES = $derived<Lane[]>(
		mountain
			? []
			: [
					{
						name: 'High',
						sub: units === 'imperial' ? '26k+ ft' : '8+ km',
						key: 'cloudHigh',
						y0: 4,
						h: 96
					},
					{
						name: 'Mid',
						sub: units === 'imperial' ? '10–26k' : '3–8 km',
						key: 'cloudMid',
						y0: 102,
						h: 96
					},
					{
						name: 'Low',
						sub: units === 'imperial' ? '<10k ft' : '<3 km',
						key: 'cloudLow',
						y0: 200,
						h: 96
					}
				]
	);
	/** The cross-section's height ticks (display units): a few through the mountain's own
	 *  heights and one or two in the compressed sky above. */
	const secTicks = $derived.by(() => {
		if (!mountain) return [];
		const per = c.height(1) ?? 1; // display units per metre
		const lo = zLo * per;
		const mid = zSplit * per;
		const hi = zHi * per;
		const low = niceAxis(lo, mid, 3).ticks.filter((v) => v > lo + (mid - lo) * 0.04 && v < mid);
		if (lowFrac >= 1) return low;
		// Up there a tick only where it keeps clear of the one below.
		const out = [...low];
		for (const v of niceAxis(mid, hi, 3).ticks) {
			const prev = out.at(-1);
			if (v > mid && v <= hi && (prev === undefined || ySec(prev / per) - ySec(v / per) >= 24))
				out.push(v);
		}
		return out;
	});
	// Thousands as "k" from 10,000 (metric's "10,000" didn't fit the phone's gutter), feet
	// always; the top tick carries the unit.
	const heightTick = (v: number, top = false) => {
		const k = units === 'imperial' || v >= 10_000;
		const n = k ? `${(v / 1000).toLocaleString('en-US')}k` : v.toLocaleString('en-US');
		return top ? `${n} ${c.heightUnit}` : n;
	};

	// Left-axis labels; each also draws a grid line.
	const yticks = $derived.by<{ label: string; sub: string; y: number; ly?: number; cls: string }[]>(
		() => {
			if (metric === 'cloud') {
				const per = c.height(1) ?? 1;
				return [
					...LANES.map((l) => ({
						label: l.name,
						sub: l.sub,
						y: l.y0 + l.h / 2,
						// Inside the plot (phones), at the lane's top, off its cloud.
						ly: inside ? l.y0 : undefined,
						cls: 'lane'
					})),
					...secTicks.map((v, i) => ({
						label: heightTick(v, i === secTicks.length - 1),
						sub: '',
						y: ySec(v / per),
						cls: ''
					}))
				];
			}
			if (metric === 'precip')
				return pAx.ticks.map((v) => ({ label: `${v}`, sub: '', y: yP(v), cls: '' }));
			return view.axis.ticks.map((v) => ({ label: tickLabel(v), sub: '', y: y(v), cls: '' }));
		}
	);
	/** Inside the plot a number stands on its line; on the top line, just under it. */
	const TOP_IN = 24;
	/** The scale's zero on the floor of the plot, which says as much itself. */
	const isZero = (label: string, yy: number) => yy > H - 2 && /^0(%| ?ft)?$/.test(label);
	const grid = $derived(yticks.map((t) => `M0 ${t.y.toFixed(1)}H1000`).join(''));

	const linePath = (f: (st: Step) => number | null, yf: (v: number) => number) => {
		let p = '';
		let pen = false;
		steps.forEach((st, k) => {
			const v = f(st);
			if (v === null) {
				pen = false;
				return;
			}
			p += `${pen ? 'L' : 'M'}${(k * W + W / 2).toFixed(1)} ${yf(v).toFixed(1)}`;
			pen = true;
		});
		return p;
	};

	const paths = $derived.by(() => {
		const bars: Record<string, string> = { snow: '', heavy: '', mix: '', rain: '' };
		let line = '';
		let line2 = '';
		let band = '';
		const clouds: string[] = [];
		let faint = '';
		const zones: { y: number; h: number; cls: string }[] = [];
		// The second metric's mark, on the right-hand scale.
		let ovLine = '';
		/** Snow per step as bars (by kind) on a scale; mixed steps show their snow part. */
		const snowBars = (yf: (v: number) => number) => {
			const bw = W * 0.72;
			steps.forEach((st, k) => {
				const v = snowIn(st);
				const kind = st.kind === 'rain' || st.kind === 'none' ? null : st.kind;
				if (!kind || H - yf(v) < 0.3) return;
				const x = k * W + W * 0.14;
				bars[kind] +=
					`M${x.toFixed(2)} ${yf(v).toFixed(1)}h${bw.toFixed(2)}V${H}h-${bw.toFixed(2)}z`;
			});
		};
		/** The snow ratio: solid where snow is falling, faint where it is dry. */
		const slrLines = (yf: (v: number) => number) => {
			let solid = '';
			let dry = '';
			const at = (k: number) =>
				`${(k * W + W / 2).toFixed(1)} ${yf(steps[k].slr as number).toFixed(1)}`;
			for (let k = 1; k < steps.length; k++) {
				if (steps[k - 1].slr === null || steps[k].slr === null) continue;
				const seg = `M${at(k - 1)}L${at(k)}`;
				if (steps[k - 1].snow > 0.05 || steps[k].snow > 0.05) solid += seg;
				else dry += seg;
			}
			return [solid, dry];
		};
		if (ov) {
			if (ov.m === 'precip') snowBars(yOv);
			// One line, the ratio as it would fall (a gap where it is too warm): the snow bars
			// and the main metric say where it snows.
			else ovLine = linePath(ov.val, yOv);
		}
		// The ratio's zones, on whichever scale has the guides (fainter as a second metric's).
		if (guideMetric === 'slr')
			for (const z of ZONES)
				zones.push({
					y: yGuide(z.hi),
					h: yGuide(z.lo) - yGuide(z.hi),
					cls: guideSide === 'right' ? `${z.cls} ov` : z.cls
				});
		if (showRain) {
			// Rain: short solid marks on their own small scale, never on the snow axis.
			steps.forEach((st, k) => {
				if (!rainOnly(st)) return;
				const hh = rainH(st);
				const { x, rw } = rainBox(st, k);
				bars.rain += `M${x.toFixed(2)} ${(H - hh).toFixed(1)}h${rw.toFixed(2)}V${H}h-${rw.toFixed(2)}z`;
			});
		}
		if (metric === 'precip') {
			// Snow only: mixed steps show their snow part; their rain is a rain mark.
			snowBars(yP);
			// The running total, unless a second metric has the right-hand scale.
			if (!ov) line = linePath((st) => c.snow(st.cum), yCum);
		} else if (metric === 'slr') {
			// Solid where snow is falling, faint where it is dry (the ratio if it snowed).
			[line, faint] = slrLines(y);
		} else if (metric === 'cloud') {
			for (const l of LANES) {
				const mid = l.y0 + l.h / 2;
				const half = (st: Step) => ((st[l.key] ?? 0) / 100) * (l.h / 2 - 2);
				const pts = steps.map((st, k) => ({ x: k * W + W / 2, h: half(st) }));
				if (!pts.length) continue;
				const first = pts[0];
				const last = pts[pts.length - 1];
				const top = [{ x: 0, h: first.h }, ...pts, { x: 1000, h: last.h }];
				clouds.push(
					top
						.map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(1)} ${(mid - p.h).toFixed(1)}`)
						.join('') +
						[...top]
							.reverse()
							.map((p) => `L${p.x.toFixed(1)} ${(mid + p.h).toFixed(1)}`)
							.join('') +
						'Z'
				);
			}
		} else {
			line = linePath(view.val, y);
			// The dashed second line gives way to a second metric.
			if (!ov) {
				if (metric === 'wind') line2 = linePath((st) => c.speed(st.gust), y);
				if (metric === 'fl') line2 = linePath((st) => c.height(st.fl), y);
				if (metric === 'temp') line2 = linePath((st) => c.temp(st.wetbulb), y);
			}
		}
		// Model spread as a soft band behind the line.
		const spread =
			metric === 'temp'
				? (st: Step) => [c.temp(st.tempLo), c.temp(st.tempHi)]
				: metric === 'fl'
					? (st: Step) => [c.height(st.flLo), c.height(st.flHi)]
					: null;
		if (spread) {
			const ok = steps
				.map((st, k) => ({ x: k * W + W / 2, r: spread(st) }))
				.filter((p) => p.r[0] !== null && p.r[1] !== null);
			if (ok.length > 1)
				band =
					ok
						.map((p, k) => `${k ? 'L' : 'M'}${p.x.toFixed(1)} ${y(p.r[1] as number).toFixed(1)}`)
						.join('') +
					[...ok]
						.reverse()
						.map((p) => `L${p.x.toFixed(1)} ${y(p.r[0] as number).toFixed(1)}`)
						.join('') +
					'Z';
		}
		return { bars, line, line2, band, clouds, faint, zones, ovLine };
	});

	// Night shading helps on the 1 and 3 day views, where bars are hours. On 5 and 10 days
	// each bar is already a 6 or 12 hour block, and shading every other one just makes stripes.
	const showNight = $derived(SH < 6);
	const shade = $derived(
		steps
			.filter(() => showNight)
			.map((st, k) =>
				st.night ? `M${(k * W).toFixed(2)} 0h${W.toFixed(2)}v${H}h-${W.toFixed(2)}z` : ''
			)
			.join('')
	);
	const span = $derived(N * SH);
	const i0 = $derived(steps[0]?.i0 ?? 0);
	const pos = (i: number) => (i - i0) / span;
	// Day boundaries, as fractions of the width. The plot and the date axis draw them at the
	// same spots, so a day reads as one column top to bottom.
	const dayEdges = $derived.by(() => {
		const out: number[] = [];
		for (let i = i0 + 1; i < i0 + span; i++)
			if (hourly.t[i] && hourOf(hourly.t[i]) === 0) out.push(pos(i));
		return out;
	});
	const midnights = $derived(dayEdges.map((f) => `M${(f * 1000).toFixed(1)} 0V${H}`).join(''));
	// Reference lines (freezing; this location's elevations) and their labels. Each label
	// tries its full name, then a short name, then the elevation alone, and keeps the longest
	// that fits beside its line (just above or below it) in a spot the data line stays clear
	// of. Then labels are nudged apart so close elevations never overprint.
	let plotH = $state(280);
	let plotW = $state(600);
	/** The bands' dotted lines in pixels, evenly spaced across the plot (fainter past the
	 *  data's end). Drawn on a layer of their own, so the dots stay round and evenly spaced
	 *  at any width. */
	const DOT_GAP = 6;
	const bandDots = $derived.by(() => {
		if (!section || metric !== 'cloud') return [];
		const n = Math.max(1, Math.floor(plotW / DOT_GAP));
		const gap = plotW / n;
		const end = section.end * plotW;
		// The dots up to the data's end, then the faint ones: each run one dashed line (zero
		// dashes with round ends are dots), not a circle per dot (~600 of them).
		const k = Math.max(0, Math.min(n, Math.floor(end / gap - 0.5) + 1));
		const run = (a: number, b: number) => (a < b ? [(a + 0.5) * gap, (b - 0.5) * gap] : null);
		return section.lines.map((ln) => ({
			key: ln.key,
			y: (ln.y / H) * plotH,
			mine: ln.mine,
			gap,
			runs: [run(0, k), run(k, n)]
		}));
	});
	const LABEL_H = 15; // px
	let measureCtx: CanvasRenderingContext2D | null = null;
	// Canvas measures in a fallback face until the web fonts load: measure again then.
	let fontsIn = $state(false);
	$effect(() => {
		if (fontsIn || typeof document === 'undefined' || !document.fonts) return;
		let live = true;
		document.fonts.ready.then(() => live && (fontsIn = true));
		return () => (live = false);
	});
	/** Width (px) of a label: name in the UI font, elevation in bold numerals, plus padding. */
	const labelW = (name: string, elev: string) => {
		if (!measureCtx && typeof document !== 'undefined')
			measureCtx = document.createElement('canvas').getContext('2d');
		const m = measureCtx;
		const fallback = 12 + name.length * 5.6 + elev.length * 6.2;
		if (!m) return fallback;
		m.font = '500 10px Inter, system-ui, sans-serif';
		const a = name ? m.measureText(name).width : 0;
		m.font = '600 10px Manrope, Inter, system-ui, sans-serif';
		const b = elev ? m.measureText(elev).width : 0;
		return Math.ceil(a + b + (name && elev ? 4 : 0) + 12);
	};
	/** "Rainy Pass trailhead" → "Rainy Pass": as few leading words as keep names apart. */
	const shortNames = (names: string[]) =>
		names.map((n) => {
			const words = n.split(/\s+/);
			for (let k = 1; k < words.length; k++) {
				const short = words.slice(0, k).join(' ');
				const clash = names.some((o) => o !== n && o.split(/\s+/).slice(0, k).join(' ') === short);
				if (!clash && short.length >= 4) return short;
			}
			return n;
		});
	/** Room a label leaves at the plot's ends: for the scales' numbers when they're inside. */
	const EDGE_IN = 38;
	const edgeL = $derived(inside ? EDGE_IN : 4);
	const edgeR = $derived(inside && (ov || metric === 'precip') ? EDGE_IN : 4);
	const refs = $derived.by(() => {
		void fontsIn;
		// The cross-section names the location's bands at their own heights (its dotted
		// lines, part of the cloud's picture: they stay, and no other lines join them).
		const onSection = metric === 'cloud' && mountain;
		const named = onSection ? sBands.map((b) => ({ label: b.label, m: b.elev_m })) : elevs;
		const shorts = shortNames(named.map((e) => e.label));
		// Else the guides' owner's lines: the freezing line, or the elevations, on its scale.
		const gm = onSection ? 'cloud' : guideMetric;
		const scale = guideSide === 'right' && ov ? ov.axis : view.axis;
		const raw =
			gm === 'temp'
				? c.freezing > scale.min && c.freezing < scale.max
					? [
							{
								key: 'freezing',
								options: [[`${c.freezing}${c.tempUnit}`, '']],
								y: yGuide(c.freezing)
							}
						]
					: []
				: gm === 'fl' || onSection
					? named.map((e, i) => {
							// Longest first: "Roundhouse 6,050 ft", then without the unit (the axis
							// gives it), then a short name.
							const full = elevation(e.m, units);
							const bare = full.replace(/\s*(ft|m)$/, '');
							const names = [...new Set([e.label, shorts[i]])];
							const options = [
								...names.flatMap((n) => [
									[n, full],
									[n, bare]
								]),
								// Then the name alone (the axis gives the height), and last the number.
								...names.map((n) => [n, '']),
								['', full]
							];
							return {
								key: e.label,
								options,
								y: onSection ? ySec(e.m) : yGuide(c.height(e.m) ?? 0)
							};
						})
					: [];
		if (!raw.length) return [];
		const px = (yy: number) => (yy / H) * plotH;
		// The data line's height (px) at x, joining the step points (the cross-section has
		// none: its labels clear the ribbon instead).
		const ptsOf = (val: (st: Step) => number | null, yf: (v: number) => number) =>
			(onSection ? [] : steps)
				.map((st, k) => {
					const v = val(st);
					return v === null ? null : { x: ((k + 0.5) / N) * plotW, y: px(yf(v)) };
				})
				.filter((q): q is { x: number; y: number } => q !== null);
		// A second metric's line is kept clear of too (its bars, snow, sit low).
		const lines = [ptsOf(view.val, y), ...(ov && ov.m !== 'precip' ? [ptsOf(ov.val, yOv)] : [])];
		const lineAt = (pts: { x: number; y: number }[], x: number) => {
			if (!pts.length) return null;
			if (x <= pts[0].x) return pts[0].y;
			for (let k = 1; k < pts.length; k++)
				if (x <= pts[k].x) {
					const a = pts[k - 1];
					const b = pts[k];
					return a.y + ((b.y - a.y) * (x - a.x)) / (b.x - a.x);
				}
			return pts[pts.length - 1].y;
		};
		const pad = onSection ? ((RIBBON / 2) * plotH) / H : 0;
		// On the cross-section the ribbons run the full width: a label keeps off them all.
		const ribbons = onSection ? raw.map((r) => [px(r.y) - pad, px(r.y) + pad]) : [];
		/** How close the ribbons (but one's own, `skip`) come to a label box. */
		const ribbonGap = (top: number, skip = -1) => {
			let gap = Infinity;
			ribbons.forEach(([a, b], i) => {
				if (i !== skip)
					gap = Math.min(gap, b < top ? top - b : a > top + LABEL_H ? a - top - LABEL_H : 0);
			});
			return gap;
		};
		// How close the data line (or a ribbon) comes to a label box.
		const gapTo = (x: number, w: number, top: number) => {
			let gap = ribbonGap(top);
			for (const pts of lines)
				for (let xx = x - 4; xx <= x + w + 4; xx += 4) {
					const ly = lineAt(pts, xx);
					if (ly === null) continue;
					gap = Math.min(gap, ly < top ? top - ly : ly > top + LABEL_H ? ly - top - LABEL_H : 0);
				}
			return gap;
		};
		const clampTop = (t: number) => Math.min(Math.max(t, 1), plotH - LABEL_H - 1);
		// The best spot for a label of width w: above first, right-hand end first on ties.
		const spot = (line: number, w: number) => {
			let best = { x: plotW - w - edgeR, top: clampTop(line - LABEL_H - 2 - pad), gap: -1 };
			for (const top of [clampTop(line - LABEL_H - 2 - pad), clampTop(line + 3 + pad)])
				for (let x = plotW - w - edgeR; x >= edgeL; x -= 6) {
					const gap = gapTo(x, w, top);
					if (gap > best.gap + 2) best = { x, top, gap };
				}
			return best;
		};
		const CLEAR = 2; // px between a label and the data line
		const placed = raw.map((r, i) => {
			const line = px(r.y);
			if (onSection) {
				// Above its line if a label fits there clear of every ribbon; else an end tag
				// on its own line (covering the ribbon's last steps), never below, where it
				// would read as the next band's.
				const above = clampTop(line - LABEL_H - 2 - pad);
				const onLine = clampTop(line - LABEL_H / 2);
				const tries: [number, number][] = [
					[above, -1],
					[onLine, i]
				];
				for (const [top, skip] of tries)
					for (const [name, elev] of r.options) {
						const w = Math.min(labelW(name, elev), plotW - edgeL - edgeR);
						if (ribbonGap(top, skip) >= CLEAR)
							return {
								key: r.key,
								line: r.y,
								name,
								elev,
								w,
								x: plotW - w - edgeR,
								top,
								gap: 0,
								tag: skip >= 0
							};
					}
			}
			let pick: {
				name: string;
				elev: string;
				w: number;
				x: number;
				top: number;
				gap: number;
			} | null = null;
			for (const [name, elev] of r.options) {
				const w = Math.min(labelW(name, elev), plotW - edgeL - edgeR);
				const at = spot(line, w);
				const option = { name, elev, w, ...at };
				if (at.gap >= CLEAR) {
					pick = option;
					break;
				}
				// Nothing fits cleanly: keep the shortest, which covers the least.
				pick = option;
			}
			return { key: r.key, line: r.y, ...pick!, tag: false };
		});
		// Nudge apart labels that would overprint, top to bottom.
		placed.sort((a, b) => a.top - b.top);
		for (let k = 1; k < placed.length; k++) {
			const p = placed[k];
			for (let j = 0; j < k; j++) {
				const q = placed[j];
				const sideBySide = p.x >= q.x + q.w + 4 || q.x >= p.x + p.w + 4;
				if (!sideBySide && p.top < q.top + LABEL_H + 2) p.top = q.top + LABEL_H + 2;
			}
		}
		const over = Math.max(0, ...placed.map((p) => p.top + LABEL_H + 1 - plotH));
		return placed.map((p) => ({
			key: p.key,
			name: p.name,
			elev: p.elev,
			line: !onSection,
			top: toPct(p.line),
			labelTop: `${(p.top - over).toFixed(1)}px`,
			labelLeft: `${p.x.toFixed(1)}px`,
			tag: p.tag
		}));
	});
	// Days 6 and on are less certain, and days 11 and on (milestone 4B) only a rough
	// trend: a light veil from 5 days out and a deeper one from 10 days out, each with a
	// short tick (the snapshot's `less_certain_from`: 120 and 240 hours from its first
	// hour). No words on the plot: the readout says it when the period read is in a zone,
	// and the key row names the shade.
	const conf = $derived.by(() => {
		const p = pos(H0 + 120);
		return p > 0 && p < 1 ? { left: `${(p * 100).toFixed(2)}%` } : null;
	});
	const conf2 = $derived.by(() => {
		const p = pos(H0 + 240);
		return p > 0 && p < 1 ? { left: `${(p * 100).toFixed(2)}%` } : null;
	});
	/** "Less certain" or "Rough trend" for a forecast step that far out, else null. */
	const zoneOf = (st: Step): string | null =>
		st.i0 < H0
			? null
			: st.i0 - H0 >= 240
				? 'Rough trend'
				: st.i0 - H0 >= 120
					? 'Less certain'
					: null;
	// The past: a light veil up to now, with its tick and word, as the zones above.
	const pastZone = $derived.by(() => {
		if (!past) return null;
		const p = Math.min(1, pos(H0));
		if (!(p > 0)) return null;
		return { width: `${(p * 100).toFixed(2)}%`, roomy: p * plotW > 50 };
	});

	// The day row under the plot: each day's name at its left edge, held at the plot's
	// edge while the day runs on past it (as the strip slides), and dropped rather than
	// overlap its neighbour. Every name in the row takes the same form, the longest that
	// fits a whole day: "Thu 3", "Th 3", "T 3" or "3". On one day, hours fill in between.
	const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
	const textW = (str: string, font: string, perChar: number) => {
		if (!str) return 0;
		if (!measureCtx && typeof document !== 'undefined')
			measureCtx = document.createElement('canvas').getContext('2d');
		if (!measureCtx) return str.length * perChar;
		measureCtx.font = font;
		return measureCtx.measureText(str).width;
	};
	// Placed once per range and width; which day is current is marked apart (below), so a
	// hover doesn't measure every label again.
	const xplaced = $derived.by(() => {
		const out: { key: string; x: number; a: string; b: string; day: boolean }[] = [];
		const t = hourly.t;
		if (!(plotW > 0) || !t.length) return out;
		void fontsIn;
		const size = 12; // as .xaxis span
		const wB = (str: string) =>
			textW(str, `600 ${size}px Inter, system-ui, sans-serif`, size * 0.62);
		const wR = (str: string) =>
			textW(str, `400 ${size}px Inter, system-ui, sans-serif`, size * 0.56);
		const px = (i: number) => pos(i) * plotW;
		// The days in view, each from its first hour to the next day's.
		const spans: { d: string; a: number; b: number }[] = [];
		for (let i = i0; i < i0 + span && i < t.length; i++) {
			const d = dateOf(t[i]);
			const at = spans[spans.length - 1];
			if (at && at.d === d) at.b = i + 1;
			else spans.push({ d, a: i, b: i + 1 });
		}
		const dayPx = (24 / span) * plotW;
		// How many letters of the weekday: 3, 2, 1 or none; the widest day and date decide.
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
		const todayDate = dateOf(band.hourly.t[0] ?? '');
		for (const sp of spans) {
			const [a, b] = sp.d === todayDate && !past && letters === 3 ? ['Today', ''] : form(sp.d);
			const w = wB(a) + wR(b);
			const x0 = px(sp.a);
			const x1 = px(sp.b);
			const x = Math.min(Math.max(x0 + 5, 0), x1 - w - 5);
			if (!fits(x, w)) continue;
			placed.push({ x, w });
			out.push({ key: sp.d, x, a, b, day: true });
		}
		// One day: the hours between, every 3 hours where they fit, else every 6.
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
		const curDate = s ? dateOf(s.t) : '';
		return xplaced.map((l) => ({ ...l, cur: l.day && l.key === curDate }));
	});

	const when = (st: Step) => {
		const d = `${weekday(dateOf(st.t))} ${monthDay(dateOf(st.t))}`;
		if (st.hours === 1) return `${d} · ${hourLabel(st.t)}`;
		if (st.hours === 12) return `${d} · ${st.night ? 'night, 6 PM–6 AM' : 'day, 6 AM–6 PM'}`;
		const end = hourly.t[st.i0 + st.hours];
		return `${d} · ${hourLabel(st.t)}–${end ? hourLabel(end) : ''}`;
	};
	const zone = (m: number | null) => {
		if (m === null || !elevs.length) return '';
		const lo = elevs[0].m;
		const hi = elevs[elevs.length - 1].m;
		// One elevation marked (a spot's page): above or below it.
		if (elevs.length === 1) return m < lo ? 'below this spot' : 'above this spot';
		return m < lo ? 'below base' : m > hi ? 'above summit' : 'between base and summit';
	};
	const snowTxt = (st: Step) =>
		`${snowIn(st).toFixed(SH <= 3 ? c.snowDigits + 1 : c.snowDigits)} ${c.snowUnit}`;
	const rainTxt = (st: Step) => `${rainIn(st).toFixed(c.waterDigits)} ${c.waterUnit} rain`;

	const pc = (v: number | null) => (v === null ? '–' : `${Math.round(v)}%`);
	// A past step's readout says where its values came from, first (phones show only that).
	const cards = $derived.by(() => {
		if (!s) return [];
		const st = s;
		return readout().map((k) => {
			const src = sourceOf(st, k.id);
			return src ? { ...k, sub: `${src} · ${k.sub}` } : k;
		});
	});
	const readout = () => {
		if (!s) return [];
		const cum = `${(c.snow(s.cum) ?? 0).toFixed(c.snowDigits)} ${c.snowUnit} snow so far`;
		const t = c.temp(s.temp);
		return [
			{
				id: 'precip' as Metric,
				label: 'Snow and rain',
				short: 'Snow/rain',
				tiny: snowIn(s) > 0.04 ? (s.kind === 'mix' ? 'Mixed' : 'Snow') : rainy(s) ? 'Rain' : 'Snow',
				chip:
					snowIn(s) > 0.04
						? snowIn(s).toFixed(SH <= 3 ? c.snowDigits + 1 : c.snowDigits)
						: rainy(s)
							? rainIn(s).toFixed(c.waterDigits)
							: '0',
				color: 'var(--snow)',
				value: snowIn(s) > 0.04 ? snowTxt(s) : rainy(s) ? rainTxt(s) : `0 ${c.snowUnit}`,
				sub: [
					s.kind === 'mix' && rainy(s) ? `+${rainTxt(s)}` : null,
					s.frz === 'freezing_rain' ? 'freezing rain' : s.frz === 'sleet' ? 'sleet' : null,
					s.pop === null || s.i0 < H0 ? null : `${Math.round(s.pop)}% chance`,
					cum
				]
					.filter(Boolean)
					.join(' · ')
			},
			{
				id: 'temp' as Metric,
				label: 'Temperature',
				short: 'Temperature',
				tiny: 'Temp',
				chip: t === null ? '–' : `${Math.round(t)}°`,
				color: 'var(--temp)',
				value: t === null ? '–' : `${Math.round(t)}${c.tempUnit}`,
				sub:
					s.tempKind === 'high'
						? 'daytime high'
						: s.tempKind === 'low'
							? 'overnight low'
							: t !== null && t <= c.freezing
								? 'below freezing'
								: 'above freezing'
			},
			{
				id: 'wind' as Metric,
				label: 'Wind',
				short: 'Wind',
				tiny: 'Wind',
				chip: `${Math.round(c.speed(s.wind) ?? 0)}`,
				from: s.dir,
				color: 'var(--wind)',
				value: `${compass(s.dir)} ${speed(s.wind, units)}`,
				sub: `gusts ${speed(s.gust, units)}`
			},
			cloudCard(s),
			{
				id: 'fl' as Metric,
				label: 'Snow level',
				short: 'Snow level',
				tiny: 'Level',
				chip: elevation(s.snowLevel ?? s.fl, units).replace(/\s*(ft|m)$/, ''),
				color: 'var(--level)',
				value: elevation(s.snowLevel ?? s.fl, units),
				sub: [
					zone(s.snowLevel ?? s.fl),
					s.fl === null ? null : `freezing ${elevation(s.fl, units)}`
				]
					.filter(Boolean)
					.join(' · ')
			},
			{
				id: 'slr' as Metric,
				label: 'Snow ratio',
				short: 'Snow ratio',
				tiny: 'Ratio',
				chip: s.kind === 'rain' || s.slr === null ? '–' : `${Math.round(s.slr)}:1`,
				color: 'var(--ratio)',
				value: s.kind === 'rain' ? 'Rain' : s.slr === null ? 'Too warm' : `${Math.round(s.slr)}:1`,
				sub:
					s.kind === 'rain'
						? 'too warm for snow'
						: s.slr === null
							? 'no snow at this temperature'
							: `${slrWord(s.slr)}${s.snow > 0.05 ? '' : ' (if it snows)'}`
			}
		];
	};

	/** The cloud card: the sky's cover, and by height. */
	function cloudCard(st: Step) {
		const cover = st.cloud === null ? '–' : `${Math.round(st.cloud)}%`;
		return {
			id: 'cloud' as Metric,
			label: 'Cloud',
			short: 'Cloud',
			tiny: 'Cloud',
			color: 'rgb(var(--cloud))',
			chip: cover,
			value: cover,
			sub: `low ${pc(st.cloudLow)} · mid ${pc(st.cloudMid)} · high ${pc(st.cloudHigh)}`
		};
	}

	const hoverY = $derived.by(() => {
		if (!s) return '0%';
		// The snow total's line gives way to a second metric: no dot of its own then.
		if (metric === 'precip') return ov ? null : toPct(yCum(c.snow(s.cum) ?? 0));
		const v = view.val(s);
		return v === null ? '-20%' : toPct(y(v));
	});
	/** The dot on the second metric's line (its bars, snow, need none). */
	const ovHoverY = $derived.by(() => {
		if (!s || !ov || ov.m === 'precip') return null;
		const v = ov.val(s);
		return v === null ? null : toPct(yOv(v));
	});

	function stepAt(x: number): number {
		const r = plotEl?.getBoundingClientRect();
		if (!r) return hv;
		return Math.max(0, Math.min(N - 1, Math.floor(((x - r.left) / r.width) * N)));
	}
	const setHover = (k: number) => {
		const st = steps[k];
		if (st && st.t !== hoverT) {
			hoverT = st.t;
			onhoverdate?.(dateOf(st.t));
		}
	};

	/** A new range always starts again at today; scrub forward from there. */
	// With the timeline showing, a new range keeps the window where it is; without it,
	// there is no way to move the window, so it always starts today.
	function pickRange(r: Range) {
		back = null;
		held = null;
		range = r;
		if (!showTimeline && !fullscreen) startMs = null;
		hoverT = null;
	}
	$effect(() => {
		if (!showTimeline && !fullscreen) untrack(() => (startMs = null));
	});

	// --- The strip under the chart (LensStrip.svelte): every forecast day in miniature,
	// with a window over the days shown. Positions are "strip hours", hours from today's
	// midnight, so the part of today already gone is drawn too (hatched).
	// The past view's strip runs over its own series, from the first past day's midnight,
	// and hatches what's still to come instead.
	const today = $derived(dateOf(band.hourly.t[0] ?? ''));
	/** Hours from the strip's first midnight to the chart's first hour. */
	const lead = $derived(hourly.t.length ? hourOf(hourly.t[0]) : 0);
	const stripEnd = $derived(hourly.t.length + lead);
	/** The strip's hatched span: today before now, or (the past view) after now. */
	const hatch = $derived<[number, number]>(past ? [H0 + lead, stripEnd] : [0, lead]);
	function daySnow(date: string) {
		if (past)
			return hourly.t.reduce(
				(a, t, i) => a + (dateOf(t) === date ? (hourly.snow_cm[i] ?? 0) : 0),
				0
			);
		return band.periods.filter((p) => p.date === date).reduce((a, p) => a + (p.snow_cm ?? 0), 0);
	}
	const stripDays = $derived.by<StripDay[]>(() => {
		const t = hourly.t;
		const out: StripDay[] = [];
		t.forEach((x, i) => {
			if (i > 0 && dateOf(x) === dateOf(t[i - 1])) return;
			const d = dateOf(x);
			const prev = out[out.length - 1];
			const a = i === 0 ? 0 : i + lead;
			if (prev) prev.b = a;
			const cm = daySnow(d);
			out.push({
				a,
				b: stripEnd,
				letter: weekday(d).slice(0, 1),
				num: String(Number(d.slice(8))),
				amount: cm >= 0.25 ? (c.snow(cm) ?? 0).toFixed(c.snowDigits) : '',
				today: d === today && !past
			});
		});
		return out;
	});
	/** 6-hour bins of the forecast's snow (rain alone as a stub), from today's midnight. */
	const stripBins = $derived.by<StripBin[]>(() => {
		const h = hourly;
		const raw: { a: number; b: number; sn: number; rn: number }[] = [];
		for (let a = 0; a < stripEnd; a += 6) {
			let sn = 0;
			let rn = 0;
			for (let i = Math.max(0, a - lead); i < Math.min(h.t.length, a + 6 - lead); i++) {
				sn += h.snow_cm[i] ?? 0;
				rn += (h.rain_mm[i] ?? 0) / 10;
			}
			raw.push({ a, b: Math.min(a + 6, stripEnd), sn, rn });
		}
		const top = Math.max(2.54, ...raw.map((r) => r.sn));
		return raw.map(({ a, b, sn, rn }) => ({
			a,
			b,
			h: sn >= 0.05 ? sn / top : rn >= 0.05 ? 0.12 : 0,
			kind: sn < 0.05 ? 'rain' : rn * 10 > sn * 0.25 ? 'mix' : 'snow'
		}));
	});
	/** Whole days for a window this many hours long, up to the longest the data fills. */
	const daysFor = (hrs: number) => Math.max(1, Math.min(maxR, Math.round(hrs / 24)));
	/** Every step at each step size, for where a window of each size may start and end. */
	const stepsBySize = $derived(
		new Map([1, 3, 5, 10].map((r) => [stepHours(r), buildSteps(hourly, r, true)]))
	);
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
	/** The strip moved the window: the chart follows, and the period read keeps its place. */
	function fromStrip(a: number, hrs: number) {
		const f = steps.length ? (hv + 0.5) / steps.length : 0.25;
		const [lo, hi] = stripBounds(hrs);
		range = hrs >= hi - lo - 12 ? maxR : daysFor(hrs);
		const i = Math.round(a - lead);
		const t = hourly.t;
		// The forecast's window at its start, the past view's at its end: back to "now".
		startMs =
			!past && i <= 0
				? null
				: past && a + hrs >= hi
					? null
					: Date.parse(t[Math.max(0, Math.min(i, t.length - 1))]);
		const n = steps.length;
		if (n) hoverT = steps[Math.min(n - 1, Math.max(0, Math.floor(f * n)))].t;
	}
	// ---- Touch: pinch, tap a day, hold and drag ------------------------------------------
	/** The window as the pinch began, and as pinched so far (strip hours). */
	let pinchFrom: { a: number; s: number } | null = null;
	let pinched: { a: number; s: number } | null = null;
	const canZoom = $derived(!embedded && !lane && !tlonly);
	function pinchStart() {
		back = null;
		pinched = null;
		pinchFrom = { a: stripView.a, s: stripView.b - stripView.a };
	}
	function pinchMove(scale: number, f0: number, f1: number) {
		if (!pinchFrom) return;
		const w = pinchWindow(pinchFrom, scale, f0, f1, maxR * 24);
		pinched = { a: clampWindow(w.a, w.s, stripBounds(w.s)), s: w.s };
		fromStrip(pinched.a, pinched.s);
	}
	/** Fingers up: whole days, from a midnight, as the strip settles. */
	function pinchEnd() {
		if (pinched) {
			const hrs = daysFor(pinched.s) * 24;
			const lim = stripBounds(hrs);
			const mids = stripDays.map((d) => d.a);
			fromStrip(nearest(clampWindow(pinched.a, hrs, lim), windowStarts(lim, mids, hrs)), hrs);
		}
		pinchFrom = pinched = null;
	}

	/** The days shown before one was tapped, for the tap back. */
	let back = $state<{ range: Range; startMs: number | null; hoverT: string | null } | null>(null);
	/** Each day's column under the plot. */
	const dayCols = $derived.by(() => {
		const out: { d: string; i: number; a: number; b: number }[] = [];
		for (let i = i0; i < i0 + span && i < hourly.t.length; i++) {
			const d = dateOf(hourly.t[i]);
			const at = out[out.length - 1];
			if (at?.d === d) at.b = pos(i + 1);
			else out.push({ d, i, a: pos(i), b: pos(i + 1) });
		}
		return out;
	});
	/** One day is showing, and it's this one. */
	const dayShown = $derived(R === 1 && steps.length ? dateOf(steps[0].t) : null);
	function tapDay(d: string) {
		held = null;
		if (d === dayShown) {
			// Again: the days there were (five from this one, if it was picked another way).
			if (back) ({ range, startMs, hoverT } = back);
			else range = Math.min(5, maxR);
			back = null;
			return;
		}
		back ??= { range: R, startMs, hoverT };
		const from = hourly.t.findIndex((t) => dateOf(t) === d);
		const end = hourly.t.findLastIndex((t) => dateOf(t) === d);
		const read = hoverT && dateOf(hoverT) === d ? hoverT : hourly.t[Math.min(from + 12, end)];
		range = 1;
		// Today starts now, as the chart does.
		startMs = !past && from === 0 ? null : Date.parse(hourly.t[from]);
		hoverT = read;
	}

	/** The stretch held and dragged out: its first and last steps' first hours. It keeps its
	 *  hours across metrics and elevations, and goes with the days it was drawn on. */
	let held = $state<{ a: number; b: number } | null>(null);
	const sum = $derived.by(() => {
		if (!held) return null;
		const a = steps.findIndex((st) => st.i0 === held?.a);
		const b = steps.findIndex((st) => st.i0 === held?.b);
		return a < 0 || b < 0 ? null : stretch(steps, a, b);
	});
	function hold(from: number, to: number) {
		const a = steps[from];
		const b = steps[to];
		if (!a || !b) return;
		held = { a: a.i0, b: b.i0 };
		setHover(to);
	}
	/** Its readout: the times, the snow in it (and any rain). */
	const sumRead = $derived.by(() => {
		if (!sum) return null;
		const first = steps[sum.a];
		const last = steps[sum.b];
		const endT = hourly.t[last.i0 + last.hours];
		const at = (t: string) => `${weekday(dateOf(t))} ${hourLabel(t)}`;
		const rain = (c.water(sum.rain * 10) ?? 0).toFixed(c.waterDigits);
		return {
			when: `${at(first.t)} – ${endT ? at(endT) : weekday(dateOf(last.t))}`,
			value: `${(c.snow(sum.snow) ?? 0).toFixed(c.snowDigits)} ${c.snowUnit}`,
			note: `snow in ${sum.hours} h${Number(rain) > 0 ? ` · ${rain} ${c.waterUnit} rain` : ''}`
		};
	});

	/** Under the strip: the days shown, their snow and the size of each bar. */
	const caption = $derived.by(() => {
		const first = steps[0];
		const last = steps[steps.length - 1];
		if (!first || !last) return null;
		const endT = hourly.t[last.i0 + last.hours];
		const d0 = dateOf(first.t);
		const d1 = SH === 12 ? dateOf(last.t) : dateOf(hourly.t[last.i0 + last.hours - 1] ?? last.t);
		const name = (d: string) => `${weekday(d)} ${monthDay(d)}`;
		const whole = SH === 12 || (hourOf(first.t) === 0 && (!endT || hourOf(endT) === 0));
		const label = whole
			? d0 === d1
				? name(d0)
				: `${name(d0)} – ${name(d1)}`
			: `${name(d0)}, ${hourLabel(first.t)} – ${endT ? `${weekday(dateOf(endT))} ${hourLabel(endT)}` : name(d1)}`;
		const total = (c.snow(steps.reduce((sum, st) => sum + st.snow, 0)) ?? 0).toFixed(c.snowDigits);
		return { label, rest: `${total} ${c.snowUnit} · ${SH === 1 ? 'hourly' : `${SH}-hour`} bars` };
	});
	const stripText = $derived(
		steps[0]
			? `From ${weekday(dateOf(steps[0].t))} ${monthDay(dateOf(steps[0].t))}, ${R} ${R === 1 ? 'day' : 'days'}`
			: ''
	);
	let plotEl = $state<HTMLElement | null>(null);
	// Full screen, the timeline is always there (it's how you move through the days); in
	// the "All" view, once, under the lanes.
	const showTimeline = $derived(
		!embedded && (fullscreen ? !lane || tlonly : prefs.showTimeline === 'on')
	);

	// ---- Full window (phones and tablets) ------------------------------------------------
	// The same chart over the whole window, where a finger can scrub without scrolling the
	// page. A CSS overlay, not the Fullscreen API (which iPhones don't offer for elements);
	// it asks for landscape where the browser allows it.
	let expanded = $state(false);
	const canExpand = $derived(!viewport.desktop && !embedded && !fullscreen);
	/** Full screen: the one chart, or every lane stacked ("All"). */
	let fsView = $state<'chart' | 'all'>('chart');
	const ALL_LANES: Metric[] = ['precip', 'temp', 'wind', 'cloud', 'fl', 'slr'];
	/** A phone on its side: the lanes three across, two down. */
	let sideways = $state(false);
	$effect(() => {
		if (!expanded || typeof matchMedia === 'undefined') return;
		const mq = matchMedia('(orientation: landscape)');
		sideways = mq.matches;
		const on = (e: MediaQueryListEvent) => (sideways = e.matches);
		mq.addEventListener('change', on);
		return () => mq.removeEventListener('change', on);
	});
	/** The browser's own full screen was entered (Android); iPhones get the overlay only. */
	let nativeFull = false;
	function openFull() {
		expanded = true;
		// Inside the tap, as browsers require; where it isn't offered, the overlay alone.
		const root = document.documentElement;
		if (root.requestFullscreen && !document.fullscreenElement)
			root.requestFullscreen({ navigationUI: 'hide' }).then(
				() => (nativeFull = true),
				() => {}
			);
	}
	function closeFull() {
		expanded = false;
		if (nativeFull && document.fullscreenElement) void document.exitFullscreen().catch(() => {});
		nativeFull = false;
	}
	// Leaving the browser's full screen (its own gesture or key) closes the view too.
	$effect(() => {
		if (!expanded) return;
		const off = () => {
			if (nativeFull && !document.fullscreenElement) {
				nativeFull = false;
				expanded = false;
			}
		};
		document.addEventListener('fullscreenchange', off);
		return () => document.removeEventListener('fullscreenchange', off);
	});

	// The day the table's pointer is on, shaded across the plot.
	const shadeRect = $derived.by(() => {
		if (!shadeDate) return null;
		const ks = steps.map((st, k) => (dateOf(st.t) === shadeDate ? k : -1)).filter((k) => k >= 0);
		if (!ks.length) return null;
		return {
			left: `${((ks[0] / N) * 100).toFixed(2)}%`,
			width: `${(((ks[ks.length - 1] - ks[0] + 1) / N) * 100).toFixed(2)}%`
		};
	});
	/** The zone of the period read ("Less certain"), said in the readout, not on the plot. */
	const certainty = $derived(s ? zoneOf(s) : null);
	// The key row above the plot names what's drawn and its units, so the axes carry only
	// numbers (the left ones tinted like the bars, the right ones like the total line).
	const keyItems = $derived.by(() => {
		const items: { sw: string; label: string }[] =
			metric === 'precip'
				? [
						{ sw: 'k-bar', label: `Snow (${c.snowUnit})` },
						{ sw: 'k-line', label: `Total (${c.snowUnit})` }
					]
				: metric === 'temp'
					? [
							{ sw: 'k-line k-temp', label: `Temp (${c.tempUnit})` },
							{ sw: 'k-dash', label: 'Freezing' }
						]
					: metric === 'wind'
						? [
								{ sw: 'k-line k-wind', label: `Wind (${c.speedUnit})` },
								{ sw: 'k-dash k-wind', label: 'Gusts' }
							]
						: metric === 'cloud'
							? [
									mountain
										? { sw: 'k-dense', label: 'Thin to thick' }
										: { sw: 'k-cloud', label: 'Cover' }
								]
							: metric === 'fl'
								? [
										{ sw: 'k-line k-fl', label: `Snow level (${c.heightUnit})` },
										{ sw: 'k-dash k-fl', label: 'Freezing' }
									]
								: [{ sw: 'k-line k-slr', label: 'Snow ratio' }];
		// With a second metric, the chart's own keeps only its main mark (its dashed line and
		// the snow total give way).
		if (ov) items.splice(1);
		// The cloud keeps one shade across the days: no veil to name.
		if (!pastDays && metric !== 'cloud') items.push({ sw: 'k-veil', label: 'Less certain' });
		return items;
	});
	/** The second metric's key: its mark, name and unit, and a button to take it off. */
	const ovKey = $derived(
		ov
			? {
					sw: ov.m === 'precip' ? 'k-bar' : 'k-line',
					label: {
						precip: `Snow (${c.snowUnit})`,
						temp: `Temp (${c.tempUnit})`,
						wind: `Wind (${c.speedUnit})`,
						cloud: 'Cloud (%)',
						fl: `Snow level (${c.heightUnit})`,
						slr: 'Snow ratio'
					}[ov.m]
				}
			: null
	);
	// The big reading above the plot.
	const reading = $derived(cards.find((k) => k.id === metric));
	const totalTxt = $derived(
		`${(c.snow(prefs.snowTotal === 'window' || intoPast ? (steps.at(-1)?.cum ?? 0) : (allSteps.at(-1)?.cum ?? 0) - preNow) ?? 0).toFixed(c.snowDigits)} ${c.snowUnit}`
	);
	const cumTxt = $derived(s ? (c.snow(s.cum) ?? 0).toFixed(c.snowDigits) : '0');

	function onkey(e: KeyboardEvent) {
		if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
			const to = Math.max(0, Math.min(N - 1, hv + (e.key === 'ArrowRight' ? 1 : -1)));
			// With Shift, out from where it stands, as holding and dragging does.
			if (e.shiftKey && !lane) {
				const from = sum && s ? (steps[sum.a].i0 === s.i0 ? sum.b : sum.a) : hv;
				hold(from, to);
			} else {
				held = null;
				setHover(to);
			}
		} else if (e.key === 'Escape' && held) held = null;
		else if (e.key === 'Enter' && s && s.i0 >= H0) onpick?.(s.t);
		else return;
		e.preventDefault();
	}
</script>

{#snippet readoutRow()}
	<div class="readout">
		<span class="faint">{resolution[SH]}</span>
		{#if s}<strong
				>{sumRead
					? `${sumRead.when} · ${sumRead.value} ${sumRead.note}`
					: when(s)}{#if certainty}<span class="zchip">{certainty}</span>{/if}</strong
			>{/if}
	</div>
{/snippet}

<div
	class="fc"
	class:phone
	class:inside
	class:embedded
	class:fullscreen
	class:lane
	class:last
	class:tlonly
	class:pastdays={pastDays}
>
	{#if phone && s && reading}
		<div class="mread">
			<div class="mwhen">
				{sumRead?.when ?? when(s)}{#if certainty}<span class="zchip">{certainty}</span>{/if}
			</div>
			<div class="mmain">
				<span class="mbig num">{sumRead?.value ?? reading.value}</span>
				<span class="mnote">{sumRead?.note ?? reading.sub.split(' · ')[0]}</span>
			</div>
			{#if !embedded}
				<div class="mcum">
					<span>Snow by then</span>
					<strong class="num">{cumTxt}<small>of {totalTxt}</small></strong>
				</div>
			{/if}
		</div>
	{/if}
	{#if lane && s && reading}
		<div class="lanehead">
			<span class="lname"><i style:background={reading.color}></i>{reading.label}</span>
			{#if first}<span class="ltime">{when(s)}</span>{/if}
			<strong class="lval num">{reading.value}</strong>
		</div>
	{/if}
	<div class="top">
		<div class="titlerow">
			<h2>{pastDays ? 'Past days' : 'Forecast'}</h2>
			{#if !embedded && !fullscreen}{@render readoutRow()}{/if}
			{#if canExpand}
				<button
					class="expand"
					onclick={openFull}
					aria-label="Full screen chart"
					title="Full screen"
				>
					<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"
						><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" /></svg
					>
				</button>
			{/if}
			{#if place && !fullscreen}
				<ShareButton
					label="Share this chart"
					filename={slug(
						`${place.name} ${cardTitle({ metric, overlay })} ${spanWords({ range: R, fromNow: !pastDays && off === nowStep }, steps)}`
					)}
					render={(shape) =>
						paint(shape, (ctx, p) =>
							drawForecastCard(
								ctx,
								shape,
								{
									...place,
									band,
									bands,
									units,
									metric,
									overlay,
									range: R,
									steps,
									fromNow: !pastDays && off === nowStep,
									now: H0
								},
								p
							)
						)}
				/>
			{/if}
		</div>
		<div class="controls">
			<div class="seg" role="group" use:glide aria-label="Time range">
				{#each ranges as r (r)}
					<!-- Five ranges (to 15 days, milestone 4B) fit a phone only as "15d". -->
					<button
						aria-pressed={R === r}
						aria-label="{r} {r === 1 ? 'day' : 'days'}"
						onclick={() => pickRange(r)}
						>{phone ? `${r}d` : `${r} ${r === 1 ? 'day' : 'days'}`}</button
					>
				{/each}
			</div>
			<button
				class="tltoggle"
				hidden={fullscreen}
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
	{#if embedded || fullscreen}{@render readoutRow()}{/if}

	<div class="cards" role="group" aria-label="Chart metric">
		{#each cards as k (k.id)}
			<button
				class="mcard"
				class:on={metric === k.id}
				class:ov={overlay === k.id}
				class:lifted={drag?.id === k.id}
				style:--mc={k.color}
				aria-pressed={metric === k.id}
				aria-keyshortcuts={canOverlay ? 'Shift+Enter' : undefined}
				onclick={() => {
					// The second metric's card swaps the two: it leads, the other goes right.
					if (overlay === k.id) prefs.setChartOverlay(metric);
					metric = k.id;
				}}
				onkeydown={(e) => {
					if (e.key !== 'Enter' || !e.shiftKey || !canOverlay) return;
					e.preventDefault();
					addOverlay(k.id);
				}}
				use:metricDrag={{
					id: k.id,
					enabled: canOverlay,
					target: () => plotEl,
					onmove: (x, yy, over) => (drag = { id: k.id, x, y: yy, over }),
					ondrop: () => addOverlay(k.id),
					onend: () => (drag = null)
				}}
			>
				<span class="mlabel"
					><i style:background={k.color}></i><span class="mtxt long">{k.label}</span><span
						class="mtxt short">{phone ? k.tiny : k.short}</span
					></span
				>
				<span class="mval num"
					>{#if phone && 'from' in k}<svg
							class="marr"
							viewBox="0 0 12 12"
							width="10"
							height="10"
							aria-hidden="true"
							style:transform="rotate({(k.from ?? 0) + 180}deg)"
							style:visibility={k.from === null ? 'hidden' : null}
							><path d="M6 11V1.5M2.5 5L6 1.5 9.5 5" /></svg
						><span class="sr-only">{compass(k.from)} </span>{/if}{phone ? k.chip : k.value}</span
				>
				<span class="msub">{k.sub}</span>
				{#if fullscreen}<span class="mone">{k.sub.split(' · ')[0]}</span>{/if}
			</button>
		{/each}
	</div>

	<div class="key">
		{#if metric === 'cloud' && sky && !past}
			<span class="seg viewseg" role="group" aria-label="Cloud view" use:glide>
				<button
					aria-pressed={prefs.cloudView === 'mountain'}
					onclick={() => prefs.setCloudView('mountain')}>Detailed</button
				>
				<button
					aria-pressed={prefs.cloudView === 'layers'}
					onclick={() => prefs.setCloudView('layers')}>Layers</button
				>
			</span>
		{/if}
		{#each keyItems.slice(0, ov ? 1 : keyItems.length) as k (k.label)}<span aria-hidden="true"
				><i class="ksw {k.sw}"></i>{k.label}</span
			>{/each}
		{#if ov && ovKey}<span class="kov"
				><i class="ksw {ovKey.sw}" style:background={ov.color}></i>{ovKey.label}<button
					class="kx"
					aria-label="Take {ovKey.label} off the chart"
					title="Remove"
					onclick={() => prefs.setChartOverlay('none')}
					><svg viewBox="0 0 12 12" width="10" height="10" aria-hidden="true"
						><path d="M3 3l6 6M9 3l-6 6" /></svg
					></button
				></span
			>{#each keyItems.slice(1) as k (k.label)}<span aria-hidden="true"
					><i class="ksw {k.sw}"></i>{k.label}</span
				>{/each}{/if}
	</div>
	<div class="plotrow">
		<div class="yaxis left" class:tint={metric === 'precip'}>
			{#each yticks as t (t.label + t.y)}<span
					class={t.cls}
					class:under={t.ly !== undefined || t.y < TOP_IN}
					class:zero={isZero(t.label, t.y)}
					style:top={toPct(t.ly ?? t.y)}
					>{t.label}{#if t.sub}<small>{t.sub}</small>{/if}</span
				>{/each}
			<!-- Where the scale closes up above the mountain's own heights. -->
			{#if mountain && tall}<i class="brk" style:top={toPct(ySplit)} aria-hidden="true"></i>{/if}
		</div>
		<div
			class="plot"
			class:dropping={drag?.over && drag.id !== metric}
			style:--drop={drag ? MCOLOR[drag.id] : null}
			bind:this={plotEl}
			bind:clientHeight={plotH}
			bind:clientWidth={plotW}
			role="slider"
			tabindex="0"
			aria-label="Forecast chart: {axisTitle}"
			aria-valuemin={0}
			aria-valuemax={N - 1}
			aria-valuenow={hv}
			aria-valuetext={s ? `${when(s)}: ${cards.find((k) => k.id === metric)?.value ?? ''}` : ''}
			onpointerleave={() => onhoverdate?.(null)}
			onclick={() => !phone && s && s.i0 >= H0 && onpick?.(s.t)}
			onkeydown={onkey}
			use:plotGestures={{
				enabled: !lane,
				zoom: canZoom,
				onread: (x) => setHover(stepAt(x)),
				onstretch: (from, to) => hold(stepAt(from), stepAt(to)),
				onclear: () => (held = null),
				onpinchstart: pinchStart,
				onpinch: pinchMove,
				onpinchend: pinchEnd
			}}
		>
			{#if shadeRect}<div
					class="dayshade"
					style:left={shadeRect.left}
					style:width={shadeRect.width}
				></div>{/if}
			{#if sum}<div
					class="held"
					style:left="{(sum.a / N) * 100}%"
					style:width="{((sum.b - sum.a + 1) / N) * 100}%"
				></div>{/if}
			<svg viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true">
				<path d={shade} class="night" />
				{#each paths.zones as z (z.cls)}<rect
						x="0"
						y={z.y}
						width="1000"
						height={z.h}
						class="zone {z.cls}"
					/>{/each}
				{#if section && metric === 'cloud'}
					<rect x="0" y={SEC_TOP} width="1000" height={SEC_BOT - SEC_TOP} class="secbg" />
					<g class="cloudmass">
						{#each section.shapes as sh (sh.level)}<path
								d={sh.d}
								class="cloudlvl"
								fill-rule="evenodd"
							/>{/each}
					</g>
				{/if}
				<path d={grid} class="grid" class:lanegrid={metric === 'cloud'} />
				<path d={midnights} class="midnight" />
				{#each paths.clouds as d, i (i)}<path {d} class="cloudband" />{/each}
				<path d={paths.bars.snow} class="b-snow" />
				<path d={paths.bars.heavy} class="b-heavy" />
				<path d={paths.bars.mix} class="b-mix" />
				<path d={paths.bars.rain} class="b-rain" />
				{#if ov}
					<path d={paths.ovLine} class="ovline" style:stroke={ov.color} />
				{/if}
				<path d={paths.faint} class="line faint m-{metric}" />
				<path d={paths.band} class="band b-{metric}" />
				<path d={paths.line2} class="line2 m-{metric}" />
				<path d={paths.line} class="line m-{metric}" />
			</svg>
			{#each rainMarks as m (m.left)}<span class="rainlbl" style:left={m.left} style:top={m.top}
					>{m.label}</span
				>{/each}
			{#if noSnow}<p class="nosnow">
					No snow in these days{noSnowRain ? ': rain only' : ''}
				</p>{/if}
			{#if metric === 'slr' && guideSide === 'left'}
				{#each ZONES as z (z.cls)}<span
						class="zonename {z.cls}"
						class:off={!!ov}
						style:top={toPct((y(z.hi) + y(z.lo)) / 2)}>{z.name}</span
					>{/each}
			{/if}
			{#if pastZone}
				<div class="pastveil" style:width={pastZone.width}>
					{#if pastZone.roomy}<span>Past</span>{/if}
				</div>
			{/if}
			{#if conf}<div class="conf" class:bare={metric === 'cloud'} style:left={conf.left}></div>{/if}
			{#if conf2}<div
					class="conf conf2"
					class:bare={metric === 'cloud'}
					style:left={conf2.left}
				></div>{/if}
			{#if bandDots.length}
				<svg class="dotlayer" width={plotW} height={plotH} aria-hidden="true">
					{#each bandDots as ln (ln.key)}
						{#each ln.runs as r, j (j)}
							{#if r}<line
									x1={r[0]}
									x2={r[1] + 0.01}
									y1={ln.y}
									y2={ln.y}
									stroke-dasharray="0 {ln.gap}"
									stroke-width={ln.mine ? 3.4 : 2.6}
									class="banddot"
									class:mine={ln.mine}
									class:faint={j === 1}
								/>{/if}
						{/each}
					{/each}
				</svg>
			{/if}
			{#each refs as r (r.key)}
				{#if r.line}<div class="ref" style:top={r.top}></div>{/if}
				<span class="reflbl" class:tag={r.tag} style:top={r.labelTop} style:left={r.labelLeft}
					>{r.name}{#if r.elev}<b class="num">{r.elev}</b>{/if}</span
				>
			{/each}
			{#if s}
				<div class="cursor" style:left="{((hv + 0.5) / N) * 100}%"></div>
				{#if metric !== 'cloud' && hoverY !== null}
					<div
						class="dot m-{metric}"
						style:left="{((hv + 0.5) / N) * 100}%"
						style:top={hoverY}
					></div>
				{/if}
				{#if ov && ovHoverY !== null}
					<div
						class="dot ovdot"
						style:left="{((hv + 0.5) / N) * 100}%"
						style:top={ovHoverY}
						style:border-color={ov.color}
					></div>
				{/if}
			{/if}
		</div>
		<div
			class="yaxis right"
			class:ovaxis={!!ov}
			class:dropping={drag?.over && drag.id !== metric}
			style:--ov={ov?.color ?? null}
			style:--drop={drag ? MCOLOR[drag.id] : null}
		>
			{#if ov}
				{#each ov.axis.ticks as v (v)}<span
						class:under={yOv(v) < TOP_IN}
						class:zero={isZero(ovTick(v), yOv(v))}
						style:top={toPct(yOv(v))}>{ovTick(v)}</span
					>{/each}
			{:else if metric === 'precip'}
				{#each cumAxis.ticks as v (v)}<span
						class:under={yCum(v) < TOP_IN}
						class:zero={isZero(`${v}`, yCum(v))}
						style:top={toPct(yCum(v))}>{v}</span
					>{/each}
			{/if}
		</div>
	</div>
	<!-- The date axis sits in the same row layout as the plot (the same scale columns either
	     side), so every date lines up with the bars above it. -->
	<div class="xaxis">
		<div class="yaxis left xspace"></div>
		<div
			class="xticks"
			role={canZoom ? 'group' : undefined}
			aria-label={canZoom ? 'Days' : undefined}
		>
			{#if canZoom}
				{#each dayCols as d (d.d)}<button
						class="daybtn"
						aria-label="{weekday(d.d)} {monthDay(d.d)}"
						aria-pressed={d.d === dayShown}
						style:left="{(d.a * 100).toFixed(2)}%"
						style:width="{((d.b - d.a) * 100).toFixed(2)}%"
						onclick={() => tapDay(d.d)}
					></button>{/each}
			{/if}
			{#each dayEdges as f (f)}<i class="xtick" style:left="{(f * 100).toFixed(2)}%"></i>{/each}
			{#each xlabels as x (x.key)}
				<span style:left="{x.x.toFixed(1)}px" class:cur={x.cur}
					>{#if x.a}<b>{x.a}</b>{/if}{x.b}</span
				>
			{/each}
		</div>
		<div class="yaxis right xspace"></div>
	</div>
	{#if showTimeline && steps.length}
		<div class="tl">
			<LensStrip
				end={stripEnd}
				now={lead}
				{hatch}
				bins={stripBins}
				days={stripDays}
				view={stripView}
				bounds={stripBounds}
				plot={tlonly ? null : plotEl}
				showAmounts={!phone || fullscreen}
				valuetext={stripText}
				onchange={(a, hrs) => {
					back = null;
					held = null;
					fromStrip(a, hrs);
				}}
			/>
			{#if caption}<p class="scap"><strong>{caption.label}</strong> · {caption.rest}</p>{/if}
		</div>
	{/if}
	<!-- What the key above the plot doesn't already name: the other kinds of bar, zones and
	     faint lines. One line of a word or two each, the same height on every metric. -->
	<div class="legend">
		{#if showNight}<span><i class="sw night"></i>Night</span>{/if}
		{#if metric === 'precip'}
			<span
				title="{c.snowUnit === 'in' ? '6 in' : '15 cm'} or more in {SH} {SH === 1
					? 'hour'
					: 'hours'}"><i class="sw" style:background="var(--snow-heavy)"></i>Heavy</span
			>
			<span><i class="sw" style:background="var(--mix)"></i>Mixed</span>
			<span><i class="sw" style:background="var(--rain)"></i>Rain</span>
		{:else if metric === 'slr'}
			{#if guideSide === 'left'}
				<span><i class="sw z-dry-sw"></i>Dry</span>
				<span><i class="sw z-light-sw"></i>Light</span>
				<span><i class="sw z-avg-sw"></i>Average</span>
				<span><i class="sw z-wet-sw"></i>Wet</span>
			{/if}
			<span><i class="sw" style:background="var(--rain)"></i>Rain</span>
		{:else if metric === 'temp'}
			{#if hasWetbulb && !ov}<span title="Snow at or below about 0.5°C / 33°F"
					><i class="sw dot-sw"></i>Wet-bulb</span
				>{/if}
		{:else if metric === 'fl' && guideSide === 'left'}
			<span><i class="sw ref-sw"></i>Elevations</span>
		{/if}
		{#if metric === 'temp' || metric === 'fl'}<span
				><i class="sw band-sw b-{metric}"></i>Model range</span
			>{/if}
		<!-- A second metric's guides: the ratio's zones (one swatch, wet to dry), or the
		     elevations (not over the cloud's cross-section, which shows its own). -->
		{#if guideSide === 'right' && overlay === 'slr'}
			<span><i class="sw zones-sw"></i>Wet–dry</span>
		{:else if guideSide === 'right' && overlay === 'fl' && !mountain}
			<span><i class="sw ref-sw"></i>Elevations</span>
		{/if}
		<!-- Snow over another metric: its kinds of bar. -->
		{#if overlay === 'precip'}
			<span><i class="sw" style:background="var(--snow-heavy)"></i>Heavy</span>
			<span><i class="sw" style:background="var(--mix)"></i>Mixed</span>
			{#if metric !== 'slr'}<span><i class="sw" style:background="var(--rain)"></i>Rain</span>{/if}
		{/if}
	</div>
</div>

{#if drag}
	{@const k = cards.find((x) => x.id === drag?.id)}
	{#if k}<div
			class="dragchip"
			class:over={drag.over}
			use:portal
			style:left="{drag.x}px"
			style:top="{drag.y}px"
			style:--mc={k.color}
			aria-hidden="true"
		>
			<i></i>{k.tiny}
		</div>{/if}
{/if}

{#if expanded}
	<div class="fsx" use:portal use:modal={{ onclose: closeFull }} transition:pop={{ scale: 0.97 }}>
		<header class="fsbar">
			<button class="fsclose" onclick={closeFull} aria-label="Close the full screen chart">✕</button
			>
			<div class="fstitle">
				<strong>{pastDays ? 'Past days' : 'Forecast'}</strong>
				{#if place || band.label}<span>{[place?.name, band.label].filter(Boolean).join(' · ')}</span
					>{/if}
			</div>
		</header>
		<div
			class="fsbody"
			class:all={fsView === 'all'}
			class:sideways
			role="dialog"
			aria-label="Forecast chart, full screen"
		>
			{#if fsView === 'chart'}
				<ForecastChart
					{band}
					{bands}
					{units}
					{sky}
					{skyBands}
					bind:range
					bind:metric
					bind:hoverT
					bind:startMs
					{pastDays}
					fullscreen
				/>
			{:else}
				{#each ALL_LANES as m, i (m)}
					<ForecastChart
						{band}
						{bands}
						{units}
						{sky}
						{skyBands}
						bind:range
						bind:hoverT
						bind:startMs
						metric={m}
						{pastDays}
						fullscreen
						lane
						first={i === 0}
						last={sideways ? i >= 3 : i === ALL_LANES.length - 1}
					/>
				{/each}
				<ForecastChart
					{band}
					{bands}
					{units}
					bind:range
					bind:hoverT
					bind:startMs
					{pastDays}
					fullscreen
					lane
					tlonly
				/>
			{/if}
		</div>
		<!-- Under the thumb: the range and the view. -->
		<footer class="fsfoot">
			<div class="seg fsrange" role="group" use:glide aria-label="Time range">
				{#each ranges as r (r)}
					<button aria-pressed={R === r} onclick={() => pickRange(r)}>{r}d</button>
				{/each}
			</div>
			<div class="seg" role="group" use:glide aria-label="View">
				<button aria-pressed={fsView === 'chart'} onclick={() => (fsView = 'chart')}>Chart</button>
				<button
					aria-pressed={fsView === 'all'}
					onclick={() => (fsView = 'all')}
					title="Every measure, stacked on one time axis">All</button
				>
			</div>
		</footer>
	</div>
{/if}

<style>
	.fc {
		display: grid;
		gap: 14px;
		min-width: 0;
		/* From the window's height, so the chart and its timeline fit without a scroll, and
		   the same whatever is shown. --chrome: everything else from the top of the page to
		   the strip's foot; --alert-h: the page's alert row, when it has one. */
		--chrome: 558px;
		--plot-h: clamp(300px, calc(100svh - var(--chrome) - var(--alert-h, 0px)), 460px);
		/* The scale columns either side of the plot: numbers only, so narrow. */
		--gut-l: 40px;
		/* Wide enough for any second metric's numbers ("12.5k", "-10°"), so the plot keeps
		   its width whatever is on the right. */
		--gut-r: 34px;
	}
	.fc:not(.phone):not(.fullscreen):not(.embedded) {
		gap: 10px;
	}
	/* Tablets: a second row of metric cards, and the tab bar over the page's foot. */
	@media (min-width: 641px) and (max-width: 1099px) {
		.fc {
			--chrome: 720px;
		}
	}
	/* In a popup, a fixed height. */
	.fc.embedded {
		--plot-h: 280px;
	}
	.expand {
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
	.expand svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	/* ---- Full screen: the whole window, nothing to scroll -------------------------------
	   A bar (close, place), then the chart, whose plot takes the height left up to a
	   point; the metric cards are one row of chips, the timeline is always there; the
	   range and the view at the foot, under the thumb. */
	.fsx {
		position: fixed;
		inset: 0;
		z-index: 3000;
		display: flex;
		flex-direction: column;
		height: 100dvh;
		/* Clear of the notch and the rounded corners, whether or not the phone reports them.
		   On a tall screen the controls at the foot sit higher, nearer the thumb. */
		padding: calc(env(safe-area-inset-top) + 14px) calc(env(safe-area-inset-right) + 6px)
			calc(env(safe-area-inset-bottom) + clamp(20px, 100dvh - 700px, 32px))
			calc(env(safe-area-inset-left) + 6px);
		background: var(--surface);
		color: var(--text);
	}
	.fsbar {
		flex: none;
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 6px 10px 12px;
		border-bottom: 1px solid var(--border);
	}
	/* The range and the view, big enough to hit with a thumb. */
	.fsfoot {
		flex: none;
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 12px 10px 0;
		border-top: 1px solid var(--border);
	}
	.fsfoot .fsrange {
		flex: 1;
	}
	.fsfoot .seg button {
		height: 44px;
		padding: 0 14px;
		font-size: var(--fs-sm);
	}
	.fsfoot .fsrange button {
		flex: 1;
	}
	.fsclose {
		flex: none;
		width: 36px;
		height: 36px;
		border: 0;
		border-radius: 999px;
		background: var(--surface-2);
		color: var(--text);
		font-size: var(--fs-md);
		cursor: pointer;
	}
	.fstitle {
		flex: 1;
		min-width: 0;
		display: grid;
		line-height: 1.2;
	}
	.fstitle strong {
		font-family: var(--font-num);
		font-size: var(--fs-md);
	}
	.fstitle span {
		font-size: var(--fs-2xs);
		color: var(--text-2);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* A phone on its side: little height, so the range and view go up beside the title. */
	@media (orientation: landscape) and (max-height: 500px) {
		.fsx {
			display: grid;
			grid-template-columns: minmax(0, 1fr) auto;
			grid-template-rows: auto minmax(0, 1fr);
			padding-top: calc(env(safe-area-inset-top) + 8px);
			padding-bottom: calc(env(safe-area-inset-bottom) + 10px);
		}
		.fsbar {
			grid-row: 1;
			grid-column: 1;
		}
		.fsfoot {
			grid-row: 1;
			grid-column: 2;
			padding: 6px 10px 12px;
			border-top: 0;
			border-bottom: 1px solid var(--border);
		}
		.fsfoot .seg button {
			height: 34px;
			font-size: var(--fs-xs);
		}
		.fsbody {
			grid-row: 2;
			grid-column: 1 / -1;
		}
	}
	.fsbody {
		flex: 1;
		min-height: 0;
		display: flex;
		flex-direction: column;
		gap: 6px;
		padding: 8px 12px 10px;
		overflow: hidden;
	}
	.fc.fullscreen {
		flex: 1 1 0;
		min-height: 0;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.fc.fullscreen .top,
	.fc.fullscreen .legend {
		display: none;
	}
	.fc.fullscreen .plotrow {
		flex: 1 1 auto;
		min-height: 60px;
	}
	/* The one chart takes the height left over by the controls, which are big enough to
	   hit easily, up to a point on the tallest screens. */
	.fc.fullscreen:not(.lane) .plotrow {
		max-height: 400px;
	}
	.fc.fullscreen .plot,
	.fc.fullscreen .plotrow .yaxis {
		height: auto;
	}
	.fc.fullscreen .plot {
		touch-action: none;
	}
	/* The metric cards as one row of chips. */
	.fc.fullscreen .cards {
		display: flex;
		gap: 6px;
		overflow-x: auto;
		scrollbar-width: none;
	}
	.fc.fullscreen .cards::-webkit-scrollbar {
		display: none;
	}
	.fc.fullscreen .mcard {
		flex: none;
		min-width: 78px;
		height: 46px;
		padding: 5px 10px;
		gap: 1px;
		border-radius: 12px;
	}
	/* Upright on a phone, bigger, with a line of detail under the value. */
	.fc.fullscreen.phone .mcard {
		min-width: 92px;
		max-width: 132px;
		height: 64px;
		padding: 5px 10px;
		border-radius: 12px;
	}
	.fc.fullscreen:not(.phone) .mone {
		display: none;
	}
	.fc.fullscreen .mval {
		font-size: var(--fs-md);
	}
	.fc.fullscreen .mtxt.long,
	.fc.fullscreen .msub {
		display: none;
	}
	.fc.fullscreen .mtxt.short {
		display: inline;
	}
	/* Under the value, the first part of its detail: "94% chance", "gusts 25 mph". */
	.mone {
		font-size: var(--fs-2xs);
		line-height: 1.2;
		color: var(--text-2);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* "All": every lane stacked on one time axis, each with its value at the time read;
	   sideways, two by two. The timeline once, across the foot. */
	.fsbody.all {
		gap: 4px;
	}
	.fsbody.all.sideways {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		grid-template-rows: minmax(0, 1fr) minmax(0, 1fr) auto;
		column-gap: 14px;
	}
	.fsbody.all.sideways > :global(.fc.tlonly) {
		grid-column: 1 / -1;
	}
	.fc.tlonly {
		flex: none;
	}
	.fc.tlonly > :not(.tl) {
		display: none !important;
	}
	.fc.lane {
		gap: 2px;
	}
	.fc.lane .mread,
	.fc.lane .readout,
	.fc.lane .cards,
	.fc.lane .key,
	.fc.lane:not(.last) .xaxis {
		display: none;
	}
	.fc.lane .plotrow {
		min-height: 40px;
	}
	.lanehead {
		display: flex;
		align-items: baseline;
		gap: 8px;
		min-width: 0;
		font-size: var(--fs-xs);
	}
	.lname {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-weight: 600;
		color: var(--text-2);
		white-space: nowrap;
	}
	.lname i {
		width: 9px;
		height: 9px;
		border-radius: 3px;
	}
	.ltime {
		flex: 1;
		min-width: 0;
		color: var(--text-3);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.lval {
		margin-left: auto;
		font-size: var(--fs-md);
		font-weight: 650;
		white-space: nowrap;
	}
	.top {
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 10px;
		flex-wrap: wrap;
	}
	.titlerow {
		flex: 1 1 auto;
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 10px;
	}
	h2 {
		margin: 0;
	}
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
	.readout span {
		overflow: hidden;
		text-overflow: ellipsis;
	}
	/* Beside the title. */
	.titlerow .readout {
		flex: 1 1 auto;
		min-width: 0;
		padding: 0 6px 0 4px;
	}
	.readout strong {
		font-weight: 600;
		font-variant-numeric: tabular-nums;
	}
	/* Metric cards: every card visible at once (6 across on desktop, 3 + 3 below), fixed
	   heights so the values never reflow while you scrub the chart. */
	.cards {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 8px;
	}
	.marr {
		margin-right: 1px;
		vertical-align: 0;
		fill: none;
		stroke: currentColor;
		stroke-width: 1.8;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	@media (min-width: 1100px) {
		.cards {
			grid-template-columns: repeat(6, minmax(0, 1fr));
		}
	}
	.mcard {
		min-width: 0;
		height: 84px;
		box-sizing: border-box;
		overflow: hidden;
		text-align: left;
		display: flex;
		flex-direction: column;
		justify-content: flex-start;
		gap: 2px;
		padding: 8px 12px;
		border-radius: 16px;
		border: 0;
		background: var(--surface-2);
		cursor: pointer;
		transition:
			background-color var(--ease),
			box-shadow var(--ease);
	}
	/* A card can be held and dragged onto the plot: no text selection or long-press menu. */
	.mcard {
		user-select: none;
		-webkit-user-select: none;
		-webkit-touch-callout: none;
	}
	/* The card on the right-hand scale: ringed in its colour. */
	.mcard.ov {
		box-shadow: inset 0 0 0 2px var(--mc);
	}
	.mcard.lifted {
		opacity: 0.45;
	}
	.mcard:hover {
		background: color-mix(in srgb, var(--surface-2) 70%, var(--sel));
	}
	.mcard.on {
		background: var(--sel);
		box-shadow: var(--sel-shadow);
	}
	.mlabel {
		display: flex;
		align-items: center;
		gap: 8px;
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--text-2);
		white-space: nowrap;
	}
	.mtxt {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.mtxt.short {
		display: none;
	}
	.mlabel i {
		width: 10px;
		height: 10px;
		border-radius: 3px;
		flex-shrink: 0;
	}
	.mval {
		font-size: var(--fs-xl);
		font-weight: 600;
		line-height: 1.1;
		white-space: nowrap;
	}
	.msub {
		display: -webkit-box;
		-webkit-box-orient: vertical;
		-webkit-line-clamp: 2;
		line-clamp: 2;
		font-size: var(--fs-2xs);
		line-height: 1.25;
		color: var(--text-3);
		overflow: hidden;
	}
	/* The key row above the plot: what's drawn and its units, so the axes carry only
	   numbers. It lines up with the plot and never changes size as the window moves. */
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
		/* The same height for every metric (the cloud's view switch is the tallest item), so
		   the plot never moves as you switch. */
		height: 28px;
		align-items: center;
	}
	.key span {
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
	.k-bar {
		width: 8px;
		background: var(--snow);
	}
	.k-line {
		height: 3px;
		background: var(--text);
	}
	.k-dash {
		height: 0;
		border-top: 2px dashed var(--text-2);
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
	/* The detailed cloud's key: thin to thick, as its stacked layers. */
	.k-dense {
		width: 22px;
		background: linear-gradient(90deg, rgb(var(--cloud) / 0.12), rgb(var(--cloud) / 0.7));
	}
	.k-veil {
		background: color-mix(in srgb, var(--surface) 70%, transparent);
		box-shadow: inset 0 0 0 1px var(--border);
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
	.plotrow {
		display: flex;
		gap: 8px;
	}
	/* A card held over the plot: the plot and the right-hand scale, outlined in its colour. */
	.plot.dropping {
		outline: 2px dashed var(--drop);
		outline-offset: -2px;
		border-radius: 6px;
		background: color-mix(in srgb, var(--drop) 7%, transparent);
	}
	.yaxis.right.dropping {
		border-radius: 6px;
		background: color-mix(in srgb, var(--drop) 18%, transparent);
	}
	.yaxis.right.ovaxis span {
		color: color-mix(in srgb, var(--ov) 70%, var(--text-2));
	}
	/* The second metric's mark. */
	.ovline {
		fill: none;
		stroke-width: 2.25;
		stroke-linejoin: round;
	}
	/* Its key, with the button that takes it off. */
	.key .kov {
		gap: 5px;
	}
	.kx {
		display: grid;
		place-items: center;
		flex: none;
		width: 18px;
		height: 18px;
		margin-left: 1px;
		padding: 0;
		border: 0;
		border-radius: 999px;
		background: var(--surface-2);
		color: var(--text-2);
		cursor: pointer;
	}
	.kx svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 1.8;
		stroke-linecap: round;
	}
	/* The card being dragged: a chip under the pointer (above a finger). */
	.dragchip {
		position: fixed;
		z-index: 5000;
		display: inline-flex;
		align-items: center;
		gap: 6px;
		padding: 6px 12px;
		border-radius: 999px;
		background: var(--surface-2);
		box-shadow:
			0 6px 18px rgb(0 0 0 / 0.28),
			inset 0 0 0 2px var(--mc);
		color: var(--text);
		font-size: var(--fs-xs);
		font-weight: 600;
		white-space: nowrap;
		pointer-events: none;
		transform: translate(-50%, calc(-100% - 22px)) scale(1);
		transition: transform 120ms ease-out;
	}
	.dragchip.over {
		transform: translate(-50%, calc(-100% - 22px)) scale(1.08);
	}
	.dragchip i {
		width: 9px;
		height: 9px;
		border-radius: 3px;
		background: var(--mc);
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
	.yaxis .brk {
		position: absolute;
		right: -5px;
		width: 9px;
		height: 5px;
		border-block: 1px solid var(--text-3);
		background: var(--surface);
		transform: translateY(-50%) skewY(-25deg);
	}
	.yaxis.right {
		width: var(--gut-r);
		color: var(--text-2);
	}
	.yaxis.left.tint span {
		color: color-mix(in srgb, var(--snow) 60%, var(--text-2));
	}
	.plot {
		position: relative;
		flex: 1;
		min-width: 0;
		height: var(--plot-h);
		border-bottom: 1px solid var(--border);
		cursor: crosshair;
		touch-action: pan-y;
		/* Held and dragged across: no text selection or long-press menu. */
		user-select: none;
		-webkit-user-select: none;
		-webkit-touch-callout: none;
		/* Keep labels and the hover dot inside the plot so the page never scrolls sideways. */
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
	/* Guide lines stay quiet: one faint colour, so the data is what you read. */
	.grid {
		fill: none;
		stroke: var(--grid);
	}
	.midnight {
		fill: none;
		stroke: var(--grid);
	}
	.b-snow {
		fill: var(--snow);
	}
	.b-heavy {
		fill: var(--snow-heavy);
	}
	.b-mix {
		fill: var(--mix);
	}
	.b-rain {
		fill: var(--rain);
	}
	.line2.m-temp {
		stroke-dasharray: 2 4;
	}
	.rainlbl {
		position: absolute;
		transform: translate(-50%, calc(-100% - 2px));
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--rain-ink);
		pointer-events: none;
		white-space: nowrap;
	}
	/* "No snow in these days", across the empty plot. */
	.nosnow {
		position: absolute;
		top: 28%;
		left: 50%;
		transform: translateX(-50%);
		margin: 0;
		padding: 6px 14px;
		border-radius: 999px;
		background: var(--surface-2);
		color: var(--text-2);
		font-size: var(--fs-sm);
		font-weight: 600;
		white-space: nowrap;
		pointer-events: none;
	}
	/* Snow ratio zones: deeper blue for drier snow. */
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
	/* A second metric's zones: quieter, behind the chart's own marks. */
	.zone.ov {
		opacity: 0.55;
	}
	/* The ratio's zones as one swatch, wet to dry. */
	.sw.zones-sw {
		width: 22px;
		background: linear-gradient(
			90deg,
			color-mix(in srgb, var(--mix) 30%, var(--surface)) 0 25%,
			color-mix(in srgb, var(--snow) 22%, var(--surface)) 25% 50%,
			color-mix(in srgb, var(--snow) 40%, var(--surface)) 50% 75%,
			color-mix(in srgb, var(--snow) 62%, var(--surface)) 75%
		);
	}
	.z-wet-sw {
		background: color-mix(in srgb, var(--mix) 30%, var(--surface));
	}
	.z-avg-sw {
		background: color-mix(in srgb, var(--snow) 22%, var(--surface));
	}
	.z-light-sw {
		background: color-mix(in srgb, var(--snow) 40%, var(--surface));
	}
	.z-dry-sw {
		background: color-mix(in srgb, var(--snow) 62%, var(--surface));
	}
	.zonename {
		position: absolute;
		right: 8px;
		transform: translateY(-50%);
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--text-2);
		pointer-events: none;
	}
	.m-slr {
		stroke: var(--ratio);
	}
	.line.faint {
		stroke-width: 1.5;
		stroke-dasharray: 3 4;
		opacity: 0.6;
	}
	.dot.m-slr {
		border-color: var(--ratio);
	}
	@media (max-width: 899px) {
		.rainlbl {
			display: none;
		}
	}
	.line,
	.line2 {
		fill: none;
		stroke-width: 2.5;
		stroke-linejoin: round;
	}
	.line2 {
		stroke-width: 2;
		stroke-dasharray: 6 5;
	}
	/* Model spread: soft, no outline. */
	.band {
		stroke: none;
		fill-opacity: 0.1;
	}
	.band.b-temp {
		fill: var(--temp);
	}
	.band.b-fl {
		fill: var(--level);
	}
	.band-sw.b-temp {
		background: color-mix(in srgb, var(--temp) 16%, transparent);
	}
	.band-sw.b-fl {
		background: color-mix(in srgb, var(--level) 16%, transparent);
	}
	.yaxis span small {
		display: block;
		font-size: var(--fs-3xs);
		font-weight: 400;
		color: var(--text-3);
	}
	.cloudband {
		fill: rgb(var(--cloud) / 0.75);
		stroke: rgb(var(--cloud));
		stroke-width: 1;
	}
	.grid.lanegrid {
		stroke-dasharray: 3 4;
	}
	/* The detailed cross-section: the cloud as stacked soft layers on a faint ground, each
	   a little denser, so the thickest cloud is darkest. */
	.secbg {
		fill: rgb(var(--cloud) / 0.04);
	}
	.cloudlvl {
		fill: rgb(var(--cloud));
		fill-opacity: 0.12;
		stroke: none;
	}
	:global(:root[data-mode='dark']) .cloudlvl {
		fill-opacity: 0.1;
	}
	/* Each band: a dotted line at its elevation, the chart's own band a little stronger;
	   faint past the data. */
	.dotlayer {
		position: absolute;
		left: 0;
		top: 0;
		overflow: visible;
		pointer-events: none;
	}
	.banddot {
		stroke: var(--text-2);
		stroke-linecap: round;
	}
	.banddot.mine {
		stroke: var(--text);
	}
	.banddot.faint {
		opacity: 0.35;
	}
	/* The shared segmented control, sized to the key row (buttons 24 px tall). */
	.key .viewseg {
		padding: 2px;
	}
	.key .viewseg button {
		min-height: 24px;
		padding: 0 10px;
		font-size: var(--fs-2xs);
		font-weight: 600;
	}
	.yaxis span.lane {
		font-weight: 600;
		color: var(--text-2);
	}
	.area {
		fill-opacity: 0.18;
		stroke: none;
	}
	.m-precip {
		stroke: var(--text);
	}
	.m-temp {
		stroke: var(--temp);
	}
	.m-wind {
		stroke: var(--wind);
	}
	.m-cloud {
		stroke: rgb(var(--cloud));
		fill: rgb(var(--cloud));
	}
	.line.m-cloud,
	.line2.m-cloud {
		fill: none;
	}
	.m-fl {
		stroke: var(--level);
	}
	.conf {
		position: absolute;
		top: 0;
		bottom: 0;
		right: 0;
		background: color-mix(in srgb, var(--surface) 45%, transparent);
		pointer-events: none;
	}
	/* The cloud keeps one shade across the days: only the tick. */
	.conf.bare {
		background: none;
	}
	/* From 10 days out a second veil stacks on the first: deeper, as the forecast is
	   only a rough trend there. */
	.conf2 {
		background: color-mix(in srgb, var(--surface) 35%, transparent);
	}
	/* The past days: a light veil up to now, its tick at now and its word, as the zones. */
	.pastveil {
		position: absolute;
		top: 0;
		bottom: 0;
		left: 0;
		background: color-mix(in srgb, var(--surface) 45%, transparent);
		pointer-events: none;
	}
	.pastveil::after {
		content: '';
		position: absolute;
		top: 0;
		right: 0;
		height: 22px;
		border-right: 1px solid var(--text-3);
	}
	.pastveil span {
		position: absolute;
		top: 6px;
		right: 8px;
		font-size: var(--fs-2xs);
		font-weight: 600;
		color: var(--text-2);
		white-space: nowrap;
	}
	/* A short tick marks where "less certain" starts, instead of a full-height line. */
	.conf::before {
		content: '';
		position: absolute;
		top: 0;
		left: 0;
		height: 12px;
		border-left: 1.5px solid var(--text-2);
	}
	/* Quiet guide lines, so the data line stays the thing you read. */
	.ref {
		position: absolute;
		left: 0;
		right: 0;
		border-top: 1px dashed color-mix(in srgb, var(--text-2) 55%, transparent);
		pointer-events: none;
	}
	.reflbl {
		position: absolute;
		height: 15px;
		display: inline-flex;
		align-items: center;
		gap: 4px;
		padding: 0 5px;
		border-radius: 5px;
		font-size: 10px;
		font-weight: 500;
		line-height: 1;
		color: var(--text-2);
		background: color-mix(in srgb, var(--surface) 88%, transparent);
		white-space: nowrap;
		pointer-events: none;
	}
	/* A band's name sitting on its own line (no room above): solid, over the ribbon. */
	.reflbl.tag {
		background: var(--surface);
		box-shadow: 0 0 0 1px color-mix(in srgb, var(--text-2) 30%, transparent);
	}
	.reflbl b {
		font-weight: 600;
		color: var(--text);
	}
	/* The cursor glides from bar to bar as a finger or the pointer reads the chart. */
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
		border-radius: 50%;
		background: var(--surface);
		border: 3px solid;
		border-color: var(--text);
		pointer-events: none;
		transition:
			left 90ms ease-out,
			top 90ms ease-out;
	}
	@media (prefers-reduced-motion: reduce) {
		.cursor,
		.dot {
			transition: none;
		}
	}
	.dot.m-temp {
		border-color: var(--temp);
	}
	.dot.m-wind {
		border-color: var(--wind);
	}
	.dot.m-cloud {
		border-color: rgb(var(--cloud));
		background: var(--surface);
	}
	.dot.m-fl {
		border-color: var(--level);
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
	/* Each day's column under the plot shows that day alone; again, the days before. It
	   reaches down over the funnel, for a finger. */
	.daybtn {
		position: absolute;
		z-index: 1;
		top: 0;
		height: 38px;
		padding: 0;
		border: 0;
		border-radius: 8px;
		background: none;
		cursor: pointer;
		-webkit-tap-highlight-color: transparent;
	}
	.daybtn::before {
		content: '';
		position: absolute;
		inset: 2px 1px auto;
		height: 18px;
		border-radius: 6px;
		transition: background-color var(--ease);
	}
	.daybtn:active::before,
	.daybtn[aria-pressed='true']::before {
		background: color-mix(in srgb, var(--accent) 13%, transparent);
	}
	@media (hover: hover) {
		.daybtn:hover::before {
			background: color-mix(in srgb, var(--accent) 18%, transparent);
		}
	}
	/* A short tick under each day boundary, continuing the plot's midnight lines. */
	.xtick {
		position: absolute;
		top: 0;
		width: 1px;
		height: 6px;
		background: var(--border);
	}
	/* One line per day: its name held at its left edge (left is set in px). */
	.xaxis span {
		position: absolute;
		top: 4px;
		font-size: 12px;
		line-height: 14px;
		color: var(--text-3);
		white-space: nowrap;
		pointer-events: none;
	}
	.xaxis b {
		font-weight: 600;
		color: var(--text);
	}
	.xaxis span.cur b {
		color: var(--accent-ink);
	}
	.legend {
		height: 18px;
		display: flex;
		flex-wrap: nowrap;
		overflow: hidden;
		white-space: nowrap;
		gap: 6px 16px;
		font-size: var(--fs-2xs);
		color: var(--text-3);
	}
	.legend span {
		display: inline-flex;
		align-items: center;
		gap: 6px;
	}
	.sw {
		width: 10px;
		height: 10px;
		border-radius: 2px;
	}
	.sw.line-sw {
		width: 14px;
		height: 2.5px;
		border-radius: 2px;
		background: var(--text);
	}
	.sw.night {
		width: 14px;
		background: var(--night);
		border: 1px solid var(--border);
	}
	/* The wet-bulb's dotted line, and the elevations' faint dashed lines. */
	.sw.dot-sw {
		width: 14px;
		height: 0;
		border-radius: 0;
		border-top: 2px dotted var(--temp);
	}
	.sw.ref-sw {
		width: 14px;
		height: 0;
		border-radius: 0;
		border-top: 1px dashed var(--text-2);
	}
	/* --- Phones: the reading on top, the plot, then the controls under the thumb. --- */
	.fc.phone {
		gap: 8px;
	}
	.fc.phone .mread {
		order: 1;
	}
	.fc.phone .cards {
		order: 2;
		grid-template-columns: repeat(6, minmax(0, 1fr));
		gap: 4px;
	}
	/* Full screen, at the foot, under the thumb. */
	.fc.phone.fullscreen .cards {
		order: 9;
	}
	.fc.phone .key {
		order: 3;
		font-size: var(--fs-2xs);
	}
	.fc.phone .plotrow {
		order: 4;
	}
	.fc.phone .xaxis {
		order: 5;
	}
	.fc.phone .tl {
		order: 6;
	}
	.fc.phone .top {
		order: 7;
		flex-wrap: nowrap;
		flex-direction: row-reverse;
	}
	.fc.phone .legend {
		order: 8;
		padding-left: calc(var(--gut-l) + 8px);
	}
	/* The scales' numbers inside the plot, each standing on its line, so the plot has the
	   card's full width. */
	.fc.phone.inside {
		--gut-l: 0px;
		--gut-r: 0px;
	}
	.fc.phone.inside .plotrow,
	.fc.phone.inside .xaxis {
		position: relative;
		gap: 0;
	}
	.fc.phone.inside .key,
	.fc.phone.inside .legend {
		padding-left: 4px;
	}
	.fc.phone.inside .plotrow .yaxis {
		position: absolute;
		z-index: 2;
		top: 0;
		bottom: 0;
		left: 0;
		width: 0;
		height: auto;
		pointer-events: none;
		text-shadow:
			0 0 2px var(--surface),
			0 0 3px var(--surface),
			0 0 5px var(--surface);
	}
	.fc.phone.inside .plotrow .yaxis.right {
		left: auto;
		right: 0;
	}
	.fc.phone.inside .plotrow .yaxis span {
		left: 4px;
		right: auto;
		font-weight: 600;
		line-height: 14px;
		transform: translateY(-100%);
	}
	/* Over the bars as well as beside them: nearer the text's own colour. */
	.fc.phone.inside .plotrow .yaxis.left.tint span {
		color: color-mix(in srgb, var(--snow) 35%, var(--text));
	}
	.fc.phone.inside .plotrow .yaxis.right span {
		left: auto;
		right: 4px;
	}
	.fc.phone.inside .plotrow .yaxis span.under {
		transform: translateY(1px);
	}
	.fc.phone.inside .plotrow .yaxis span.zero {
		display: none;
	}
	.fc.phone.inside .plotrow .yaxis .brk {
		left: -5px;
		right: auto;
	}
	.fc.phone.inside .zonename.off {
		right: 40px;
	}
	.fc.phone .controls {
		flex: 1 1 auto;
		min-width: 0;
	}
	.fc.phone .tltoggle {
		flex: 0 0 44px;
		height: 44px;
		padding: 0;
		justify-content: center;
		border-radius: 50%;
	}
	.fc.phone .tltoggle span {
		display: none;
	}
	.fc.phone .readout,
	.fc.phone .top h2,
	.fc.embedded .top {
		display: none;
	}
	.fc.phone .titlerow {
		flex: 0 0 auto;
	}
	.fc.phone .top .seg {
		flex: 1 1 auto;
		display: flex;
	}
	.fc.phone .top .seg button {
		flex: 1 1 0;
		min-width: 0;
		padding: 9px 4px;
	}
	/* Six across: a bar in the metric's colour, a word and its number. */
	.fc.phone:not(.fullscreen) .mcard {
		position: relative;
		height: 46px;
		padding: 10px 2px 0 6px;
		gap: 0;
		border-radius: 11px;
	}
	.fc.phone:not(.fullscreen) .mlabel {
		font-size: 0.68rem;
		font-weight: 500;
		line-height: 14px;
	}
	.fc.phone:not(.fullscreen) .mlabel i {
		position: absolute;
		top: 5px;
		left: 6px;
		width: 16px;
		height: 3px;
		border-radius: 2px;
	}
	.fc.phone:not(.fullscreen) .mval {
		font-size: var(--fs-sm);
		line-height: 17px;
		letter-spacing: -0.01em;
	}
	.mread {
		display: grid;
		grid-template-columns: minmax(0, 1fr) auto;
		grid-template-areas: 'when cum' 'main cum';
		align-items: end;
		gap: 2px 12px;
		min-height: 52px;
	}
	.mwhen {
		grid-area: when;
		font-size: var(--fs-xs);
		font-weight: 500;
		color: var(--accent-ink);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.mmain {
		grid-area: main;
		display: flex;
		align-items: baseline;
		gap: 8px;
		white-space: nowrap;
		overflow: hidden;
	}
	.mbig {
		font-size: var(--fs-3xl);
		font-weight: 600;
		line-height: 1;
		letter-spacing: -0.02em;
	}
	.mnote {
		font-size: var(--fs-xs);
		color: var(--text-3);
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.mcum {
		grid-area: cum;
		display: grid;
		justify-items: end;
		gap: 2px;
		font-size: var(--fs-2xs);
		color: var(--text-3);
		white-space: nowrap;
	}
	.mcum strong {
		font-size: var(--fs-md);
		font-weight: 600;
		color: var(--text);
	}
	.mcum small {
		font-family: var(--font-ui);
		font-size: var(--fs-2xs);
		font-weight: 400;
		color: var(--text-3);
		margin-left: 4px;
	}
	/* --- The strip (LensStrip.svelte) and its caption --- */
	.tl {
		display: grid;
		gap: 6px;
		min-width: 0;
	}
	.tltoggle svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2.1;
		stroke-linecap: round;
		stroke-linejoin: round;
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
	/* Phones: the strip and the reading show the days and their snow; this is read aloud. */
	.fc.phone:not(.fullscreen) .scap {
		position: absolute;
		width: 1px;
		height: 1px;
		clip-path: inset(50%);
	}
	.fc.phone .tl {
		position: relative;
	}
	.scap strong {
		font-weight: 600;
		color: var(--text-2);
	}
	.controls {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	/* Desktops and tablets: the title and Share on top; the range and the timeline switch
	   under the plot and the timeline, where the pointer already is (as on phones). */
	.fc:not(.phone):not(.embedded) .top {
		display: contents;
	}
	/* Full screen, the bar above has the range: not the chart's own. */
	.fc.fullscreen:not(.phone):not(.embedded) .top {
		display: none;
	}
	.fc:not(.phone):not(.embedded) .controls {
		order: 1;
		justify-content: center;
		flex-wrap: wrap;
	}
	.fc:not(.phone):not(.embedded) .legend {
		order: 2;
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
	/* A switch, not a choice: on is tinted with the accent, so it doesn't look like a second
	   chosen range beside the range control's raised one. */
	.tltoggle[aria-pressed='true'] {
		background: var(--accent-soft);
		color: var(--accent-ink);
	}
	/* The stretch held and dragged out, edge to edge. */
	.held {
		position: absolute;
		top: 0;
		bottom: 0;
		box-sizing: border-box;
		border-inline: 1.5px solid var(--accent);
		background: color-mix(in srgb, var(--accent) 20%, transparent);
		pointer-events: none;
	}
	.dayshade {
		position: absolute;
		top: 0;
		bottom: 0;
		background: color-mix(in srgb, var(--accent) 10%, transparent);
		pointer-events: none;
	}
	@media (max-width: 640px) {
		.mtxt.long {
			display: none;
		}
		.mtxt.short {
			display: inline;
		}
		/* Too narrow for the detail line; the period sheet has it. */
		.msub {
			display: none;
		}
		.fc {
			--chrome: 521px;
			--gut-l: 30px;
			--gut-r: 30px;
			--plot-h: clamp(
				260px,
				calc(
					100svh - var(--chrome) - var(--alert-h, 0px) - env(safe-area-inset-top) -
						env(safe-area-inset-bottom)
				),
				420px
			);
		}
		.fc.embedded {
			--plot-h: 240px;
		}
		/* Cloud's lanes keep just their names here. */
		.yaxis span small {
			display: none;
		}
	}
</style>
