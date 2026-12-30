// Per-device viewer preferences, kept in localStorage (which can be missing
// or blocked, so every access is guarded).
import {
	PRESSURE_CHOICES,
	readPressureChoiceFrom,
	type PressureChoice,
	type UnitSystem
} from './units';
import { BANDS, type BandName } from './bands';
import { readGroups, type Group } from './compare';
import type { StationMetric, StationTile } from './map/stations';

/** The forecast chart's second metric (charts/forecast.ts's Metric), or none. */
export type ChartOverlay = 'precip' | 'slr' | 'temp' | 'wind' | 'cloud' | 'fl' | 'none';
export const CHART_OVERLAYS: readonly ChartOverlay[] = [
	'precip',
	'slr',
	'temp',
	'wind',
	'cloud',
	'fl',
	'none'
] as const;
/** Colour mode. */
export type Theme = 'auto' | 'light' | 'dark';
/** Theme family: Live Sky (the weather behind the page) or a still, fixed sky. */
export type ThemeFamily = 'sky' | 'alpenglow' | 'glacier' | 'larch' | 'granite';
export const THEME_FAMILIES: readonly ThemeFamily[] = [
	'sky',
	'alpenglow',
	'glacier',
	'larch',
	'granite'
] as const;
/** Full: everything moves. Subtle: no falling snow or count-ups. Off: nothing moves. */
export type Motion = 'full' | 'subtle' | 'off';
export type { BandName };
/** The one weather layer on the map. */
export type MapWeather =
	| 'radar'
	| 'totals'
	| 'snowlevel'
	| 'temp'
	| 'ocean'
	| 'wind'
	| 'depth'
	| 'snowfall'
	| 'clouds'
	| 'pressure'
	| 'longrange'
	| 'off';
export const MAP_WEATHER: readonly MapWeather[] = [
	'radar',
	'totals',
	'snowlevel',
	'temp',
	'ocean',
	'wind',
	'depth',
	'snowfall',
	'clouds',
	'pressure',
	'longrange',
	'off'
] as const;
/** The long range layer (ECMWF's weeks and months ahead), against the usual: snowfall,
 *  the storm pattern (colder or milder, wetter or drier), the temperature, rain and snow,
 *  the pressure and wind, or the sea's temperature (NOAA's months). */
export type MapLongRange = 'snow' | 'pattern' | 'temp' | 'precip' | 'pressure' | 'sst';
export const MAP_LONG_RANGES: readonly MapLongRange[] = [
	'snow',
	'pattern',
	'temp',
	'precip',
	'pressure',
	'sst'
] as const;
/**
 * The wind layer: gusts near the ground, or the free-air wind at one of three heights,
 * low (850 hPa, about 1,500 m), mid (700 hPa, about 3,000 m: ridge level, still `ridge`
 * so the choice saved before stays) or high (250 hPa, about 10,000 m: the jet stream).
 */
export type MapWind = 'gust' | 'low' | 'ridge' | 'high';
export const MAP_WINDS: readonly MapWind[] = ['gust', 'low', 'ridge', 'high'] as const;
/** The ocean's temperature as it is, or against the usual for the day. */
export type MapOcean = 'actual' | 'anomaly';
export const MAP_OCEANS: readonly MapOcean[] = ['actual', 'anomaly'] as const;
/** The one terrain overlay on the map. */
export type MapOverlay = 'none' | 'slope' | 'aspect' | 'bands' | 'sun' | 'wind' | 'avalanche';
export const MAP_OVERLAYS: readonly MapOverlay[] = [
	'none',
	'slope',
	'aspect',
	'bands',
	'sun',
	'wind',
	'avalanche'
] as const;
/** Things drawn on top that can each be on or off. */
export type MapFeature =
	| 'runs'
	| 'unofficial'
	| 'peaks'
	| 'contours'
	| 'zones'
	| 'places'
	| 'glaciers'
	| 'stations'
	| 'obs'
	| 'ates'
	| 'names'
	| 'clouds3d';
