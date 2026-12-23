// The shared frame and marks (frame.ts, marks.ts): days, their names, the words for a
// time, and the paths the forecast chart and Compare both draw.
import { describe, expect, it } from 'vitest';
import { buildSteps, type Step } from './forecast';
import {
	certaintyAt,
	dayColumns,
	dayEdges,
	dayLabels,
	shortNames,
	stepWhen,
	stretchWhen,
	stripDaysOf,
	windowLimits,
	windowWhen
} from './frame';
import {
	coverBand,
	linePath,
	nightPath,
	rainBars,
	rainBox,
	rangeBand,
	ratioLines,
	snowBars
} from './marks';
import whistler from '../fixtures/whistler.json';
import type { Snapshot } from '../types.gen';

/** Hourly times from 6 PM on 4 Nov. */
const t = Array.from({ length: 24 * 6 }, (_, i) => {
	const d = new Date(Date.UTC(2026, 10, 4, 18 + i));
	return `${d.toISOString().slice(0, 16)}-08:00`;
});
const step = (o: Partial<Step>) =>
	({
		i0: 0,
		t: t[0],
		hours: 6,
		night: false,
		kind: 'none',
		snow: 0,
		rain: 0,
		slr: null,
		...o
	}) as Step;

describe('frame', () => {
	it('gives each day in view its column, meeting at the midnights', () => {
		const cols = dayColumns(t, 0, 48);
		expect(cols.map((c) => c.d)).toEqual(['2026-11-04', '2026-11-05', '2026-11-06']);
		expect(cols[0].a).toBe(0);
		expect(cols.at(-1)!.b).toBe(1);
		expect(cols.slice(1).map((c) => c.a)).toEqual(dayEdges(t, 0, 48));
	});

	it('names days without overlap, shorter where they are narrow, with hours on one day', () => {
		const wide = dayLabels(t, 0, 120, 900, '2026-11-04');
		expect(wide.some((l) => l.a === 'Thu' && l.b === ' 5')).toBe(true);
		expect(dayLabels(t, 6, 24, 600, null).some((l) => !l.day && /AM|PM/.test(l.b))).toBe(true);
		// Too narrow for any letters: the dates alone.
		expect(dayLabels(t, 0, 120, 130, null).every((l) => l.a === '')).toBe(true);
		expect(dayLabels(t, 0, 120, 0, null)).toEqual([]);
	});

	it('says a step, a stretch and a window in words', () => {
		const s6 = step({ i0: 6, t: t[6] });
		expect(stepWhen(s6, t)).toBe('Thu Nov 5 · Midnight–6 AM');
		expect(stepWhen({ ...s6, hours: 12, night: true }, t)).toMatch(/night/);
		expect(stretchWhen(s6, step({ i0: 12, t: t[12] }), t)).toBe('Thu Midnight – Thu Noon');
		expect(windowWhen([s6, step({ i0: 24, t: t[24] })], t)).toBe('Thu Nov 5');
		expect(windowWhen([step({}), s6], t)).toBe('Wed Nov 4, 6 PM – Thu 6 AM');
		expect(windowWhen([], t)).toBeNull();
	});

	it('is less certain from 5 days out and a rough trend from 10', () => {
		expect([119, 120, 239, 240].map(certaintyAt)).toEqual([
			null,
			'Less certain',
			'Less certain',
			'Rough trend'
		]);
	});

	it('lays the strip out from the first midnight', () => {
		const days = stripDaysOf(t, '2026-11-04', (d) => d.slice(8));
		expect(days[0]).toMatchObject({
			a: 0,
			b: 24,
			letter: 'W',
			num: '4',
			amount: '04',
			today: true
		});
		expect(days.at(-1)!.b).toBe(t.length + 18);
	});

	it('keeps a window inside the steps of its own size', () => {
		const h = (whistler as unknown as Snapshot).bands[1].hourly;
		const { daysFor, bounds } = windowLimits(h, 10);
		expect([daysFor(1), daysFor(50), daysFor(9999)]).toEqual([1, 2, 10]);
		for (const hrs of [24, 72, 120, 240]) {
			const [a, b] = bounds(hrs);
			expect(b).toBeGreaterThan(a);
		}
		expect(windowLimits(null, 5).bounds(24)).toEqual([0, 0]);
	});

	it('shortens names only as far as they stay apart', () => {
		expect(shortNames(['Crystal Mountain', 'Mount Baker', 'Mount Hood'])).toEqual([
			'Crystal',
			'Mount Baker',
			'Mount Hood'
		]);
	});
});

describe('marks', () => {
	const y = (v: number) => 300 - v;
	const steps = [
		step({ kind: 'snow', snow: 10, slr: 10 }),
		step({ kind: 'rain', rain: 1 }),
		step({ kind: 'mix', snow: 4, slr: 8 }),
		step({ kind: 'none', slr: 12 }),
		step({ kind: 'none', slr: 13 })
	];

	it('breaks a line where a step is missing or has no value', () => {
		expect(linePath([steps[0], null, steps[2], steps[3]], (s) => s.slr, y, 100)).toBe(
			'M50.0 290.0M250.0 292.0L350.0 288.0'
		);
	});

	it('draws snow by kind on the baseline, and rain apart from it', () => {
		const b = snowBars(steps, (s) => s.snow, y, 100, 300);
		expect(b).toEqual({
			snow: 'M14.00 290.0h72.00V300h-72.00z',
			heavy: '',
			mix: 'M214.00 296.0h72.00V300h-72.00z'
		});
		const r = rainBars(steps, (s) => (s.kind === 'rain' ? 12 : null), 100, 300);
		expect(r).toBe(`M${rainBox(1, 100).x.toFixed(2)} 288.0h50.00V300h-50.00z`);
	});

	it('draws the ratio solid where it snows, faint where it would be', () => {
		const { solid, dry } = ratioLines(steps, y, 100);
		expect(solid.match(/M/g)).toHaveLength(1);
		expect(dry.match(/M/g)).toHaveLength(1);
	});

	it('needs two steps for a range, and closes its shapes', () => {
		const lo = (s: Step) => s.snow;
		const hi = (s: Step) => s.snow + 5;
		expect(rangeBand(steps.slice(0, 1), lo, hi, y, 100)).toBe('');
		expect(rangeBand(steps, lo, hi, y, 100)).toMatch(/^M.*Z$/);
		expect(coverBand(steps, () => 50, 0, 100, 200)).toMatch(/^M0\.0 .*Z$/);
	});

	it('shades nights only where steps are hours', () => {
		const night = (hours: number) => nightPath([step({ hours, night: true })], 100, 300);
		expect(night(1)).not.toBe('');
		expect(night(6)).toBe('');
	});
});
