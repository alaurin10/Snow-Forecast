// Share image of the forecast chart as it is set up in the app: the chosen metric,
// range and elevation. Headline numbers on top, the chart, then its legend.
import type { BandOut } from '../types.gen';
import { converters, elevation, type UnitSystem } from '../units';
import { compass } from '../conditions';
import { dateOf, hourLabel, monthDay, weekday } from '../time';
import {
	buildSteps,
	cloudAxis,
	fitAxis,
	niceAxis,
	stepHours,
	type Metric,
	type Range,
	type Step
} from '../charts/forecast';
import {
	ellipsize,
	fillRound,
	font,
	frame,
	legend,
	madeAt,
	statRow,
	text,
	type Ctx,
	type LegendItem,
	type Palette,
	type Rect,
	type Shape,
	type Stat
} from './canvas';

export interface ForecastShare {
	name: string;
	region: string;
	band: BandOut;
	bands: BandOut[];
	units: UnitSystem;
	metric: Metric;
	/** A second metric on the right axis, as set up on the chart. */
	overlay?: Metric | null;
	range: Range;
	/** The steps the chart shows (the window picked on its timeline); else the first days. */
	steps?: Step[];
	/** Whether that window starts now (then "next 5 days"; else its dates). */
	fromNow?: boolean;
	/** The hour that is now, as an index into the steps' hours (0 unless past days lead). */
	now?: number;
	generatedAt: string;
}

export const METRIC_NAME: Record<Metric, string> = {
	precip: 'Snow and rain',
	temp: 'Temperature',
	wind: 'Wind',
	cloud: 'Cloud cover',
	fl: 'Snow level',
	slr: 'Snow ratio'
};

const PER: Record<number, string> = { 1: 'per hour', 3: 'per 3 h', 6: 'per 6 h', 12: 'per 12 h' };

/** "Fri" for a whole-day step range, "Fri 6 AM" for shorter steps. */
function when(st: Step): string {
	const d = weekday(dateOf(st.t));
	if (st.hours === 12) return `${d} ${st.night ? 'night' : ''}`.trim();
	return `${d} ${hourLabel(st.t)}`;
}

export function rangeWords(range: number): string {
	return range === 1 ? 'next 24 hours' : `next ${range} days`;
}

/** The second metric, if one is on the chart (never the main one again). */
const second = (d: ForecastShare): Metric | null =>
	d.overlay && d.overlay !== d.metric ? d.overlay : null;

/** "Snow and rain · next 7 days", or with a second metric "Snow and rain + Temperature · …". */
export function cardTitle(d: Pick<ForecastShare, 'metric' | 'overlay'>): string {
	const ov = d.overlay && d.overlay !== d.metric ? d.overlay : null;
	return ov ? `${METRIC_NAME[d.metric]} + ${METRIC_NAME[ov]}` : METRIC_NAME[d.metric];
}

const colorOf = (m: Metric, p: Palette): string =>
	({
		precip: p.snow,
		temp: p.temp,
		wind: p.wind,
		cloud: p.cloud,
		fl: p.level,
		slr: p.ratio
	})[m];

/** A metric's value at a step, in display units, as the chart plots it. */
function valueOf(m: Metric, units: UnitSystem): (s: Step) => number | null {
	const c = converters(units);
	return (s) =>
		m === 'precip'
			? (c.snow(s.snow) ?? 0)
			: m === 'temp'
				? c.temp(s.temp)
				: m === 'wind'
					? c.speed(s.wind)
					: m === 'cloud'
						? s.cloud
						: m === 'fl'
							? c.height(s.snowLevel ?? s.fl)
							: s.slr;
}

/** As on the chart: from 5 days out a light veil over the plot ("Less certain"), from
 *  10 days a second ("Rough trend"). The hours they start at, where they fall in view;
 *  none on the cloud chart, which keeps one shade. */
function veils(d: ForecastShare, steps: Step[]): number[] {
	if (d.metric === 'cloud' || !steps.length) return [];
	const now = d.now ?? 0;
	const end = steps[steps.length - 1].i0 + stepHours(d.range);
	return [now + 120, now + 240].filter((h) => h < end);
}

/** "next 5 days" for a window from now; else its days: "Sun Dec 20 – Thu Dec 24". */
export function spanWords(d: Pick<ForecastShare, 'range' | 'fromNow'>, steps: Step[]): string {
	if (d.fromNow !== false || !steps.length) return rangeWords(d.range);
	const day = (iso: string) => `${weekday(dateOf(iso))} ${monthDay(dateOf(iso))}`;
	const a = day(steps[0].t);
	const b = day(steps[steps.length - 1].t);
	return a === b ? a : `${a} – ${b}`;
}

