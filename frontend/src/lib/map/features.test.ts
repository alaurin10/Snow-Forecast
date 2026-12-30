import { describe, expect, it } from 'vitest';
import type { AtesOut, ObsOut } from '../types.gen';
import {
	ago,
	ATES,
	atesGeojson,
	depthColor,
	DEPTH_STEPS,
	REPORT_KINDS,
	reportColor,
	reportsGeojson
} from './features';
import { hereItems, skiLines, tapTargets, type Hit } from './here';

describe('snow depth and ages', () => {
	it('colours depth from bare to deep', () => {
		expect(depthColor(0)).toBe(DEPTH_STEPS[0].color);
		expect(depthColor(40)).toBe(DEPTH_STEPS[2].color);
		expect(depthColor(250)).toBe(DEPTH_STEPS[4].color);
		expect(depthColor(null)).toBe('#8a8f98');
	});

	it('says how old a reading is', () => {
		const now = Date.parse('2026-11-12T18:00:00Z');
		expect(ago('2026-11-12T17:30:00Z', now)).toBe('within the hour');
		expect(ago('2026-11-12T13:00:00Z', now)).toBe('5 h ago');
		expect(ago('2026-11-09T18:00:00Z', now)).toBe('3 days ago');
		expect(ago(null, now)).toBe('');
	});
});

describe('field reports and ATES', () => {
	it('colours a report by its most telling kind', () => {
		expect(reportColor(['avalanche', 'quick'])).toBe(REPORT_KINDS.avalanche.color);
		expect(reportColor([])).toBe(REPORT_KINDS.quick.color);
		const d: ObsOut = {
			generated_at: 'x',
			days: 14,
			features: [
				{
					geometry: { type: 'Point', coordinates: [-117, 51] },
					properties: {
						id: 'a',
						title: 't',
						time: '2026-11-11T19:00+00:00',
						region: 'Purcells',
						kinds: ['snowpack'],
						images: 0,
						url: null
					}
				}
			]
		};
		expect(reportsGeojson(d).features[0].properties).toEqual({
			i: 0,
			color: REPORT_KINDS.snowpack.color
		});
	});

	it('keeps ATES ratings as the file gave them', () => {
		const d: AtesOut = {
			files: [],
			features: [
				{
					geometry: { type: 'LineString', coordinates: [] },
					properties: { rating: 'complex', name: 'Couloir', file: 'a.kmz' }
				}
			]
		};
		expect(atesGeojson(d).features[0].properties).toEqual({
			rating: 'complex',
			name: 'Couloir',
			file: 'a.kmz'
		});
	});
});

