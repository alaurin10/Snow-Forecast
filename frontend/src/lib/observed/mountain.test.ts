// What the Observed tab may say about the resort: where each number was measured, and
// never a station's reading stretched to elevations it didn't measure.
import { describe, expect, it } from 'vitest';
import whistler from '../fixtures/whistler.json';
import crystal from '../fixtures/crystal.json';
import type { MountainStation, Snapshot } from '../types.gen';
import { day, roundhouse } from '../fixtures/mountain';
import {
	measuresSnow,
	mountainDays,
	mountainKind,
	mountainRead,
	stationFit,
	timelineStation
} from './mountain';
import { stormOf, stormSteps } from './read';

const bc = whistler as unknown as Snapshot;
const us = crystal as unknown as Snapshot;

/** Whistler - Nesters (659 m), the valley: precipitation and temperatures only. */
const nesters = (): MountainStation => ({
	band: 'base',
	id: '1100875',
	name: 'Whistler - Nesters',
	network: 'Environment Canada',
	elev_m: 659,
	daily: [
		day('2026-11-25', { precip_mm: 16.3, tmin_c: 0.6, tmax_c: 6.4 }),
		day('2026-11-26', { precip_mm: 32.8, tmin_c: 1.4, tmax_c: 6.6 }),
		day('2026-11-28', { precip_mm: 0, tmin_c: 0, tmax_c: 4.7 }),
		day('2026-11-29', { precip_mm: 4, tmin_c: -0.5, tmax_c: 4.4 })
	]
});

describe('whether the snow station speaks for the resort', () => {
	it('says Callaghan Creek is off the mountain, how far and how much lower', () => {
		const fit = stationFit(bc.snotel!, bc.bands, 'metric');
		expect(fit.onMountain).toBe(false);
		expect(fit.note).toBe(
			'Callaghan Creek is 14 km from the resort, 830 m below Roundhouse. It can rain there while it snows higher up.'
		);
	});

	it('takes a station near the resort and within its elevations', () => {
		expect(stationFit(us.snotel!, us.bands, 'metric')).toEqual({ onMountain: true, note: null });
	});

	it('leaves out a station far away even at the right height', () => {
		const far = { ...us.snotel!, distance_km: 25, elev_m: us.bands[1].elev_m };
		const fit = stationFit(far, us.bands, 'imperial');
		expect(fit.onMountain).toBe(false);
		expect(fit.note).toMatch(/16 mi from the resort\. What fell there can differ/);
	});

	it('never takes a station it can’t place for the resort', () => {
		const unknown = { ...bc.snotel!, name: null, elev_m: null, distance_km: null };
		expect(stationFit(unknown, bc.bands, 'metric')).toEqual({
			onMountain: false,
			note: 'Where 3A20P:BC:ASWS is against the resort isn’t known. What fell there can differ from the slopes.'
		});
	});

	it('leaves out a station close by but far below the base', () => {
		const low = { ...us.snotel!, distance_km: 3, elev_m: us.bands[0].elev_m - 400 };
		expect(stationFit(low, us.bands, 'metric').onMountain).toBe(false);
	});
});

