// Share image of the Compare chart as it's set up in the app: the metric, band and days in
// view, each location's summary for those days on top, and the chart, together (each in its
// colour, snow as bars with the totals over them) or stacked (a plot each, in the forecast's
// colours), with the selected location picked out as on screen.
import {
	chartAxes,
	chartLines,
	levelOf,
	lineValues,
	LIFT_HOLD_KMH,
	METRIC_NAMES,
	summarizeSteps,
	summaryText,
	tickText,
	type Axis,
	type BandName,
	type CompareMetric,
	type Comparison,
	type SnowTotal,
	type Timeline,
	type Track,
	type Win
} from '../compare';
import type { Step } from '../charts/forecast';
import { converters, elevation, type UnitSystem } from '../units';
import { dateOf, hourOf, monthDay, weekday } from '../time';
import { NIGHT, type KeyMark, type KeyName } from '../charts/key';
import {
	barMarks,
	chartLegend,
	font,
	frame,
	madeAt,
	statRow,
	text,
	type ChartLegend,
	type Ctx,
	type Palette,
	type Rect,
	type Shape
} from './canvas';

export interface CompareShare {
	/** The group's name, or "Compare". */
	title: string;
	timeline: Timeline;
	cmp: Comparison;
	win: Win;
	units: UnitSystem;
	/** The location picked out (selected), if any. */
	selected: string | null;
	/** Each line colour (by slot), as the app shows it. */
	colors: string[];
	/** Snow as a running total from now, or from the window's first step. */
	total?: SnowTotal;
	/** Days shown, when the timeline has stretched the window past the comparison's own. */
	range?: number;
}

const BAND_WORD: Record<BandName, string> = { base: 'Base', mid: 'Mid', summit: 'Summit' };

/** What a location's number on top means, per metric. */
export const SUMMARY_WORDS: Record<CompareMetric, string> = {
	snow: 'Total snow over these days',
	temp: 'High and low over these days',
	wind: 'Top gust over these days',
	cloud: 'Average cloud cover over these days',
	fl: 'Lowest snow level over these days',
	slr: 'Average snow ratio while snowing'
};

/** The line colours the app is showing now (the theme's), by slot. */
export function compareColors(): string[] {
	const cs = getComputedStyle(document.documentElement);
	const fall = ['#4a8fe7', '#dd6b20', '#c2479f', '#5b3fb5'];
	return fall.map((f, i) => cs.getPropertyValue(`--cmp${i + 1}`).trim() || f);
}

/** "Sat Nov 7 – Mon Nov 9" for the days in view (one date when they're all one day). */
export function windowWords(steps: Step[]): string {
	if (!steps.length) return '';
	const day = (iso: string) => `${weekday(dateOf(iso))} ${monthDay(dateOf(iso))}`;
	const a = day(steps[0].t);
	const b = day(steps[steps.length - 1].t);
	return a === b ? a : `${a} – ${b}`;
}

export function drawCompareCard(ctx: Ctx, shape: Shape, d: CompareShare, p: Palette): void {
	const m = d.cmp.metric;
	const steps = d.timeline.slots.slice(d.win.off, d.win.off + d.win.n);
	const lines = chartLines(d.timeline, d.cmp);
	const days = d.range ?? d.cmp.range;
	const r = frame(
		ctx,
		shape,
		{
			eyebrow: `${METRIC_NAMES[m].long} · ${BAND_WORD[d.cmp.band]} · ${
				days === 1 ? '24 hours' : `${days} days`
			}`,
			title: d.title,
			subtitle: windowWords(steps),
			note: d.timeline.ref ? `Forecast from ${madeAt(d.timeline.ref.generatedAt)}` : ''
		},
		p
	);
	if (!lines.length || !steps.length) {
		font(ctx, 28, 400);
		text(ctx, 'No lines drawn in this comparison.', r.x, r.y + 40, p.text2);
		return;
	}
	// Each line on top: its name in its colour, its number for the days shown, its height.
	const used = statRow(
		ctx,
		r,
		lines.map(({ slot, track }) => ({
			label: track.name,
			value: summaryText(
				summarizeSteps(track.steps.slice(d.win.off, d.win.off + d.win.n)),
				m,
				d.units
			),
			sub: `${track.band.label} · ${elevation(track.band.elev_m, d.units)}`,
			color: d.colors[slot]
		})),
		p
	);
	font(ctx, 21, 400);
	text(ctx, SUMMARY_WORDS[m], r.x, r.y + used + 8, p.text3);
	const top = used + 36;
	drawChart(ctx, { x: r.x, y: r.y + top, w: r.w, h: r.h - top }, d, steps, p);
}