export function drawForecastCard(ctx: Ctx, shape: Shape, d: ForecastShare, p: Palette): void {
	const steps = d.steps ?? buildSteps(d.band.hourly, d.range);
	const r = frame(
		ctx,
		shape,
		{
			eyebrow: `${cardTitle(d)} · ${spanWords(d, steps)}`,
			title: d.name,
			subtitle: `${d.region} · ${d.band.label} ${elevation(d.band.elev_m, d.units)}`,
			note: `Forecast from ${madeAt(d.generatedAt)}`
		},
		p
	);
	if (!steps.length) {
		font(ctx, 28, 400);
		text(ctx, 'No forecast for this range yet.', r.x, r.y + 40, p.text2);
		return;
	}
	const ov = second(d);
	// With a second metric: the chart's two lead figures and the second's first.
	const row = ov
		? [...stats(d, steps, p).slice(0, 2), stats({ ...d, metric: ov }, steps, p)[0]]
		: stats(d, steps, p);
	const used = statRow(ctx, r, row, p);
	const legendH = legend(
		ctx,
		r,
		[
			...legendItems(d, p).filter((i) => stepHours(d.range) < 6 || i.label !== 'Night'),
			...(veils(d, steps).length ? [{ label: 'Less certain', color: p.text3, alpha: 0.3 }] : [])
		],
		p
	);
	const chart = { x: r.x, y: r.y + used + 20, w: r.w, h: r.h - used - 20 - legendH - 18 };
	drawChart(ctx, chart, d, steps, p);
}

function stats(d: ForecastShare, steps: Step[], p: Palette): Stat[] {
	const c = converters(d.units);
	const pick = (f: (s: Step) => number | null, best: 'max' | 'min') => {
		let out: Step | null = null;
		let v: number | null = null;
		for (const s of steps) {
			const x = f(s);
			if (x === null) continue;
			if (v === null || (best === 'max' ? x > v : x < v)) {
				v = x;
				out = s;
			}
		}
		return { s: out, v };
	};
	const fmtH = (m: number | null) => elevation(m, d.units);
	if (d.metric === 'precip') {
		// What falls in the window (its running total may count from now).
		const total = c.snow(steps.reduce((a, s) => a + s.snow, 0)) ?? 0;
		const byDay = new Map<string, number>();
		for (const s of steps) byDay.set(dateOf(s.t), (byDay.get(dateOf(s.t)) ?? 0) + s.snow);
		let bestDay = '';
		let bestCm = 0;
		for (const [day, cm] of byDay)
			if (cm > bestCm) {
				bestCm = cm;
				bestDay = day;
			}
		const rain = steps.reduce((a, s) => a + s.rain, 0);
		return [
			{
				label: 'Total snow',
				value: `${total.toFixed(c.snowDigits)} ${c.snowUnit}`,
				sub: spanWords(d, steps),
				color: p.snow
			},
			{
				label: 'Snowiest day',
				value: bestCm > 0 ? `${(c.snow(bestCm) ?? 0).toFixed(c.snowDigits)} ${c.snowUnit}` : '–',
				sub: bestCm > 0 ? `${weekday(bestDay)} ${monthDay(bestDay)}` : 'no snow'
			},
			{
				label: 'Rain',
				value: `${(c.water(rain * 10) ?? 0).toFixed(c.waterDigits)} ${c.waterUnit}`,
				sub: 'of water',
				color: p.rain
			}
		];
	}
	if (d.metric === 'temp') {
		const hi = pick((s) => c.temp(s.temp), 'max');
		const lo = pick((s) => c.temp(s.temp), 'min');
		const below = steps.filter((s) => (c.temp(s.temp) ?? 99) <= c.freezing).length;
		return [
			{
				label: 'Warmest',
				value: `${Math.round(hi.v ?? 0)}${c.tempUnit}`,
				sub: hi.s ? when(hi.s) : '',
				color: p.temp
			},
			{
				label: 'Coldest',
				value: `${Math.round(lo.v ?? 0)}${c.tempUnit}`,
				sub: lo.s ? when(lo.s) : ''
			},
			{
				label: 'Below freezing',
				value: `${Math.round((below / steps.length) * 100)}%`,
				sub: 'of the time'
			}
		];
	}
	if (d.metric === 'wind') {
		const w = pick((s) => c.speed(s.wind), 'max');
		const g = pick((s) => c.speed(s.gust), 'max');
		return [
			{
				label: 'Strongest wind',
				value: `${Math.round(w.v ?? 0)} ${c.speedUnit}`,
				sub: w.s ? `${compass(w.s.dir)} · ${when(w.s)}` : '',
				color: p.wind
			},
			{
				label: 'Peak gust',
				value: `${Math.round(g.v ?? 0)} ${c.speedUnit}`,
				sub: g.s ? when(g.s) : ''
			}
		];
	}
	if (d.metric === 'cloud') {
		const vals = steps.map((s) => s.cloud).filter((v): v is number => v !== null);
		const clear = pick((s) => s.cloud, 'min');
		return [
			{
				label: 'Average cover',
				value: `${Math.round(vals.reduce((a, b) => a + b, 0) / Math.max(1, vals.length))}%`,
				sub: spanWords(d, steps),
				color: p.cloud
			},
			{
				label: 'Clearest',
				value: `${Math.round(clear.v ?? 0)}%`,
				sub: clear.s ? when(clear.s) : ''
			}
		];
	}
	if (d.metric === 'fl') {
		const lo = pick((s) => s.snowLevel ?? s.fl, 'min');
		const hi = pick((s) => s.snowLevel ?? s.fl, 'max');
		return [
			{ label: 'Lowest', value: fmtH(lo.v), sub: lo.s ? when(lo.s) : '', color: p.level },
			{ label: 'Highest', value: fmtH(hi.v), sub: hi.s ? when(hi.s) : '' }
		];
	}
	// Snow ratio, weighted by how much snow falls.
	let w = 0;
	let sum = 0;
	for (const s of steps)
		if (s.slr !== null && s.snow > 0) {
			w += s.snow;
			sum += s.slr * s.snow;
		}
	const driest = pick((s) => (s.snow > 0.05 ? s.slr : null), 'max');
	return [
		{
			label: 'Average while snowing',
			value: w > 0 ? `${Math.round(sum / w)}:1` : '–',
			sub: w > 0 ? slrWord(sum / w) : 'no snow',
			color: p.ratio
		},
		{
			label: 'Driest snow',
			value: driest.v !== null ? `${Math.round(driest.v)}:1` : '–',
			sub: driest.s ? when(driest.s) : ''
		}
	];
}