describe('a day at a station on the mountain', () => {
	it('is what the observer recorded', () => {
		expect(mountainKind(day('d', { new_snow_cm: 41, rain_mm: 0 }))).toBe('snow');
		expect(mountainKind(day('d', { new_snow_cm: 5, rain_mm: 4 }))).toBe('mix');
		expect(mountainKind(day('d', { new_snow_cm: 0, rain_mm: 12 }))).toBe('rain');
		expect(mountainKind(day('d', { new_snow_cm: 0, rain_mm: 0 }))).toBe('dry');
		expect(mountainKind(day('d', {}))).toBeNull();
	});

	it('is told from the temperature only when it stayed on one side of freezing', () => {
		expect(mountainKind(day('d', { precip_mm: 16, tmin_c: 0.6, tmax_c: 6 }))).toBe('rain');
		expect(mountainKind(day('d', { precip_mm: 16, tmin_c: -8, tmax_c: -1 }))).toBe('snow');
		expect(mountainKind(day('d', { precip_mm: 4, tmin_c: -0.5, tmax_c: 4 }))).toBeNull();
		expect(mountainKind(day('d', { precip_mm: 0.2, tmin_c: 2, tmax_c: 5 }))).toBe('dry');
	});

	it('takes an observer’s water on a day with no snowfall as rain, not a sensor’s', () => {
		const d = day('d', { new_snow_cm: 0, precip_mm: 20 }); // Hyak, 1 Dec 2026
		expect(mountainKind(d, true)).toBe('rain');
		expect(mountainKind(d)).toBeNull(); // a depth sensor: rain or snow that settled
		// A dusting with the water: some of it was snow.
		expect(mountainKind(day('d', { new_snow_cm: 0.3, precip_mm: 1.3 }), true)).toBeNull();
	});
});

describe('a station on the mountain’s week', () => {
	it('adds up the snow, says there was no rain, and how deep it is', () => {
		const r = mountainRead(roundhouse(), '2026-12-03', 'metric');
		expect(r.latest).toBe('2026-12-01');
		expect(r.headline).toBe('56 cm of snow, no rain'); // 25 Nov … 1 Dec
		expect(r.week.map((c) => c.amount)).toEqual(['31', '8', '2', '0', '4', '9', '2']);
		expect(r.week[0].label).toBe('Wed: 31 cm of snow');
		expect(r.depth).toEqual({ cm: 101, date: '2026-12-01' });
		// Today's record never exists yet; yesterday's is late.
		expect(r.pending).toBe('Wed');
	});

	it('rounds as the rest of the tab does, in inches too', () => {
		const r = mountainRead(roundhouse(), '2026-12-03', 'imperial');
		expect(r.headline).toBe('22 in of snow, no rain');
		expect(r.week.map((c) => c.amount)).toEqual(['12', '3', '0.8', '0', '1.6', '4', '0.8']);
		expect(r.week[0].label).toBe('Wed: 12 in of snow');
	});

	it('shows a gap as a dash and never a zero', () => {
		const r = mountainRead(nesters(), '2026-11-30', 'metric');
		const cells = Object.fromEntries(r.week.map((c) => [c.date, c]));
		expect(cells['2026-11-27'].amount).toBe('–');
		expect(cells['2026-11-27'].kind).toBe('missing');
		expect(cells['2026-11-26'].kind).toBe('rain');
		expect(cells['2026-11-29'].kind).toBe('unsure');
		expect(cells['2026-11-29'].label).toBe('Sun: 4 mm of rain or snow');
		expect(r.headline).toBe('53 mm of rain or snow');
		expect(r.pending).toBeNull();
	});

	it('follows a station that measures snow, mid first, for the storm timeline', () => {
		expect(measuresSnow(nesters())).toBe(false);
		expect(timelineStation([nesters(), roundhouse()])?.id).toBe('1108906');
		expect(timelineStation([nesters()])).toBeNull();
	});

	it('steps through the storm as snow, and says nothing of days not yet published', () => {
		const days = mountainDays(roundhouse());
		const steps = stormSteps(days, stormOf(days, '2026-12-03'), '2026-12-03', 'metric', {
			water: false
		});
		// The latest storm: Sun 29 Nov to Tue 1 Dec (Sat 28 was dry), all snow.
		expect(steps.map((s) => [s.when, s.title, s.kind])).toEqual([
			['Sun', 'Wet snow', 'snow'],
			['Mon', 'Storm peak', 'snow'],
			['Tue', 'Snow', 'snow']
		]);
		// Nothing for Wed and Thu: the station hasn't published them, so no "Since".
		expect(steps.at(-1)!.when).toBe('Tue');
		expect(steps.flatMap((s) => s.chips).some((c) => c.includes('water'))).toBe(false);
	});
});
