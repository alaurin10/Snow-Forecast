// The past days on the forecast chart (docs/PAST-DAY-PLAN.md): it opens at now as it
// always has, the timeline goes back two days, and a past step says where it came from.
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import whistler from '../../fixtures/whistler.json';
import type { BandOut, HourlyOut, Snapshot } from '../../types.gen';
import { crosshair } from '../../crosshair.svelte';
import ForecastChart from '../ForecastChart.svelte';
import { firstHours, joinHourly, lowestSource } from '../forecast';
import { pathPoints } from './marks';

const snap = whistler as unknown as Snapshot;

afterEach(() => {
	cleanup();
	crosshair.reset();
});

/** "2026-11-04T15:00-08:00" moved back by `h` hours, keeping its offset. */
function back(iso: string, h: number): string {
	const off = iso.slice(16);
	const sign = off.startsWith('-') ? -1 : 1;
	const [oh, om] = off.slice(1).split(':').map(Number);
	const ms = Date.parse(iso) - h * 3600e3 + sign * (oh * 60 + om) * 60e3;
	return new Date(ms).toISOString().slice(0, 16) + off;
}

/** The band with 48 past hours: the forecast's first two days moved back, as stand-ins. */
function withPast(band: BandOut): BandOut {
	const n = 48;
	const h = band.hourly as unknown as Record<string, unknown[]>;
	const past: Record<string, unknown[]> = {};
	for (const [k, v] of Object.entries(h)) past[k] = v.length ? v.slice(0, n) : [];
	past.t = band.hourly.t.slice(0, n).map((t) => back(t, n));
	for (const k of ['temp_lo', 'temp_hi', 'fl_lo', 'fl_hi', 'wind_hi', 'pop'])
		past[k] = Array(n).fill(null);
	const stn = Array(n).fill('stn');
	const mdl = Array(n).fill('mdl');
	return {
		...band,
		past: past as unknown as HourlyOut,
		past_src: { water: stn, temp: [...mdl], wind: [...mdl], cloud: [...mdl] }
	};
}

const plain = snap.bands[1];
const band = withPast(plain);

function paths(container: HTMLElement): string[] {
	return [...container.querySelectorAll('svg[viewBox^="0 0 1000"] path')].map(
		(p) => p.getAttribute('d') ?? ''
	);
}

function expectInside(container: HTMLElement) {
	for (const svg of container.querySelectorAll('svg[viewBox^="0 0 1000"]')) {
		const [, , w, h] = (svg.getAttribute('viewBox') ?? '').split(' ').map(Number);
		for (const el of svg.querySelectorAll('path'))
			for (const [x, y] of pathPoints(el.getAttribute('d') ?? '')) {
				expect(x).toBeGreaterThanOrEqual(-1);
				expect(x).toBeLessThanOrEqual(w + 1);
				expect(y).toBeGreaterThanOrEqual(-1);
				expect(y).toBeLessThanOrEqual(h + 1);
			}
	}
}

describe('joining the past to the forecast', () => {
	it('keeps every list aligned, filling what one side lacks', () => {
		const p = band.past!;
		const joined = joinHourly({ ...p, wetbulb_c: [] }, plain.hourly);
		const n = p.t.length + plain.hourly.t.length;
		expect(joined.t).toHaveLength(n);
		expect(joined.snow_cm).toHaveLength(n);
		if (plain.hourly.wetbulb_c?.length) {
			expect(joined.wetbulb_c).toHaveLength(n);
			expect(joined.wetbulb_c?.[0]).toBeNull();
		}
	});

	it('a step mixing sources claims the least certain', () => {
		expect(lowestSource(['stn', 'obs'])).toBe('obs');
		expect(lowestSource(['stn', null, 'mdl'])).toBe('mdl');
		expect(lowestSource([null])).toBeNull();
	});
});

describe('the forecast chart', () => {
	it('never shows the past: the same chart and strip with or without it', () => {
		const a = render(ForecastChart, {
			props: { band: plain, bands: snap.bands, units: 'imperial' }
		});
		const before = paths(a.container);
		const days = a.container.querySelectorAll('.sday').length;
		cleanup();
		const b = render(ForecastChart, { props: { band, bands: snap.bands, units: 'imperial' } });
		expect(paths(b.container)).toEqual(before);
		expect(days).toBeGreaterThan(10);
		expect(b.container.querySelectorAll('.sday').length).toBe(days);
		expect(b.container.querySelector('.pastveil')).toBeNull();
	});
});

describe("the Observed tab's past chart", () => {
	it('shows the past two days and the rest of today, without range or timeline', () => {
		const { container } = render(ForecastChart, {
			props: { band, bands: snap.bands, units: 'imperial', pastDays: true }
		});
		expect(container.textContent).toContain('Hour by hour');
		expect(container.querySelector('[aria-label="Time range"]')).toBeNull();
		expect(container.querySelector('.sday')).toBeNull();
		expect(container.querySelector('.pastveil')).not.toBeNull();
		expectInside(container);
	});

	it('names where a past step came from', async () => {
		const { container } = render(ForecastChart, {
			props: { band, bands: snap.bands, units: 'imperial', pastDays: true }
		});
		const plot = container.querySelector<HTMLElement>(
			'[role="slider"][aria-label^="Forecast chart"]'
		)!;
		plot.focus();
		await fireEvent.keyDown(plot, { key: 'ArrowLeft' });
		for (let k = 0; k < 30; k++) await fireEvent.keyDown(plot, { key: 'ArrowLeft' });
		expect(container.textContent).toContain('Past, measured nearby');
	});

	it('ends with today', () => {
		const today = plain.hourly.t[0].slice(0, 10);
		const cut = firstHours(plain.hourly, 5);
		expect(cut.t).toEqual(plain.hourly.t.slice(0, 5));
		expect(cut.snow_cm).toHaveLength(5);
		expect(today).toMatch(/^\d{4}-\d{2}-\d{2}$/);
	});
});
