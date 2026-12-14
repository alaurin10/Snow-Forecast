import { describe, expect, it } from 'vitest';
import {
	availableRanges,
	buildSteps,
	cloudAxis,
	fitAxis,
	niceAxis,
	pairedAxes,
	STEP,
	stepHours
} from './forecast';
import type { HourlyOut } from '../types.gen';

// 48 hours from Thu 1 PM; snow on Friday, rain for the first two hours.
function hourly(): HourlyOut {
	const n = 48;
	const t = Array.from({ length: n }, (_, i) => {
		const d = new Date(Date.UTC(2026, 10, 5, 13 + i));
		const pad = (x: number) => String(x).padStart(2, '0');
		return `2026-11-${pad(d.getUTCDate())}T${pad(d.getUTCHours())}:00-08:00`;
	});
	const hr = (i: number) => (13 + i) % 24;
	const fill = <T>(f: (i: number) => T) => Array.from({ length: n }, (_, i) => f(i));
	const friday = (i: number) => t[i].startsWith('2026-11-06');
	return {
		t,
		snow_cm: fill((i) => (friday(i) ? 1 : 0)),
		rain_mm: fill((i) => (i < 2 ? 2 : 0)),
		ptype: fill((i) => (i < 2 ? 'rain' : friday(i) ? 'snow' : 'none')),
		temp_c: fill((i) => -5 + (hr(i) > 6 && hr(i) < 18 ? 4 : 0)),
		wind_kmh: fill(() => 20),
		gust_kmh: fill((i) => 30 + i),
		wdir: fill(() => 225),
		cloud: fill(() => 80),
		fl_m: fill(() => 1500),
		is_day: fill((i) => (hr(i) >= 6 && hr(i) < 18 ? 1 : 0)),
		cloud_high: [],
		cloud_low: [],
		cloud_mid: [],
		fl_hi: [],
		fl_lo: [],
		pop: [],
		snow_level_m: [],
		swe_mm: [],
		temp_hi: [],
		temp_lo: [],
		visibility_m: [],
		water_mm: [],
		wcode: [],
		wind_hi: []
	};
}

describe('availableRanges', () => {
	it('offers only ranges the data covers', () => {
		expect(availableRanges(240)).toEqual([1, 3, 5, 10]);
		expect(availableRanges(48)).toEqual([1]);
	});
	it('offers 15 days once the data reaches about 14.5 days', () => {
		// Sixteen days of forecast (today and the next 15) end 15.0–15.9 days from now.
		expect(availableRanges(377)).toEqual([1, 3, 5, 10, 15]);
		expect(availableRanges(350)).toEqual([1, 3, 5, 10, 15]);
		expect(availableRanges(340)).toEqual([1, 3, 5, 10]);
	});
});

describe('stepHours', () => {
	it('matches the range buttons and fills the days between', () => {
		for (const r of [1, 3, 5, 10, 15]) expect(stepHours(r)).toBe(STEP[r]);
		expect([2, 4, 6, 7, 12].map(stepHours)).toEqual([3, 6, 12, 12, 12]);
	});
	it('builds a window of any whole number of days at its step size', () => {
		// Two days: 3-hour steps from 3 PM (the first clean boundary after 1 PM), 16 of them
		// once the data is long enough; here the 48 hours fit 15.
		const two = buildSteps(hourly(), 2);
		expect(two[0].hours).toBe(3);
		expect(two[0].t).toContain('T15:00');
		expect(two.length).toBe(15);
	});
});

