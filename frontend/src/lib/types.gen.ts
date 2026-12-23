// Generated from backend/snowwatch/api/models.py by `npm run types`. Do not edit.

/**
 * Every response shape, exported as one JSON Schema for the TypeScript types.
 */
export interface ApiTypes {
	admin_locations: Location[];
	ates: AtesOut;
	avalanche: {
		[k: string]: AvalancheView;
	};
	avalanche_zones: ZonesOut;
	budget: BudgetOut;
	catalog: CatalogItem[];
	catalog_add: CatalogAddOut;
	catalog_add_in: CatalogAddIn;
	compare: CompareOut;
	job: JobOut;
	locations: LocationSummary[];
	lookups: LookupStatus;
	map_clouds: MapCloudsOut;
	map_concern: ConcernOut;
	map_point: PointOut;
	map_station_days: StationDaysOut;
	map_stations: StationsOut;
	map_weather_stations: StationsNowOut;
	map_wind: MapWindOut;
	me: Me;
	meta: MetaOut;
	nearby: NearbyOut;
	observations: ObsOut;
	overlay_files: OverlayFile[];
	overview: OverviewRow[];
	plan: PlanOut;
	resolve_in: ResolveIn;
	resolve_out: ResolveOut;
	runs: RunOut[];
	sat: SatOut;
	save: SaveOut;
	snapshot: Snapshot;
	status: StatusOut;
	trend: TrendOut;
	verification: VerificationOut;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "Location".
 */
export interface Location {
	active?: boolean;
	avy?: AvyRef | null;
	bands: Band[];
	catalog_ref?: string | null;
	country: 'US' | 'CA';
	id: string;
	kind: 'resort' | 'backcountry';
	links?: {
		[k: string]: string;
	};
	name: string;
	nws_office?: string | null;
	radar_station?: string | null;
	region?: string;
	snotel?: string | null;
	sort_order?: number;
	tz?: string | null;
	webcams?: Webcam[];
}
/**
 * Where to find the avalanche forecast. Canadian zones are looked up by point.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "AvyRef".
 */
export interface AvyRef {
	center_id?: string | null;
	provider: 'nac' | 'avcan';
	zone_id?: string | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "Band".
 */
export interface Band {
	band: 'base' | 'mid' | 'summit';
	elev_m: number;
	label: string;
	lat: number;
	lon: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "Webcam".
 */
export interface Webcam {
	image_url?: string | null;
	name: string;
	url: string;
	video_url?: string | null;
}
/**
 * Every ATES file the owner has supplied, as one collection.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "AtesOut".
 */
export interface AtesOut {
	features: AtesFeature[];
	files: OverlayFile[];
	type?: 'FeatureCollection';
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "AtesFeature".
 */
export interface AtesFeature {
	geometry: {
		[k: string]: unknown;
	};
	properties: AtesProps;
	type?: 'Feature';
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "AtesProps".
 */
export interface AtesProps {
	file: string;
	name: string;
	rating: 'non' | 'simple' | 'challenging' | 'complex' | 'extreme' | 'unrated';
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "OverlayFile".
 */
export interface OverlayFile {
	bytes: number;
	error?: string | null;
	features: number;
	name: string;
	ratings: {
		[k: string]: number;
	};
}
/**
 * What the app may show right now.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "AvalancheView".
 */
export interface AvalancheView {
	doc: AvalancheDoc | null;
	held?: boolean;
	location_id: string;
	status: 'current' | 'expired' | 'no_rating' | 'none';
	today_max: number | null;
}
/**
 * One location's forecast, normalised from either provider.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "AvalancheDoc".
 */
export interface AvalancheDoc {
	center: string | null;
	center_id: string | null;
	days?: AvyDay[];
	expires_at: string | null;
	issued_at: string | null;
	link: string | null;
	off_season?: boolean;
	problems?: AvyProblem[];
	provider: string;
	summary?: string | null;
	zone: string | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "AvyDay".
 */
export interface AvyDay {
	alpine: number | null;
	below: number | null;
	date: string;
	treeline: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "AvyProblem".
 */
export interface AvyProblem {
	aspects?: string[];
	elevations?: string[];
	likelihood?: string | null;
	name: string;
	size?: string | null;
}
/**
 * Every forecast zone in the map's box, as published, with expiry applied now.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ZonesOut".
 */
export interface ZonesOut {
	features: ZoneFeature[];
	generated_at: string | null;
	problem_slope_deg?: number;
	spot_km?: number;
	treeline: TreelineRule[];
	treeline_spots: TreelineSpot[];
	type?: 'FeatureCollection';
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ZoneFeature".
 */
export interface ZoneFeature {
	geometry: {
		[k: string]: unknown;
	};
	id: string;
	properties: ZoneProps;
	type?: 'Feature';
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ZoneProps".
 */
export interface ZoneProps {
	id: string;
	today: string;
	tz: string;
	view: AvalancheView;
}
/**
 * Where the treeline band is: the first rule whose conditions all match wins.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "TreelineRule".
 */
export interface TreelineRule {
	/**
	 * @minItems 2
	 * @maxItems 2
	 */
	band: [number, number];
	box?: [number, number, number, number] | null;
	center?: string | null;
	name: string;
	zone?: string | null;
}
/**
 * The owner's treeline numbers near one location.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "TreelineSpot".
 */
export interface TreelineSpot {
	/**
	 * @minItems 2
	 * @maxItems 2
	 */
	band: [number, number];
	lat: number;
	location_id: string;
	lon: number;
	name: string;
}
/**
 * Estimated daily Open-Meteo use. `per_location` and `total` count against the public
 * daily limit (`budget`): everything without a self-hosted server, only ensembles with
 * one (`local_forecasts`).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "BudgetOut".
 */
export interface BudgetOut {
	active: number;
	budget: number;
	ensembles_available?: number;
	ensembles_local?: string[];
	ensembles_total: number;
	forecasts_total: number;
	local_forecasts: boolean;
	max_locations: number;
	per_location: {
		[k: string]: number;
	};
	public_used_today: number;
	tier?: number;
	tier_fits?: boolean;
	tier_label?: string;
	tiers?: TierOut[];
	total: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "TierOut".
 */
export interface TierOut {
	label: string;
	n: number;
	weight: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CatalogItem".
 */
export interface CatalogItem {
	country: string | null;
	id: string;
	lat: number;
	lon: number;
	max_elev_m: number | null;
	min_elev_m: number | null;
	name: string;
	region: string | null;
	website: string | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CatalogAddOut".
 */
export interface CatalogAddOut {
	jobs: JobOut[];
	skipped?: {
		[k: string]: string;
	};
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "JobOut".
 */
export interface JobOut {
	arg?: string | null;
	created_at: string;
	error: string | null;
	finished_at: string | null;
	id: number;
	kind: string;
	location_id: string | null;
	status: string;
}
/**
 * Ski areas to add from the catalog, each resolved and saved by the worker.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CatalogAddIn".
 */
export interface CatalogAddIn {
	/**
	 * @minItems 1
	 * @maxItems 25
	 */
	ids: [string, ...string[]];
}
/**
 * Every location's days at each band, for ranking them on Compare's Add list.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CompareOut".
 */
export interface CompareOut {
	rows: CompareRow[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CompareRow".
 */
export interface CompareRow {
	bands: CompareBand[];
	id: string;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CompareBand".
 */
export interface CompareBand {
	band: string;
	days: CompareDay[];
	elev_m: number;
}
/**
 * One location's day at one band (a night goes with its evening's date).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CompareDay".
 */
export interface CompareDay {
	cloud: number | null;
	date: string;
	fl_min_m: number | null;
	gust_kmh: number | null;
	rain_mm: number;
	sl_min_m: number | null;
	slr: number | null;
	snow_cm: number;
	tmax_c: number | null;
	tmin_c: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "LocationSummary".
 */
export interface LocationSummary {
	alerts?: number;
	bands: BandSummary[];
	country: string;
	d11_16_cm?: number | null;
	d11_16_p10_cm?: number | null;
	d11_16_p90_cm?: number | null;
	d6_10_cm?: number | null;
	generated_at?: string | null;
	id: string;
	kind: string;
	last24_cm?: number | null;
	name: string;
	next5_cm?: number | null;
	next5_p10_cm?: number | null;
	next5_p90_cm?: number | null;
	region: string;
	run_id?: number | null;
	tz: string | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "BandSummary".
 */
export interface BandSummary {
	band: string;
	elev_m: number;
	label: string;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "LookupStatus".
 */
export interface LookupStatus {
	avy_zones: number;
	ski_areas: number;
	snotel_stations: number;
}
/**
 * Each location's cloud layers for the map's 3D clouds: an approximation.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "MapCloudsOut".
 */
export interface MapCloudsOut {
	locations: MapCloudsLocation[];
}
/**
 * A location's cloud layers hour by hour, placed at its middle, with the heights its
 * bands span (so the map can say whether the summit is above the cloud).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "MapCloudsLocation".
 */
export interface MapCloudsLocation {
	base_m: number;
	clouds: CloudsOut;
	generated_at: string;
	id: string;
	lat: number;
	lon: number;
	name: string;
	summit_m: number;
}
/**
 * The cloud layers above a location hour by hour, from one model's cloud cover at each
 * pressure level (analysis/clouds.py): an approximation, for the map's 3D clouds.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CloudsOut".
 */
export interface CloudsOut {
	cover: (number | null)[];
	layers: [number, number, number][][];
	model: string;
	start: number;
	step_h?: number;
}
/**
 * The Avalanche layer's settings (config `terrain:`): the experimental concern index
 * and the runouts, for every visitor unless HAZARD_INDEX is off. The browser works both
 * out from these.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ConcernOut".
 */
export interface ConcernOut {
	caption: string;
	/**
	 * @minItems 3
	 * @maxItems 3
	 */
	classes: [number, number, number];
	likelihood: {
		[k: string]: number;
	};
	match_none: number;
	match_other: number;
	runout_angle: [number, number][];
	runout_max_head_m: number;
	runout_min_area_m2: number;
	runout_min_class: number;
	/**
	 * @minItems 2
	 * @maxItems 2
	 */
	runout_slope: [number, number];
	size: [number, number][];
	slope: [number, number][];
	sun: number;
	sun_hours: number;
	wind_effect: number;
	wind_loaded: number;
	wind_scoured: number;
	wind_snow_cm: number;
}
/**
 * What the map's weather says at a point (GET /api/map/point).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PointOut".
 */
export interface PointOut {
	aloft?: PointAloft[];
	cpc?: CpcPoint | null;
	depth: PointDepth | null;
	elevations?: number[];
	generated: string | null;
	gust: PointValue[];
	inside: boolean;
	lat: number;
	lon: number;
	long_range?: LongRangePoint | null;
	min_snow_cm: number;
	min_wind_kmh: number;
	observed: PointObserved[];
	pressure?: PointPressure[];
	rates: PointRate[];
	ridge: PointWind[];
	roses: RoseOut[];
	sea?: PointSea | null;
	snow_level: PointValue[];
	temp?: PointTemp[];
	temp_lapse_c_per_km?: number;
	totals: PointTotal[];
	wide?: boolean;
}
/**
 * The wind at one height through the forecast: from the fine pictures over the box
 * while they last, then (and beyond the box) from the coarse ones over the world.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PointAloft".
 */
export interface PointAloft {
	hpa: number;
	winds: PointWind[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PointWind".
 */
export interface PointWind {
	dir: number | null;
	kmh: number | null;
	t: number;
}
/**
 * NOAA's forecasters at a point in the US: their outlooks and heavy-snow risk.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CpcPoint".
 */
export interface CpcPoint {
	heavy_snow?: CpcSnow[];
	outlooks?: CpcOutlook[];
}
/**
 * A heavy-snow risk area over a point.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CpcSnow".
 */
export interface CpcSnow {
	end: string;
	risk: string;
	start: string;
}
/**
 * CPC's 8–14 day or week 3–4 outlook at a point.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CpcOutlook".
 */
export interface CpcOutlook {
	end: string;
	issued: string;
	kind: string;
	label: string;
	precip: CpcCall | null;
	start: string;
	temp: CpcCall | null;
}
/**
 * One of CPC's outlooks at a point: the favoured third and its chance (%).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CpcCall".
 */
export interface CpcCall {
	cat: string;
	prob: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PointDepth".
 */
export interface PointDepth {
	cm: number | null;
	src: {
		[k: string]: string;
	};
	t: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PointValue".
 */
export interface PointValue {
	t: number;
	value: number | null;
}
/**
 * EC46's weeks and SEAS5's months past them at a point: the area's pattern, from
 * cells ~36 km across.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "LongRangePoint".
 */
export interface LongRangePoint {
	model?: string;
	months?: LongRangeMonth[];
	nmme_run?: number | null;
	run: number;
	seas5_run?: number | null;
	weeks: LongRangeWeek[];
}
/**
 * One month of SEAS5 at a point: the same, without chances; and NMME's systems for
 * the same month, when there are.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "LongRangeMonth".
 */
export interface LongRangeMonth {
	end: number;
	msl_anom_hpa: number | null;
	precip_mm: number | null;
	precip_usual_mm: number | null;
	snow_mm: number | null;
	snow_usual_mm: number | null;
	start: number;
	systems?: SystemMonth[];
	t_anom_c: number | null;
}
/**
 * One of NMME's seasonal systems for a month at a point (nmme.py).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SystemMonth".
 */
export interface SystemMonth {
	centre: string;
	name: string;
	precip_mm: number | null;
	precip_usual_mm: number | null;
	t_anom_c: number | null;
}
/**
 * One week of EC46 at a point (GET /api/map/point).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "LongRangeWeek".
 */
export interface LongRangeWeek {
	msl_anom_hpa: number | null;
	precip_mm: number | null;
	precip_usual_mm: number | null;
	precip_wetter_pct: number | null;
	snow_mm: number | null;
	snow_usual_mm: number | null;
	start: number;
	t_anom_c: number | null;
	t_warmer_pct: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PointObserved".
 */
export interface PointObserved {
	cm: number | null;
	end: number;
	hours: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PointPressure".
 */
export interface PointPressure {
	msl: number | null;
	sd?: number | null;
	t: number;
}
/**
 * One frame of the precipitation timeline at the point.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PointRate".
 */
export interface PointRate {
	filled?: boolean;
	high: number | null;
	kind: string;
	low: number | null;
	span_h: number;
	t: number;
	type: ('snow' | 'mix' | 'rain') | null;
}
/**
 * Where wind would drift new snow: snowfall × ridge wind per sector (N first, clockwise).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "RoseOut".
 */
export interface RoseOut {
	label: string;
	loading: string[];
	mean_kmh: number | null;
	sectors: number[];
	snow_cm: number;
	wind_from: string | null;
	window: string;
}
/**
 * The sea's temperature at or near the point (layers `sst` and `widesst`).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PointSea".
 */
export interface PointSea {
	c: number;
	t: number;
	water: boolean;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PointTemp".
 */
export interface PointTemp {
	c: number | null;
	sea_c: number | null;
	t: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PointTotal".
 */
export interface PointTotal {
	by_elevation?: number[] | null;
	cm: number | null;
	end: number;
	hours: number;
	source: string;
	start: number;
	window: number;
}
/**
 * One station's last five days.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "StationDaysOut".
 */
export interface StationDaysOut {
	hours_from: string;
	station: WeatherStation;
}
/**
 * A station with its last five days.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "WeatherStation".
 */
export interface WeatherStation {
	depth_cm?: number | null;
	elev_m?: number | null;
	gust_kmh?: number | null;
	hourly: StationSeries;
	humidity?: number | null;
	id: string;
	kind: 'mountain' | 'snow' | 'weather' | 'road' | 'home';
	lat: number;
	lon: number;
	name: string;
	network: string;
	new24_cm?: number | null;
	obs_time: string;
	precip24_mm?: number | null;
	swe_mm?: number | null;
	temp_c?: number | null;
	tz: string;
	url?: string | null;
	wind_dir?: number | null;
	wind_kmh?: number | null;
}
/**
 * One of each an hour from the file's `hours_from` on, null where it sent nothing; the
 * whole list null for what it doesn't measure.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "StationSeries".
 */
export interface StationSeries {
	depth_cm?: (number | null)[] | null;
	gust_kmh?: (number | null)[] | null;
	humidity?: (number | null)[] | null;
	precip_mm?: (number | null)[] | null;
	swe_mm?: (number | null)[] | null;
	temp_c?: (number | null)[] | null;
	wind_dir?: (number | null)[] | null;
	wind_kmh?: (number | null)[] | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "StationsOut".
 */
export interface StationsOut {
	errors?: string[];
	generated_at: string;
	stations: MapStation[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "MapStation".
 */
export interface MapStation {
	change24_cm: number | null;
	daily: StationDay[];
	depth_cm: number | null;
	elev_m: number | null;
	id: string;
	lat: number;
	lon: number;
	name: string;
	network: 'snotel' | 'bc';
	obs_time: string | null;
	url?: string | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "StationDay".
 */
export interface StationDay {
	date: string;
	depth_cm: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "StationsNowOut".
 */
export interface StationsNowOut {
	errors?: string[];
	generated_at: string;
	stations: StationNow[];
}
/**
 * A station as the map draws it: each value its newest reading, null when that's too
 * old to be now (or it doesn't measure it).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "StationNow".
 */
export interface StationNow {
	depth_cm?: number | null;
	elev_m?: number | null;
	gust_kmh?: number | null;
	humidity?: number | null;
	id: string;
	kind: 'mountain' | 'snow' | 'weather' | 'road' | 'home';
	lat: number;
	lon: number;
	name: string;
	network: string;
	new24_cm?: number | null;
	obs_time: string;
	precip24_mm?: number | null;
	swe_mm?: number | null;
	temp_c?: number | null;
	wind_dir?: number | null;
	wind_kmh?: number | null;
}
/**
 * Wind and new snow per location for the map's wind-effect layer.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "MapWindOut".
 */
export interface MapWindOut {
	locations: MapWindLocation[];
	min_snow_cm: number;
	min_wind_kmh: number;
}
/**
 * A location's loading roses, placed at its summit (where the wind is taken).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "MapWindLocation".
 */
export interface MapWindLocation {
	flags?: Flag[];
	generated_at: string;
	id: string;
	lat: number;
	lon: number;
	name: string;
	roses: RoseOut[];
}
/**
 * Something worth a look (see docs/ARCHITECTURE.md). The browser words it in your units.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "Flag".
 */
export interface Flag {
	date?: string | null;
	detail?: string | null;
	first_run?: number | null;
	model?: string | null;
	period_key?: string | null;
	severity: string;
	type: string;
	value?: number | null;
	value2?: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "Me".
 */
export interface Me {
	is_owner: boolean;
	owner_login_enabled: boolean;
}
/**
 * About this server: version, and numbers the app shows instead of hard-coding them.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "MetaOut".
 */
export interface MetaOut {
	commit: string | null;
	hazard_index?: boolean;
	local_forecasts?: boolean;
	open_meteo_daily_budget: number;
	powder_cm: number;
	snowfall_cm_per_mm: number;
	storm_cm: number;
	version: string;
}
/**
 * What was measured and reported around a location (the Observed tab): the
 * closest snow stations and recent field reports (Avalanche Canada's Mountain
 * Information Network and NWAC's observations), read from the files the map's layers
 * use.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "NearbyOut".
 */
export interface NearbyOut {
	area_reports?: NearbyReport[];
	avalanche?: AvalancheView | null;
	board?: BoardOut | null;
	location_id: string;
	near_km?: number;
	photo_reports?: NearbyReport[];
	radius_km: number;
	reports: NearbyReport[];
	reports_at: string | null;
	reports_days: number | null;
	stations: NearbyStation[];
	stations_at: string | null;
	zone_id?: string | null;
	zone_name?: string | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "NearbyReport".
 */
export interface NearbyReport {
	distance_km: number;
	group?: ('near' | 'zone') | null;
	report: ObsProps;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ObsProps".
 */
export interface ObsProps {
	avalanche_note?: string | null;
	center?: string | null;
	day?: string | null;
	id: string;
	images: number;
	instability_note?: string | null;
	kinds: string[];
	observer?: string | null;
	photos?: ObsPhoto[];
	region: string;
	signs?: ObsSign[];
	source?: 'min' | 'nwac';
	summary?: string | null;
	time: string;
	title: string;
	url: string | null;
	zone?: string | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ObsPhoto".
 */
export interface ObsPhoto {
	caption?: string;
	height?: number | null;
	thumb: string;
	url: string;
	width?: number | null;
}
/**
 * A sign of instability an observer reported (NWAC's form).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ObsSign".
 */
export interface ObsSign {
	extent?: string | null;
	kind:
		| 'avalanches_caught'
		| 'avalanches_triggered'
		| 'avalanches_observed'
		| 'collapsing'
		| 'cracking';
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "BoardOut".
 */
export interface BoardOut {
	dates: string[];
	forecast?: BoardForecast | null;
	now: number;
	rows?: BoardRow[];
	wind?: BoardWind | null;
}
/**
 * The snow forecast for each day by the last run before it began. None for today,
 * which isn't over, and days without one.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "BoardForecast".
 */
export interface BoardForecast {
	elev_m: number;
	snow_cm: (number | null)[];
}
/**
 * A station's snow. One value an hour from the first day's midnight, to the last
 * day's end: depth and temperature on the hour, new snow and rain in the hour after it.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "BoardRow".
 */
export interface BoardRow {
	depth_cm: (number | null)[];
	elev_m: number | null;
	group: 'on' | 'near';
	id: string;
	km: number;
	layers?: SnowLayer[];
	name: string;
	network: string;
	new_cm: (number | null)[];
	old_cm?: number | null;
	rain_mm?: (number | null)[] | null;
	temp_c?: (number | null)[] | null;
	url?: string | null;
}
/**
 * Some of what lies on top of the older snow: a day's snow, or a crust.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SnowLayer".
 */
export interface SnowLayer {
	cm?: number;
	crust?: boolean;
	day: number;
	temp_c?: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "BoardWind".
 */
export interface BoardWind {
	elev_m: number | null;
	group: 'on' | 'near';
	gust_kmh: (number | null)[];
	id: string;
	km: number;
	name: string;
	network: string;
	url?: string | null;
	wind_dir: (number | null)[];
	wind_kmh: (number | null)[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "NearbyStation".
 */
export interface NearbyStation {
	distance_km: number;
	station: MapStation;
}
/**
 * Recent field reports in the map's box.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ObsOut".
 */
export interface ObsOut {
	days: number;
	errors?: string[];
	features: ObsFeature[];
	generated_at: string | null;
	type?: 'FeatureCollection';
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ObsFeature".
 */
export interface ObsFeature {
	geometry: {
		[k: string]: unknown;
	};
	properties: ObsProps;
	type?: 'Feature';
}
/**
 * One location on the Overview and Calendar pages (mid band).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "OverviewRow".
 */
export interface OverviewRow {
	alerts?: string[];
	best_day?: BestDay | null;
	country: string;
	d11_16_cm?: number | null;
	d11_16_p10_cm?: number | null;
	d11_16_p90_cm?: number | null;
	d6_10_cm?: number | null;
	danger?: DangerChip | null;
	flags?: Flag[];
	generated_at?: string | null;
	id: string;
	kind: string;
	last24_cm?: number | null;
	lat?: number | null;
	lon?: number | null;
	name: string;
	next5_cm?: number | null;
	next5_p10_cm?: number | null;
	next5_p90_cm?: number | null;
	periods?: OverviewPeriod[];
	powder_dates?: string[];
	region: string;
	run_id?: number | null;
	snow_depth_cm?: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "BestDay".
 */
export interface BestDay {
	date: string;
	label: string;
	rating: string;
	score: number;
}
/**
 * The highest avalanche rating for a day, when the forecast is current.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "DangerChip".
 */
export interface DangerChip {
	level: number | null;
	status: string;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "OverviewPeriod".
 */
export interface OverviewPeriod {
	date: string;
	key: string;
	kind: string;
	label: string;
	ptype?: string;
	rain_mm?: number | null;
	snow_cm: number | null;
}
/**
 * Plan a day: every location on one date.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PlanOut".
 */
export interface PlanOut {
	date: string;
	dates: PlanDate[];
	rows: PlanRow[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PlanDate".
 */
export interface PlanDate {
	date: string;
	label: string;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PlanRow".
 */
export interface PlanRow {
	danger: DangerChip;
	day: DayOut | null;
	id: string;
	kind: string;
	name: string;
	region: string;
}
/**
 * One day for Plan a day and the ski-day rating. Snow and temperatures at mid.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "DayOut".
 */
export interface DayOut {
	cloud_low: number | null;
	date: string;
	day_cm: number | null;
	gust_max_kmh: number | null;
	label: string;
	overnight_cm: number | null;
	quality: string | null;
	rain_mm: number | null;
	rating: string | null;
	reasons?: Reason[];
	score: number | null;
	tmax_c: number | null;
	tmin_c: number | null;
	vis_min_m: number | null;
	wcode: number | null;
}
/**
 * Why a day got its rating. The browser words it in the viewer's units.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "Reason".
 */
export interface Reason {
	code: string;
	value?: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ResolveIn".
 */
export interface ResolveIn {
	catalog_id?: string | null;
	kind?: 'resort' | 'backcountry';
	name?: string;
	/**
	 * @minItems 1
	 */
	pins: [Pin, ...Pin[]];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "Pin".
 */
export interface Pin {
	band: 'base' | 'mid' | 'summit';
	elev_m?: number | null;
	label?: string | null;
	lat: number;
	lon: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ResolveOut".
 */
export interface ResolveOut {
	avy: AvyRef | null;
	avy_name: string | null;
	bands: Band[];
	country: 'US' | 'CA';
	id: string;
	kind: string;
	links: {
		[k: string]: string;
	};
	name: string;
	nws_office: string | null;
	radar_station: string | null;
	region: string;
	snotel: string | null;
	snotel_candidates: SnotelCandidate[];
	tz: string | null;
	warnings: string[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SnotelCandidate".
 */
export interface SnotelCandidate {
	distance_km: number;
	elev_m: number | null;
	name: string;
	triplet: string;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "RunOut".
 */
export interface RunOut {
	api_weight: number;
	errors: string[];
	finished_at: string | null;
	id: number;
	kind: string;
	started_at: string;
	status: string;
}
/**
 * The map's recent satellite imagery: daily VIIRS everywhere, and per location a
 * stitched newest-clear view and the newest whole clear scenes (Sentinel-2, Landsat).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SatOut".
 */
export interface SatOut {
	attribution?: string[];
	days?: number;
	generated_at?: string | null;
	locations?: SatLocation[];
	min_clear_pct?: number;
	scene_days?: number;
	viirs_date?: string | null;
	wide_km?: number | null;
	wide_zooms?: number[];
	zooms?: number[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SatLocation".
 */
export interface SatLocation {
	box?: [number, number, number, number] | null;
	checked_at?: string | null;
	composite?: SatComposite | null;
	error?: string | null;
	id: string;
	lat: number;
	lon: number;
	name: string;
	scenes?: SatScene[];
	wide?: SatComposite | null;
	wide_box?: [number, number, number, number] | null;
}
/**
 * The newest clear view of the area, stitched from passes (see `stitch`).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SatComposite".
 */
export interface SatComposite {
	at_location: string | null;
	filled_pct: number;
	latest_pass: string | null;
	layers: SatLayer[];
	lines?: [number, number][][];
	parts: SatPart[];
	view: string;
}
/**
 * One pass in a stitched view.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SatLayer".
 */
export interface SatLayer {
	id: string;
	platform: string;
	share_pct: number;
	time: string;
}
/**
 * Where one pass supplies a stitched view, for the map's outlines and dates.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SatPart".
 */
export interface SatPart {
	polygons: [number, number][][][];
	share_pct: number;
	time: string;
}
/**
 * One pass that covers the whole area and sees most of it: a coherent picture.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SatScene".
 */
export interface SatScene {
	clear_pct: number;
	id: string;
	nodata_pct: number;
	platform: string;
	snow_pct: number;
	time: string;
	view: string;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SaveOut".
 */
export interface SaveOut {
	job_id: number | null;
	location: Location;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "Snapshot".
 */
export interface Snapshot {
	alerts?: Alert[];
	backcountry?: BackcountryOut | null;
	bands: BandOut[];
	basis_switch: string | null;
	calibration?: CalibrationOut | null;
	clouds?: CloudsOut | null;
	daily: DailyRow[];
	days?: DayOut[];
	depth_method: string;
	ensembles: {
		[k: string]: number;
	};
	flags?: Flag[];
	generated_at: string;
	less_certain_from?: string[];
	location: LocationMeta;
	model_runs?: {
		[k: string]: string;
	};
	models: string[];
	now: string;
	on_mountain?: MountainStation[];
	past_info?: PastInfo | null;
	pressure?: PressureOut | null;
	ridge?: RidgeOut | null;
	run_id: number | null;
	sky?: SkyOut | null;
	snotel?: Snotel | null;
	snowpack?: SnowpackOut | null;
	spot?: SpotInfo | null;
	sun: SunDay[];
	version?: number;
	warnings?: string[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "Alert".
 */
export interface Alert {
	ends: string | null;
	event: string | null;
	headline: string | null;
	onset: string | null;
	severity: string | null;
	url: string | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "BackcountryOut".
 */
export interface BackcountryOut {
	corn?: CornDay[];
	outlook?: OutlookDay[];
	outlook_steps?: OutlookSteps | null;
	refreeze: RefreezeNight[];
	rose: RoseOut[];
	sky: SkyDay[];
	storm: StormOut;
	warming: WarmingOut;
}
/**
 * A spring corn window: after a refreeze, when sunny aspects soften (an estimate
 * from the sun on 35° slopes and the temperature at mid).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CornDay".
 */
export interface CornDay {
	date: string;
	refreeze: string;
	windows: CornWindow[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CornWindow".
 */
export interface CornWindow {
	aspect: string;
	end: string;
	start: string;
}
/**
 * One calendar day of avalanche weather: what the forecast would do to the
 * snowpack, and the day's touring weather. Not a danger rating: it knows nothing of
 * the snowpack itself. Snow, wind, sky and the thaw are the summit's; rain, the
 * freezing level and warming are mid's.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "OutlookDay".
 */
export interface OutlookDay {
	date: string;
	fl_max_m: number | null;
	levels: OutlookLevels;
	loading?: string[];
	new_cm: number | null;
	rain_mm: number | null;
	rain_to_m: number | null;
	refreeze?: RefreezeNight[];
	sky?: SkyDay | null;
	storm_cm: number | null;
	stress: number;
	sun_kwh?: {
		[k: string]: number | null;
	} | null;
	temp_rise_c: number | null;
	thaw_h: number;
	trend: string | null;
	wind_from: string | null;
	wind_kmh: number | null;
}
/**
 * How hard each weather factor pushes on the snowpack: 0 nothing, 1 some,
 * 2 strong, 3 very strong (thresholds in config `backcountry:`).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "OutlookLevels".
 */
export interface OutlookLevels {
	rain: number;
	snow: number;
	sun?: number;
	warm: number;
	wind: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "RefreezeNight".
 */
export interface RefreezeNight {
	band: string;
	clear_frac: number | null;
	date: string;
	low_c: number | null;
	status: string;
}
/**
 * Daytime sky at the summit: mean cloud per layer (%) and the lowest visibility.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SkyDay".
 */
export interface SkyDay {
	cloud_high: number | null;
	cloud_low: number | null;
	cloud_mid: number | null;
	date: string;
	fog_h?: number | null;
	rime_h?: number | null;
	vis_min_m: number | null;
}
/**
 * The values where each outlook factor becomes some, strong and very strong
 * (config `backcountry:`), so the page can say what its levels mean.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "OutlookSteps".
 */
export interface OutlookSteps {
	rain_mm: number[];
	rise_c: number[];
	snow_cm: number[];
	storm_cm: number[];
	sun_kwh?: number[];
	thaw_h: number[];
	wind_kmh: number[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "StormOut".
 */
export interface StormOut {
	next48_cm: number | null;
	past72_cm: number | null;
}
/**
 * The biggest 24 h warming in the next 72 h, and rain falling on snow.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "WarmingOut".
 */
export interface WarmingOut {
	fl_rise_at: string | null;
	fl_rise_m: number | null;
	rain_on_snow_mm: number | null;
	temp_rise_at: string | null;
	temp_rise_c: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "BandOut".
 */
export interface BandOut {
	band: string;
	elev_m: number;
	hourly: HourlyOut;
	label: string;
	past?: HourlyOut | null;
	past_depth?: DepthDay[] | null;
	past_src?: PastSources | null;
	periods: PeriodOut[];
	stats: ElevationOut;
	windows: {
		[k: string]: WindowOut;
	};
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "HourlyOut".
 */
export interface HourlyOut {
	cloud: (number | null)[];
	cloud_high: (number | null)[];
	cloud_low: (number | null)[];
	cloud_mid: (number | null)[];
	fl_hi: (number | null)[];
	fl_lo: (number | null)[];
	fl_m: (number | null)[];
	frz?: (string | null)[];
	gust_kmh: (number | null)[];
	is_day: (number | null)[];
	msl_hpa?: (number | null)[];
	pop: (number | null)[];
	pressure_hpa?: (number | null)[];
	ptype: string[];
	rain_mm: (number | null)[];
	slr?: (number | null)[];
	snow_cm: (number | null)[];
	snow_level_how?: (string | null)[];
	snow_level_m: (number | null)[];
	swe_mm: (number | null)[];
	t: string[];
	temp_c: (number | null)[];
	temp_hi: (number | null)[];
	temp_lo: (number | null)[];
	visibility_m: (number | null)[];
	water_mm: (number | null)[];
	wcode: (number | null)[];
	wdir: (number | null)[];
	wetbulb_c?: (number | null)[];
	wind_hi: (number | null)[];
	wind_kmh: (number | null)[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "DepthDay".
 */
export interface DepthDay {
	date: string;
	depth_cm: number;
	src: string;
}
/**
 * Where each past hour's values came from, aligned with `BandOut.past.t`: "stn"
 * (measured nearby), "obs" (an analysis of observations) or "mdl" (the model's
 * estimate). One list per group of values (docs/PAST-DAY-PLAN.md).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PastSources".
 */
export interface PastSources {
	cloud: (string | null)[];
	model_mm?: (number | null)[];
	temp: (string | null)[];
	water: (string | null)[];
	wind: (string | null)[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PeriodOut".
 */
export interface PeriodOut {
	basis: string | null;
	blend_cm: number | null;
	cape_max?: number | null;
	cloud_mean: number | null;
	date: string;
	ens: EnsStats | null;
	frz?: string | null;
	frz_h?: number;
	gust_max_kmh: number | null;
	hours: number;
	key: string;
	kind: string;
	label: string;
	models: {
		[k: string]: number | null;
	};
	nmodels: number;
	pop_max: number | null;
	ptype: string;
	quality: string | null;
	rain_mm: number | null;
	showery?: boolean;
	slr: number | null;
	slr_col?: number | null;
	snow_cm: number | null;
	snow_cm_raw: number | null;
	snow_cm_slr: number | null;
	snow_level_how?: string | null;
	snow_level_min_m: number | null;
	start: string;
	swe_mm: number | null;
	tmax_c: number | null;
	tmin_c: number | null;
	water_mm: number | null;
	wetbulb_max_c?: number | null;
	wetbulb_min_c?: number | null;
	wind_max_kmh: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "EnsStats".
 */
export interface EnsStats {
	estimated?: boolean;
	mean: number | null;
	n: number;
	p10: number | null;
	p50: number | null;
	p90: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ElevationOut".
 */
export interface ElevationOut {
	d6_10_cm: number | null;
	last24_cm: number | null;
	next24_cm: number | null;
	next5_cm: number | null;
	temp_now_c: number | null;
	tmax24_c: number | null;
	tmin24_c: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "WindowOut".
 */
export interface WindowOut {
	ens: EnsStats | null;
	ens_raw?: EnsStats | null;
	ens_slr: EnsStats | null;
	members_cm?: number[];
	members_cm_raw?: number[];
	scale?: number | null;
	snow_cm: number | null;
	snow_cm_raw: number | null;
	snow_cm_slr: number | null;
}
/**
 * The consensus is calibrated (milestone 5, `calibration: apply`): each model's
 * amounts scaled by its bias at a snow station over past winters, the median
 * weighted by how close each tended to be. For a spot, the nearest calibrated
 * location's station (`location_id`, `km`).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "CalibrationOut".
 */
export interface CalibrationOut {
	km?: number | null;
	location_id?: string | null;
	location_name?: string | null;
	station?: string | null;
	station_name?: string | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "DailyRow".
 */
export interface DailyRow {
	date: string;
	ens_cum: {
		[k: string]: DailyEns | null;
	};
	ens_day: DailyEns | null;
	hours: number;
	models: {
		[k: string]: number | null;
	};
	models_cum: {
		[k: string]: number | null;
	};
	pooled_cum: DailyEns | null;
	pooled_tail: string | null;
	snow_level_min_m: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "DailyEns".
 */
export interface DailyEns {
	n: number;
	p10: number | null;
	p50: number | null;
	p90: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "LocationMeta".
 */
export interface LocationMeta {
	country: string;
	id: string;
	kind: string;
	lat: number;
	links: {
		[k: string]: string;
	};
	lon: number;
	name: string;
	region: string;
	tz: string;
	webcams?: Webcam[];
}
/**
 * A weather station on the mountain itself (docs/OBSERVED-PLAN.md): within 10 km of
 * the resort and within its elevations, found in the station networks or listed in
 * config/resort-stations.yaml. Unlike a snow station in another valley, it speaks for
 * its own elevation of the resort.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "MountainStation".
 */
export interface MountainStation {
	band: string | null;
	daily: MountainDay[];
	distance_km?: number | null;
	elev_m: number | null;
	id: string;
	name: string;
	network: string;
	snow_method?: ('observer' | 'sensor') | null;
	url?: string | null;
}
/**
 * One day at a weather station on the mountain, as it recorded it (an observer's
 * board and gauge, or a snowpack sensor's change by the next morning).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "MountainDay".
 */
export interface MountainDay {
	date: string;
	depth_cm: number | null;
	new_snow_cm: number | null;
	precip_mm: number | null;
	rain_mm: number | null;
	tmax_c: number | null;
	tmin_c: number | null;
}
/**
 * What the past days behind the chart are made from, for the About card.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PastInfo".
 */
export interface PastInfo {
	sources?: string[];
	start: string;
	station?: string | null;
	station_elev_m?: number | null;
}
/**
 * The air pressure day by day, as far ahead as there is any (snowwatch/outlook.py):
 * the forecast's days, then GEFS's ensemble average to about 35 days, then CFS's
 * average to about 60.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PressureOut".
 */
export interface PressureOut {
	days: PressureDay[];
	ensemble_run?: string | null;
}
/**
 * One local day of the air pressure (hPa), its mean over the day.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PressureDay".
 */
export interface PressureDay {
	bands: (number | null)[];
	bands_hi?: (number | null)[];
	bands_lo?: (number | null)[];
	date: string;
	msl: number | null;
	msl_hi?: number | null;
	msl_lo?: number | null;
	source: 'forecast' | 'ensemble' | 'long';
}
/**
 * Free-air wind at summit height, aligned with each band's `hourly.t`.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "RidgeOut".
 */
export interface RidgeOut {
	dir: (number | null)[];
	kmh: (number | null)[];
	level_m: number;
}
/**
 * How well you'll see on the mountain, hour by hour, as far as the cloud data reaches
 * (~10 days; analysis/visibility.py). An estimate: the models' levels are ~500 m apart.
 *
 * Kept small, one character an hour. A chance is in tenths: "0" under 5%, "9" 85% or
 * more. "-": no data that hour.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SkyOut".
 */
export interface SkyOut {
	cloud: string[];
	in_cloud: string[];
	sources: string[];
	start: string;
	step_h?: number;
	vis: string[];
	z_m: number[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "Snotel".
 */
export interface Snotel {
	change24_cm: number | null;
	change72_cm: number | null;
	daily: SnotelDay[];
	depth_cm: number | null;
	distance_km?: number | null;
	elev_m: number | null;
	hours?: StationHours | null;
	name: string | null;
	network?: string;
	obs_time: string | null;
	season?: SnowSeason | null;
	swe_mm: number | null;
	triplet: string;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SnotelDay".
 */
export interface SnotelDay {
	date: string;
	depth_cm: number | null;
	precip_mm: number | null;
	swe_mm: number | null;
	temp_c: number | null;
	tmax_c?: number | null;
	tmin_c?: number | null;
}
/**
 * The snow station's hourly readings over the Observed tab's days: one a hour from
 * `start` (the past's first hour) to now, None where it sent none.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "StationHours".
 */
export interface StationHours {
	depth_cm: (number | null)[];
	prec_mm: (number | null)[];
	start: string;
	swe_mm: (number | null)[];
	temp_c: (number | null)[];
}
/**
 * The snow station's snow water this season beside its median (swemedian.py), by
 * day from `start` (1 Oct): this season's to today, the median for the whole season.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SnowSeason".
 */
export interface SnowSeason {
	median_mm: (number | null)[];
	start: string;
	swe_mm: (number | null)[];
}
/**
 * The models' snow on the ground at mid (milestone 3): for places with no station
 * (every spot), and as a line beside a station's depth.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SnowpackOut".
 */
export interface SnowpackOut {
	dates: string[];
	depth_cm: (number | null)[];
	elev_m: number;
	models: {
		[k: string]: number | null;
	};
	now_cm: number | null;
}
/**
 * A forecast for a point tapped on the map (a spot), made on request
 * (snowwatch/spots.py). Its three bands share the point and differ in elevation.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SpotInfo".
 */
export interface SpotInfo {
	band: 'base' | 'mid' | 'summit';
	elev_m: number;
	ensembles: 'fresh' | 'cached' | 'allowance_spent' | 'unavailable';
	lat: number;
	lon: number;
	method: 'top' | 'bottom' | 'slope' | 'flat';
	nearest?: SpotNearest | null;
	peak?: SpotPeak | null;
}
/**
 * The saved location nearest a spot.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SpotNearest".
 */
export interface SpotNearest {
	id: string;
	km: number;
	name: string;
}
/**
 * The named peak a spot is named after: on it (`bearing` None, within 0.5 km), or
 * `km` away with the spot to its `bearing` (N, NE …). The app words the distance.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SpotPeak".
 */
export interface SpotPeak {
	bearing?: string | null;
	km: number;
	name: string;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SunDay".
 */
export interface SunDay {
	date: string;
	daylight_s: number | null;
	sunrise: string | null;
	sunset: string | null;
}
/**
 * The Status page: per-source health, runs, usage and data age.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "StatusOut".
 */
export interface StatusOut {
	budget: number;
	ensembles?: EnsemblesOut | null;
	local?: LocalServerOut | null;
	locations: LocationAge[];
	model_runs?: ModelRunOut[];
	past_check?: PastCheckRow[];
	refresh?: string;
	runs: RunOut[];
	sources: SourceRow[];
	weight_today: number;
}
/**
 * Self-hosted ensembles (OPEN_METEO_ENSEMBLES, with OPEN_METEO_URL set).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "EnsemblesOut".
 */
export interface EnsemblesOut {
	mode: string;
	shadow: ShadowOut[];
	systems: EnsembleSystemOut[];
}
/**
 * A system's shadow-mode comparisons over the last 7 days: the server's answers
 * against the public API's for the same requests.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ShadowOut".
 */
export interface ShadowOut {
	comparisons: number;
	errors: number;
	label: string;
	max_diff_cm: number | null;
	mean_diff_cm: number | null;
	members_local_min: number | null;
	members_public_max: number | null;
	reach_gap_h: number | null;
	same_run: number;
	system: string;
}
/**
 * Where one ensemble system's members come from (milestone 1b).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "EnsembleSystemOut".
 */
export interface EnsembleSystemOut {
	age_h: number | null;
	label: string;
	reason: string | null;
	run: string | null;
	since: string | null;
	source: string;
	system: string;
}
/**
 * The self-hosted Open-Meteo server (OPEN_METEO_URL), from today's requests.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "LocalServerOut".
 */
export interface LocalServerOut {
	fallbacks_today: number;
	last_error: string | null;
	last_error_at: string | null;
	last_ok_at: string | null;
	latency_s: number | null;
	ok: boolean;
	requests_today: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "LocationAge".
 */
export interface LocationAge {
	flags: number;
	generated_at: string | null;
	id: string;
	name: string;
	station: string | null;
	station_obs_time: string | null;
}
/**
 * One model's latest run, as the model watcher last read it (milestone 4).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "ModelRunOut".
 */
export interface ModelRunOut {
	available_at: string | null;
	init_time: string | null;
	label: string;
	model: string;
}
/**
 * The past days against nearby snow stations that didn't make them, over two weeks:
 * the served past and the model alone, for halves of one source (stn, obs, mdl).
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "PastCheckRow".
 */
export interface PastCheckRow {
	halves: number;
	model_bias_pct: number | null;
	model_mae_mm: number;
	served_bias_pct: number | null;
	served_mae_mm: number;
	source: string;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "SourceRow".
 */
export interface SourceRow {
	calls_today: number;
	errors_today: number;
	last_error: string | null;
	last_error_at: string | null;
	last_ok_at: string | null;
	source: string;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "TrendOut".
 */
export interface TrendOut {
	location_id: string;
	runs: TrendRun[];
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "TrendRun".
 */
export interface TrendRun {
	daily: {
		[k: string]: number | null;
	};
	issued_at: string;
	next5_cm: number | null;
	run_id: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "VerificationOut".
 */
export interface VerificationOut {
	band_elev_m: number;
	calibration?: 'off' | 'score' | 'apply';
	headline?: string;
	history?: HistoryRow[];
	location_id: string;
	n_days: number;
	n_water_days?: number;
	needs_days: number;
	pairs: VerificationPair[];
	ready: boolean;
	rows: VerificationRow[];
	settled_ratio?: number;
	since: string | null;
	skipped_bare?: number;
	skipped_warm?: number;
	station: string | null;
	station_elev_m: number | null;
	station_name: string | null;
	water_rows?: WaterRow[];
}
/**
 * A model's record at the station over past winters (milestone 5, `calibrate.py`):
 * the start of each model run (short range) and, lately, day-ahead runs, against the
 * station's daily water. Shown until live scores build up.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "HistoryRow".
 */
export interface HistoryRow {
	bias: number | null;
	factor: number;
	first_day: string | null;
	hit_rate: number | null;
	last_day: string | null;
	mae_mm: number | null;
	model: string;
	n_days: number;
	n_run: number;
	n_wet: number;
	weight: number;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "VerificationPair".
 */
export interface VerificationPair {
	cons_cal_cm?: number | null;
	cons_cm: number | null;
	cons_col_cm?: number | null;
	cons_model_cm?: number | null;
	cons_settled_cm?: number | null;
	cons_slr_cm: number | null;
	cons_water_mm?: number | null;
	cons_wb_cm?: number | null;
	date: string;
	from_swe: boolean;
	models_cm?: {
		[k: string]: number | null;
	};
	models_water_mm?: {
		[k: string]: number | null;
	};
	observed_cm: number | null;
	observed_water_mm?: number | null;
	skip?: ('bare' | 'warm') | null;
	stn_settled_cm?: number | null;
	stn_water_mm?: number | null;
}
/**
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "VerificationRow".
 */
export interface VerificationRow {
	bias_cm: number | null;
	false_alarms: number;
	hits: number;
	mae_cm: number | null;
	misses: number;
	n: number;
	source: string;
}
/**
 * A source's precipitation forecasts against the station's gauge.
 *
 * This interface was referenced by `ApiTypes`'s JSON-Schema
 * via the `definition` "WaterRow".
 */
export interface WaterRow {
	bias_mm: number | null;
	false_alarms: number;
	hits: number;
	mae_mm: number | null;
	misses: number;
	n: number;
	source: string;
}
