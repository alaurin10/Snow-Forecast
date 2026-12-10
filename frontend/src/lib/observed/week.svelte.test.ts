// The Observed tab's "Last 7 days" chart (docs/OBSERVED-REDESIGN-PLAN.md, section 1).
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import whistler from '../fixtures/whistler.json';
import type { BandOut, HourlyOut, Snapshot } from '../types.gen';
import PastWeek from './PastWeek.svelte';
import { bins, runs, SLOTS, totals, weekOf } from './week';

afterEach(cleanup);

const snap = whistler as unknown as Snapshot;
const NOW = snap.now; // 2026-11-04T14:00-07:00
const OFF = NOW.slice(16);

/** `n` past hours ending the hour before now, snowing 1 cm an hour on the first day. */
function withPast(band: BandOut, n = 6 * 24 + 14): BandOut {
	const start = Date.parse(NOW) - n * 3600e3;
	const t = Array.from({ length: n }, (_, i) => {
		const d = new Date(start + i * 3600e3 - 7 * 3600e3);
		return d.toISOString().slice(0, 16) + OFF;
	});
	const col = (v: number | string | null) => Array(n).fill(v);
	const past = {
		...Object.fromEntries(Object.keys(band.hourly).map((k) => [k, col(null)])),
		t,
		snow_cm: t.map((x) => (x.startsWith('2026-10-29') ? 1 : 0)),
		rain_mm: t.map((x) => (x.startsWith('2026-11-02') ? 1 : 0)),
		temp_c: t.map((_, i) => (i % 24 < 12 ? -3 : 2)),
		wind_kmh: col(20),
		gust_kmh: col(40),
		wdir: col(225),
		cloud: col(50),
		is_day: t.map((x) => (Number(x.slice(11, 13)) >= 8 && Number(x.slice(11, 13)) < 17 ? 1 : 0)),
		snow_level_m: col(1200),
		ptype: col('snow')
	} as unknown as HourlyOut;
	return { ...band, past };
}

const band = withPast(snap.bands[1]);

describe('the week', () => {
	it('is seven whole days ending today, filled up to now', () => {
		const w = weekOf(band, NOW);
		expect(w.dates).toEqual([
			'2026-10-29',
			'2026-10-30',
			'2026-10-31',
			'2026-11-01',
			'2026-11-02',
			'2026-11-03',
			'2026-11-04'
		]);
		expect(w.hours).toHaveLength(SLOTS);
		expect(w.now).toBe(6 * 24 + 14);
		// Every hour up to now is filled (the hour holding now from the forecast).
		expect(w.hours.slice(0, w.now + 1).every((h) => h !== null)).toBe(true);
		expect(w.hours.slice(w.now + 1).every((h) => h === null)).toBe(true);
	});

	it('leaves a gap where the past is missing, and the axis where it was', () => {
		const short = withPast(snap.bands[1], 48);
		const w = weekOf(short, NOW);
		expect(w.hours.filter(Boolean).length).toBe(49);
		expect(w.hours[0]).toBeNull();
		expect(w.now).toBe(6 * 24 + 14);
	});

	it('totals the last 24 hours, 3 days and 7 days', () => {
		const w = weekOf(band, NOW);
		expect(totals(w, SLOTS).snow).toBe(24);
		expect(totals(w, 72).snow).toBe(0);
		expect(totals(w, 72).rain).toBe(24);
		expect(totals(w, 24).rain).toBe(0);
		const b = bins(w);
		expect(b).toHaveLength(28);
		expect(b[3].cum).toBe(24);
		expect(b.at(-1)!.cum).toBe(24);
	});

	it('splits a line at its gaps', () => {
		expect(runs([1, 2, null, 3, null, null, 4])).toEqual([
			[0, 1],
			[3, 3],
			[6, 6]
		]);
	});
});

describe('last 7 days', () => {
	it('shows four tiles, the dates, now and a readout at now', () => {
		const { container, getByRole } = render(PastWeek, { band, now: NOW, units: 'metric' });
		expect(getByRole('heading', { name: 'Last 7 days' })).toBeTruthy();
		const tiles = [...container.querySelectorAll('.tile')];
		expect(tiles.map((t) => t.querySelector('.tl')?.textContent)).toEqual([
			'24 h',
			'3 days',
			'7 days',
			'Ground'
		]);
		expect(tiles[2].querySelector('.tv')?.textContent).toBe('24 cm');
		expect(tiles[1].querySelector('.ts')?.textContent).toBe('24.0 mm rain');
		// Every tile keeps its rain line, empty or not.
		expect(tiles.every((t) => t.querySelector('.ts'))).toBe(true);
		const dates = [...container.querySelectorAll('.dates span')].map((s) => s.textContent?.trim());
		expect(dates).toHaveLength(7);
		expect(dates.at(-1)).toBe('Today 4');
		expect(container.querySelector('.rwhen')?.textContent).toBe('Now · 2 PM');
		expect((container.querySelector('.nowline') as HTMLElement).style.left).toBe('94.048%');
	});

	it('moves the read hour with the keys, never past now', async () => {
		const { container, getByRole } = render(PastWeek, { band, now: NOW, units: 'metric' });
		const plot = getByRole('slider');
		await fireEvent.keyDown(plot, { key: 'ArrowRight' });
		expect(container.querySelector('.rwhen')?.textContent).toBe('Now · 2 PM');
		await fireEvent.keyDown(plot, { key: 'ArrowLeft', shiftKey: true });
		expect(container.querySelector('.rwhen')?.textContent).toMatch(/^Tue .* · 2 PM$/);
		expect(container.querySelector('.rvals')?.textContent).toContain('% cloud');
		await fireEvent.keyDown(plot, { key: 'End' });
		expect(container.querySelector('.rwhen')?.textContent).toBe('Now · 2 PM');
	});

	it('keeps its tiles and dates without a past, as dashes', () => {
		const { container } = render(PastWeek, {
			band: { ...snap.bands[1], past: undefined },
			now: NOW,
			units: 'imperial'
		});
		expect(container.querySelectorAll('.tile')).toHaveLength(4);
		expect(container.querySelectorAll('.dates span')).toHaveLength(7);
		expect(container.querySelector('.tile:last-child .tv')?.textContent).toBe('–');
	});
});