interface Pane {
	y: number;
	h: number;
	lines: { slot: number; track: Track }[];
}

/** The legend as the app's: each scale's metric over it, then the plot's other marks
 *  (`holds`: the lift-hold gust is on the scale).
 *  Together, a mark is grey: its colours are the locations'. */
function keyOf(d: CompareShare, steps: Step[], holds: boolean, p: Palette): ChartLegend {
	const m = d.cmp.metric;
	const c = converters(d.units);
	const stacked = d.cmp.view === 'stacked';
	/** Every mark of a location is drawn: its own plot, or it is picked. */
	const whole =
		stacked || chartLines(d.timeline, d.cmp).some(({ track }) => track.id === d.selected);
	const inked = stacked || (m === 'snow' && whole);
	const names: Record<CompareMetric, KeyName> = {
		snow: { kind: 'bar', color: p.snow, name: 'Snow', unit: c.snowUnit },
		temp: { kind: 'line', color: p.temp, name: 'Temp', unit: c.tempUnit },
		wind: { kind: 'line', color: p.wind, name: 'Gusts', unit: c.speedUnit },
		cloud: stacked
			? { kind: 'bar', color: p.cloud, name: 'Cloud' }
			: { kind: 'line', color: p.cloud, name: 'Cloud', unit: '%' },
		fl: { kind: 'line', color: p.level, name: 'Level', unit: c.heightUnit },
		slr: { kind: 'line', color: p.ratio, name: 'Ratio' }
	};
	const color = inked ? names[m].color : undefined;
	const marks: Record<CompareMetric, KeyMark[]> = {
		snow: whole ? barMarks(p) : [],
		temp: [{ kind: 'ref', label: 'Freezing' }],
		wind: [
			...(whole ? [{ kind: 'dash', color, label: 'Wind' } as const] : []),
			// Together, the line has its words on it.
			...(stacked && holds ? [{ kind: 'ref', label: 'Lift holds' } as const] : [])
		],
		cloud: [],
		fl: [
			...(whole ? [{ kind: 'dash', color, label: 'Freezing' } as const] : []),
			{ kind: stacked ? 'ref' : 'tick', label: 'Elevations' }
		],
		slr: [{ kind: 'zones', label: 'Wet–dry' }]
	};
	return {
		left: { ...names[m], color },
		right:
			m === 'snow'
				? { kind: 'line', color: stacked ? p.text : undefined, name: 'Total', unit: c.snowUnit }
				: null,
		marks: marks[m],
		shades: (steps[0]?.hours ?? 12) < 6 ? [NIGHT] : []
	};
}