describe('what a tap landed on', () => {
	const ski: GeoJSON.FeatureCollection = {
		type: 'FeatureCollection',
		features: [
			{
				type: 'Feature',
				properties: { kind: 'run', osm: 'w1', name: 'Couloir' },
				geometry: {
					type: 'LineString',
					coordinates: [
						[0, 0],
						[0, 1],
						[0, 2]
					]
				}
			},
			{
				type: 'Feature',
				properties: { kind: 'route', osm: 'r2' },
				geometry: {
					type: 'MultiLineString',
					coordinates: [
						[
							[1, 1],
							[1, 2]
						],
						[
							[1, 0],
							[1, 1]
						]
					]
				}
			},
			{
				type: 'Feature',
				properties: { kind: 'peak' },
				geometry: { type: 'Point', coordinates: [0, 0] }
			}
		]
	};

	it('indexes runs and routes by their OpenStreetMap ids', () => {
		const lines = skiLines(ski);
		expect([...lines.keys()]).toEqual(['w1', 'r2']);
		expect(lines.get('r2')).toEqual([
			[1, 0],
			[1, 1],
			[1, 2]
		]);
	});

	it('lists each thing once, in words, most specific first, with the whole line of a run', () => {
		const hits: Hit[] = [
			{
				layer: 'places',
				properties: { kind: 'hut', type: 'alpine_hut', name: 'Wedgemount Hut', ele: 1880 }
			},
			{
				layer: 'runs',
				properties: {
					kind: 'run',
					type: 'downhill',
					difficulty: 'expert',
					name: 'Couloir',
					osm: 'w1'
				},
				geometry: {
					type: 'LineString',
					coordinates: [
						[0, 0],
						[0, 1]
					]
				}
			},
			// The same run in the next tile.
			{ layer: 'runs', properties: { kind: 'run', name: 'Couloir', osm: 'w1' } },
			{ layer: 'glaciers', properties: { kind: 'glacier', name: '' } },
			{ layer: 'ates-fill', properties: { rating: 'challenging', name: '', file: 'a.kmz' } },
			{ layer: 'places', properties: { kind: 'pass', type: 'pass', name: '' } }
		];
		const items = hereItems(hits, 'metric', skiLines(ski));
		expect(items.map((i) => [i.kind, i.name, i.detail ?? ''])).toEqual([
			['Hut', 'Wedgemount Hut', '1,880 m'],
			['Pass', 'Unnamed', ''],
			['Run', 'Couloir', 'expert'],
			['Glacier', 'Glacier ice', ''],
			['ATES', 'Challenging', '']
		]);
		expect(items[2].line).toHaveLength(3);
		expect(items[2].osm).toBe('w1');
		expect(items[4].color).toBe(ATES.challenging.color);
		expect(items[4].file).toBe('a.kmz');
		// Without the index, the line as drawn.
		expect(hereItems([hits[1]], 'metric', null)[0].line).toHaveLength(2);
		// A run mapped as an outline: named, but no profile.
		const ring: Hit = {
			layer: 'runs',
			properties: { kind: 'run', name: 'Glacier Bowl', osm: 'w9' },
			geometry: {
				type: 'LineString',
				coordinates: [
					[0, 0],
					[0, 1],
					[1, 1],
					[0, 0]
				]
			}
		};
		const bowl = hereItems([ring], 'metric', null)[0];
		expect(bowl.name).toBe('Glacier Bowl');
		expect(bowl.line).toBeUndefined();
		expect(bowl.osm).toBeUndefined();
	});

	it('an unofficial run links to its CalTopo map, and several are told apart by name', () => {
		const hit = (name: string, map = 'G1KCA0P'): Hit => ({
			layer: 'unofficial',
			properties: { kind: 'unofficial', name, osm: `c${name}`, map },
			geometry: {
				type: 'LineString',
				coordinates: [
					[0, 0],
					[0, 1]
				]
			}
		});
		const here = hereItems([hit('Pinball Chute'), hit('Brain Damage', '../x')], 'metric', null);
		expect(here[0]).toMatchObject({
			type: 'route',
			kind: 'Unofficial run',
			link: 'https://caltopo.com/m/G1KCA0P',
			source: 'CalTopo'
		});
		expect(here[1].link).toBeUndefined();
		// One that's a mapped run too: by its grade.
		const both = hit('K2');
		both.properties.difficulty = 'advanced';
		both.properties.aka = 'The K';
		expect(hereItems([both], 'metric', null)[0]).toMatchObject({
			kind: 'Run',
			detail: 'advanced',
			aka: 'The K'
		});
		// Out of bounds, and a named spot.
		const out = hit('Banana Chute');
		out.properties.type = 'backcountry';
		const spot = { ...hit("Coop's Couloir", '4151G2K'), layer: 'unofficial-spots' };
		expect(hereItems([out, spot], 'metric', null)).toMatchObject([
			{ type: 'place', kind: 'Spot', link: 'https://caltopo.com/m/4151G2K', source: 'CalTopo' },
			{ type: 'route', kind: 'Backcountry run' }
		]);
		const chips = (h: typeof here) => tapTargets({ here: h, spot: true }).map((t) => t.chip);
		expect(chips(here)).toEqual(['Pinball Chute', 'Brain Damage', 'This spot']);
		expect(chips(here.slice(0, 1))).toEqual(['Unofficial run', 'This spot']);
	});
});
