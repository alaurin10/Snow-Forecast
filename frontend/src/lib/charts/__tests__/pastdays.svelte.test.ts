// The past days on the forecast chart (docs/PAST-DAY-PLAN.md): it opens at now as it
// always has, the timeline goes back two days, and a past step says where it came from.
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import whistler from '../../fixtures/whistler.json';
import type { BandOut, HourlyOut, Snapshot } from '../../types.gen';
import { crosshair } from '../../crosshair.svelte';
import { prefs } from '../../prefs.svelte';
import ForecastChart from '../ForecastChart.svelte';
import { joinHourly, lowestSource } from '../forecast';
import { pathPoints } from './marks';

const snap = whistler as unknown as Snapshot;

afterEach(() => {
	cleanup();
	crosshair.reset();
	prefs.setShowPast(true);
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

describe('the forecast chart with past days', () => {
	it('opens at now, exactly as it does without them', () => {
		const a = render(ForecastChart, {
			props: { band: plain, bands: snap.bands, units: 'imperial' }
		});
		const before = paths(a.container);
		cleanup();
		const b = render(ForecastChart, { props: { band, bands: snap.bands, units: 'imperial' } });
		expect(paths(b.container)).toEqual(before);
		expect(b.container.querySelector('.pastveil')).toBeNull();
	});

	it('the timeline has the two past days first, in its own format', () => {
		const a = render(ForecastChart, {
			props: { band: plain, bands: snap.bands, units: 'imperial' }
		});
		const n = a.container.querySelectorAll('.tlday').length;
		cleanup();
		const { container } = render(ForecastChart, {
			props: { band, bands: snap.bands, units: 'imperial' }
		});
		expect(container.querySelectorAll('.tlday').length).toBe(n + 2);
		// It opens at now: a day earlier is there to go to.
		const earlier = container.querySelector<HTMLButtonElement>('[aria-label="One day earlier"]');
		expect(earlier?.disabled).toBe(false);
	});

	it('going back shows the past veil, keeps every mark inside, and names the source', async () => {
		const { container } = render(ForecastChart, {
			props: { band, bands: snap.bands, units: 'imperial', range: 3 }
		});
		const earlier = container.querySelector<HTMLButtonElement>('[aria-label="One day earlier"]')!;
		await fireEvent.click(earlier);
		await fireEvent.click(earlier);
		expect(container.querySelector('.pastveil')).not.toBeNull();
		expectInside(container);
		// The window starts in the past: the readout of its first step says so.
		const plot = container.querySelector<HTMLElement>(
			'[role="slider"][aria-label^="Forecast chart"]'
		)!;
		plot.focus();
		await fireEvent.keyDown(plot, { key: 'Home' });
		expect(container.textContent).toContain('Past, measured nearby');
	});

	it('hidden in Settings, the chart and timeline are as before', () => {
		prefs.setShowPast(false);
		const a = render(ForecastChart, { props: { band, bands: snap.bands, units: 'imperial' } });
		const n = a.container.querySelectorAll('.tlday').length;
		const earlier = a.container.querySelector<HTMLButtonElement>('[aria-label="One day earlier"]');
		expect(earlier?.disabled).toBe(true);
		cleanup();
		prefs.setShowPast(true);
		const b = render(ForecastChart, { props: { band, bands: snap.bands, units: 'imperial' } });
		expect(b.container.querySelectorAll('.tlday').length).toBe(n + 2);
	});
});
