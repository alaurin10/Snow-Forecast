// The full map is a globe zoomed out and flat zoomed in (../style.ts), and the weather
// layers follow it (./globe.ts) without touching how they draw on the flat map.
import { describe, expect, it } from 'vitest';
import type { CustomRenderMethodInput } from 'maplibre-gl';
import {
	mapStyle,
	FLAT_FROM,
	GLOBE_UNTIL,
	flatMinZoom,
	globeMinZoom,
	globeRadius,
	MIN_3D_ZOOM,
	PROJECTION
} from '../style';
import { CLOUDS3D_MIN_ZOOM } from '../clouds3d/layer';
import { CLOUD_ADJUST_FROM } from './cloudlayer';
import { ADJUST_FROM } from './totallayer';
import { GLOBE_HEAD, globeFragment, globeFrame, grid } from './globe';
import { mercBox, placeRound } from './globepicture';

const style = (full: boolean) =>
	mapStyle({
		dark: false,
		full,
		units: 'imperial',
		base: 'topo',
		runs: true,
		unofficial: true,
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

	it('zooms out only until the whole globe shows, and never to the globe in 3D', () => {
		// A phone: the globe fits the free space, further out with a panel open (less room).
		const phone = globeMinZoom(350);
		const panel = globeMinZoom(300);
		expect(phone).toBeGreaterThan(0);
		expect(phone).toBeLessThan(GLOBE_UNTIL);
		expect(panel).toBeLessThan(phone);
		// At that limit the whole globe is inside the space.
		expect(2 * globeRadius(phone)).toBeLessThanOrEqual(350 * 0.9 + 0.5);
		// Further north the globe draws bigger, so it stops further out.
		expect(globeMinZoom(350, 61)).toBeLessThan(phone);
		// A wide screen goes no further out than where the globe is round.
		expect(globeMinZoom(2000)).toBe(GLOBE_UNTIL);
		expect(globeMinZoom(0)).toBe(0);
		expect(MIN_3D_ZOOM).toBeGreaterThanOrEqual(FLAT_FROM);
	});

	it('zooms out to the world’s width across the window when the flat map is chosen', () => {
		expect(flatMinZoom(512)).toBe(0);
		expect(flatMinZoom(2048)).toBe(2);
		expect(flatMinZoom(390)).toBe(0);
	});

	it('leaves out what lies on the far side of the globe', () => {
		expect(GLOBE_HEAD).toContain('u_projection_clipping_plane');
		const frag = globeFragment(
			'#version 300 es\nprecision highp float;\nout vec4 o;\nvoid main() {\n\to = vec4(1.0);\n}'
		);
		expect(frag).toContain('in float v_globe_front;\nvoid main() {');
		expect(frag.indexOf('discard')).toBeLessThan(frag.indexOf('o = vec4'));
		expect(() => globeFragment('nothing')).toThrow();
	});

	it('places a picture round the world in Mercator', () => {
		const [x, y, w, h] = mercBox([
			[-80, -180],
			[80, 180]
		]);
		expect([x, w]).toEqual([0, 1]);
		expect(y).toBeCloseTo(0.5 - h / 2);
		expect(h).toBeLessThan(1);
		expect(
			mercBox([
				[-90, -180],
				[90, 180]
			])[3]
		).toBeCloseTo(1, 3);
	});

	it('draws a picture round the world centred on the view, its seam on the far side', () => {
		const world: [number, number, number, number] = [0, 0.1, 1, 0.8];
		// Looking at the Pacific Northwest: the date line goes half a world away.
		const at = placeRound(world, -120);
		expect(at.merc[0]).toBeCloseTo((-120 + 180) / 360 - 0.5);
		expect(at.merc[0] + at.merc[2] / 2).toBeCloseTo((-120 + 180) / 360);
		// The texture turns by as much, so each place keeps its own part of the picture.
		expect(at.uvShift).toBeCloseTo(at.merc[0]);
		expect(placeRound(world, 0)).toEqual({ merc: world, uvShift: 0 });
		// A smaller box moves only by whole worlds, to the copy nearest the view.
		const west: [number, number, number, number] = [0.1, 0.3, 0.6, 0.2];
		expect(placeRound(west, -100).merc).toEqual(west);
		expect(placeRound(west, 179).merc[0]).toBeCloseTo(1.1);
		expect(placeRound(west, -179).merc[0]).toBeCloseTo(0.1);
		expect(placeRound([0.7, 0.3, 0.6, 0.2], -170).merc[0]).toBeCloseTo(-0.3);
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
