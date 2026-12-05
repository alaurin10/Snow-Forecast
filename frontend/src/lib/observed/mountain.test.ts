// What the Observed tab may say about the resort: where each number was measured, and
// never a station's reading stretched to elevations it didn't measure.
import { describe, expect, it } from 'vitest';
import whistler from '../fixtures/whistler.json';
import crystal from '../fixtures/crystal.json';
import type { Snapshot } from '../types.gen';
import { day } from '../fixtures/mountain';
import { mountainKind, stationFit } from './mountain';

const bc = whistler as unknown as Snapshot;
const us = crystal as unknown as Snapshot;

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
