import { describe, expect, it } from 'vitest';
import { chanceOf, cloudAt, skyIndex } from './visibility';
import type { SkyOut } from './types.gen';

const sky: SkyOut = {
	start: '2026-11-06T00:00-08:00',
	step_h: 1,
	z_m: [1000, 1500, 2000, 2500],
	cloud: ['0990', '', '0000'],
	vis: [],
	in_cloud: [],
	sources: ['gfs_seamless']
};

describe('the sky cross-section', () => {
	it('finds an hour in the sky', () => {
		expect(skyIndex(sky, '2026-11-06T10:00-08:00')).toBe(10);
		expect(skyIndex(sky, '2026-11-06T09:00-07:00')).toBe(8);
	});

	it('reads the cover at each height, nothing where there is no data', () => {
		expect(cloudAt(sky, 0)).toEqual([0, 90, 90, 0]);
		expect(cloudAt(sky, 1)).toBeNull();
		expect(cloudAt(sky, -1)).toBeNull();
		expect(cloudAt(sky, 9)).toBeNull();
		expect(chanceOf('-')).toBeNull();
		expect(chanceOf('7')).toBe(70);
	});
});
