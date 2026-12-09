import { describe, expect, it } from 'vitest';
import {
	bandNames,
	cloudAt,
	daySight,
	deckAt,
	mountainSlices,
	mountainSvg,
	sightWords,
	skyIndex,
	summarise,
	visAt,
	worst
} from './visibility';
import type { HourlyOut, SkyOut } from './types.gen';

// Two days of hours from midnight, local (UTC−8).
const times = Array.from({ length: 48 }, (_, i) => {
	const d = 6 + Math.floor(i / 24);
	return `2026-11-0${d}T${String(i % 24).padStart(2, '0')}:00-08:00`;
});
const hourly = { t: times } as unknown as HourlyOut;

/** A sky over those hours: base, mid and summit each one letter all day. */
const sky = (letters: [string, string, string], day2?: [string, string, string]): SkyOut => ({
	start: times[0],
	step_h: 1,
	z_m: [1000, 1500, 2000, 2500],
	cloud: times.map((_, k) => (k < 24 ? '0990' : '0000')),
	vis: letters.map((l, b) => l.repeat(24) + (day2 ? day2[b] : l).repeat(24)),
	in_cloud: ['0'.repeat(48), '0'.repeat(48), '9'.repeat(48)],
	sources: ['gfs_seamless']
});

describe('visibility words', () => {
	it('sums up hours by the commonest word, a tie going to the worse', () => {
		expect(summarise(['clear', 'clear', 'flat'])).toBe('clear');
		expect(summarise(['clear', 'flat'])).toBe('flat');
		expect(summarise([null, null])).toBeNull();
		expect(worst(['grey', 'whiteout', 'clear'])).toBe('whiteout');
	});

	it('reads summit first', () => {
		expect(sightWords(['Base', 'Mid', 'Summit'], ['grey', 'flat', 'whiteout'])).toBe(
			'Summit whiteout · Mid flat light · Base overcast'
		);
		expect(bandNames(3)).toEqual(['Base', 'Mid', 'Summit']);
	});

	it('finds an hour in the sky and its word', () => {
		const s = sky(['g', 'f', 'w']);
		expect(skyIndex(s, '2026-11-06T10:00-08:00')).toBe(10);
		expect(visAt(s, 2, 10)).toBe('whiteout');
		expect(visAt(s, 0, -1)).toBeNull();
	});

	it('reads the cross-section and its lowest deck', () => {
		const s = sky(['g', 'f', 'w']);
		expect(cloudAt(s, 0)).toEqual([0, 90, 90, 0]);
		expect(deckAt(s, 0)).toEqual({ base: 1500, top: 2000 });
		expect(deckAt(s, 30)).toBeNull();
	});

	it('gives each day its lift-hour words per band', () => {
		const m = daySight(sky(['g', 'f', 'w'], ['c', 'c', 'a']), hourly);
		expect(m.get('2026-11-06')?.bands).toEqual(['grey', 'flat', 'whiteout']);
		expect(m.get('2026-11-07')?.bands).toEqual(['clear', 'clear', 'above']);
		expect(daySight(null, hourly).size).toBe(0);
	});
});

describe('the mountain glyph', () => {
	it('cuts a mountain into slices, the summit a triangle on top', () => {
		const s = mountainSlices(3);
		expect(s).toHaveLength(3);
		// The summit's slice (last) is the tip: three points, starting at the apex.
		expect(s[2].split(' ')).toHaveLength(3);
		expect(s[2].startsWith('9.00,0.00')).toBe(true);
		expect(s[0].split(' ')).toHaveLength(4);
	});

	it('colours each slice by its word, outlining a missing one', () => {
		const svg = mountainSvg(['grey', null, 'whiteout']);
		expect(svg).toContain('var(--vis-grey)');
		expect(svg).toContain('var(--vis-white)');
		expect(svg).toContain('class="none"');
	});
});
