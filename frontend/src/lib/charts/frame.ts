// The frame around a chart's plot: its days and their names, the time read in words, the
// strip's days, and how long a window of days may be. Shared by the forecast chart and
// Compare. Hours are indexes into the hourly times `t` (local ISO times); a window starts
// at hour `i0` and spans `span` hours.
import type { HourlyOut } from '../types.gen';
import { dateOf, hourLabel, hourOf, monthDay, weekday } from '../time';
import { buildSteps, stepHours, type Step } from './forecast';
import type { StripDay } from './LensStrip.svelte';

/** How big a chart's steps are, in words. */
export const RESOLUTION: Record<number, string> = {
	1: 'Hourly',
	3: 'Every 3 hours',
	6: 'Every 6 hours',
	12: 'Day and night'
};

/** Each day in view: its date, its first hour, and where it starts and ends (0–1). */
export interface DayCol {
	d: string;
	i: number;
	a: number;
	b: number;
}
export function dayColumns(t: string[], i0: number, span: number): DayCol[] {
	const out: DayCol[] = [];
	for (let i = i0; i < i0 + span && i < t.length; i++) {
		const d = dateOf(t[i]);
		const at = out[out.length - 1];
		if (at?.d === d) at.b = (i + 1 - i0) / span;
		else out.push({ d, i, a: (i - i0) / span, b: (i + 1 - i0) / span });
	}
	return out;
}

/** The midnights in view (0–1 across the plot). The plot and the day row draw them at the
 *  same spots, so a day reads as one column top to bottom. */
export function dayEdges(t: string[], i0: number, span: number): number[] {
	const out: number[] = [];
	for (let i = i0 + 1; i < i0 + span; i++)
		if (t[i] && hourOf(t[i]) === 0) out.push((i - i0) / span);
	return out;
}

let ctx: CanvasRenderingContext2D | null = null;
/** A canvas to measure text with (none in some test environments). */
export function textCtx(): CanvasRenderingContext2D | null {
	if (!ctx && typeof document !== 'undefined')
		ctx = document.createElement('canvas').getContext('2d');
	return ctx;
}
const textW = (str: string, font: string, perChar: number) => {
	if (!str) return 0;
	const m = textCtx();
	if (!m) return str.length * perChar;
	m.font = font;
	return m.measureText(str).width;
};

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
export interface DayLabel {
	key: string;
	x: number;
	a: string;
	b: string;
	day: boolean;
}
/**
 * The day row under the plot: each day's name at its left edge, held at the plot's edge
 * while the day runs on past it (as the strip slides), and dropped rather than overlap its
 * neighbour. Every name in the row takes the same form, the longest that fits a whole day:
 * "Thu 3", "Th 3", "T 3" or "3". On one day, hours fill in between. `today` is named so.
 */
