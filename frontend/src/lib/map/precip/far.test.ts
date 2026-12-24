// The radar beyond the box: which frames each layer takes, and when a radar hands over to
// the forecast. (The drawing is checked in a real browser: e2e/worldradar.spec.ts.)
import { describe, expect, it } from 'vitest';
import type { Timeline } from '../../radar';
import { radarShare, worldFrames } from './far';

const H = 3600;
const frame = (kind: string, valid: number, data = `${kind}${valid}`) => ({ kind, valid, data });

describe('the world loop', () => {
	it('is radar over GFS, whose hours run on from under it into the forecast', () => {
		const w = {
			frames: [
				frame('radar', -1200),
				frame('radar', 0),
				frame('forecast', 0.8 * H),
				frame('forecast', 1.8 * H),
				frame('forecast', 2.8 * H, '')
			],
			layers: {
				fill: [
					{ t: -1.2 * H, data: 'a' },
					{ t: -0.2 * H, data: 'b' }
				],
				seen: [{ t: 0, data: 'c' }]
			}
		} as unknown as Timeline;
		const { radar, gfs, seen } = worldFrames(w);
		expect(radar.map((f) => f.valid)).toEqual([-1200, 0]);
		expect(gfs.map((f) => f.valid / H)).toEqual([-1.2, -0.2, 0.8, 1.8]);
		expect(gfs[0].url).toBe('/api/precip/world/a');
		expect(seen?.file).toBe('c');
	});
	it('does without the mask or the forecast', () => {
		const w = { frames: [frame('radar', 0)], layers: {} } as unknown as Timeline;
		expect(worldFrames(w)).toMatchObject({ gfs: [], seen: null });
	});
});

describe('the hand-over', () => {
	it('keeps all the radar to its last scan and none past the first forecast', () => {
		expect(radarShare(-600, 0, H)).toBe(1);
		expect(radarShare(0, 0, H)).toBe(1);
		expect(radarShare(H / 2, 0, H)).toBeCloseTo(0.5);
		expect(radarShare(H, 0, H)).toBe(0);
		expect(radarShare(3 * H, 0, H)).toBe(0);
		// No forecast to fade into: gone after its last scan.
		expect([radarShare(0, 0, 0), radarShare(1, 0, 0)]).toEqual([1, 0]);
	});
});