const slrWord = (v: number) =>
	v < 9.5 ? 'heavy & wet' : v < 12.5 ? 'average' : v < 15.5 ? 'light' : 'dry powder';

function legendItems(d: ForecastShare, p: Palette): LegendItem[] {
	const ov = second(d);
	const guidesRight = ov === 'slr' || ov === 'fl' || ov === 'temp';
	const night: LegendItem = {
		label: 'Night',
		color: p.dark ? '#000000' : p.text,
		alpha: p.dark ? 0.5 : 0.12
	};
	if (!ov) return [...ownItems(d, d.metric, p, true), night];
	// The chart's marks without their second lines (the app hides them too) and, when the
	// second metric brings guides, without the chart's own.
	const main = ownItems(d, d.metric, p, !guidesRight).filter(
		(i) => !['Running total', 'Gusts', 'Freezing level'].includes(i.label)
	);
	const extra: LegendItem[] =
		ov === 'precip'
			? [
					{ label: 'Snow', color: p.snow },
					{ label: 'Mixed', color: p.mix },
					{ label: 'Rain', color: p.rain }
				].filter((i) => !main.some((m) => m.label.startsWith(i.label)))
			: [{ label: METRIC_NAME[ov], color: colorOf(ov, p), line: 'solid' }];
	return [...main, ...extra, ...guideItems(ov, p), night];
}

/** The guides a metric brings: the freezing line, the elevations, the ratio's zones. */
function guideItems(m: Metric, p: Palette): LegendItem[] {
	if (m === 'temp') return [{ label: 'Freezing', color: p.text2, line: 'dashed' }];
	if (m === 'fl') return [{ label: 'This location’s elevations', color: p.text2, line: 'dashed' }];
	if (m === 'slr') return [{ label: 'Wet to dry snow', color: p.snow, alpha: 0.2 }];
	return [];
}

