// The map's point and area features from the server: Avalanche Canada's field reports and
// the ATES ratings the owner supplied (stations: ./stations.ts), and snow depth's colours.
// Pure functions: GeoJSON for the map, and words for the sheets.
import type { AtesOut, ObsOut } from '../types.gen';

// ---- Snow stations -----------------------------------------------------------------

/** Snow depth colours for station dots: bare to deep. */
export const DEPTH_STEPS = [
	{ from: 0, color: '#c9d1d9', label: 'bare' },
	{ from: 1, color: '#9cc7ee' },
	{ from: 30, color: '#5b9be0' },
	{ from: 100, color: '#2f63c4' },
	{ from: 200, color: '#2b2f8f' }
] as const;

export function depthColor(cm: number | null | undefined): string {
	if (cm == null) return '#8a8f98';
	let c: string = DEPTH_STEPS[0].color;
	for (const s of DEPTH_STEPS) if (cm >= s.from) c = s.color;
	return c;
}

/** "3 h ago", "2 days ago": how old a reading or report is. */
export function ago(iso: string | null | undefined, now = Date.now()): string {
	if (!iso) return '';
	const ms = now - Date.parse(iso);
	if (!Number.isFinite(ms)) return '';
	const h = ms / 3600000;
	if (h < 1) return 'within the hour';
	if (h < 36) return `${Math.round(h)} h ago`;
	return `${Math.round(h / 24)} days ago`;
}

// ---- Field reports -----------------------------------------------------------------

/** Each kind of observation in a report, in words and as its dot's colour. */
export const REPORT_KINDS: Record<string, { label: string; color: string }> = {
	avalanche: { label: 'Avalanche', color: '#d2382c' },
	incident: { label: 'Incident', color: '#7a1f3d' },
	snowpack: { label: 'Snowpack', color: '#2f63c4' },
	weather: { label: 'Weather', color: '#2a9d8f' },
	quick: { label: 'Quick report', color: '#6b7280' }
};

export function reportColor(kinds: readonly string[]): string {
	return REPORT_KINDS[kinds[0]]?.color ?? REPORT_KINDS.quick.color;
}

export function reportsGeojson(d: ObsOut): GeoJSON.FeatureCollection {
	return {
		type: 'FeatureCollection',
		features: d.features.map((f, i) => ({
			type: 'Feature',
			id: i,
			properties: { i, color: reportColor(f.properties.kinds) },
			geometry: f.geometry as unknown as GeoJSON.Geometry
		}))
	};
}

// ---- ATES --------------------------------------------------------------------------

/** ATES classes as Avalanche Canada draws them; "unrated" means the file didn't say. */
export const ATES: Record<string, { label: string; color: string }> = {
	non: { label: 'Non-avalanche', color: '#9ccc65' },
	simple: { label: 'Simple', color: '#2e9d4a' },
	challenging: { label: 'Challenging', color: '#1f6fd6' },
	complex: { label: 'Complex', color: '#1b1b1f' },
	extreme: { label: 'Extreme', color: '#c2185b' },
	unrated: { label: 'Unrated', color: '#8a8f98' }
};

export function atesGeojson(d: AtesOut): GeoJSON.FeatureCollection {
	return {
		type: 'FeatureCollection',
		features: d.features.map((f) => ({
			type: 'Feature',
			properties: {
				rating: f.properties.rating,
				name: f.properties.name,
				file: f.properties.file
			},
			geometry: f.geometry as unknown as GeoJSON.Geometry
		}))
	};
}