describe('buildSteps', () => {
	it('runs 15 days to the end of the data', () => {
		// The 48 test hours start 1 PM: day and night halves from 6 PM, to the last whole one.
		const s = buildSteps(hourly(), 15);
		expect(s.map((x) => x.hours)).toEqual([12, 12, 12]);
		expect(s[0].t.slice(11, 13)).toBe('18');
	});
	it('uses hourly steps for one day', () => {
		const s = buildSteps(hourly(), 1);
		expect(s).toHaveLength(24);
		expect(s[0].kind).toBe('rain');
		// 2 mm of rain is 0.2 cm of water, shown as 2 cm of snow at 10:1.
		expect(s[0].rain).toBeCloseTo(0.2);
		expect(s[0].precip).toBeCloseTo(2);
	});
	it('starts 3-hour steps on a boundary', () => {
		const s = buildSteps(hourly(), 3);
		expect(s[0].t.slice(11, 13)).toBe('15');
		expect(s).toHaveLength(15);
		expect(s[0].hours).toBe(3);
	});
	it('colours a bar heavy only when that bar itself is 6+ in', () => {
		// Friday has 13 cm by noon on the hourly view, but no single hour is anywhere near 6 in.
		const s = buildSteps(hourly(), 1);
		const fri = s.filter((x) => x.t.startsWith('2026-11-06'));
		expect(fri.every((x) => x.kind === 'snow')).toBe(true);
		expect(s[s.length - 1].cum).toBeCloseTo(13);
		// 1.5 cm an hour: each hour is plain snow, but Friday's 12-hour day bar (18 cm) is heavy.
		const h = hourly();
		h.snow_cm = h.snow_cm.map((v) => (v ? 1.5 : 0));
		expect(buildSteps(h, 1).find((x) => x.t.startsWith('2026-11-06T08'))?.kind).toBe('snow');
		expect(buildSteps(h, 10).find((x) => x.t.startsWith('2026-11-06T06'))?.kind).toBe('heavy');
	});
	it('splits 10 days into day and night halves with highs and lows', () => {
		const s = buildSteps(hourly(), 10);
		expect(s.map((x) => x.t.slice(11, 13))).toEqual(['18', '06', '18']);
		expect(s.map((x) => x.tempKind)).toEqual(['low', 'high', 'low']);
		expect(s[1].temp).toBe(-1);
		expect(s[0].temp).toBe(-5);
	});
});

describe('model range and precipitation chance', () => {
	it('carries the temperature spread and the highest chance in each step', () => {
		const h = hourly();
		h.temp_lo = h.temp_c.map((v) => (v ?? 0) - 2);
		h.temp_hi = h.temp_c.map((v) => (v ?? 0) + 3);
		h.pop = h.t.map((_, i) => i);
		const s = buildSteps(h, 10);
		expect(s[1].tempKind).toBe('high');
		expect([s[1].tempLo, s[1].tempHi]).toEqual([-3, 2]);
		expect(s[0].pop).toBe(16);
	});
	it('averages cloud cover at each height', () => {
		const h = hourly();
		h.cloud_low = h.t.map(() => 90);
		h.cloud_mid = h.t.map((_, i) => (i % 2 ? 40 : 60));
		h.cloud_high = h.t.map(() => 10);
		const [s] = buildSteps(h, 1);
		expect([s.cloudLow, s.cloudMid, s.cloudHigh]).toEqual([90, 60, 10]);
		expect(buildSteps(h, 3)[0].cloudMid).toBeCloseTo(53.33, 1);
	});
});

describe('precipitation type', () => {
	it('gives each step one type and keeps orange for snow', () => {
		const h = hourly();
		// Friday: 1 cm of snow an hour; add 0.5 mm of rain an hour on Friday morning only.
		h.rain_mm = h.t.map((t) => (t.startsWith('2026-11-06T0') ? 0.5 : 0));
		const s = buildSteps(h, 1);
		const fri = s.filter((x) => x.t.startsWith('2026-11-06'));
		// 1 cm snow + 0.05 cm water (0.5 cm as snow) per hour: a third is rain, so mixed.
		expect(fri.filter((x) => x.t.slice(11, 12) === '0').every((x) => x.kind === 'mix')).toBe(true);
		expect(fri.filter((x) => x.t.slice(11, 12) === '1').every((x) => x.kind === 'snow')).toBe(true);
	});
});

describe('snow ratio', () => {
	it('averages the hourly ratio and leaves warm steps empty', () => {
		const h = hourly();
		h.slr = h.t.map((_, i) => (i < 6 ? null : i % 2 ? 11 : 14));
		const s = buildSteps(h, 3);
		expect(s[0].slr).toBeNull(); // hours 2–4: all warm
		expect(s[1].slr).toBeCloseTo(12.5, 1); // hours 5–7: one warm hour, then 14 and 11
		expect(s[2].slr).toBeCloseTo(13, 1);
	});
});

describe('niceAxis', () => {
	it('rounds to tidy ticks', () => {
		expect(niceAxis(0, 2.3)).toEqual({ min: 0, max: 2.5, ticks: [0, 0.5, 1, 1.5, 2, 2.5] });
		const a = niceAxis(14, 37);
		expect(a.min).toBeLessThanOrEqual(14);
		expect(a.max).toBeGreaterThanOrEqual(37);
	});
});