/** A metric's own key: its marks and, with `guides`, its reference lines. */
function ownItems(d: ForecastShare, m: Metric, p: Palette, guides: boolean): LegendItem[] {
	const c = converters(d.units);
	const g = guides && m !== 'slr' ? guideItems(m, p) : [];
	switch (m) {
		case 'precip':
			return [
				{ label: 'Snow', color: p.snow },
				{
					label: `Heavy: ${c.snowUnit === 'in' ? '6 in' : '15 cm'} or more in ${stepHours(d.range)} ${stepHours(d.range) === 1 ? 'hour' : 'hours'}`,
					color: p.heavy
				},
				{ label: 'Mixed', color: p.mix },
				{ label: `Rain (${c.waterUnit} of water)`, color: p.rain },
				{ label: 'Running total', color: p.text, line: 'solid' }
			];
		case 'temp':
			return [
				{
					label: stepHours(d.range) === 12 ? 'Highs and lows' : 'Temperature',
					color: p.temp,
					line: 'solid'
				},
				{ label: 'Range across models', color: p.temp, alpha: 0.2 },
				...g
			];
		case 'wind':
			return [
				{ label: 'Sustained wind', color: p.wind, line: 'solid' },
				{ label: 'Gusts', color: p.wind, line: 'dashed' }
			];
		case 'cloud':
			return [{ label: 'Cloud cover', color: p.cloud, alpha: 0.6 }];
		case 'fl':
			return [
				{ label: 'Snow level', color: p.level, line: 'solid' },
				{ label: 'Freezing level', color: p.level, line: 'dashed' },
				{ label: 'Range across models', color: p.level, alpha: 0.2 },
				...g
			];
		default:
			return [
				{ label: 'Snow ratio while snowing', color: p.ratio, line: 'solid' },
				{ label: 'If it snowed', color: p.ratio, line: 'dashed', alpha: 0.5 }
			];
	}
}

/** A metric's axis title. */
function unitWord(m: Metric, d: ForecastShare): string {
	const c = converters(d.units);
	return {
		precip: `Snow ${PER[stepHours(d.range)]} (${c.snowUnit})`,
		temp: `Temperature (${c.tempUnit})`,
		wind: `Wind (${c.speedUnit})`,
		cloud: 'Cloud cover (%)',
		fl: `Snow level (${c.heightUnit})`,
		slr: 'Snow-to-liquid ratio'
	}[m];
}

/** The chart itself: axes, night shading, day labels and the metric's marks; a second
 *  metric on its own right-hand scale, as on the app's chart. */
