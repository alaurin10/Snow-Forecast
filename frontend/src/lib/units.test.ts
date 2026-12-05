import { describe, expect, it } from 'vitest';
import {
	cToF,
	cmToIn,
	converters,
	elevation,
	hpaToInHg,
	mToFt,
	mmToIn,
	pressure,
	pressureChange,
	snow,
	speed,
	temperature
} from './units';

describe('conversions', () => {
	it('converts snow, water, temperature, height and speed', () => {
		expect(cmToIn(2.54)).toBeCloseTo(1);
		expect(mmToIn(25.4)).toBeCloseTo(1);
		expect(cToF(0)).toBe(32);
		expect(cToF(-40)).toBe(-40);
		expect(mToFt(1000)).toBeCloseTo(3280.84);
	});
});

describe('formatting', () => {
	it('formats in both unit systems', () => {
		expect(snow(15.24, 'imperial')).toBe('6.0 in');
		expect(snow(15.24, 'metric')).toBe('15 cm');
		expect(temperature(-1, 'imperial')).toBe('30°F');
		expect(elevation(1800, 'imperial')).toBe('5,900 ft');
		expect(elevation(1800, 'metric')).toBe('1,800 m');
		expect(speed(50, 'imperial')).toBe('31 mph');
	});

	it('shows a dash for missing values', () => {
		expect(snow(null, 'imperial')).toBe('–');
		expect(temperature(null, 'metric')).toBe('–');
	});
});

describe('air pressure', () => {
	it('gives hPa, or inHg in imperial', () => {
		expect(hpaToInHg(1013.25)).toBeCloseTo(29.92, 2);
		expect(pressure(1016.4, 'metric')).toBe('1016 hPa');
		expect(pressure(1013.25, 'imperial')).toBe('29.92 inHg');
		expect(pressure(null, 'metric')).toBe('–');
	});

	it('signs a change, and calls a tiny one zero', () => {
		expect(pressureChange(3.4, 'metric')).toBe('+3 hPa');
		expect(pressureChange(-6, 'metric')).toBe('−6 hPa');
		expect(pressureChange(0.2, 'metric')).toBe('0 hPa');
		expect(pressureChange(-3.4, 'imperial')).toBe('−0.10 inHg');
	});

	it('converts for the charts', () => {
		const c = converters('imperial');
		expect(c.pressure(1000)).toBeCloseTo(29.53, 2);
		expect([c.pressureUnit, c.pressureDigits]).toEqual(['inHg', 2]);
		expect(converters('metric').pressure(1000)).toBe(1000);
	});
});