export const MAP_FEATURES: readonly MapFeature[] = [
	'runs',
	'unofficial',
	'peaks',
	'contours',
	'zones',
	'places',
	'glaciers',
	'stations',
	'obs',
	'ates',
	'names',
	// Off until chosen (not one of NEW_FEATURES): more fun than useful.
	'clouds3d'
] as const;
/** Features added later that are on for everyone once, like the ones before them. */
const NEW_FEATURES: readonly MapFeature[] = ['places', 'glaciers', 'names', 'unofficial'];
/** The features version each of those arrived in: a browser that saw an older one gets
 *  only what came after it, so a feature switched off stays off. */
const ADDED_IN: Partial<Record<MapFeature, number>> = {
	places: 2,
	glaciers: 2,
	names: 3,
	unofficial: 4
};
const FEATURES_VERSION = '4';
export type MapShade = 'off' | 'light' | 'strong';
/** The base map: Esri/OpenTopoMap topo, Esri's undated imagery, or recent satellite views. */
export type MapBase = 'topo' | 'satellite' | 'recent';
export const MAP_BASES: readonly MapBase[] = ['topo', 'satellite', 'recent'] as const;
/** Recent satellite in natural colour, or snow vs cloud (snow cyan, cloud white). */
export type SatBands = 'natural' | 'snow';

function load<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
	try {
		const v = localStorage.getItem(key);
		return v !== null && (allowed as readonly string[]).includes(v) ? (v as T) : fallback;
	} catch {
		return fallback;
	}
}

function read(key: string): string | null {
	try {
		return localStorage.getItem(key);
	} catch {
		return null;
	}
}

/** The weather layer, from before it had its own setting (precipitation on/off + mode). */
function loadWeather(): MapWeather {
	const v = read('sw.mapWeather');
	if (v !== null && (MAP_WEATHER as readonly string[]).includes(v)) return v as MapWeather;
	if (read('sw.mapPrecip') === 'off') return 'off';
	return read('sw.mapMode') === 'totals' ? 'totals' : 'radar';
}

/** The Avalanche layer was two: a bulletin's problems, and the concern index. */
function loadOverlay(): MapOverlay {
	const v = read('sw.mapOverlay');
	if (v === 'problems' || v === 'concern') return 'avalanche';
	return load('sw.mapOverlay', MAP_OVERLAYS, 'none');
}

const loadStation = () => load('sw.mapStation', ['temp', 'wind', 'depth', 'new'] as const, 'temp');
const tileOf = (m: StationMetric): StationTile => (m === 'new' ? 'depth' : m);

function loadFeatures(): Set<MapFeature> {
	const v = read('sw.mapFeatures');
	if (v === null) {
		// Before: only ski runs could be switched off.
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- replaced wholesale on change
		const all = new Set<MapFeature>(['runs', 'peaks', 'contours', ...NEW_FEATURES]);
		if (read('sw.mapPistes') === 'off') all.delete('runs');
		return all;
	}
	// eslint-disable-next-line svelte/prefer-svelte-reactivity -- replaced wholesale on change
	const got = new Set(
		v.split(',').filter((f): f is MapFeature => (MAP_FEATURES as readonly string[]).includes(f))
	);
	// Huts, trailheads, passes, glaciers, cliffs, names and unofficial runs arrived later:
	// on once for everyone.
	const seen = Number(read('sw.mapFeaturesV') ?? '1') || 1;
	if (String(seen) !== FEATURES_VERSION) {
		for (const f of NEW_FEATURES) if ((ADDED_IN[f] ?? 0) > seen) got.add(f);
		save('sw.mapFeatures', [...got].join(','));
		save('sw.mapFeaturesV', FEATURES_VERSION);
	}
	return got;
}

function save(key: string, value: string): void {
	try {
		localStorage.setItem(key, value);
	} catch {
		// private window or blocked storage: the choice just won't persist
	}
}