function drawChart(ctx: Ctx, r: Rect, d: ForecastShare, steps: Step[], p: Palette): void {
	const c = converters(d.units);
	const N = steps.length;
	const ov = second(d);
	const precip = d.metric === 'precip';
	const titleH = 34;
	const left = 88;
	const right = ov ? 76 : precip ? 64 : 12;
	const bottom = 62;
	const plot = {
		x: r.x + left,
		y: r.y + titleH + 10,
		w: r.w - left - right,
		h: r.h - titleH - 10 - bottom
	};
	const colW = plot.w / N;
	const xAt = (k: number) => plot.x + (k + 0.5) * colW;

	// Axis titles.
	font(ctx, 21, 600);
	text(ctx, unitWord(d.metric, d), r.x, r.y + 22, p.text2);
	if (ov) text(ctx, unitWord(ov, d), r.x + r.w, r.y + 22, colorOf(ov, p), 'right');
	else if (precip) text(ctx, `Total (${c.snowUnit})`, r.x + r.w, r.y + 22, p.text2, 'right');

	// Scale.
	const val = valueOf(d.metric, d.units);
	const vals = steps.map(val).filter((v): v is number => v !== null);
	const elevs = d.bands.map((b) => c.height(b.elev_m) ?? 0);
	let axis: { min: number; max: number; ticks: number[] };
	if (precip) axis = niceAxis(0, Math.max(d.units === 'imperial' ? 0.2 : 0.5, ...vals), 4);
	else if (d.metric === 'temp') {
		const spread = steps
			.flatMap((s) => [c.temp(s.tempLo), c.temp(s.tempHi)])
			.filter((v): v is number => v !== null);
		axis = niceAxis(
			Math.min(c.freezing, ...vals, ...spread) - 2,
			Math.max(c.freezing, ...vals, ...spread) + 2,
			4
		);
	} else if (d.metric === 'wind') {
		const g = steps.map((s) => c.speed(s.gust)).filter((v): v is number => v !== null);
		axis = niceAxis(0, Math.max(10, ...vals, ...g), 4);
	} else if (d.metric === 'fl') {
		const e = [...elevs];
		for (const s of steps)
			for (const v of [c.height(s.flLo), c.height(s.flHi), c.height(s.fl)])
				if (v !== null) e.push(v);
		axis = niceAxis(Math.min(...vals, ...e) * 0.9, Math.max(...vals, ...e) * 1.05, 4);
	} else if (d.metric === 'slr') axis = { min: 4, max: 20, ticks: [5, 8, 11, 14, 17, 20] };
	else axis = { min: 0, max: 100, ticks: [0, 25, 50, 75, 100] };
	const yAt = (v: number) => plot.y + plot.h - ((v - axis.min) / (axis.max - axis.min)) * plot.h;

	// The second metric's scale: its ticks on the left's gridlines (the ratio keeps its own).
	const ovVal = ov ? valueOf(ov, d.units) : () => null;
	let ovAxis = axis;
	if (ov) {
		const v = steps.map(ovVal).filter((x): x is number => x !== null);
		const n = d.metric === 'cloud' || d.metric === 'slr' ? 4 : axis.ticks.length - 1;
		if (ov === 'precip')
			ovAxis = fitAxis(0, Math.max(d.units === 'imperial' ? 0.2 : 0.5, ...v), n, true);
		else if (ov === 'temp')
			ovAxis = fitAxis(
				Math.min(c.freezing, ...v) - 2,
				Math.max(c.freezing, ...v) + 2,
				n,
				false,
				[1, 2, 3, 4, 5, 6, 8]
			);
		else if (ov === 'wind') ovAxis = fitAxis(0, Math.max(10, ...v), n, true);
		else if (ov === 'cloud') ovAxis = cloudAxis(n);
		else if (ov === 'slr') ovAxis = { min: 4, max: 20, ticks: [5, 8, 11, 14, 17, 20] };
		else {
			const e = [...v, ...elevs];
			ovAxis = e.length
				? fitAxis(Math.min(...e) * 0.95, Math.max(...e) * 1.03, n)
				: fitAxis(0, 1000, n, true);
		}
	}
	// Snow's scale stops just short of the plot's top, as in the app.
	const ovTop = precip ? 6 : 0;
	const yOv = (v: number) =>
		plot.y + plot.h - ((v - ovAxis.min) / (ovAxis.max - ovAxis.min)) * (plot.h - ovTop);

	// Whose guides show: a second metric with guides brings them, the chart's step aside.
	const guidesRight = ov === 'slr' || ov === 'fl' || ov === 'temp';
	const gm: Metric = guidesRight && ov ? ov : d.metric;
	const yG = guidesRight ? yOv : yAt;
	const gAxis = guidesRight ? ovAxis : axis;

	// Night shading (1 and 3 day views only, as in the app) and midnight lines.
	ctx.fillStyle = p.night;
	if (stepHours(d.range) < 6)
		steps.forEach((s, k) => {
			if (s.night) ctx.fillRect(plot.x + k * colW, plot.y, colW + 0.5, plot.h);
		});
	ctx.fillStyle = p.grid;
	for (let k = 1; k < N; k++)
		if (dateOf(steps[k].t) !== dateOf(steps[k - 1].t))
			ctx.fillRect(Math.round(plot.x + k * colW), plot.y, 1.5, plot.h);

	// Snow-ratio zones behind everything else (fainter as a second metric's).
	if (gm === 'slr') {
		const zones = [
			{ lo: 4, hi: 9.5, color: p.mix, a: 0.1 },
			{ lo: 9.5, hi: 12.5, color: p.snow, a: 0.07 },
			{ lo: 12.5, hi: 15.5, color: p.snow, a: 0.13 },
			{ lo: 15.5, hi: 20, color: p.snow, a: 0.2 }
		];
		for (const z of zones) {
			ctx.globalAlpha = z.a * (guidesRight ? 0.6 : 1);
			ctx.fillStyle = z.color;
			ctx.fillRect(plot.x, yG(z.hi), plot.w, yG(z.lo) - yG(z.hi));
		}
		ctx.globalAlpha = 1;
	}

	// Grid and left ticks; the second metric's ticks on the right, in its colour.
	font(ctx, 21, 400);
	for (const t of axis.ticks) {
		const y = yAt(t);
		ctx.fillStyle = p.grid;
		ctx.fillRect(plot.x, Math.round(y), plot.w, 1.5);
		text(ctx, tickLabel(t, d.metric, d.units), plot.x - 12, y, p.text3, 'right', 'middle');
	}
	if (ov)
		for (const t of ovAxis.ticks)
			text(
				ctx,
				tickLabel(t, ov, d.units, true),
				plot.x + plot.w + 12,
				yOv(t),
				colorOf(ov, p),
				'left',
				'middle'
			);

	// Day (or hour) labels under the plot.
	const labelY = plot.y + plot.h + 28;
	if (d.range === 1) {
		font(ctx, 20, 500);
		steps.forEach((s, k) => {
			const hr = Number(s.t.slice(11, 13));
			if (hr % 3 === 0) text(ctx, hourShort(hr), xAt(k), labelY, p.text2, 'center');
		});
		font(ctx, 20, 400);
		text(
			ctx,
			`${weekday(dateOf(steps[0].t))} ${monthDay(dateOf(steps[0].t))}`,
			plot.x,
			labelY + 26,
			p.text3
		);
	} else {
		let k0 = 0;
		for (let k = 1; k <= N; k++)
			if (k === N || dateOf(steps[k].t) !== dateOf(steps[k0].t)) {
				const w = (k - k0) * colW;
				const day = dateOf(steps[k0].t);
				const cx = plot.x + ((k0 + k) / 2) * colW;
				if (w >= 46) {
					font(ctx, w >= 70 ? 22 : 19, 600);
					text(ctx, weekday(day), cx, labelY, p.text2, 'center');
					font(ctx, 19, 400);
					text(
						ctx,
						w >= 70 ? monthDay(day) : day.slice(8).replace(/^0/, ''),
						cx,
						labelY + 24,
						p.text3,
						'center'
					);
				}
				k0 = k;
			}
	}

	ctx.lineJoin = 'round';
	ctx.lineCap = 'round';

	// Areas first: the snow bars (on whichever scale snow is), the model range, cloud.
	const bars = (yF: (v: number) => number) => {
		const barW = Math.max(3, colW * 0.68);
		const color = { snow: p.snow, heavy: p.heavy, mix: p.mix, rain: p.rain, none: p.snow };
		const rainIn = (s: Step) => c.water(s.rain * 10) ?? 0;
		const rainMax = Math.max(d.units === 'imperial' ? 0.1 : 2.5, ...steps.map(rainIn));
		steps.forEach((s, k) => {
			const v = c.snow(s.snow) ?? 0;
			const x = xAt(k) - barW / 2;
			if (v > 0.005 && s.kind !== 'rain') {
				const top = yF(v);
				fillRound(ctx, x, top, barW, plot.y + plot.h - top, Math.min(6, barW / 3), color[s.kind]);
			}
			if (s.kind === 'rain' && rainIn(s) >= (d.units === 'imperial' ? 0.01 : 0.2)) {
				const h = Math.max(5, (rainIn(s) / rainMax) * plot.h * 0.14);
				fillRound(ctx, x + barW * 0.2, plot.y + plot.h - h, barW * 0.6, h, 3, p.rain);
				if (colW >= 40) {
					font(ctx, 17, 600);
					text(
						ctx,
						rainIn(s).toFixed(c.waterDigits),
						xAt(k),
						plot.y + plot.h - h - 8,
						p.rain,
						'center'
					);
				}
			}
		});
	};
	if (ov === 'precip') {
		// Behind the chart's own marks, as in the app.
		ctx.globalAlpha = 0.85;
		bars(yOv);
		ctx.globalAlpha = 1;
	}
	if (precip) bars(yAt);
	else if (d.metric === 'temp')
		band(
			ctx,
			steps,
			xAt,
			(s) => c.temp(s.tempLo),
			(s) => c.temp(s.tempHi),
			yAt,
			p.temp
		);
	else if (d.metric === 'fl')
		band(
			ctx,
			steps,
			xAt,
			(s) => c.height(s.flLo),
			(s) => c.height(s.flHi),
			yAt,
			p.level
		);
	else if (d.metric === 'cloud') {
		const pts = steps.map((s, k) => pt(xAt(k), val(s), yAt));
		ctx.beginPath();
		let open = false;
		let lastX = 0;
		const base = yAt(0);
		pts.forEach((q) => {
			if (!q) return;
			if (!open) {
				ctx.moveTo(q.x, base);
				open = true;
			}
			ctx.lineTo(q.x, q.y);
			lastX = q.x;
		});
		if (open) {
			ctx.lineTo(lastX, base);
			ctx.closePath();
			ctx.globalAlpha = 0.45;
			ctx.fillStyle = p.cloud;
			ctx.fill();
			ctx.globalAlpha = 1;
		}
	}

	// The guides' reference lines, labels clear of both data lines.
	const mainPts = steps.map((s, k) => pt(xAt(k), val(s), yAt));
	const ovPts = ov && ov !== 'precip' ? steps.map((s, k) => pt(xAt(k), ovVal(s), yOv)) : [];
	const inG = (v: number) => v >= gAxis.min && v <= gAxis.max;
	const refs =
		gm === 'temp'
			? inG(c.freezing)
				? [{ label: `${c.freezing}${c.tempUnit}`, y: yG(c.freezing) }]
				: []
			: gm === 'fl'
				? d.bands.map((b) => ({
						label: `${b.label} ${elevation(b.elev_m, d.units)}`,
						y: yG(c.height(b.elev_m) ?? 0)
					}))
				: [];
	refLines(ctx, plot, refs, [mainPts, ovPts], p);

	// Lines.
	if (precip) {
		if (!ov) {
			// Running total on the right axis.
			const cum = niceAxis(0, Math.max(1, c.snow(steps[N - 1].cum) ?? 1), 4);
			const yC = (v: number) => plot.y + plot.h - (v / cum.max) * (plot.h - 6);
			font(ctx, 21, 400);
			for (const t of cum.ticks)
				text(ctx, String(t), plot.x + plot.w + 12, yC(t), p.text3, 'left', 'middle');
			line(
				ctx,
				steps.map((s, k) => ({ x: xAt(k), y: yC(c.snow(s.cum) ?? 0) })),
				p.text,
				4
			);
		}
	} else if (d.metric === 'temp') line(ctx, mainPts, p.temp, 5);
	else if (d.metric === 'fl') {
		if (!ov)
			line(
				ctx,
				steps.map((s, k) => pt(xAt(k), c.height(s.fl), yAt)),
				p.level,
				3.5,
				[10, 8],
				0.8
			);
		line(ctx, mainPts, p.level, 5);
	} else if (d.metric === 'wind') {
		if (!ov)
			line(
				ctx,
				steps.map((s, k) => pt(xAt(k), c.speed(s.gust), yAt)),
				p.wind,
				3.5,
				[10, 8],
				0.8
			);
		line(ctx, mainPts, p.wind, 5);
	} else if (d.metric === 'cloud') line(ctx, mainPts, p.cloud, 4);
	else {
		// Snow ratio: solid while snow falls, faint and dashed when it is only "if it snowed".
		line(ctx, mainPts, p.ratio, 3, [8, 7], 0.45);
		line(
			ctx,
			steps.map((s, k) => (s.snow > 0.05 ? mainPts[k] : null)),
			p.ratio,
			5
		);
	}
	// The second metric's line on top.
	if (ov && ov !== 'precip') line(ctx, ovPts, colorOf(ov, p), 4.5);

	// The far days' veils over the marks, from the hour each starts.
	const SH = stepHours(d.range);
	for (const h of veils(d, steps)) {
		const k = steps.findIndex((s) => s.i0 + SH > h);
		const x = k < 0 ? plot.x + plot.w : plot.x + (k + Math.max(0, (h - steps[k].i0) / SH)) * colW;
		ctx.globalAlpha = 0.45;
		ctx.fillStyle = p.surface;
		ctx.fillRect(x, plot.y, plot.x + plot.w - x, plot.h);
		ctx.globalAlpha = 1;
	}
}

