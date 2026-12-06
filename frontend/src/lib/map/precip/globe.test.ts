// The full map is a globe zoomed out and flat zoomed in (../style.ts), and the weather
// layers follow it (./globe.ts) without touching how they draw on the flat map.
import { describe, expect, it } from 'vitest';
import type { CustomRenderMethodInput } from 'maplibre-gl';
import { mapStyle, FLAT_FROM, GLOBE_UNTIL, PROJECTION } from '../style';
import { CLOUDS3D_MIN_ZOOM } from '../clouds3d/layer';
import { CLOUD_ADJUST_FROM } from './cloudlayer';
import { ADJUST_FROM } from './totallayer';
import { globeFrame, grid } from './globe';

const style = (full: boolean) =>
	mapStyle({
		dark: false,
		full,
		units: 'imperial',
		base: 'topo',
		runs: true,
		peaks: true,
		places: true,
		glaciers: true,
		contours: false,
		shade: 'light',
		overlay: 'none',
		worker: false
	});

const args = (variantName: string) =>
	({
		shaderData: { variantName, vertexShaderPrelude: '', define: '' },
		defaultProjectionData: { mainMatrix: new Float32Array(16) }
	}) as unknown as CustomRenderMethodInput;

describe('the globe', () => {
	it('is the full map’s projection, round zoomed out and flat zoomed in', () => {
		expect(style(true).projection).toEqual(PROJECTION);
		expect(PROJECTION!.type).toEqual([
			'interpolate',
			['linear'],
			['zoom'],
			GLOBE_UNTIL,
			'vertical-perspective',
			FLAT_FROM,
			'mercator'
		]);
		// The small maps elsewhere stay flat.
		expect(style(false).projection).toBeUndefined();
	});

	it('has flattened before anything drawn only up close', () => {
		for (const z of [CLOUDS3D_MIN_ZOOM, CLOUD_ADJUST_FROM - 0.5, ADJUST_FROM - 0.5])
			expect(FLAT_FROM).toBeLessThanOrEqual(z);
	});

	it('takes the globe path only when MapLibre draws on the globe', () => {
		expect(globeFrame(args('mercator'), [0, 0, 1, 1])).toBeUndefined();
		const f = globeFrame(args('globe'), [0.1, 0.2, 0.3, 0.4]);
		expect(f?.merc).toEqual([0.1, 0.2, 0.3, 0.4]);
		expect(f?.shader.variantName).toBe('globe');
	});

	it('draws a box as a grid of triangles across 0..1', () => {
		const { pos, index } = grid(2);
		expect(pos.length).toBe(9 * 2);
		expect([pos[0], pos[1], pos[16], pos[17]]).toEqual([0, 0, 1, 1]);
		expect(index.length).toBe(4 * 6);
		expect(Math.max(...index)).toBe(8);
		// The default grid's corners still fit 16-bit indices.
		expect(Math.max(...grid().index)).toBeLessThan(65536);
	});
});