export function dayLabels(
	t: string[],
	i0: number,
	span: number,
	plotW: number,
	today: string | null
): DayLabel[] {
	const out: DayLabel[] = [];
	if (!(plotW > 0) || !t.length || !(span > 0)) return out;
	const size = 12; // as .xaxis span
	const wB = (str: string) => textW(str, `600 ${size}px Inter, system-ui, sans-serif`, size * 0.62);
	const wR = (str: string) => textW(str, `400 ${size}px Inter, system-ui, sans-serif`, size * 0.56);
	const px = (i: number) => ((i - i0) / span) * plotW;
	const dayPx = (24 / span) * plotW;
	// How many letters of the weekday: 3, 2, 1 or none; the widest day and date decide.
	const letters = [3, 2, 1, 0].find(
		(n) => n === 0 || Math.max(...WEEKDAYS.map((w) => wB(w.slice(0, n)))) + wR(' 28') + 12 <= dayPx
	)!;
	const form = (d: string): [string, string] =>
		letters
			? [weekday(d).slice(0, letters), ` ${Number(d.slice(8))}`]
			: ['', String(Number(d.slice(8)))];
	const placed: { x: number; w: number }[] = [];
	const fits = (x: number, w: number) =>
		x >= 0 && x + w <= plotW + 0.5 && placed.every((p) => x + w + 6 <= p.x || x >= p.x + p.w + 6);
	for (const c of dayColumns(t, i0, span)) {
		const [a, b] = c.d === today && letters === 3 ? ['Today', ''] : form(c.d);
		const w = wB(a) + wR(b);
		const x = Math.min(Math.max(c.a * plotW + 5, 0), c.b * plotW - w - 5);
		if (!fits(x, w)) continue;
		placed.push({ x, w });
		out.push({ key: c.d, x, a, b, day: true });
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
}

/** "Fri Nov 6". */
export const dayName = (d: string) => `${weekday(d)} ${monthDay(d)}`;

/** A step's time in words: "Fri Nov 6 · Midnight–6 AM". */
export function stepWhen(st: Step, t: string[]): string {
	const d = dayName(dateOf(st.t));
	if (st.hours === 1) return `${d} · ${hourLabel(st.t)}`;
	if (st.hours === 12) return `${d} · ${st.night ? 'night, 6 PM–6 AM' : 'day, 6 AM–6 PM'}`;
	const end = t[st.i0 + st.hours];
	return `${d} · ${hourLabel(st.t)}–${end ? hourLabel(end) : ''}`;
}

/** A held stretch's times: "Fri 6 AM – Sat 6 PM". */
export function stretchWhen(first: Step, last: Step, t: string[]): string {
	const end = t[last.i0 + last.hours];
	const at = (x: string) => `${weekday(dateOf(x))} ${hourLabel(x)}`;
	return `${at(first.t)} – ${end ? at(end) : weekday(dateOf(last.t))}`;
}

/** The days a window shows: "Thu Nov 5 – Mon Nov 9", with its hours where it starts or
 *  ends inside a day. */
export function windowWhen(steps: Step[], t: string[]): string | null {
	const first = steps[0];
	const last = steps[steps.length - 1];
	if (!first || !last) return null;
	const end = t[last.i0 + last.hours];
	const d0 = dateOf(first.t);
	const d1 = first.hours === 12 ? dateOf(last.t) : dateOf(t[last.i0 + last.hours - 1] ?? last.t);
	const whole = first.hours === 12 || (hourOf(first.t) === 0 && (!end || hourOf(end) === 0));
	if (whole) return d0 === d1 ? dayName(d0) : `${dayName(d0)} – ${dayName(d1)}`;
	return `${dayName(d0)}, ${hourLabel(first.t)} – ${end ? `${weekday(dateOf(end))} ${hourLabel(end)}` : dayName(d1)}`;
}

/** Hours from the forecast's first at which it's less certain, then only a rough trend
 *  (the snapshot's `less_certain_from`). */
export const LESS_CERTAIN_H = 120;
export const ROUGH_TREND_H = 240;
/** "Less certain" or "Rough trend" for an hour that far out, else null. */
export const certaintyAt = (h: number): string | null =>
	h >= ROUGH_TREND_H ? 'Rough trend' : h >= LESS_CERTAIN_H ? 'Less certain' : null;

/** The strip's days, in strip hours (from the first day's midnight; `lead` is how much of
 *  that day had gone by the first hour). `amount` labels a day (its snow). */
export function stripDaysOf(
	t: string[],
	today: string | null,
	amount: (date: string) => string = () => ''
): StripDay[] {
	const lead = t.length ? hourOf(t[0]) : 0;
	const end = t.length + lead;
	const out: StripDay[] = [];
	t.forEach((x, i) => {
		if (i > 0 && dateOf(x) === dateOf(t[i - 1])) return;
		const d = dateOf(x);
		const prev = out[out.length - 1];
		const a = i === 0 ? 0 : i + lead;
		if (prev) prev.b = a;
		out.push({
			a,
			b: end,
			letter: weekday(d).slice(0, 1),
			num: String(Number(d.slice(8))),
			amount: amount(d),
			today: d === today
		});
	});
	return out;
}

/** How long a window of days may be, and where one may start and end (strip hours). */
export interface WindowLimits {
	/** Whole days for a window this many hours long, up to the longest the data fills. */
	daysFor: (hrs: number) => number;
	/** The first and last hour a window this long may show, at its own step size. */
	bounds: (hrs: number) => [number, number];
}
export function windowLimits(h: HourlyOut | null, maxDays: number): WindowLimits {
	const lead = h?.t.length ? hourOf(h.t[0]) : 0;
	const bySize = new Map(
		h ? [1, 3, 5, 10].map((r) => [stepHours(r), buildSteps(h, r, true)] as const) : []
	);
	const daysFor = (hrs: number) => Math.max(1, Math.min(maxDays, Math.round(hrs / 24)));
	return {
		daysFor,
		bounds(hrs) {
			const all = bySize.get(stepHours(daysFor(hrs))) ?? [];
			if (!all.length) return [lead, (h?.t.length ?? 0) + lead];
			const last = all[all.length - 1];
			return [all[0].i0 + lead, last.i0 + last.hours + lead];
		}
	};
}

/** "Rainy Pass trailhead" → "Rainy Pass": as few leading words as keep names apart. */
export const shortNames = (names: string[]) =>
	names.map((n) => {
		const words = n.split(/\s+/);
		for (let k = 1; k < words.length; k++) {
			const short = words.slice(0, k).join(' ');
			const clash = names.some((o) => o !== n && o.split(/\s+/).slice(0, k).join(' ') === short);
			if (!clash && short.length >= 4) return short;
		}
		return n;
	});