function pt(x: number, v: number | null, yAt: (v: number) => number) {
	return v === null ? null : { x, y: yAt(v) };
}

/** A line through the points, broken at gaps. */
function line(
	ctx: Ctx,
	pts: ({ x: number; y: number } | null)[],
	color: string,
	width: number,
	dash: number[] = [],
	alpha = 1
): void {
	ctx.strokeStyle = color;
	ctx.lineWidth = width;
	ctx.setLineDash(dash);
	ctx.globalAlpha = alpha;
	ctx.beginPath();
	let open = false;
	for (const q of pts) {
		if (!q) {
			open = false;
			continue;
		}
		if (open) ctx.lineTo(q.x, q.y);
		else ctx.moveTo(q.x, q.y);
		open = true;
	}
	ctx.stroke();
	// A single isolated point still shows as a dot.
	pts.forEach((q, k) => {
		if (q && !pts[k - 1] && !pts[k + 1]) {
			ctx.beginPath();
			ctx.arc(q.x, q.y, width, 0, Math.PI * 2);
			ctx.fillStyle = color;
			ctx.fill();
		}
	});
	ctx.setLineDash([]);
	ctx.globalAlpha = 1;
}

/** The model range as a soft band. */
function band(
	ctx: Ctx,
	steps: Step[],
	xAt: (k: number) => number,
	lo: (s: Step) => number | null,
	hi: (s: Step) => number | null,
	yAt: (v: number) => number,
	color: string
): void {
	const ks = steps.map((s, k) => k).filter((k) => lo(steps[k]) !== null && hi(steps[k]) !== null);
	if (ks.length < 2) return;
	ctx.beginPath();
	ks.forEach((k, i) =>
		i ? ctx.lineTo(xAt(k), yAt(hi(steps[k])!)) : ctx.moveTo(xAt(k), yAt(hi(steps[k])!))
	);
	for (const k of [...ks].reverse()) ctx.lineTo(xAt(k), yAt(lo(steps[k])!));
	ctx.closePath();
	ctx.globalAlpha = 0.14;
	ctx.fillStyle = color;
	ctx.fill();
	ctx.globalAlpha = 1;
}

