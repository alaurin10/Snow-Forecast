import { describe, expect, it } from 'vitest';
import { historyName, historyRows, leanWords, sourceName, sourceShort } from './scores';
import type { HistoryRow } from './types.gen';

describe('scorecard source names', () => {
	it('names the milestone 3 consensus depths', () => {
		expect(sourceName('cons_col')).toBe('Consensus (column snow ratio)');
		expect(sourceName('cons_wb')).toBe('Consensus (rain and snow split by wet-bulb)');
		expect(sourceShort('cons_wb')).toBe('the wet-bulb consensus');
		expect(sourceName('cons_model')).toBe('Consensus (models’ own rain/snow split)');
	});
});

const row = (model: string, over: Partial<HistoryRow> = {}): HistoryRow => ({
	model,
	n_days: 500,
	n_wet: 300,
	n_run: 10,
	bias: 0.7,
	mae_mm: 6,
	hit_rate: 0.5,
	factor: 1.3,
	weight: 1,
	first_day: '2023-11-01',
	last_day: '2026-11-26',
	...over
});

describe('past winters', () => {
	it('names the calibrated consensus and the history rows', () => {
		expect(sourceName('cons_cal')).toBe('Consensus calibrated from past winters');
		expect(historyName('gfs_seamless')).toBe('GFS, first 2 days');
		expect(historyName('gfs_global')).toBe('GFS, from day 3');
		expect(historyName('ncep_hrrr_conus')).toBe('HRRR');
	});
	it('words the lean', () => {
		expect(leanWords(0.53)).toBe('47% low');
		expect(leanWords(1.12)).toBe('12% high');
		expect(leanWords(1.04)).toBe('about right');
		expect(leanWords(null)).toBe('–');
	});
	it('leaves out a global model that is its seamless twin', () => {
		const rows = [
			row('icon_global'),
			row('icon_seamless'),
			row('gfs_global', { bias: 0.98 }),
			row('gfs_seamless')
		];
		expect(historyRows(rows).map((r) => r.model)).toEqual([
			'icon_seamless',
			'gfs_global',
			'gfs_seamless'
		]);
	});
});