class Prefs {
	units = $state<UnitSystem>(load('sw.units', ['imperial', 'metric'] as const, 'imperial'));
	/** The air pressure's unit: "auto" follows `units`. */
	pressureUnit = $state<PressureChoice>(load('sw.pressureUnit', PRESSURE_CHOICES, 'auto'));
	theme = $state<Theme>(load('sw.theme', ['auto', 'light', 'dark'] as const, 'auto'));
	themeFamily = $state<ThemeFamily>(load('sw.themeFamily', THEME_FAMILIES, 'sky'));
	motion = $state<Motion>(load('sw.motion', ['full', 'subtle', 'off'] as const, 'full'));
	/** The day-scrubbing strip under the forecast chart. */
	showTimeline = $state<'on' | 'off'>(load('sw.showTimeline', ['on', 'off'] as const, 'on'));
	/** The forecast chart's cloud view: detailed (a cross-section from the mountain's
	 *  heights up through the sky) or the three cloud layers. */
	cloudView = $state<'mountain' | 'layers'>(
		load('sw.cloudView', ['mountain', 'layers'] as const, 'mountain')
	);
	/** Snow totals on the forecast and Compare charts: a running total from now (lines keep
	 *  their place as the window moves) or from the first day the chart shows. */
	snowTotal = $state<'run' | 'window'>(load('sw.snowTotal', ['run', 'window'] as const, 'run'));
	/** A second metric drawn over the forecast chart's own, on the right-hand scale (a card
	 *  dragged onto the plot), or none. */
	chartOverlay = $state<ChartOverlay>(load('sw.chartOverlay', CHART_OVERLAYS, 'none'));
	band = $state<BandName>(load('sw.band', BANDS, 'mid'));
	mapWeather = $state<MapWeather>(loadWeather());
	mapWind = $state<MapWind>(load('sw.mapWind', MAP_WINDS, 'gust'));
	mapOcean = $state<MapOcean>(load('sw.mapOcean', MAP_OCEANS, 'actual'));
	mapLongRange = $state<MapLongRange>(load('sw.mapLongRange', MAP_LONG_RANGES, 'snow'));
	/** The sea-level pressure's isobars, highs and lows over the wind aloft. */
	mapWindIsobars = $state<'on' | 'off'>(load('sw.mapWindIsobars', ['on', 'off'] as const, 'on'));
	/** What the map's weather stations show, and the station card's tile. */
	mapStation = $state<StationMetric>(loadStation());
	stationTile = $state<StationTile>(tileOf(loadStation()));
	/** Radar's blind spots (blocked by ridges, overshooting valleys, out of range) filled
	 *  from the forecast, hatched; or radar only. */
	mapRadarGaps = $state<'on' | 'off'>(load('sw.mapRadarGaps', ['on', 'off'] as const, 'on'));
	/** Zoomed out, the full map is a globe (round, as the Earth is) or stays flat. */
	mapGlobe = $state<'on' | 'off'>(load('sw.mapGlobe', ['on', 'off'] as const, 'on'));
	mapOverlay = $state<MapOverlay>(loadOverlay());
	mapFeatures = $state<Set<MapFeature>>(loadFeatures());
	mapShade = $state<MapShade>(load('sw.mapShade', ['off', 'light', 'strong'] as const, 'light'));
	/** 3D terrain: for this visit only. The map always opens flat. */
	mapTerrain = $state<'on' | 'off'>('off');
	/** The Avalanche layer's warning has been read and accepted on this device (the one
	 *  before it, for the concern index alone, doesn't count: this one covers runouts). */
	avalancheAck = $state<boolean>(read('sw.avalancheAck') === '1');
	mapBase = $state<MapBase>(load('sw.mapBase', MAP_BASES, 'topo'));
	satBands = $state<SatBands>(load('sw.satBands', ['natural', 'snow'] as const, 'natural'));

	/** Overview order on phones: the order set on the Manage page, or most snow first. */
	sort = $state<'mine' | 'snow'>(load('sw.sort', ['mine', 'snow'] as const, 'mine'));

	/** Compare: saved groups of locations (this browser only) and the comparison open last
	 *  (its query string). */
	compareGroups = $state<Group[]>(readGroups(read('sw.compareGroups')));
	compareOpen = $state<string>(read('sw.compareOpen') ?? '');

	setCompareGroups(groups: Group[]) {
		this.compareGroups = groups;
		save('sw.compareGroups', JSON.stringify(groups));
	}

	setCompareOpen(query: string) {
		this.compareOpen = query;
		save('sw.compareOpen', query);
	}

	/** Webcams tab: start every camera's live video on opening it (this device only). */
	camsAutoplay = $state<'on' | 'off'>(load('sw.camsAutoplay', ['on', 'off'] as const, 'off'));