describe('buildSteps with every step', () => {
	it('runs to the end of the data when asked for every step', () => {
		const h = hourly();
		// 48 hours from 1 PM: a 1-day range is 24 hourly steps, but all 48 with `all`.
		expect(buildSteps(h, 1)).toHaveLength(24);
		const all = buildSteps(h, 1, true);
		expect(all).toHaveLength(48);
		// The first day of both is the same, running total included.
		expect(all.slice(0, 24)).toEqual(buildSteps(h, 1));
		expect(all[47].cum).toBeCloseTo(24);
	});
});

describe('snow level line', () => {
	it('averages the snow level per step, null without it', () => {
		const h = { ...hourly(), snow_level_m: Array.from({ length: 48 }, () => 1200) };
		expect(buildSteps(h, 1)[0].snowLevel).toBe(1200);
		expect(buildSteps(hourly(), 1)[0].snowLevel).toBeNull();
	});
});

describe('wet-bulb and freezing rain per step', () => {
	it('aggregates the wet-bulb and marks freezing rain over sleet', () => {
		const n = 48;
		const h = {
			...hourly(),
			wetbulb_c: Array.from({ length: n }, (_, i) => (i % 2 ? 1 : -1)),
			frz: Array.from({ length: n }, (_, i) =>
				i === 1 ? 'sleet' : i === 2 ? 'freezing_rain' : null
			)
		};
		const hourlySteps = buildSteps(h, 1);
		expect(hourlySteps[0].wetbulb).toBe(-1);
		expect(hourlySteps[1].frz).toBe('sleet');
		expect(hourlySteps[2].frz).toBe('freezing_rain');
		expect(buildSteps(hourly(), 1)[0].wetbulb).toBeNull();
		expect(buildSteps(hourly(), 1).some((s) => s.frz)).toBe(false);
	});
});

describe('pairedAxes', () => {
	it('fits both axes tightly with the same number of steps', () => {
		const [a, b] = pairedAxes(4.93, 30.9);
		expect(a.ticks.length).toBe(b.ticks.length);
		expect(a.max).toBeGreaterThanOrEqual(4.93);
		expect(b.max).toBeGreaterThanOrEqual(30.9);
		expect(b.max).toBeLessThan(40);
	});
	it('scales down for a small window', () => {
		const [a, b] = pairedAxes(0.98, 10.2);
		expect(a.max).toBe(1);
		expect(b.max).toBeLessThanOrEqual(12);
		expect(b.max).toBeGreaterThanOrEqual(10.2);
	});
	it('handles zero', () => {
		const [a, b] = pairedAxes(0, 0);
		expect(a.max).toBeGreaterThan(0);
		expect(b.max).toBeGreaterThan(0);
	});
});

describe('fitAxis', () => {
	const round = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8];
	const isRound = (step: number) => {
		const mag = 10 ** Math.floor(Math.log10(step) + 1e-9);
		return round.some((m) => Math.abs(m * mag - step) < 1e-6 * mag);
	};
	const cases: [number, number, number, boolean][] = [
		[18, 41, 4, false],
		[-12, 3, 4, false],
		[0, 37, 4, true],
		[0, 0.4, 3, true],
		[1600, 2900, 5, false],
		[4, 20, 6, false],
		[0, 100, 4, true]
	];
	it.each(cases)('[%d, %d] in %d steps (zero %s): covers it on round steps', (lo, hi, n, z) => {
		const a = fitAxis(lo, hi, n, z);
		expect(a.ticks).toHaveLength(n + 1);
		expect(a.min).toBeLessThanOrEqual(lo);
		expect(a.max).toBeGreaterThanOrEqual(hi);
		if (z) expect(a.min).toBe(0);
		expect(isRound(a.ticks[1] - a.ticks[0])).toBe(true);
		// Tight: one round step smaller wouldn't do.
		expect(a.max - a.min).toBeLessThan((hi - Math.min(lo, z ? 0 : lo)) * 2.6 + 1e-9);
	});
	it('handles a flat range', () => {
		const a = fitAxis(5, 5, 4);
		expect(a.max).toBeGreaterThan(a.min);
		expect(a.ticks).toHaveLength(5);
	});
});

describe('cloudAxis', () => {
	it('stays within 0–100%, on the left gridlines when they divide it evenly', () => {
		expect(cloudAxis(4).ticks).toEqual([0, 25, 50, 75, 100]);
		expect(cloudAxis(5).ticks).toEqual([0, 20, 40, 60, 80, 100]);
		for (const n of [3, 4, 5, 6]) expect(cloudAxis(n).max).toBe(100);
	});
});
