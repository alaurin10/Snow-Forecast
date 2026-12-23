// The forecast chart's share image draws what the chart shows, a second metric included:
// its line in its colour on a right-hand scale, its guides, its key and a figure for it.
import { describe, expect, it } from 'vitest';
import whistler from '../fixtures/whistler.json';
import type { BandOut, Snapshot } from '../types.gen';
import { buildSteps, type Metric } from '../charts/forecast';
import { cardTitle, drawForecastCard, spanWords, type ForecastShare } from './forecastCard';
import type { Ctx, Palette } from './canvas';

const snap = whistler as unknown as Snapshot;
// Each colour is its palette name, so a stroke says which metric drew it.
const P = new Proxy({} as Palette, { get: (_t, k) => (k === 'dark' ? false : String(k)) });

/** A stand-in 2D context: records the text drawn and each stroke's colour and points. */
function fakeCtx() {
	const texts: { s: string; color: string; x: number; y: number }[] = [];
	const strokes: { color: string; points: number; dashed: boolean }[] = [];
	let points = 0;
	let dash: number[] = [];
	const state: Record<string, unknown> = { globalAlpha: 1, lineWidth: 1, strokeStyle: '#000' };
	const ctx = new Proxy(state, {
		get(t, k: string) {
			if (k in t) return t[k];
			if (k === 'measureText') return (s: string) => ({ width: s.length * 10 });
			if (k === 'fillText')
				return (s: string, x: number, y: number) =>
					texts.push({ s, color: String(t.fillStyle), x, y });
			if (k === 'setLineDash') return (d: number[]) => (dash = d);
			if (k === 'beginPath') return () => (points = 0);
			if (k === 'moveTo' || k === 'lineTo') return () => points++;
			if (k === 'stroke')
				return () =>
					strokes.push({ color: String(t.strokeStyle), points, dashed: dash.length > 0 });
			return () => {};
		},
		set(t, k: string, v) {
			t[k] = v;
			return true;
		}
	}) as unknown as Ctx;
	return { ctx, texts, strokes };
}

const bands = snap.bands as unknown as BandOut[];
const share = (metric: Metric, overlay: Metric | null = null): ForecastShare => ({
	name: 'Whistler',
	region: 'BC',
	band: bands[2],
	bands,
	units: 'metric',
	metric,
	overlay,
	range: 7,
	generatedAt: snap.generated_at
});
const draw = (metric: Metric, overlay: Metric | null = null) => {
	const f = fakeCtx();
	drawForecastCard(f.ctx, 'portrait', share(metric, overlay), P);
	return { ...f, all: f.texts.map((t) => t.s) };
};
const COLOR: Record<Metric, string> = {
	precip: 'snow',
	temp: 'temp',
	wind: 'wind',
	cloud: 'cloud',
	fl: 'level',
	slr: 'ratio'
};
/** The guides' dashed reference lines. */
const guides = (strokes: { color: string; dashed: boolean }[]) =>
	strokes.filter((s) => s.color === 'text2' && s.dashed).length;
const METRICS: Metric[] = ['precip', 'temp', 'wind', 'cloud', 'fl', 'slr'];

