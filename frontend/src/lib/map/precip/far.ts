// The radar beyond the map's box (docs/RADAR-PLAN.md M6 and M8), in up to three layers
// beneath the box's own, each finer one over the coarser:
//
//   wide    Environment Canada's radar and nowcast over most of North America;
//   world   RainViewer's radar round the world, past only;
//   gfs     NOAA's GFS round the world: what no radar sees, hatched, while the slider is in
//           the past, and everything once the radar's time is over.
//
// Each radar fades into GFS after its last frame, the way the box's own nowcast hands over
// to its forecast; at each box's edge one layer fades into the next (./gl.ts).
import type { Map as MlMap } from 'maplibre-gl';
import { dataUrl, posAt, type Timeline } from '../../radar';
import { RadarLayer, type Box, type RadarFrame, type RadarOptions } from './layer';

export const WIDE_ID = 'radar-wide';
export const WORLD_ID = 'radar-world';
export const GFS_ID = 'radar-gfs';

const WORLD_URL = '/api/precip/world';
/** GFS frames on hand either side of the slider. */
const WINDOW = 8;
const WINDOW_LEAN = 4;

/** 0 to 1 with no corner at either end (render.py's `_ease`). */
const ease = (x: number) => {
	const c = Math.min(1, Math.max(0, x));
	return c * c * (3 - 2 * c);
};

type Timed = RadarFrame & { valid: number };

/** The world's frames: the radar's, and GFS's under and after it. */
export function worldFrames(w: Timeline): { radar: Timed[]; gfs: Timed[]; seen: Timed | null } {
	const of = (f: { data?: string }, valid: number, full: boolean): Timed => ({
		file: f.data!,
		url: dataUrl(f, WORLD_URL),
		full,
		valid
	});
	const has = (f: { data?: string }) => !!f.data;
	const frames = w.frames.filter(has);
	const seen = w.layers.seen?.find(has);
	return {
		radar: frames.filter((f) => f.kind === 'radar').map((f) => of(f, f.valid, true)),
		gfs: [
			...(w.layers.fill ?? []).filter(has).map((f) => of(f, f.t, false)),
			...frames.filter((f) => f.kind === 'forecast').map((f) => of(f, f.valid, false))
		].sort((a, b) => a.valid - b.valid),
		seen: seen ? of(seen, seen.t, false) : null
	};
}

/** How much of a radar still shows at `t`: all of it to its last scan, none from `end` on. */
export function radarShare(t: number, last: number, end: number): number {
	return end > last ? 1 - ease((t - last) / (end - last)) : t <= last ? 1 : 0;
}

export interface FarOptions {
	/** The box's own frames' box, which none of these draw. */
	home: Box;
	opacity: (zoom: number) => number;
	maxzoom: number;
	lean: boolean;
	gaps: boolean;
	onChange?: () => void;
}

export class FarRadar {
	private wide: { layer: RadarLayer; tl: Timeline } | null = null;
	private world: {
		radar: RadarLayer;
		gfs: RadarLayer;
		at: ReturnType<typeof worldFrames>;
	} | null = null;
	private t: number | null = null;

	constructor(
		private map: MlMap,
		private opts: FarOptions
	) {}

	private layer(tl: Timeline, more: Partial<RadarOptions>): RadarLayer {
		const { home, opacity, maxzoom, lean, gaps, onChange } = this.opts;
		return new RadarLayer(this.map, {
			bounds: tl.bounds,
			width: tl.width,
			height: tl.height,
			hole: home,
			opacity,
			maxzoom,
			lean,
			gaps,
			onChange,
			...more
		});
	}

	setWide(tl: Timeline | null) {
		if (!tl) {
			this.wide?.layer.remove();
			this.wide = null;
		} else {
			const layer = this.wide?.layer ?? this.layer(tl, { id: WIDE_ID, beforeId: RadarLayer.ID });
			this.wide = { layer, tl };
			layer.setFrames(
				tl.frames
					.filter((f) => f.data)
					.map((f) => ({
						file: f.data!,
						url: dataUrl(f, '/api/precip/wide'),
						full: (f.ds ?? 1) === 1
					}))
			);
		}
		this.place();
	}

	setWorld(tl: Timeline | null) {
		if (!tl) {
			this.world?.radar.remove();
			this.world?.gfs.remove();
			this.world = null;
		} else {
			const at = worldFrames(tl);
			// 4096 pixels round the world: every device holds the loop at half that, and the
			// frame at rest in full.
			const radar =
				this.world?.radar ??
				this.layer(tl, { id: WORLD_ID, beforeId: [WIDE_ID, RadarLayer.ID], lean: true });
			const gfs =
				this.world?.gfs ??
				this.layer(tl, {
					id: GFS_ID,
					beforeId: [WORLD_ID, WIDE_ID, RadarLayer.ID],
					lean: false,
					window: this.opts.lean ? WINDOW_LEAN : WINDOW
				});
			this.world = { radar, gfs, at };
			radar.setFrames(at.radar);
			gfs.setFrames(at.gfs);
			gfs.setSeen(at.seen);
		}
		this.place();
	}

	/** The time on the slider (Unix seconds). */
	setTime(t: number | null) {
		this.t = t;
		this.place();
	}

	setGaps(on: boolean) {
		this.opts.gaps = on;
		this.wide?.layer.setGaps(on);
		this.world?.radar.setGaps(on);
		this.world?.gfs.setGaps(on);
	}

	/** Something is drawn beneath the box's own frames now, for their edges to fade into. */
	get beneath(): boolean {
		return !!(this.wide?.layer.showing || this.world?.gfs.showing);
	}

	private put(layer: RadarLayer, at: number | null, share = 1) {
		layer.setHidden(at == null || share <= 0);
		if (at == null) return;
		layer.setPosition(at);
		layer.setFade(share);
	}

	private place() {
		const { t, wide, world } = this;
		const near = wide?.tl.bounds;
		let inWide = 0;
		if (wide) {
			const frames = wide.tl.frames;
			const last = frames[wide.tl.now]?.valid;
			const end = frames.at(-1)?.valid;
			// With GFS to take over it fades into it; without, it shows to its end.
			if (t != null && last != null && end != null) inWide = radarShare(t, last, end);
			const share = world?.at.gfs.length ? inWide : 1;
			this.put(wide.layer, t == null ? null : posAt(frames, t), share);
			wide.layer.setEdge(!!world);
		}
		if (!world) return;
		const { radar, gfs } = world.at;
		const last = radar.at(-1)?.valid;
		// The first of GFS's frames past the radar's hand-over (world.py puts it at least
		// half an hour on).
		const end = last == null ? null : (gfs.find((f) => f.valid >= last + 1800)?.valid ?? last);
		const share = t == null || last == null || end == null ? 0 : radarShare(t, last, end);
		const at = t == null || last == null ? null : posAt(radar, Math.min(t, last), 1800);
		this.put(world.radar, at, share);
		world.radar.setHole(near ?? this.opts.home);
		this.put(world.gfs, t == null ? null : posAt(gfs, t, 1800));
		world.gfs.setBlind(share, near ? inWide : share, near);
	}

	remove() {
		this.setWide(null);
		this.setWorld(null);
	}
}
