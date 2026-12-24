// The Ocean temperature layer: its two views, their keys and colours.
import { describe, expect, it } from 'vitest';
import { cellsKey } from './legend';
import { OCEAN_SCALES } from './precip/totalgl';
import {
	anomalyTick,
	seaRef,
	signed,
	WEATHER_CHOICES,
	WEATHER_WORDS,
	weatherView
} from './weather';
import { MAP_WEATHER } from '../prefs.svelte';
import type { Timeline } from '../radar';

const bounds = [
	[-80, -180],
	[85, 180]
];
const day = (d: number) => Date.UTC(2026, 11, d, 12) / 1000;
const at = (name: string, d: number) => ({ t: day(d), file: `${name}.bin`, data: `${name}.bin` });
const tl = {
	layers: {
		sst: [at('ss20', 20), at('ss21', 21)],
		widesst: [{ ...at('sw21', 21), bounds }],
		sstanom: [at('sa19', 19)],
		widesstanom: [{ ...at('sx19', 19), bounds }]
	}
} as unknown as Timeline;

describe('the ocean temperature layer', () => {
	it('is a choice of its own', () => {
		expect(MAP_WEATHER).toContain('ocean');
		expect(WEATHER_CHOICES.map((c) => c.id)).toContain('ocean');
		expect(WEATHER_WORDS.ocean).toBe('the ocean temperature');
	});

	it("draws each view's newest day, over the region and the world", () => {
		expect(seaRef(tl, 'actual')).toEqual({
			fine: { file: 'ss21.bin', url: '/api/precip/ss21.bin' },
			wide: { file: 'sw21.bin', url: '/api/precip/sw21.bin', bounds }
		});
		expect(seaRef(tl, 'anomaly').fine?.file).toBe('sa19.bin');
		expect(seaRef({ layers: {} } as unknown as Timeline, 'actual')).toEqual({});
	});

	it('says which view it is and its day, with no slider', () => {
		const of = (view: 'actual' | 'anomaly') => weatherView(tl, 'ocean', 'gust', 'snow', view);
		expect(of('actual').mode).toBe('pick');
		expect(of('actual').picks).toMatchObject([
			{ name: 'Ocean temperature', span: 'Dec 21', file: 'ss21.bin' }
		]);
		expect(of('anomaly').picks).toMatchObject([
			{ name: 'Ocean vs average', span: 'Dec 19', file: 'sa19.bin' }
		]);
		const none = { layers: {} } as unknown as Timeline;
		expect(weatherView(none, 'ocean', 'gust').picks).toEqual([]);
	});

	it('keys each view in either unit, in as many cells', () => {
		const ticks = (view: 'actual' | 'anomaly', units: 'metric' | 'imperial') => {
			const k = cellsKey('ocean', units, 'gust', view)!;
			return [k.unit, ...k.steps.map((s) => k.tick(s.from)).filter(Boolean)];
		};
		expect(ticks('actual', 'metric')).toEqual(['°C', '0', '10', '20', '30']);
		expect(ticks('actual', 'imperial')).toEqual(['°F', '32', '50', '68', '86']);
		expect(ticks('anomaly', 'metric')).toEqual(['°C', '−6', '−3', '0', '+3', '+6']);
		expect(ticks('anomaly', 'imperial')).toEqual(['°F', '−11', '−5', '0', '+5', '+11']);
		expect(cellsKey('ocean', 'metric', 'gust', 'actual')!.steps).toHaveLength(
			cellsKey('ocean', 'metric', 'gust', 'anomaly')!.steps.length
		);
		expect(anomalyTick(0.5, 'metric')).toBe('');
	});

	it('signs a difference', () => {
		expect([1.54, -0.42, 0.04, -0.04].map((v) => signed(v))).toEqual(['+1.5', '−0.4', '0', '0']);
	});

	it("colours the server's codes: the usual pale, cooler blue, warmer red", () => {
		const lut = OCEAN_SCALES.anomaly.lut();
		const rgb = (c: number) => Array.from(lut.slice(c * 4, c * 4 + 4));
		expect(rgb(0)).toEqual([0, 0, 0, 0]); // no data: clear
		expect(rgb(128)).toEqual([242, 240, 236, 255]); // the usual (backend anomaly_codes)
		expect(rgb(68)[2]).toBeGreaterThan(rgb(68)[0]); // 3 °C below
		expect(rgb(188)[0]).toBeGreaterThan(rgb(188)[2]); // 3 °C above
		expect(rgb(248)[0]).toBeLessThan(rgb(208)[0]); // 6 °C above, darker than 4
		// 10 °C, in the temperature's codes (161 = 1 + (10 + 70) / 0.5).
		const actual = OCEAN_SCALES.actual.lut();
		expect(Array.from(actual.slice(161 * 4, 161 * 4 + 3))).toEqual([0x66, 0xcb, 0xb4]);
	});
});
