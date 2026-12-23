// What the page and the terrain worker say to each other.
import type { MatchParams, TerrainMode } from './analysis';
import type { Bounds } from './grid';
import type { ConcernInputs, ConcernParams } from './concern';
import type { AvySpot, Exposure } from './avygrid';
import type { SunFacts } from './shade';
import type { Ymd } from './sun';

/** Zones the workers remember: as many as a long line can cross, and a view's. */
export const ZONES_KEPT = 16;

export interface PointFacts {
	/** Metres above sea level. */
	elevation: number;
	/** Degrees. */
	slope: number;
	/** Compass degrees: the way the slope faces. */
	aspect: number;
	sea: boolean;
	/** The zoom the elevation came from (16 is 1 m lidar, 12 is 10–30 m). */
	srcZ: number;
	/** Ground size of the grid the slope was measured on. */
	metresPerPixel: number;
	/** Elevation came from the AWS tiles because Mapterhorn wasn't answering. */
	fallback: boolean;
}

/** One forecast zone for the Avalanche layer. */
export interface ZoneJob {
	/** Sent with a `zone` message first: nothing starts outside it. */
	id: string;
	inputs: ConcernInputs;
	/** The nearest location's loading by wind sector and its transport, when wind counts. */
	windSectors: number[] | null;
	windScale: number;
	/** The day shown, when sunny slopes count. */
	sunDate: Ymd | null;
}

/** The Avalanche layer: start zones and runouts (see avygrid.ts). */
export interface AvalancheJob {
	/** The first wins where two overlap. */
	zones: ZoneJob[];
	params: ConcernParams;
}

export type WorkerRequest =
	| {
			id: number;
			type: 'init';
			/** Decoded elevation tiles kept. */
			maxTiles: number;
			/** Elevation files kept as downloaded. */
			maxFiles?: number;
			/** Overlay tiles whose slope and aspect are kept. */
			overlayTiles?: number;
			/** Views kept per whole-view layer. */
			keepViews?: number;
	  }
	| { id: number; type: 'dem'; z: number; x: number; y: number }
	/** A tile's elevation at `size` px, Terrarium-encoded RGBA, for the snow total's shader. */
	| { id: number; type: 'elev'; z: number; x: number; y: number; size: number }
	| {
			id: number;
			type: 'tile';
			mode: TerrainMode;
			z: number;
			x: number;
			y: number;
			match?: MatchParams;
			/** Draw only inside this zone (registered with a `zone` message first). */
			zone?: string;
	  }
	| { id: number; type: 'zone'; zone: string; polys: number[][][][] }
	| { id: number; type: 'point'; lat: number; lon: number }
	// Whole-view layers: one picture over `bounds`, at most `maxPx` on its longer side.
	| { id: number; type: 'shade'; bounds: Bounds; maxPx: number; time: number }
	| { id: number; type: 'sunhours'; bounds: Bounds; maxPx: number; date: Ymd }
	| {
			id: number;
			type: 'wind';
			bounds: Bounds;
			maxPx: number;
			/** Share of the loading by wind sector, north first. */
			sectors: number[];
			/** How much snow the wind could move, 0 to 1. */
			scale: number;
	  }
	| ({
			id: number;
			type: 'avalanche';
			bounds: Bounds;
			maxPx: number;
			/** Draw the runouts too. */
			runouts: boolean;
	  } & AvalancheJob)
	/** The Avalanche layer at a spot, from the picture last drawn. */
	| { id: number; type: 'avyspot'; lat: number; lon: number }
	/** The Avalanche layer at each [lon, lat] along a line. */
	| ({ id: number; type: 'avyline'; points: [number, number][]; maxPx: number } & AvalancheJob)
	| { id: number; type: 'sunpoint'; lat: number; lon: number; date: Ymd }
	| { id: number; type: 'windpoint'; lat: number; lon: number; sectors: number[] }
	/** Elevation and ground slope at each [lon, lat] along a line, from tiles at `z`. */
	| { id: number; type: 'profile'; points: [number, number][]; z: number }
	| { id: number; type: 'cancel'; target: number };

export type WorkerResponse =
	| { id: number; ok: false; error: string }
	| {
			id: number;
			ok: true;
			bytes?: ArrayBuffer;
			bitmap?: ImageBitmap;
			/** An elevation tile came from the AWS tiles (Mapterhorn wasn't answering). */
			fallback?: boolean;
			empty?: boolean;
			point?: PointFacts;
			/** The box a whole-view picture covers. */
			bounds?: Bounds;
			sun?: SunFacts;
			/** Wind effect at a spot, −1 (stripped) to 1 (loaded), before scaling. */
			wind?: number;
			/** Along a line: metres above sea level and the ground's slope in degrees. */
			profile?: { elev: number[]; slope: number[] };
			spot?: AvySpot | null;
			exposure?: Exposure[];
	  };
