// Names placed on the main thread follow the map as the graphics chip draws it part way
// between globe and flat.
import { describe, expect, it } from 'vitest';
import { blendSymbols, mixProjection, type PointProjection } from './globeblend';

const pt = (x: number, y: number) => ({ x, y });
const proj = (x: number, y: number, w: number, isOccluded = false): PointProjection => ({
	point: { x, y },
	signedDistanceFromCamera: w,
	isOccluded
});

describe('mixing the globe and the flat map', () => {
	const flat = proj(0.2, -0.4, 2);
	const globe = proj(-0.6, 0.3, 5, true);

	it('is the flat map’s place with no globe, and the globe’s fully round', () => {
		expect(mixProjection(flat, globe, 0, pt)).toEqual(proj(0.2, -0.4, 2));
		const round = mixProjection(flat, globe, 1, pt);
		expect(round.point.x).toBeCloseTo(-0.6, 12);
		expect(round.point.y).toBeCloseTo(0.3, 12);
		expect(round.signedDistanceFromCamera).toBe(5);
		expect(round.isOccluded).toBe(true);
	});

	it('is where the chip draws it: x·w, y·w and w mixed, then divided', () => {
		const t = 0.3;
		// The chip's: each place in clip space, before dividing by w.
		const cf = [0.2 * 2, -0.4 * 2, 2];
		const cg = [-0.6 * 5, 0.3 * 5, 5];
		const c = cf.map((v, i) => v + (cg[i] - v) * t);
		const m = mixProjection(flat, globe, t, pt);
		expect(m.point.x).toBeCloseTo(c[0] / c[2], 12);
		expect(m.point.y).toBeCloseTo(c[1] / c[2], 12);
		expect(m.signedDistanceFromCamera).toBeCloseTo(c[2], 12);
	});

	it('hides nothing behind the globe until the chip does', () => {
		expect(mixProjection(flat, globe, 0.1, pt).isOccluded).toBe(false);
		expect(mixProjection(flat, globe, 0.5, pt).isOccluded).toBe(true);
		expect(mixProjection(flat, proj(0, 0, 5, false), 0.5, pt).isOccluded).toBe(false);
	});
});

describe('the globe’s transform', () => {
	class Point {
		constructor(
			public x: number,
			public y: number
		) {}
	}
	const answer = (x: number, y: number, w: number) => ({
		projectTileCoordinates: () => ({
			point: new Point(x, y),
			signedDistanceFromCamera: w,
			isOccluded: false
		})
	});
	/** Shaped like MapLibre's GlobeTransform. */
	class GlobeTransform {
		_globeness = 1;
		_mercatorTransform = answer(1, 1, 1);
		_verticalPerspectiveTransform = answer(-1, -1, 1);
		projectTileCoordinates(this: GlobeTransform, ...args: unknown[]) {
			void args;
			const t = this._globeness > 0 ? this._verticalPerspectiveTransform : this._mercatorTransform;
			return t.projectTileCoordinates();
		}
	}

	it('places names on the mix part way, and as MapLibre does round or flat', () => {
		const transform = new GlobeTransform();
		blendSymbols({ _camera: { transform } });
		transform._globeness = 0.5;
		const half = transform.projectTileCoordinates(0, 0, {});
		expect(half.point).toBeInstanceOf(Point);
		expect(half.point.x).toBeCloseTo(0, 12);
		transform._globeness = 1;
		expect(transform.projectTileCoordinates(0, 0, {}).point.x).toBe(-1);
		transform._globeness = 0;
		expect(transform.projectTileCoordinates(0, 0, {}).point.x).toBe(1);
		// Copies (MapLibre places names with them) are the same kind, so mix too.
		const copy = new GlobeTransform();
		copy._globeness = 0.5;
		expect(copy.projectTileCoordinates(0, 0, {}).point.x).toBeCloseTo(0, 12);
		// Only once.
		const patched = GlobeTransform.prototype.projectTileCoordinates;
		blendSymbols({ _camera: { transform } });
		expect(GlobeTransform.prototype.projectTileCoordinates).toBe(patched);
	});

	it('leaves a transform of another shape alone', () => {
		const other = { projectTileCoordinates: () => 1 };
		const before = other.projectTileCoordinates;
		blendSymbols({ _camera: { transform: other } });
		blendSymbols({});
		expect(other.projectTileCoordinates).toBe(before);
	});
});
