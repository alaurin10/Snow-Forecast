// The map's keys: the panel's steps, and the long range's full key.
import { describe, expect, it } from 'vitest';
import { MAP_LONG_RANGES } from '../prefs.svelte';
import { TOTAL } from '../radar';
import { cellsKey, longRangeLegend } from './legend';
import { longLegend } from './longrange';

describe('longRangeLegend', () => {
	it('gives each long range view its full key, the pattern as a grid', () => {
		for (const v of MAP_LONG_RANGES) {
			const lg = longRangeLegend(v, 'imperial');
			const full = longLegend(v, 'imperial');
			expect(lg.title).toBe(full.title);
			expect(lg.rows).toEqual(full.rows);
			expect(lg.rows.length).toBeGreaterThan(0);
			expect(lg.pattern).toBe(v === 'pattern');
		}
	});
});

describe('cellsKey', () => {
	it("gives the panel's key its steps and unit", () => {
		expect(cellsKey('totals', 'imperial', 'gust')!.steps).toBe(TOTAL);
		expect(cellsKey('temp', 'metric', 'gust')!.unit).toBe('°C');
		expect(cellsKey('radar', 'metric', 'gust')).toBeNull();
	});
});