	setCamsAutoplay(on: boolean) {
		this.camsAutoplay = on ? 'on' : 'off';
		save('sw.camsAutoplay', this.camsAutoplay);
	}

	setSort(s: 'mine' | 'snow') {
		this.sort = s;
		save('sw.sort', s);
	}

	setUnits(u: UnitSystem) {
		this.units = u;
		save('sw.units', u);
	}

	setPressureUnit(u: PressureChoice) {
		this.pressureUnit = u;
		save('sw.pressureUnit', u);
	}

	setTheme(t: Theme) {
		this.theme = t;
		save('sw.theme', t);
	}

	setThemeFamily(f: ThemeFamily) {
		this.themeFamily = f;
		save('sw.themeFamily', f);
	}

	setMotion(m: Motion) {
		this.motion = m;
		save('sw.motion', m);
	}

	setShowTimeline(on: boolean) {
		this.showTimeline = on ? 'on' : 'off';
		save('sw.showTimeline', this.showTimeline);
	}

	setCloudView(v: 'mountain' | 'layers') {
		this.cloudView = v;
		save('sw.cloudView', v);
	}

	setChartOverlay(m: ChartOverlay) {
		this.chartOverlay = m;
		save('sw.chartOverlay', m);
	}

	setSnowTotal(t: 'run' | 'window') {
		this.snowTotal = t;
		save('sw.snowTotal', t);
	}

	setBand(b: BandName) {
		this.band = b;
		save('sw.band', b);
	}

	setMapWeather(w: MapWeather) {
		this.mapWeather = w;
		save('sw.mapWeather', w);
	}

	setMapWind(w: MapWind) {
		this.mapWind = w;
		save('sw.mapWind', w);
	}

	setMapOcean(v: MapOcean) {
		this.mapOcean = v;
		save('sw.mapOcean', v);
	}

	setMapLongRange(v: MapLongRange) {
		this.mapLongRange = v;
		save('sw.mapLongRange', v);
	}

	setMapWindIsobars(on: boolean) {
		this.mapWindIsobars = on ? 'on' : 'off';
		save('sw.mapWindIsobars', this.mapWindIsobars);
	}

	setMapGlobe(on: boolean) {
		this.mapGlobe = on ? 'on' : 'off';
		save('sw.mapGlobe', this.mapGlobe);
	}

	/** What the map's stations show; the station card opens on it too. */
	setMapStation(m: StationMetric) {
		this.mapStation = m;
		save('sw.mapStation', m);
		this.stationTile = tileOf(m);
	}
	/** The station card's tile; the map's stations follow where they can show it. */
	setStationTile(t: StationTile) {
		if (t === 'temp' || t === 'wind' || (t === 'depth' && this.mapStation !== 'new'))
			this.setMapStation(t);
		this.stationTile = t;
	}

	setMapRadarGaps(on: boolean) {
		this.mapRadarGaps = on ? 'on' : 'off';
		save('sw.mapRadarGaps', this.mapRadarGaps);
	}

	setMapOverlay(o: MapOverlay) {
		this.mapOverlay = o;
		save('sw.mapOverlay', o);
	}

	setMapFeature(f: MapFeature, on: boolean) {
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- replaced wholesale on change
		const next = new Set(this.mapFeatures);
		if (on) next.add(f);
		else next.delete(f);
		this.mapFeatures = next;
		save('sw.mapFeatures', [...next].join(','));
		save('sw.mapFeaturesV', FEATURES_VERSION);
	}

	setMapShade(s: MapShade) {
		this.mapShade = s;
		save('sw.mapShade', s);
	}

	setMapBase(base: MapBase) {
		this.mapBase = base;
		save('sw.mapBase', base);
	}

	setSatBands(b: SatBands) {
		this.satBands = b;
		save('sw.satBands', b);
	}

	acceptAvalanche() {
		this.avalancheAck = true;
		save('sw.avalancheAck', '1');
	}

	setMapTerrain(on: boolean) {
		this.mapTerrain = on ? 'on' : 'off';
	}
}

export const prefs = new Prefs();
readPressureChoiceFrom(() => prefs.pressureUnit);