function drawChart(ctx: Ctx, r: Rect, d: CompareShare, steps: Step[], p: Palette): void {
	const m = d.cmp.metric;
	const c = converters(d.units);
	const lines = chartLines(d.timeline, d.cmp);
	const stacked = d.cmp.view === 'stacked';
	/** A plot each shows cloud by height, as the forecast chart does. */
	const layers = stacked && m === 'cloud';
	const total = d.total ?? 'run';
	const N = steps.length;
	const axes = chartAxes(
		lines.map((l) => l.track),
		m,
		d.win,
		d.units,
		total
	);
	const hold = c.speed(LIFT_HOLD_KMH) ?? 0;
	const holds = hold <= axes.left.max;
	const keyH = chartLegend(ctx, r, keyOf(d, steps, holds, p), p);
	const left = 104;
	const right = m === 'snow' ? 74 : 18;
	const bottom = 62;
	const plot = {
		x: r.x + left,
		y: r.y + keyH,
		w: r.w - left - right,
		h: r.h - keyH - bottom
	};
	const colW = plot.w / N;
	const xAt = (k: number) => plot.x + (k + 0.5) * colW;
	// One plot for them all, or one each on the same scale.
	const GAP = 26;
	const paneH = stacked ? (plot.h - GAP * (lines.length - 1)) / lines.length : plot.h;
	const panes: Pane[] = stacked
		? lines.map((l, k) => ({ y: plot.y + k * (paneH + GAP), h: paneH, lines: [l] }))
		: [{ y: plot.y, h: plot.h, lines }];
	const scale = (a: Axis, q: Pane) => (v: number) =>
		Math.min(q.y + q.h, Math.max(q.y, q.y + q.h - ((v - a.min) / (a.max - a.min)) * q.h));
	/** The ticks a plot this tall has room for. */
	const thin = (a: Axis) => {
		const by = Math.max(1, Math.ceil(30 / (paneH / Math.max(1, a.ticks.length - 1))));
		return a.ticks.filter((_, k) => k % by === 0);
	};

	// Night shading (1 and 3 days, as in the app) and the lines between days.
	ctx.fillStyle = p.night;
	if ((steps[0]?.hours ?? 12) < 6)
		steps.forEach((s, k) => {
			if (s.night) ctx.fillRect(plot.x + k * colW, plot.y, colW + 0.5, plot.h);
		});
	ctx.fillStyle = p.grid;
	for (let k = 1; k < N; k++)
		if (dateOf(steps[k].t) !== dateOf(steps[k - 1].t))
			ctx.fillRect(Math.round(plot.x + k * colW), plot.y, 1.5, plot.h);

	const dash = (y: number) => {
		ctx.strokeStyle = p.text3;
		ctx.lineWidth = 2;
		ctx.setLineDash([8, 7]);
		ctx.beginPath();
		ctx.moveTo(plot.x, y);
		ctx.lineTo(plot.x + plot.w, y);
		ctx.stroke();
		ctx.setLineDash([]);
	};
	for (const q of panes) {
		const y = scale(axes.left, q);
		// Snow-ratio zones behind everything else.
		if (m === 'slr') {
			const zones = [
				{ lo: 4, hi: 9.5, color: p.mix, a: 0.1 },
				{ lo: 9.5, hi: 12.5, color: p.snow, a: 0.07 },
				{ lo: 12.5, hi: 15.5, color: p.snow, a: 0.13 },
				{ lo: 15.5, hi: 20, color: p.snow, a: 0.2 }
			];
			for (const z of zones) {
				ctx.globalAlpha = z.a;
				ctx.fillStyle = z.color;
				ctx.fillRect(plot.x, y(z.hi), plot.w, y(z.lo) - y(z.hi));
			}
			ctx.globalAlpha = 1;
		}
		// Grid and ticks.
		font(ctx, 21, 400);
		if (layers)
			['High', 'Mid', 'Low'].forEach((name, i) =>
				text(ctx, name, plot.x - 12, q.y + ((i + 0.5) * q.h) / 3, p.text3, 'right', 'middle')
			);
		for (const t of layers ? [] : thin(axes.left)) {
			ctx.fillStyle = p.grid;
			ctx.fillRect(plot.x, Math.round(y(t)), plot.w, 1.5);
			text(ctx, tickText(t, m, d.units), plot.x - 12, y(t), p.text3, 'right', 'middle');
		}
		if (axes.right) {
			const yr = scale(axes.right, q);
			for (const t of thin(axes.right))
				text(ctx, `${t}`, plot.x + plot.w + 12, yr(t), p.text3, 'left', 'middle');
		}
		// Reference lines: freezing, the lift-hold gust, and a plot's own elevation.
		const ref = (v: number, label: string) => {
			dash(y(v));
			if (stacked) return;
			font(ctx, 19, 500);
			text(ctx, label, plot.x + 8, y(v) - 10, p.text2);
		};
		if (m === 'temp') ref(c.freezing, `${c.freezing}°`);
		if (m === 'wind' && holds) ref(hold, 'Lift holds likely');
		// The snow level: its own elevation across a plot of its own; else each one's, a tick.
		if (m === 'fl')
			for (const { slot, track } of q.lines) {
				const at = y(c.height(track.band.elev_m) ?? 0);
				if (stacked) {
					dash(at);
					continue;
				}
				ctx.fillStyle = d.colors[slot];
				ctx.fillRect(plot.x + plot.w - 22, at - 3, 22, 6);
			}
	}

	// Day (or hour) labels under the plot.
	const labelY = plot.y + plot.h + 28;
	if ((steps[0]?.hours ?? 12) === 1) {
		font(ctx, 20, 500);
		steps.forEach((s, k) => {
			const hr = hourOf(s.t);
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

	// --- The marks ---
	const sel = d.selected && lines.some((l) => l.track.id === d.selected) ? d.selected : null;
	const alphaOf = (id: string) => (sel && id !== sel ? 0.28 : 1);
	ctx.lineJoin = 'round';
	ctx.lineCap = 'round';
	const poly = (
		vals: (number | null)[],
		y: (v: number) => number,
		color: string,
		width: number,
		dashes: number[] = []
	) => {
		ctx.strokeStyle = color;
		ctx.lineWidth = width;
		ctx.setLineDash(dashes);
		ctx.beginPath();
		let pen = false;
		vals.forEach((v, k) => {
			if (v === null) {
				pen = false;
				return;
			}
			if (pen) ctx.lineTo(xAt(k), y(v));
			else ctx.moveTo(xAt(k), y(v));
			pen = true;
		});
		ctx.stroke();
		ctx.setLineDash([]);
	};
	const KIND = { snow: p.snow, heavy: p.heavy, mix: p.mix, rain: p.rain, none: p.snow };
	/** One location's bars by kind, the whole step wide, as the forecast chart's. */
	const bars = (st: (Step | null)[], q: Pane) => {
		const y = scale(axes.left, q);
		const most = Math.max(
			2.5,
			...lines.flatMap((l) => inView(l.track).map((s) => (s?.rain ?? 0) * 10))
		);
		st.forEach((s, k) => {
			if (!s || s.kind === 'none') return;
			const rain = s.kind === 'rain';
			if (rain && s.rain * 10 < 0.2) return;
			const h = rain
				? Math.max(5, ((s.rain * 10) / most) * q.h * 0.12)
				: q.y + q.h - y(c.snow(s.snow) ?? 0);
			const w = colW * (rain ? 0.5 : 0.72);
			ctx.fillStyle = KIND[s.kind];
			ctx.fillRect(xAt(k) - w / 2, q.y + q.h - h, w, h);
		});
	};
	const inView = (t: Track) => t.steps.slice(d.win.off, d.win.off + d.win.n);

	for (const q of panes) {
		const y = scale(axes.left, q);
		// The selected location's line goes on top.
		const order = [...q.lines].sort(
			(a, b) => Number(a.track.id === sel) - Number(b.track.id === sel)
		);
		if (m === 'snow') {
			if (stacked) {
				ctx.globalAlpha = alphaOf(q.lines[0].track.id);
				bars(inView(q.lines[0].track), q);
			} else if (sel) bars(inView(order[order.length - 1].track), q);
			else {
				const n = q.lines.length;
				const group = colW * (n > 1 ? 0.84 : 0.72);
				q.lines.forEach(({ slot, track }, i) => {
					ctx.fillStyle = d.colors[slot];
					inView(track).forEach((s, k) => {
						const top = y((s && c.snow(s.snow)) ?? 0);
						if (q.y + q.h - top < 0.5) return;
						ctx.fillRect(
							xAt(k) - group / 2 + (i * group) / n,
							top,
							(group / n) * 0.88,
							q.y + q.h - top
						);
					});
				});
			}
		}
		for (const { slot, track } of order) {
			const st = inView(track);
			ctx.globalAlpha = alphaOf(track.id);
			if (layers) {
				// By height: three lanes, each as thick as its cover.
				ctx.fillStyle = p.cloud;
				(['cloudHigh', 'cloudMid', 'cloudLow'] as const).forEach((key, i) => {
					const lane = q.h / 3;
					const mid = q.y + (i + 0.5) * lane;
					st.forEach((s, k) => {
						const h = ((s?.[key] ?? 0) / 100) * (lane - 4);
						ctx.fillRect(plot.x + k * colW, mid - h / 2, colW + 0.5, h);
					});
				});
				continue;
			}
			const full = stacked || track.id === sel;
			const ink = stacked
				? {
						snow: p.text,
						temp: p.temp,
						wind: p.wind,
						cloud: p.cloud,
						fl: p.level,
						slr: p.ratio
					}[m]
				: d.colors[slot];
			// Beside its line, sustained wind and the freezing level, dashed.
			if (full && m === 'wind')
				poly(
					st.map((s) => (s ? c.speed(s.wind) : null)),
					y,
					ink,
					3,
					[10, 8]
				);
			if (full && m === 'fl')
				poly(
					st.map((s) => (s && levelOf(s) !== null ? c.height(s.fl) : null)),
					y,
					ink,
					3,
					[10, 8]
				);
			poly(
				lineValues(track, m, d.win, d.units, total),
				axes.right ? scale(axes.right, q) : y,
				ink,
				track.id === sel ? 7 : 4.5
			);
		}
		ctx.globalAlpha = 1;
		// Whose plot it is.
		if (stacked) {
			const { slot, track } = q.lines[0];
			font(ctx, 20, 600);
			ctx.globalAlpha = 0.85;
			ctx.fillStyle = p.surface;
			ctx.fillRect(plot.x + 2, q.y + 2, 26 + ctx.measureText(track.name).width, 28);
			ctx.globalAlpha = 1;
			ctx.fillStyle = d.colors[slot];
			ctx.fillRect(plot.x + 8, q.y + 6, 6, 20);
			text(ctx, track.name, plot.x + 22, q.y + 23, p.text);
		}
	}
}

function hourShort(hr: number): string {
	if (hr === 0) return '12a';
	if (hr === 12) return '12p';
	return hr < 12 ? `${hr}a` : `${hr - 12}p`;
}