describe('the forecast share image', () => {
	it('names both metrics, here and in the file name', () => {
		expect(cardTitle({ metric: 'precip', overlay: null })).toBe('Snow and rain');
		expect(cardTitle({ metric: 'precip', overlay: 'temp' })).toBe('Snow and rain + Temperature');
		expect(cardTitle({ metric: 'temp', overlay: 'temp' })).toBe('Temperature');
		expect(draw('precip', 'temp').all).toContain('SNOW AND RAIN + TEMPERATURE · NEXT 7 DAYS');
	});

	it('with snow alone: the running total on the right', () => {
		const { all, strokes } = draw('precip');
		for (const w of ['Snow', 'Total', 'cm', 'Heavy', 'Mixed', 'Rain']) expect(all).toContain(w);
		expect(strokes.some((s) => s.color === 'temp')).toBe(false);
	});

	it('puts a second metric on the right in place of the snow total', () => {
		const { all, texts, strokes } = draw('precip', 'temp');
		expect(all).not.toContain('Total');
		// Each scale's metric over it: snow on the left, temperature on the right.
		const at = (s: string) => texts.find((t) => t.s === s)!;
		expect(at('Temp').y).toBe(at('Snow').y);
		expect(at('Temp').x).toBeGreaterThan(at('Snow').x + 500);
		expect(all).toContain('°C');
		// Its line, and its scale's ticks in its colour.
		expect(strokes.some((s) => s.color === 'temp' && !s.dashed && s.points > 10)).toBe(true);
		const right = texts.filter((t) => t.color === 'temp' && /^-?\d+°$/.test(t.s));
		expect(right.length).toBeGreaterThanOrEqual(3);
		// A figure for it, and its freezing line, named on the plot.
		expect(all).toContain('Warmest');
		expect(all).toContain('0°C');
		expect(guides(strokes)).toBe(1);
	});

	it('brings the second metric’s guides, and the chart’s own step aside', () => {
		// Temperature with the snow level: the elevations, not the freezing line.
		const t = draw('temp', 'fl');
		expect(t.all.some((s) => /^Peak 2,180 m$/.test(s))).toBe(true);
		expect(guides(t.strokes)).toBe(3);
		// Snow with the ratio: its zones in the key, its ticks on the right.
		const r = draw('precip', 'slr');
		expect(r.all).toContain('Wet–dry');
		for (const k of ['5:1', '11:1', '20:1']) expect(r.all).toContain(k);
		// Snow with wind: no guides at all.
		const w = draw('precip', 'wind');
		expect(w.all).not.toContain('Wet–dry');
		expect(guides(w.strokes)).toBe(0);
	});

	it('draws every pair', () => {
		for (const m of METRICS)
			for (const o of METRICS) {
				if (o === m) continue;
				const { all, strokes } = draw(m, o);
				expect(all).toContain(
					`${cardTitle({ metric: m, overlay: o })} · next 7 days`.toUpperCase()
				);
				if (o !== 'precip')
					expect(strokes.some((s) => s.color === COLOR[o] && !s.dashed && s.points > 1)).toBe(true);
				// The chart's own dashed second line steps aside (gusts, the freezing level).
				expect(strokes.some((s) => s.color === COLOR[m] && s.dashed && m !== 'slr')).toBe(false);
			}
	});

	it('names the marks on one line over the plot, none over another', () => {
		const words = ['Heavy', 'Mixed', 'Rain', 'Range', 'Gusts', 'Freezing', 'If it snowed'];
		for (const m of METRICS)
			for (const o of [null, ...METRICS])
				for (const range of [3, 15] as const) {
					if (o === m) continue;
					const f = fakeCtx();
					drawForecastCard(f.ctx, 'portrait', { ...share(m, o), range }, P);
					const y = f.texts.find((t) => t.s === 'Less certain' || t.s === 'Night')?.y;
					const line = f.texts
						.filter(
							(t) => t.y === y && [...words, 'Wet–dry', 'Night', 'Less certain'].includes(t.s)
						)
						.sort((a, b) => a.x - b.x);
					// Room for each word (10 px a letter) and the next mark.
					line.forEach((t, i) => {
						if (i) expect(t.x - line[i - 1].x).toBeGreaterThan(line[i - 1].s.length * 10 + 40);
					});
				}
	});

	it('shows the snow level as the chart does, the freezing level dashed', () => {
		const { all, strokes } = draw('fl');
		expect(all).toContain('SNOW LEVEL · NEXT 7 DAYS');
		expect(all).toContain('Freezing');
		expect(strokes.some((s) => s.color === 'level' && s.dashed)).toBe(true);
	});
});

describe('the forecast share image, as the chart is set', () => {
	// The chart moved to a day a week out on its timeline: one day of hourly steps.
	const all = buildSteps(bands[2].hourly, 1, true);
	// The snowiest whole day from 5 days out (so in the "Less certain" veil).
	const days = all
		.map((s, i) => i)
		.filter((i) => all[i].i0 >= 5 * 24 && all[i].t.slice(11, 13) === '00' && i + 24 <= all.length);
	const sum = (i: number) => all.slice(i, i + 24).reduce((a, s) => a + s.snow, 0);
	const k = days.reduce((b, i) => (sum(i) > sum(b) ? i : b), days[0]);
	const win = all.slice(k, k + 24);
	const at = (o: Partial<ForecastShare> = {}) => {
		const f = fakeCtx();
		drawForecastCard(f.ctx, 'portrait', { ...share('precip'), range: 1, ...o }, P);
		return { ...f, all: f.texts.map((t) => t.s) };
	};

	it('draws the window in view, named by its day', () => {
		const day = spanWords({ range: 1, fromNow: false }, win);
		expect(day).toMatch(/^[A-Z][a-z]{2} [A-Z][a-z]{2} \d+$/);
		const { all: texts } = at({ steps: win, fromNow: false });
		expect(texts).toContain(`SNOW AND RAIN · ${day}`.toUpperCase());
		expect(texts).toContain(day);
		// Not the first day's.
		const first = at();
		expect(first.all).toContain('SNOW AND RAIN · NEXT 24 HOURS');
		expect(first.all).not.toContain(day);
	});

	it('totals the snow in the window, not since now', () => {
		const inWin = win.reduce((a, s) => a + s.snow, 0);
		const { all: texts } = at({
			steps: win.map((s) => ({ ...s, cum: s.cum + 50 })),
			fromNow: false
		});
		expect(inWin).toBeGreaterThan(2);
		expect(texts).toContain(`${Math.round(inWin)} cm`);
	});

	it('veils the far days, as the chart does', () => {
		expect(at({ steps: win, fromNow: false }).all).toContain('Less certain');
		expect(at().all).not.toContain('Less certain');
		const cloud = fakeCtx();
		drawForecastCard(cloud.ctx, 'portrait', { ...share('cloud'), range: 1, steps: win }, P);
		expect(cloud.texts.map((t) => t.s)).not.toContain('Less certain');
	});

	it('names a window of several days by its first and last', () => {
		const three = all.slice(k, k + 72);
		expect(spanWords({ range: 3, fromNow: false }, three)).toMatch(/^\w+ \w+ \d+ – \w+ \w+ \d+$/);
		expect(spanWords({ range: 3, fromNow: true }, three)).toBe('next 3 days');
	});
});