/**
 * Dashed reference lines with labels. Each label sits just above or below its line where
 * the data lines come least close (the right-hand end wins ties), nudged apart from the others.
 */
function refLines(
	ctx: Ctx,
	plot: Rect,
	refs: { label: string; y: number }[],
	lines: ({ x: number; y: number } | null)[][],
	p: Palette
): void {
	ctx.strokeStyle = p.text2;
	ctx.globalAlpha = 0.6;
	ctx.lineWidth = 2;
	ctx.setLineDash([9, 7]);
	for (const r of refs) {
		const y = Math.round(r.y);
		ctx.beginPath();
		ctx.moveTo(plot.x, y);
		ctx.lineTo(plot.x + plot.w, y);
		ctx.stroke();
	}
	ctx.setLineDash([]);
	ctx.globalAlpha = 1;

	font(ctx, 20, 600);
	const H = 30;
	// Each data line's height at x, joining its points.
	const polys = lines
		.map((l) => l.filter((q): q is { x: number; y: number } => q !== null))
		.filter((l) => l.length);
	const lineAt = (pts: { x: number; y: number }[], x: number) => {
		if (x < pts[0].x || x > pts[pts.length - 1].x) return null;
		for (let k = 1; k < pts.length; k++)
			if (x <= pts[k].x) {
				const a = pts[k - 1];
				const b = pts[k];
				return a.y + ((b.y - a.y) * (x - a.x)) / (b.x - a.x);
			}
		return pts[pts.length - 1].y;
	};
	const placed = refs.map((r) => {
		const w = ctx.measureText(r.label).width + 18;
		const line = r.y;
		let best = { x: plot.x + plot.w - w - 8, top: line - H - 4, gap: -1 };
		for (const top of [line - H - 4, line + 4]) {
			if (top < plot.y || top + H > plot.y + plot.h) continue;
			for (let x = plot.x + plot.w - w - 8; x >= plot.x + 8; x -= 12) {
				let gap = Infinity;
				for (let xx = x - 6; xx <= x + w + 6; xx += 6)
					for (const pts of polys) {
						const ly = lineAt(pts, xx);
						if (ly !== null)
							gap = Math.min(gap, ly < top ? top - ly : ly > top + H ? ly - top - H : 0);
					}
				if (gap > best.gap + 3) best = { x, top, gap };
			}
		}
		return { label: r.label, w, x: best.x, top: best.top };
	});
	placed.sort((a, b) => a.top - b.top);
	for (let k = 1; k < placed.length; k++)
		for (let j = 0; j < k; j++) {
			const a = placed[k];
			const b = placed[j];
			const apart = a.x >= b.x + b.w + 6 || b.x >= a.x + a.w + 6;
			if (!apart && a.top < b.top + H + 4) a.top = b.top + H + 4;
		}
	for (const q of placed) {
		ctx.globalAlpha = 0.92;
		fillRound(ctx, q.x, q.top, q.w, H, 8, p.surface);
		ctx.globalAlpha = 1;
		text(
			ctx,
			ellipsize(ctx, q.label, plot.w - 16),
			q.x + 9,
			q.top + H / 2 + 1,
			p.text2,
			'left',
			'middle'
		);
	}
}

/** A tick's label; `short` for the right scale, where heights read "12.5k" in both units. */
function tickLabel(v: number, metric: Metric, units: UnitSystem, short = false): string {
	if (metric === 'temp') return `${v}°`;
	if (metric === 'slr') return `${v}:1`;
	if (metric === 'cloud') return `${v}%`;
	if (metric === 'fl' && short)
		return v >= 1000 ? `${(v / 1000).toLocaleString('en-US')}k` : String(v);
	if (metric === 'fl')
		return units === 'imperial'
			? `${(v / 1000).toLocaleString('en-US')}k`
			: `${(v / 1000).toLocaleString('en-US')} km`;
	return String(v);
}

function hourShort(hr: number): string {
	if (hr === 0) return '12a';
	if (hr === 12) return '12p';
	return hr < 12 ? `${hr}a` : `${hr - 12}p`;
}
