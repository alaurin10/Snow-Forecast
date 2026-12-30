<!--
  Every location on a map. Each marker shows the next-5-day snow on the
  Calendar's colour ramp, with a ring in the avalanche danger colour when the
  center's rating is current. Tap a marker for the numbers and a link.
  With `radar`, the map fills the window and becomes the full Map page: one weather
  layer (radar, nowcast and forecast on one timeline, see ../radar.ts, or snow totals),
  one terrain overlay (slope, aspect, elevation bands, sun and shade, or the likely wind
  effect, all computed in the browser, see ../map/terrain/; or the avalanche layers:
  avalanche start zones and runouts, unless the server has the app's own estimates off, an
  experimental layer drawn once this browser has accepted its warning), avalanche danger zones as published, hill shading,
  contours, ski runs and peaks, chosen in the Layers sheet. Tap the map for the terrain there. It's a MapLibre map: tilt and turn it, and
  switch on 3D terrain.
-->
<script lang="ts">
	import { glide } from '../glide';
	import { pop, rise, still } from '../motion';
	import 'maplibre-gl/dist/maplibre-gl.css';
	import maplibreWorker from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
	import type {
		GeoJSONSource,
		Map as MlMap,
		MapMouseEvent,
		MapTouchEvent,
		Marker,
		Popup
	} from 'maplibre-gl';
	import type { OverviewRow } from '../types.gen';
	import { BAND_WORD } from '../bands';
	import { bucket } from '../calendar';
	import { dangerWord } from '../conditions';
	import { PRESSURE_UNITS, snowNum, type UnitSystem } from '../units';
	import {
		getAtes,
		getAvalancheZones,
		getConcern,
		getMapPoint,
		getMapClouds,
		getMapWind,
		getMeta,
		startSpot,
		getReports,
		getSat,
		getStations
	} from '../api';
	import { forecasts } from '../forecasts.svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { spotSearch } from '../recentSpots';
	import { lastView, near, saveView, takeSpot } from '../map/lastView';
	import type {
		AtesOut,
		ConcernOut,
		MapWindOut,
		ObsOut,
		PointOut,
		SatOut,
		StationsNowOut,
		ZoneFeature,
		ZonesOut
	} from '../types.gen';
	import {
		prefs,
		type MapBase,
		type MapOcean,
		type MapOverlay,
		type MapWeather
	} from '../prefs.svelte';
	import { tick, untrack } from 'svelte';
	import {
		freezingHeightAt,
		hoursAt,
		valueAt,
		layerLabel,
		posAt as markPosAt,
		layerSource,
		coastRef,
		seaRef,
		wideAir,
		mapPressureDigits,
		pictureBox,
		pressureMapUnit,
		tempSlider,
		WEATHER_WORDS,
		weatherView,
		WIND,
		windLevel
	} from '../map/weather';
	import {
		DIVIDER_HPA,
		isobarFeatures,
		mixIsobars,
		setIsobars,
		type IsobarsDoc
	} from '../map/layers/isobars';
	import { LONG_WIND_CALM_KMH, LONG_WIND_TOP_KMH } from '../map/longrange';
	import {
		CALM_KMH,
		setStreaks,
		streakFeatures,
		toGrid,
		type VectorGrid,
		type VectorsDoc
	} from '../map/layers/windstreaks';
	import { WindFlow } from '../map/layers/windflow';
	import { globeSwitch, type GlobeSwitch } from '../map/globezoom';
	import { declutter } from '../map/declutter';
	import { budgetRatio, MAP_PIXELS } from '../map/pixels';
	import { viewport } from '../viewport.svelte';
	import { RAIL_FOLDED_DROP, RAIL_FOLDED_INSET, RAIL_OPEN_INSET, railUi } from '../railui.svelte';
	import {
		dataUrl,
		loadWide,
		loadWorld,
		timeAt,
		frameLabel,
		frameMs,
		frameSource,
		loadTimeline,
		PrecipError,
		RADAR_GAPS,
		RAMPS,
		rampTop,
		type Frame,
		type Timeline
	} from '../radar';
	import { FrameStore, PrecipLayer } from '../precipOverlay';
	import { FarRadar } from '../map/precip/far';
	import { RadarLayer, radarGlSupported } from '../map/precip/layer';
	import { UserLocation, type LocState } from '../userLocation';
	import OfflineMaps from './OfflineMaps.svelte';
	import {
		basePaint,
		DETAIL_ZOOM,
		EXAGGERATION,
		GLACIER_LAYERS,
		halo,
		mapStyle,
		OTM_OPACITY,
		peakColor,
		peakLabel,
		peakText,
		placeLabel,
		PEAK_DOT,
		PEAK_LAYERS,
		peakDot,
		PLACE_LAYERS,
		SKI_DATA,
		ANALYSIS_OPACITY,
		AVALANCHE_MIN_ZOOM,
		OVERLAY_MIN_ZOOM,
		PRECIP_BEFORE,
		SAT_BORDER_LAYERS,
		SAT_NAME_LAYERS,
		SAT_PLACE_NAME_LAYERS,
		sky,
		runFilter,
		SKI_LAYERS,
		UNOFFICIAL_LAYERS,
		SUN_MIN_ZOOM,
		weatherOpacity,
		opacityAt,
		goneAt,
		readsAt,
		FLAT_FROM,
		CLOUD_NUMBERS_OPACITY,
		WIND_MIN_ZOOM,
		globeMinZoom,
		flatMinZoom,
		MIN_3D_ZOOM
	} from '../map/style';
	import { AnalysisLayer, AreaRunner, viewBounds, type AreaState } from '../map/layers/analysis';
	import {
		setSnowTiles,
		SNOWTILES_ZOOM,
		snowTilesUrl,
		TERRAIN_NOTE
	} from '../map/layers/snowtiles';
	import type { AreaJob } from '../map/terrain/client';
	import type { SunFacts } from '../map/terrain/shade';
	import { sunDay, sunPosition, type Ymd } from '../map/terrain/sun';
	import {
		distanceKm,
		POINT_RANGE_KM,
		WIND_WINDOWS,
		windSource,
		type WindWindow
	} from '../map/windsource';
	import TerrainControls from '../map/TerrainControls.svelte';
	import {
		contourTiles,
		setContours,
		addContours,
		setOverlay,
		setShade,
		setTerrainUnits,
		setupTerrain
	} from '../map/layers/terrain';
	import { TotalLayer } from '../map/precip/totallayer';
	import { LEVEL_SCALE, OCEAN_SCALES, TEMP_SCALE } from '../map/precip/totalgl';
	import { CloudLayer } from '../map/precip/cloudlayer';
	import { Clouds3dLayer } from '../map/clouds3d/layer';
	import type { CloudSite } from '../map/clouds3d/puffs';
	import {
		elevationTile,
		jobsClient,
		onDemSourceChange,
		retainTerrain,
		sendZone,
		terrainClient
	} from '../map/terrain/client';
	import type { PointFacts } from '../map/terrain/messages';
	import { ANALYSIS_ZOOM } from '../map/terrain/analysis';
	import {
		DEFAULT_BEARING,
		nearbyRuns,
		viewpoint,
		VIEW_ZOOM,
		type Viewpoint
	} from '../map/viewpoint';
	import TimelineControls from '../map/Timeline.svelte';
	import LayersSheet from '../map/LayersSheet.svelte';
	import PopupWindow from './Popup.svelte';
	import Legend from '../map/Legend.svelte';
	import { longRangeLegend } from '../map/legend';
	import Inspector from '../map/Inspector.svelte';
	import AvalancheControls from '../map/AvalancheControls.svelte';
	import ZoneCard from '../map/ZoneCard.svelte';
	import MapPanel from '../map/MapPanel.svelte';
	import FeatureCard from '../map/FeatureCard.svelte';
	import AvalancheAck from '../map/AvalancheAck.svelte';
	import {
		avyHere,
		concernParams,
		polygons,
		problemRule,
		ratingsOn,
		zoneDate,
		zoneJobs,
		type AvyDayPick,
		treelineAt,
		zoneAt,
		zoneName,
		zonesGeojson
	} from '../map/avalanche';
	import {
		addZones,
		EXTREME_STRIPES,
		extremeStripes,
		setAbove,
		setZones,
		ZONES_FADED_ZOOM
	} from '../map/layers/avalanche';
	import { nearestSpot, recentSpec, satSummary, satViews, type RecentSpec } from '../map/sat';
	import { setRecent, setRecentDates } from '../map/layers/sat';
	import { useOwnLabels } from '../map/layers/labels';
	import { placesProtocol } from '../map/placeTiles';
	import { setSnowLine, SNOWLINE_ZOOM } from '../map/layers/snowline';
	import SatControls from '../map/SatControls.svelte';
	import { matchQuery } from '../map/terrain/client';
	import { setDrapeQuality } from '../map/drape';
	import type { AvySpot, Exposure } from '../map/terrain/avygrid';
	import Measure from '../map/Measure.svelte';
	import DockItem from '../map/DockItem.svelte';
	import DockTabs from '../map/DockTabs.svelte';
	import { CHEVRON_PX, coversTools, placeTabs } from '../map/tabslot';
	import CompassDial from '../map/CompassDial.svelte';
	import { headingName } from '../map/compass';
	import { hscroll } from '../hscroll';
	import { dragscroll } from '../dragscroll';
	import StationCard from '../map/StationCard.svelte';
	import { stationsGeojson, tappedStations } from '../map/stations';
	import ReportCard from '../map/ReportCard.svelte';
	import { plainLine, setMeasure, setMeasureHover } from '../map/layers/measure';
	import { visibleInterval } from '../visibleInterval';
	import {
		lineBounds,
		parseGpx,
		profileZoom,
		sampleLine,
		segmentsGeojson,
		type LngLat,
		type Sample
	} from '../map/measure';
	import { atesGeojson, reportsGeojson } from '../map/features';
	import {
		setAtes,
		setReports,
		setStations,
		STATION_LAYERS,
		WIND_ARROW,
		windArrow,
		TAP_LAYERS
	} from '../map/layers/features';
	import {
		findGlacier,
		glacierArea,
		HERE_LAYERS,
		hereItems,
		skiLines,
		tapTargets,
		type HereItem,
		targetKey,
		type SkiLines,
		type TapInput,
		type Target
	} from '../map/here';
	import { glacierGrid, glacierStats, type GlacierInfo } from '../map/glacier';
	import { DOUBLE_TAP_MS, TapGate, whenCaughtUp, whenOneTap } from '../map/taps';
	/** A press this long on a touch screen opens the full forecast there. */
	const LONG_PRESS_MS = 600;
	/** The spot panel open this long on a point starts its full forecast. */
	const EARLY_SPOT_MS = 700;

	interface Props {
		rows: OverviewRow[];
		units: UnitSystem;
		href: (id: string) => string;
		/** The full map: weather, terrain, their controls, and the whole window. It opens
		 *  where this tab last left it, unless sent to a location or a point elsewhere. */
		radar?: boolean;
		/** A location to open on (its id), from its page's Map button: centred, close in,
		 *  flat, with its popup open. Otherwise the full map opens over Washington. */
		focus?: string | null;
		/** A point to open on (from a spot's Map button), close in. */
		focusPoint?: { lat: number; lon: number } | null;
	}

	let { rows, units, href, radar = false, focus = null, focusPoint = null }: Props = $props();
	/** Whether this server makes a forecast for any point (a self-hosted forecast server):
	 *  then the spot panel offers "Full forecast here", and a long press or right-click
	 *  opens one. */
	let anywhere = $state(false);
	/** Something to ask the server for once. One that failed (a bad connection, a server just
	 *  starting) is asked for again at the next call: with each check of the forecasts. */
	function once<T>(load: () => Promise<T>, got: (v: T) => void): () => void {
		let state: 'to ask' | 'asking' | 'in' = 'to ask';
		return () => {
			if (state !== 'to ask') return;
			state = 'asking';
			load().then(
				(v) => {
					state = 'in';
					got(v);
				},
				(e) => {
					state = 'to ask';
					console.error('map data', e);
				}
			);
		};
	}
	const askMeta = once(getMeta, (m) => (anywhere = !!m.local_forecasts));
	$effect(() => {
		void forecasts.checks;
		if (radar) askMeta();
	});
	/** The full forecast for a point (the spot page). */
	function openSpot(lat: number, lon: number) {
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/spot')}${spotSearch(lat, lon)}`);
	}
	let el = $state<HTMLDivElement>();
	let wrap = $state<HTMLDivElement>();
	let map: MlMap | null = null;
	/** The full map's globe or flat (../map/globezoom.ts). */
	let globeSw: GlobeSwitch | null = null;
	let ml: typeof import('maplibre-gl') | null = null;
	let markers: Marker[] = [];
	/** Each marker's pin and how much it matters (the snowiest first), to thin them out. */
	let pinRanks: { el: HTMLElement; rank: number }[] = [];
	let popups: Popup[] = [];
	/** Each location's popup, by id. */
	let popupOf: Record<string, Popup> = {};
	let ready = $state(false);
	/** Which floating panel is open (one at a time). */
	let panel = $state<'none' | 'info' | 'offline' | 'layers'>('none');
	let loc: UserLocation | null = null;
	let locState = $state<LocState>('off');
	const canLocate = UserLocation.supported();
	/** No connection: the map shows only what's saved (OpenTopoMap at every zoom). */
	let offline = $state(typeof navigator !== 'undefined' && navigator.onLine === false);
	let zoom = $state(0);
	/** The map is as far out, or in, as it goes (the zoom buttons' ends). */
	let zoomLimit = $state({ lo: false, hi: false });
	/** Looks again at the zoom buttons' ends: as the map zooms, and as its limits change. */
	function zoomEnds() {
		if (!map) return;
		const z = map.getZoom();
		const lo = z <= map.getMinZoom() + 0.01;
		const hi = z >= map.getMaxZoom() - 0.01;
		if (lo !== zoomLimit.lo || hi !== zoomLimit.hi) zoomLimit = { lo, hi };
	}
	/** The terrain worker is running (slope, aspect, the inspector, gap-filled elevation). */
	let analysis = $state(false);
	let contoursReady = $state(false);

	const terrainOn = $derived(radar && prefs.mapTerrain === 'on');
	const satellite = $derived(radar && prefs.mapBase === 'satellite');
	/** Recent satellite: daily VIIRS, and Sentinel-2 scenes near the locations (../map/sat.ts). */
	const recent = $derived(radar && prefs.mapBase === 'recent');
	/** Either kind of imagery: place names and contours go over it. */
	const imagery = $derived(satellite || recent);
	const runsOn = $derived(radar && prefs.mapFeatures.has('runs'));
	const unofficialOn = $derived(radar && prefs.mapFeatures.has('unofficial'));
	const peaksOn = $derived(!radar || prefs.mapFeatures.has('peaks'));
	const placesOn = $derived(radar && prefs.mapFeatures.has('places'));
	const glaciersOn = $derived(radar && prefs.mapFeatures.has('glaciers'));
	/** Place, water and park names over imagery. */
	const namesOn = $derived(!radar || prefs.mapFeatures.has('names'));
	const stationsOn = $derived(radar && prefs.mapFeatures.has('stations'));
	const reportsOn = $derived(radar && prefs.mapFeatures.has('obs'));
	/** Contours show on imagery: the topo maps draw their own. */
	const contoursOn = $derived(radar && prefs.mapFeatures.has('contours') && imagery && !offline);
	/** The Avalanche layer's settings: null where the server has the app's own estimate off,
	 *  undefined until that's known. */
	let concernCfg = $state.raw<ConcernOut | null | undefined>(undefined);
	/** The Avalanche layer is chosen but its warning hasn't been accepted on this device. */
	const askAck = $derived(
		radar && prefs.mapOverlay === 'avalanche' && !!concernCfg && !prefs.avalancheAck
	);
	const overlayMode = $derived(
		!radar ||
			(prefs.mapOverlay === 'avalanche' &&
				(concernCfg === undefined || (!!concernCfg && !prefs.avalancheAck)))
			? 'none'
			: prefs.mapOverlay
	);
	const zonesOn = $derived(radar && prefs.mapFeatures.has('zones'));
	const avyOverlay = $derived(overlayMode === 'avalanche');
	/** The app's own start zones and runouts, rather than the matching terrain. */
	const avyOn = $derived(avyOverlay && !!concernCfg);
	// The precipitation pictures are ~1.4 km a pixel: they fade as the map zooms past
	// that and are gone up close, where one pixel would fill the screen.
	const weather = $derived<MapWeather>(radar ? prefs.mapWeather : 'off');

	const layersOpen = $derived(panel === 'layers');
	/** Phones and tablets: the More menu (measure, offline maps, about) is open. */
	let moreOpen = $state(false);
	/** Height of the controls at the foot: on phones the map's buttons may sit on them. */
	let dockH = $state(0);
	function togglePanel(p: 'info' | 'offline' | 'layers') {
		panel = panel === p ? 'none' : p;
		closeTap();
	}

	// ---- The map panel: what a tap landed on ---------------------------------------------
	// One panel in one place (../map/MapPanel.svelte), whatever was tapped: it opens on the
	// most specific thing under the tap, with chips for the rest (../map/here.ts).
	/** What the last tap landed on; the panel's chips are these, ranked for the zoom. */
	let tapInput = $state.raw<TapInput | null>(null);
	/** Where the map was tapped; null for a panel opened another way (a zone's bulletin). */
	let tapAt = $state.raw<{ lat: number; lon: number } | null>(null);
	/** The chip chosen by hand; until then the panel shows the first, which follows the
	 *  zoom (the zone's bulletin zoomed out, the spot once the zones' colour has faded). */
	let chosen = $state<string | null>(null);
	const close = $derived(zoom >= ZONES_FADED_ZOOM);
	const targets = $derived<Target[]>(tapInput ? tapTargets({ ...tapInput, close }) : []);
	const active = $derived.by(() => {
		const i = chosen ? targets.findIndex((t) => targetKey(t) === chosen) : -1;
		return i >= 0 ? i : 0;
	});
	const target = $derived<Target | null>(targets[active] ?? null);

	function openTap(input: TapInput, at: { lat: number; lon: number } | null) {
		closeInspector();
		tapInput = input;
		tapAt = at;
		chosen = null;
	}
	function closeTap() {
		tapInput = null;
		tapAt = null;
		chosen = null;
		closeInspector();
	}
	/** A zone's bulletin, in place: its chip if the tap has one, else a new chip for it. */
	function showZone(z: ZoneFeature | null) {
		if (!z) return;
		if (!tapInput) return (openTap({ zone: z, spot: false }, null), void (chosen = `z:${z.id}`));
		tapInput = { ...tapInput, zone: z };
		chosen = `z:${z.id}`;
	}
	/** The panel's name for what it shows. */
	function heading(t: Target): { kind: string; title: string } {
		switch (t.kind) {
			case 'station':
				return {
					kind: t.station.kind === 'snow' ? 'Snow station' : 'Weather station',
					title: t.station.name
				};
			case 'report':
				return { kind: 'Field report', title: t.report.title || 'Field report' };
			case 'feature':
				return t.item.type === 'ates'
					? { kind: 'ATES terrain rating', title: t.item.name }
					: { kind: t.item.kind, title: t.item.name };
			case 'zone':
				return { kind: 'Avalanche forecast', title: zoneName(t.zone) };
			default:
				return {
					kind: 'Terrain & weather',
					title: spotGlacier ? `This spot · ${spotGlacier.name}` : 'This spot'
				};
		}
	}
	const head = $derived(target ? heading(target) : null);
	/** A glacier or ATES area under the tap: the spot names them, each a chip away. */
	const spotGlacier = $derived(tapInput?.here?.find((i) => i.type === 'glacier') ?? null);
	const spotAtes = $derived(tapInput?.here?.find((i) => i.type === 'ates') ?? null);
	/** The spot's glacier's whole area, for its line in the spot's terrain. */
	let spotGlacierArea = $state<number | null | undefined>(undefined);
	$effect(() => {
		const ice = spotGlacier;
		const at = tapAt;
		spotGlacierArea = undefined;
		if (!ice || !at || target?.kind !== 'spot') return;
		let gone = false;
		void loadSki().then((fc) => {
			if (!gone) spotGlacierArea = fc ? glacierArea(fc, at.lon, at.lat, ice.osm) : null;
		});
		return () => (gone = true);
	});
	/** Switch the panel to a feature's own chip. */
	function showFeature(item: HereItem | null) {
		const t = item && targets.find((x) => x.kind === 'feature' && x.item === item);
		if (t) chosen = targetKey(t);
	}
	/** The spot's coordinates, under its title; a tap copies them. */
	const coordsText = $derived(
		tapAt
			? `${Math.abs(tapAt.lat).toFixed(4)}° ${tapAt.lat >= 0 ? 'N' : 'S'}, ${Math.abs(tapAt.lon).toFixed(4)}° ${tapAt.lon >= 0 ? 'E' : 'W'}`
			: ''
	);
	let copied = $state(false);
	let copiedTimer: ReturnType<typeof setTimeout> | undefined;
	async function copyCoords() {
		if (!tapAt) return;
		try {
			await navigator.clipboard.writeText(`${tapAt.lat.toFixed(5)}, ${tapAt.lon.toFixed(5)}`);
			copied = true;
			clearTimeout(copiedTimer);
			copiedTimer = setTimeout(() => (copied = false), 1500);
		} catch (e) {
			console.error('copy', e);
		}
	}

	// ---- Theme ----------------------------------------------------------------
	let systemDark = $state(false);
	const dark = $derived(prefs.theme === 'dark' || (prefs.theme === 'auto' && systemDark));

	$effect(() => {
		const mq = matchMedia('(prefers-color-scheme: dark)');
		systemDark = mq.matches;
		const on = (e: MediaQueryListEvent) => (systemDark = e.matches);
		mq.addEventListener('change', on);
		return () => mq.removeEventListener('change', on);
	});

	$effect(() => {
		const d = dark;
		if (!ready || !map) return;
		for (const id of ['esri', 'otm', 'sat']) {
			const p = basePaint(d, id === 'sat' ? 0.8 : 0.72);
			map.setPaintProperty(id, 'raster-brightness-max', p['raster-brightness-max']);
			map.setPaintProperty(id, 'raster-saturation', p['raster-saturation']);
		}
		// No haze over recent satellite imagery in 3D: nothing should dim it.
		const s = sky(d, recent);
		if (s) map.setSky(s);
	});

	$effect(() => {
		// Offline, only OpenTopoMap is saved (Esri's terms don't allow storing its tiles),
		// so it shows at every zoom and satellite (of either kind) waits for a connection.
		const off = offline;
		const sat = satellite && !off;
		const img = imagery && !off;
		if (!ready || !map) return;
		map.setLayoutProperty('esri', 'visibility', img || off ? 'none' : 'visible');
		map.setLayoutProperty('otm', 'visibility', img ? 'none' : 'visible');
		map.setLayerZoomRange('otm', off ? 0 : DETAIL_ZOOM - 0.5, 24);
		map.setPaintProperty('otm', 'raster-opacity', off ? 1 : OTM_OPACITY);
		map.setLayoutProperty('sat', 'visibility', sat ? 'visible' : 'none');
		const names = img && namesOn;
		// State and country lines over imagery, and over the pressure's colours (which
		// cover the base map's own, a continent at a time); and there, states' and towns'
		// names too.
		const opaque = weather === 'pressure' || weather === 'longrange';
		const borders = img || opaque;
		const places = names || (opaque && namesOn);
		for (const id of SAT_BORDER_LAYERS)
			map.setLayoutProperty(id, 'visibility', borders ? 'visible' : 'none');
		for (const id of SAT_NAME_LAYERS)
			map.setLayoutProperty(
				id,
				'visibility',
				names || (places && SAT_PLACE_NAME_LAYERS.includes(id)) ? 'visible' : 'none'
			);
	});

	// Rivers, lakes and hamlets round the locations are named from the server's own file;
	// the tiles' water names are left out there (once per map).
	let ownLabels = false;
	$effect(() => {
		if (!ready || !map || !radar || ownLabels) return;
		ownLabels = true;
		void useOwnLabels(map);
	});

	$effect(() => {
		const set = () => (offline = navigator.onLine === false);
		addEventListener('online', set);
		addEventListener('offline', set);
		return () => {
			removeEventListener('online', set);
			removeEventListener('offline', set);
		};
	});

	$effect(() => {
		const runs = runsOn;
		const unofficial = unofficialOn;
		const peaks = peaksOn;
		const places = placesOn;
		const glaciers = glaciersOn;
		if (!ready || !map) return;
		const show = (ids: string[], on: boolean) => {
			for (const id of ids)
				if (map!.getLayer(id)) map!.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none');
		};
		show(SKI_LAYERS, runs);
		show(UNOFFICIAL_LAYERS, unofficial);
		map.setFilter('run-casing', runFilter(unofficial));
		map.setFilter('runs', runFilter(unofficial));
		map.setFilter('run-labels', runFilter(unofficial, true));
		show(PEAK_LAYERS, peaks);
		show(PLACE_LAYERS, places);
		show(GLACIER_LAYERS, glaciers);
	});

	// Peak heights and contours in the viewer's units; label colours with the theme.
	$effect(() => {
		const u = units;
		const d = dark;
		if (!ready || !map) return;
		map.setLayoutProperty('peak-labels', 'text-field', peakLabel(u));
		map.setPaintProperty('peak-labels', 'text-halo-color', halo(d));
		map.setPaintProperty('run-casing', 'line-color', halo(d));
		map.setPaintProperty('unofficial-casing', 'line-color', halo(d));
		map.setPaintProperty('peak-labels', 'text-color', peakText(d));
		map.setPaintProperty('peak-labels', 'icon-color', peakColor(d));
		map.setPaintProperty('peak-labels', 'icon-halo-color', halo(d));
		if (radar) setTerrainUnits(map, u);
		if (map.getLayer('place-labels')) {
			map.setLayoutProperty('place-labels', 'text-field', placeLabel(u));
			map.setPaintProperty('place-labels', 'text-halo-color', halo(d));
			map.setPaintProperty('place-labels', 'text-color', peakText(d));
		}
	});

	// ---- Terrain layers ------------------------------------------------------------
	$effect(() => {
		const o = overlayMode;
		const q = matchQ;
		if (!ready || !map || !radar) return;
		// The worker needs the zone's outline before it draws tiles clipped to it (once per
		// zone: it keeps it).
		if (q && centreZone)
			sendZone(centreZone.id, polygons(centreZone.geometry), centreZone.geometry);
		setOverlay(map, o, q);
	});
	$effect(() => {
		// No hill shading over recent satellite (the Sun & shade layer still lights the
		// hills, since that's what it shows).
		const s = recent ? 'off' : prefs.mapShade;
		const d = dark;
		const b = prefs.mapBase === 'topo' || !radar ? 'topo' : prefs.mapBase;
		const sun = sunLight;
		if (ready && map && radar) setShade(map, s, d, b, sun);
	});
	$effect(() => {
		const c = contoursOn;
		const d = dark;
		if (ready && map && radar) setContours(map, c, d);
	});

	// ---- Sun & shade and Wind effect: one picture for the view, from the terrain worker --
	const phone = typeof matchMedia !== 'undefined' && matchMedia('(max-width: 700px)').matches;
	/** The longer side of the grid the worker works on. */
	const AREA_PX = phone ? 768 : 1024;
	/** The Avalanche layer's: enough for the finest grid from a zoom further out. */
	const AVALANCHE_PX = phone ? 1024 : 1600;
	const pad2 = (n: number) => String(n).padStart(2, '0');
	const today = () => {
		const d = new Date();
		return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
	};
	/** The middle of the map, as of the last time it came to rest. */
	let centre = $state({ lat: 48, lon: -120 });
	const setCentre = (m: MlMap) => {
		const c = m.getCenter();
		centre = { lat: c.lat, lon: c.lng };
	};
	/** Counts the map coming to rest, so the picture is redone for the new view. */
	let viewTick = $state(0);
	let sunMode = $state<'shade' | 'hours'>('shade');
	let sunDate = $state(today());
	/** The time on the shade slider; 0 until first placed. */
	let sunTime = $state(0);
	let windWindow = $state<WindWindow>('next24');
	let windData = $state.raw<MapWindOut | null>(null);
	let windLoaded = $state(false);
	let areaState = $state<AreaState>('idle');
	/** Counts the pictures drawn. */
	let areaTick = $state(0);
	let analysisLayer: AnalysisLayer | null = null;
	let runner: AreaRunner | null = null;

	const sunYmd = $derived.by<Ymd>(() => {
		const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(sunDate);
		const d = new Date();
		return m ? [+m[1], +m[2], +m[3]] : [d.getFullYear(), d.getMonth() + 1, d.getDate()];
	});
	const day = $derived(sunDay(sunYmd, centre.lat, centre.lon));
	// Keep the slider inside the day: at this moment if the sun is up, else at its highest.
	$effect(() => {
		const { sunrise, sunset, noon } = day;
		if (sunrise == null || sunset == null) return;
		const step = 15 * 60000;
		if (sunTime >= sunrise && sunTime <= sunset) return;
		const now = Date.now();
		sunTime = Math.round((now > sunrise && now < sunset ? now : noon) / step) * step;
	});
	const sunPos = $derived(sunTime ? sunPosition(sunTime, centre.lat, centre.lon) : null);
	const sunOn = $derived(overlayMode === 'sun');
	const windOn = $derived(overlayMode === 'wind');
	const areaTooFar = $derived(
		(sunOn && zoom < SUN_MIN_ZOOM) ||
			(windOn && zoom < WIND_MIN_ZOOM) ||
			(avyOn && zoom < AVALANCHE_MIN_ZOOM)
	);
	/** Hill shading lit from where the sun is, while the shade is showing: below the
	 *  horizon too, so the last step of the day only darkens (style.ts, sunPaint). */
	const sunLight = $derived(sunOn && sunMode === 'shade' && sunPos && !areaTooFar ? sunPos : null);
	/** The map's own forecast at the centre: the wind-effect layer's wind away from locations. */
	let centrePoint = $state.raw<PointOut | null>(null);
	let pointTried = $state(false);
	$effect(() => {
		const c = centre;
		if (!windOn || !windLoaded || areaTooFar) return;
		if (untrack(() => windSource(windData, c.lat, c.lon, 'next24'))) return;
		const have = untrack(() => centrePoint);
		if (have && distanceKm(have.lat, have.lon, c.lat, c.lon) < POINT_RANGE_KM / 2) return;
		pointTried = false;
		let gone = false;
		getMapPoint(c.lat, c.lon)
			.then((p) => !gone && (centrePoint = p))
			.catch((e) => console.error('point', e))
			.finally(() => !gone && (pointTried = true));
		return () => (gone = true);
	});
	const wind = $derived(windSource(windData, centre.lat, centre.lon, windWindow, centrePoint));

	// The locations' wind, fetched when the layer is first switched on.
	$effect(() => {
		if (!(windOn || avyOn || exposed) || windLoaded) return;
		getMapWind()
			.then((d) => (windData = d))
			.catch((e) => console.error('wind', e))
			.finally(() => (windLoaded = true));
	});

	// Ask for the picture again whenever what it shows changes, or the map comes to rest.
	$effect(() => {
		void viewTick;
		const mode = overlayMode;
		let job: AreaJob | null = null;
		let opacity = 0.5;
		let px = AREA_PX;
		if (mode === 'sun' && !areaTooFar && day.sunrise != null && day.sunset != null) {
			if (sunMode === 'hours') {
				job = { type: 'sunhours', date: sunYmd };
				opacity = ANALYSIS_OPACITY.hours;
			} else if (sunTime) {
				job = { type: 'shade', time: sunTime };
				opacity = ANALYSIS_OPACITY.shade;
			}
		} else if (mode === 'wind' && !areaTooFar && wind?.rose && wind.scale > 0) {
			job = { type: 'wind', sectors: $state.snapshot(wind.rose.sectors), scale: wind.scale };
			opacity = ANALYSIS_OPACITY.wind;
		} else if (avyOn && !areaTooFar && concernCfg && zonesData && windLoaded && ready && map) {
			// Every rated zone in view, each with its own bulletin, wind and treeline.
			const jobs = zoneJobs(zonesData, windData, viewBounds(map), {
				windSnowCm: concernCfg.wind_snow_cm,
				day: avyDay,
				pick: problemPick
			});
			// The job worker keeps to the zones it has been told about.
			for (const { zone: z } of jobs) jobsClient()?.setZone(z.id, polygons(z.geometry), z.geometry);
			if (jobs.length)
				job = {
					type: 'avalanche',
					zones: $state.snapshot(jobs.map((j) => j.job)),
					params: concernParams(concernCfg),
					runouts
				};
			opacity = ANALYSIS_OPACITY.avalanche;
			px = AVALANCHE_PX;
		}
		if (!ready || !map || !runner) return;
		if (job) runner.request(job, viewBounds(map), px, opacity);
		else runner.request(null);
	});

	// ---- Recent satellite ----------------------------------------------------------
	let satData = $state.raw<SatOut | null>(null);
	let satState = $state<'idle' | 'loading' | 'ready' | 'failed'>('idle');
	/** Which of the nearest location's views is shown (0: stitched, when there is one). */
	let sceneIndex = $state(0);
	async function loadSat() {
		if (satState === 'loading') return;
		satState = 'loading';
		try {
			satData = await getSat();
			satState = 'ready';
		} catch (e) {
			console.error('recent satellite', e);
			satState = satData ? 'ready' : 'failed';
		}
	}
	// Fetched when the base is first switched to it; new scenes arrive every few hours.
	$effect(() => {
		if (recent && !offline && satState === 'idle') void loadSat();
	});
	// A first load that failed is tried again with the next check of the forecasts.
	$effect(() => {
		void forecasts.checks;
		untrack(() => {
			if (recent && !offline && satState === 'failed') void loadSat();
			if (zonesState === 'failed') void loadZones();
		});
	});
	$effect(() => {
		if (!recent) return;
		return visibleInterval(() => satState !== 'loading' && void loadSat(), 30 * 60 * 1000);
	});
	const satSpot = $derived(nearestSpot(satData, centre.lat, centre.lon)?.spot ?? null);
	// Another location's scenes: start from its newest.
	let sceneSpot = '';
	$effect(() => {
		const id = satSpot?.id ?? '';
		if (id !== sceneSpot) {
			sceneSpot = id;
			sceneIndex = 0;
		}
	});
	/** What the Sentinel-2 tier shows: stitched first, then whole scenes. */
	const satView = $derived.by(() => {
		const views = satViews(satSpot);
		return views.length ? views[Math.min(sceneIndex, views.length - 1)] : null;
	});
	const NO_RECENT: RecentSpec = { viirs: null, wides: [], views: [], dates: null };
	$effect(() => {
		const spec =
			recent && !offline ? recentSpec(satData, satSpot, satView, prefs.satBands) : NO_RECENT;
		if (!ready || !map) return;
		// Over the other bases, under the hill shading and everything else.
		setRecent(map, spec, 'shade');
		setRecentDates(map, spec.dates);
	});

	// ---- Avalanche: zones as published, start zones and runouts --------------------------
	let zonesData = $state.raw<ZonesOut | null>(null);
	let zonesState = $state<'idle' | 'loading' | 'ready' | 'failed'>('idle');
	/** The one listed problem shown, by name (null: all of them), the day, and the runouts. */
	let problemPick = $state<string | null>(null);
	let avyDay = $state<AvyDayPick>('today');
	let runouts = $state(true);

	let zonesPrinted = '';
	/** Everything but the outlines (which don't change without the rest changing too). */
	const zonesPrint = (d: ZonesOut) =>
		JSON.stringify(d, (k, v: unknown) => (k === 'geometry' ? undefined : v));

	async function loadZones() {
		if (zonesState === 'loading') return;
		zonesState = 'loading';
		try {
			const d = await getAvalancheZones();
			// The 5-minute refresh mostly brings the same zones: keep the object then, so
			// the map isn't sent them again and nothing that follows them is redone.
			const print = zonesPrint(d);
			if (print !== zonesPrinted) {
				zonesPrinted = print;
				zonesData = d;
			}
			zonesState = 'ready';
		} catch (e) {
			console.error('avalanche zones', e);
			// A refresh that fails keeps what's shown (the API applied expiry when it was sent).
			zonesState = zonesData ? 'ready' : 'failed';
		}
	}
	// Fetched the first time something needs them; refreshed every 5 minutes after that.
	$effect(() => {
		if ((zonesOn || avyOverlay || probe || exposed) && zonesState === 'idle') void loadZones();
	});
	const askConcern = once(getConcern, (c) => (concernCfg = c));
	$effect(() => {
		void forecasts.checks;
		if (radar) askConcern();
	});

	const centreZone = $derived(
		zonesData ? zoneAt(zonesData.features, centre.lat, centre.lon) : null
	);
	const centreTreeline = $derived(
		zonesData ? treelineAt(zonesData, centreZone, centre.lat, centre.lon) : null
	);
	/** Matching terrain's terrain:// query, where the app's own estimate is off. */
	const matchQ = $derived.by(() => {
		if (!avyOverlay || avyOn || !zonesData || !centreZone || !centreTreeline) return null;
		const v = centreZone.properties.view;
		const probs = (ratingsOn(v, zoneDate(centreZone, avyDay)) && v.doc?.problems) || [];
		const chosen = probs.filter((p) => !problemPick || p.name === problemPick);
		if (!chosen.length) return null;
		return matchQuery(
			{
				slopeMin: zonesData.problem_slope_deg ?? 30,
				rules: chosen.map((p) => problemRule(p, centreTreeline.band))
			},
			centreZone.id
		);
	});

	$effect(() => {
		const d = zonesData;
		if (!ready || !map || !d) return;
		addZones(
			map,
			zonesGeojson(d.features, avyOverlay ? avyDay : 'today'),
			map.getLayer('overlay') ? 'overlay' : PRECIP_BEFORE,
			PRECIP_BEFORE
		);
	});
	$effect(() => {
		const d = zonesData;
		// The Avalanche layer brings them: zoomed out, their colours are what there is to see.
		const on = zonesOn || avyOverlay;
		const focus = avyOverlay ? (centreZone?.id ?? null) : null;
		const dk = dark;
		if (ready && map && d) setZones(map, on, focus, dk);
	});

	// ---- Weather and snow stations, field reports and ATES ratings -----------------------------------
	let stationsData = $state.raw<StationsNowOut | null>(null);
	let reportsData = $state.raw<ObsOut | null>(null);
	let atesData = $state.raw<AtesOut | null>(null);
	const atesOn = $derived(radar && prefs.mapFeatures.has('ates') && !!atesData);

	// Fetched once each, when first needed (no ATES data: none on this server).
	const askStations = once(getStations, (d) => (stationsData = d));
	const askReports = once(getReports, (d) => (reportsData = d));
	const askAtes = once(getAtes, (d) => (atesData = d));
	$effect(() => {
		void forecasts.checks;
		if (offline) return;
		if (stationsOn) askStations();
		if (reportsOn) askReports();
		// Whether the server has ATES files is known once the Layers sheet has been opened.
		if (radar && (layersOpen || prefs.mapFeatures.has('ates'))) askAtes();
	});
	// Stations report hourly; new field reports come in through the day.
	$effect(() => {
		if (!radar) return;
		return visibleInterval(
			() => {
				if (stationsOn)
					void getStations()
						.then((d) => (stationsData = d))
						.catch(() => {});
				if (reportsOn)
					void getReports()
						.then((d) => (reportsData = d))
						.catch(() => {});
			},
			30 * 60 * 1000
		);
	});
	// Built once per download (and units): switching a layer on or off, or the theme,
	// doesn't build or send its data again (setStations etc. skip data they have).
	const stationsGj = $derived(
		stationsData ? stationsGeojson(stationsData, prefs.mapStation, units) : null
	);
	const reportsGj = $derived(reportsData ? reportsGeojson(reportsData) : null);
	const atesGj = $derived(atesData ? atesGeojson(atesData) : null);
	$effect(() => {
		const d = stationsGj;
		const on = stationsOn;
		const dk = dark;
		if (ready && map && (d || map.getSource('stations'))) setStations(map, d, on, dk, halo(dk));
	});
	$effect(() => {
		const d = reportsGj;
		const on = reportsOn;
		if (ready && map && (d || map.getSource('reports'))) setReports(map, d, on);
	});
	$effect(() => {
		const d = atesGj;
		const on = atesOn;
		// Under the place names, runs and the weather.
		if (ready && map && (d || map.getSource('ates'))) setAtes(map, d, on, PRECIP_BEFORE);
	});

	// ---- Measure: a line tapped out, a run or route, or a GPX track ----------------------
	let measuring = $state(false);
	/** Taps on the map add points (rather than a run or track being shown). */
	let measureEdit = $state(false);
	let measurePts = $state.raw<LngLat[]>([]);
	let measureTitle = $state('Measure');
	let measureNote = $state('');
	let measureSamples = $state.raw<Sample[] | null>(null);
	let measureState = $state<'idle' | 'loading' | 'ready' | 'failed'>('idle');
	let measureError = $state<string | null>(null);
	let gpxError = $state<string | null>(null);
	let measureHover = $state<number | null>(null);
	/** Every run's and route's whole line, fetched the first time one is profiled. */
	let skiIndex: SkiLines | null = null;
	/** The map's OpenStreetMap file (runs, routes, glaciers…), read once when needed. */
	let skiData: Promise<GeoJSON.FeatureCollection | null> | null = null;
	/** The ski source's own copy: MapLibre keeps the file it loaded for drawing on the page,
	 *  so a second download would only make a second copy. Null if it hasn't loaded within
	 *  a few seconds (getData waits for as long as the file takes, or for ever if it failed). */
	async function skiFromMap(): Promise<GeoJSON.FeatureCollection | null> {
		const src = map?.getSource('ski') as GeoJSONSource | undefined;
		if (!src) return null;
		let timer: ReturnType<typeof setTimeout> | undefined;
		const late = new Promise<null>((r) => (timer = setTimeout(() => r(null), 4000)));
		const data = await Promise.race([src.getData(), late]).finally(() => clearTimeout(timer));
		return data?.type === 'FeatureCollection' && data.features.length ? data : null;
	}
	function loadSki(): Promise<GeoJSON.FeatureCollection | null> {
		skiData ??= skiFromMap()
			.catch(() => null)
			.then(
				async (fc) =>
					fc ??
					fetch(SKI_DATA).then((r) =>
						r.ok ? (r.json() as Promise<GeoJSON.FeatureCollection>) : null
					)
			)
			.catch((e) => {
				console.error('ski map', e);
				skiData = null;
				return null;
			});
		return skiData;
	}

	/** The line's avalanche terrain is worked out too, once this browser has accepted the
	 *  layer's warning; whether the layer is on doesn't matter. */
	const exposed = $derived(measuring && !!concernCfg && prefs.avalancheAck && analysis);
	/** Start zone, runout or neither under each sample; null until known. */
	let measureExposure = $state.raw<Exposure[] | null>(null);
	$effect(() => {
		const s = measureSamples;
		measureExposure = null;
		if (!exposed || !s?.length || !concernCfg || !zonesData || !windLoaded) return;
		const c = jobsClient();
		if (!c) return;
		const pts = s.map((q) => [q.lon, q.lat] as [number, number]);
		const jobs = zoneJobs(zonesData, windData, lineBounds(pts), {
			windSnowCm: concernCfg.wind_snow_cm,
			day: avyOverlay ? avyDay : 'today',
			most: 8
		});
		for (const { zone: z } of jobs) c.setZone(z.id, polygons(z.geometry), z.geometry);
		if (!jobs.length) return;
		const ctl = new AbortController();
		c.avyLine(
			pts,
			{ zones: $state.snapshot(jobs.map((j) => j.job)), params: concernParams(concernCfg) },
			AVALANCHE_PX,
			ctl.signal
		).then(
			(got) => !ctl.signal.aborted && (measureExposure = got),
			(e) => !ctl.signal.aborted && console.error('line exposure', e)
		);
		return () => ctl.abort();
	});

	// The terrain under the line, again whenever it changes (the last request is called off).
	$effect(() => {
		const pts = measurePts;
		const on = measuring;
		measureSamples = null;
		measureHover = null;
		measureError = null;
		if (!on || pts.length < 2) {
			measureState = 'idle';
			return;
		}
		const c = terrainClient();
		if (!c) {
			measureState = 'failed';
			measureError = 'Measuring needs a newer browser.';
			return;
		}
		const ctl = new AbortController();
		measureState = 'loading';
		sampleLine(pts, (q, z, sig) => c.profile(q, z, sig), ctl.signal).then(
			(got) => {
				if (ctl.signal.aborted) return;
				measureSamples = got;
				measureState = 'ready';
			},
			(e) => {
				if (ctl.signal.aborted) return;
				measureState = 'failed';
				measureError = offline
					? 'No saved terrain along this line. Save the area for offline use first.'
					: `Couldn’t measure the terrain along this line (${e instanceof Error ? e.message : e}).`;
			}
		);
		return () => ctl.abort();
	});
	$effect(() => {
		const on = measuring;
		const pts = measurePts;
		const s = measureSamples;
		const edit = measureEdit;
		if (!ready || !map) return;
		if (!on) return setMeasure(map, null);
		setMeasure(map, {
			line: s ? segmentsGeojson(s) : plainLine(pts),
			points: edit ? pts : []
		});
	});
	$effect(() => {
		const s = measureSamples;
		const hv = measureHover;
		if (!ready || !map || !measuring) return;
		setMeasureHover(map, hv != null && s?.[hv] ? [s[hv].lon, s[hv].lat] : null);
	});

	function startMeasure() {
		panel = 'none';
		closeTap();
		measuring = true;
		measureEdit = true;
		measurePts = [];
		measureTitle = 'Measure';
		measureNote = '';
		gpxError = null;
	}
	function stopMeasure() {
		measuring = false;
		measureEdit = false;
		measurePts = [];
		gpxError = null;
	}
	/** Show a whole line (a run, a route, a track) with its numbers and profile. */
	function showLine(title: string, note: string, pts: LngLat[], fit: boolean) {
		measuring = true;
		measureEdit = false;
		measureTitle = title;
		measureNote = note;
		measurePts = pts;
		gpxError = null;
		if (fit && map) {
			const [w, s_, e, n] = lineBounds(pts);
			// Once the panel is on screen, so the track lands in the space above it (on top of
			// the map's padding, which leaves only the tabs).
			void tick().then(() => {
				if (!map) return;
				applyPadding(false);
				map.fitBounds(
					[
						[w, s_],
						[e, n]
					],
					{
						padding: { top: 60, bottom: 40 + panelsAbove(), left: 50, right: 50 },
						maxZoom: 15
					}
				);
			});
		}
	}
	async function openGpx(file: File) {
		try {
			if (file.size > 30_000_000) throw new Error('This file is too big for a GPX track.');
			const t = parseGpx(await file.text());
			closeTap();
			showLine(
				t.name || file.name.replace(/\.gpx$/i, ''),
				'GPX · read on this device',
				t.points,
				true
			);
		} catch (e) {
			measuring = true;
			gpxError = e instanceof Error ? e.message : String(e);
		}
	}
	/** A run's or route's Profile button in the map panel. */
	async function profileRun(item: HereItem) {
		// The profile opens in the Measure panel at the foot of the map.
		closeTap();
		let line = item.line;
		if (item.osm) {
			if (!skiIndex) {
				const fc = await loadSki();
				if (fc) skiIndex = skiLines(fc);
			}
			line = skiIndex?.get(item.osm) ?? line;
		}
		if (!line || line.length < 2) return;
		// The whole run turned out to be an outline (the tap only saw part of it).
		const [a, b] = [line[0], line[line.length - 1]];
		if (item.kind !== 'Route' && line.length > 3 && a[0] === b[0] && a[1] === b[1]) {
			showLine(item.name, `${item.kind} · ${item.source ?? 'OpenStreetMap'}`, [], false);
			gpxError = 'This run is mapped as its outline, so it has no profile.';
			return;
		}
		showLine(item.name, `${item.kind} · ${item.source ?? 'OpenStreetMap'}`, line, false);
	}

	// ---- Taps: what's under one, as the map panel's targets ---------------------------
	/** Taps on a touch screen, told from double taps and other gestures (../map/taps.ts). */
	const taps = new TapGate();
	let pendingTap: (() => void) | undefined;
	/** Takes back what the last tap did, should a second make it a double tap. */
	let undoTap: (() => void) | undefined;
	/** The panel has just opened under a finger that may tap again: the map gets that tap. */
	let tapThrough = $state(false);
	let throughTimer: ReturnType<typeof setTimeout> | undefined;
	function tapMap(pt: { x: number; y: number }, ll: { lat: number; lng: number }) {
		if (!map) return;
		const at = { lat: ll.lat, lon: ll.lng };
		const near = (px: number): [[number, number], [number, number]] => [
			[pt.x - px, pt.y - px],
			[pt.x + px, pt.y + px]
		];
		const tapLayers = TAP_LAYERS.filter((id) => map!.getLayer(id));
		const tapped = tapLayers.length
			? map.queryRenderedFeatures(near(8), { layers: tapLayers })
			: [];
		const index = (id: string) => {
			const f = tapped.find((x) => x.layer.id === id);
			return f ? Number(f.properties?.i) : -1;
		};
		const hits = tapped
			.filter((f) => STATION_LAYERS.includes(f.layer.id) && f.geometry.type === 'Point')
			.map((f) => {
				const [lng, lat] = (f.geometry as GeoJSON.Point).coordinates;
				return { i: Number(f.properties?.i), ...map!.project([lng, lat]) };
			});
		const stations = tappedStations(hits, pt).flatMap((i) => stationsData?.stations[i] ?? []);
		const report = reportsData?.features[index('reports')]?.properties ?? null;
		const hereLayers = HERE_LAYERS.filter((id) => map!.getLayer(id));
		const here = hereLayers.length
			? hereItems(
					map.queryRenderedFeatures(near(5), { layers: hereLayers }).map((f) => ({
						layer: f.layer.id,
						properties: f.properties ?? {},
						geometry: f.geometry as { type: string; coordinates?: unknown }
					})),
					units,
					skiIndex
				)
			: [];
		// The avalanche zone only while zones or an avalanche overlay are on the map.
		const zone =
			(zonesOn || avyOverlay) && zonesData ? zoneAt(zonesData.features, at.lat, at.lon) : null;
		const input: TapInput = { stations, report, here, zone, spot: analysis };
		if (!tapTargets(input).length) return closeTap();
		openTap(input, at);
	}

	// ---- Inspector: tap the map for the terrain there --------------------------------
	let probe = $state<{ lat: number; lon: number } | null>(null);
	let facts = $state<PointFacts | null>(null);
	let factsError = $state<string | null>(null);
	let probeSun = $state<SunFacts | null>(null);
	let probeWind = $state<{ value: number; window: string } | null>(null);
	/** What the map's weather says at the tapped spot (/api/map/point). */
	let probePoint = $state.raw<PointOut | null>(null);
	let probePointState = $state<'loading' | 'ready' | 'failed'>('loading');
	let probeMarker: Marker | null = null;
	let probeToken = 0;
	/** Sun and wind at the spot: still being worked out, done, or not to be had. */
	let probeSunState = $state<'loading' | 'ready' | 'none'>('loading');
	let probeWindState = $state<'loading' | 'ready' | 'none'>('none');

	// The spot's numbers are worked out only when its chip is shown: they cost a worker
	// call and a request to the server.
	$effect(() => {
		const at = tapAt;
		if (target?.kind !== 'spot' || !at) return;
		if (probe && probe.lat === at.lat && probe.lon === at.lon) return;
		untrack(() => void inspect(at.lat, at.lon));
	});
	// Forecasts anywhere: once the spot's panel has stayed open on a point for a moment,
	// start its full forecast, so "Full forecast here" finds it made or on its way (the
	// server makes it only when that costs nothing; see startSpot).
	$effect(() => {
		const at = tapAt;
		if (!anywhere || offline || target?.kind !== 'spot' || !at) return;
		const t = setTimeout(() => startSpot(at.lat, at.lon), EARLY_SPOT_MS);
		return () => clearTimeout(t);
	});
	// The dot on the spot described, for things with an area (not a station or a hut,
	// which have their own mark).
	$effect(() => {
		const at = tapAt;
		const t = target;
		if (!ready || !map || !ml) return;
		const area =
			t?.kind === 'spot' ||
			t?.kind === 'zone' ||
			(t?.kind === 'feature' && (t.item.type === 'glacier' || t.item.type === 'ates'));
		if (!at || !area) return void probeMarker?.remove();
		if (!probeMarker) {
			const dot = document.createElement('div');
			dot.className = 'probe';
			probeMarker = new ml.Marker({ element: dot, opacityWhenCovered: '1' });
		}
		probeMarker.setLngLat([at.lon, at.lat]).addTo(map);
	});
	// A glacier, described: its whole area (from the map's OpenStreetMap file), its top,
	// toe, slope and the way it flows (the terrain worker, over a grid on the ice), and
	// the forecast where it was tapped (the server).
	let glacier = $state.raw<GlacierInfo>({ pointState: 'loading' });
	const glacierKey = $derived(
		target?.kind === 'feature' && target.item.type === 'glacier' && tapAt
			? `${target.item.osm ?? target.item.name}|${tapAt.lat}|${tapAt.lon}`
			: null
	);
	$effect(() => {
		if (!glacierKey) return;
		const t = untrack(() => target);
		const at = untrack(() => tapAt);
		if (t?.kind !== 'feature' || !at) return;
		const osm = t.item.osm;
		let gone = false;
		const ctl = new AbortController();
		const set = (g: Partial<GlacierInfo>) => {
			if (!gone) glacier = { ...glacier, ...g };
		};
		const away = untrack(() => offline);
		glacier = { pointState: away ? 'failed' : 'loading' };
		if (!away)
			getMapPoint(at.lat, at.lon).then(
				(point) => set({ point, pointState: 'ready' }),
				() => set({ pointState: 'failed' })
			);
		void loadSki().then(async (fc) => {
			const f = fc ? findGlacier(fc, at.lon, at.lat, osm) : null;
			set({ area: fc ? glacierArea(fc, at.lon, at.lat, osm) : null });
			const grid = f ? glacierGrid(f.geometry) : null;
			const c = terrainClient();
			if (!grid || !c) return set({ stats: null });
			try {
				const { elev, slope } = await c.profile(
					grid.points,
					profileZoom(Math.min(grid.dx, grid.dy), at.lat),
					ctl.signal
				);
				set({ stats: glacierStats(grid, elev, slope) });
			} catch {
				set({ stats: null });
			}
		});
		return () => {
			gone = true;
			ctl.abort();
		};
	});

	const probeZone = $derived(
		probe && zonesData ? zoneAt(zonesData.features, probe.lat, probe.lon) : null
	);
	const probeAvy = $derived(
		probe && facts && !facts.sea && zonesData && probeZone
			? avyHere(
					zonesData,
					probeZone,
					probe.lat,
					probe.lon,
					facts.elevation,
					avyOverlay ? avyDay : 'today'
				)
			: null
	);
	/** The Avalanche layer at the tapped spot, from the picture on the map: undefined until
	 *  known, null where it has nothing (outside every rated zone, zoomed out, at sea). */
	let probeAvySpot = $state.raw<AvySpot | null | undefined>(undefined);
	const avyProbe = $derived(avyOn && !areaTooFar ? probe : null);
	$effect(() => {
		void avyProbe;
		probeAvySpot = undefined;
	});
	$effect(() => {
		// Asked again with each new picture: another day or problem, or the map moved.
		void areaTick;
		const p = avyProbe;
		const c = p && areaState === 'idle' ? jobsClient() : null;
		if (!p || !c) return;
		let gone = false;
		c.avySpot(p.lat, p.lon).then(
			(got) => !gone && (probeAvySpot = got),
			() => !gone && (probeAvySpot = null)
		);
		return () => (gone = true);
	});
	$effect(() => {
		const outline = avyProbe ? (probeAvySpot?.above?.outline ?? null) : null;
		if (ready && map) setAbove(map, outline, PRECIP_BEFORE);
	});

	async function inspect(lat: number, lon: number) {
		const c = terrainClient();
		if (!c || !map || !ml) return;
		const token = ++probeToken;
		probe = { lat, lon };
		facts = null;
		factsError = null;
		probeSun = null;
		probeWind = null;
		probeSunState = 'loading';
		probeWindState = windOn ? 'loading' : 'none';
		probePoint = null;
		probePointState = 'loading';
		// The weather there comes from the server, the terrain from this device: each joins
		// the sheet when it's ready.
		const pointP = offline ? Promise.reject(new Error('offline')) : getMapPoint(lat, lon);
		pointP.then(
			(p) => {
				if (token !== probeToken) return;
				probePoint = p;
				probePointState = 'ready';
			},
			() => token === probeToken && (probePointState = 'failed')
		);
		try {
			const f = await c.point(lat, lon);
			if (token !== probeToken) return;
			facts = f;
			if (f.sea) return;
			// Sun and wind take a little longer and join the numbers when ready; neither is
			// worth an error message if its terrain can't be had.
			c.sunPoint(lat, lon, sunYmd).then(
				(s) => {
					if (token !== probeToken) return;
					probeSun = s;
					probeSunState = 'ready';
				},
				() => token === probeToken && (probeSunState = 'none')
			);
			// The nearest location's wind, else the map's forecast at the spot itself.
			const w =
				windSource(windData, lat, lon, windWindow) ??
				(windOn
					? await pointP.then(
							(p) => windSource(windData, lat, lon, windWindow, p),
							() => null
						)
					: null);
			if (token !== probeToken) return;
			if (windOn && w?.rose && w.scale > 0) {
				const { scale } = w;
				const label = WIND_WINDOWS.find((x) => x.id === windWindow)!.label;
				c.windPoint(lat, lon, $state.snapshot(w.rose.sectors)).then(
					(v) => {
						if (token !== probeToken) return;
						probeWind = { value: v * scale, window: label };
						probeWindState = 'ready';
					},
					() => token === probeToken && (probeWindState = 'none')
				);
			} else if (windOn) probeWindState = 'none';
		} catch (e) {
			if (token === probeToken)
				factsError = offline
					? 'No saved terrain here. Save this area for offline use first.'
					: `Couldn't measure the terrain here (${e instanceof Error ? e.message : e}).`;
		}
	}

	function closeInspector() {
		probeToken++;
		probe = null;
		facts = null;
		factsError = null;
		probeSun = null;
		probeWind = null;
		probeSunState = 'loading';
		probeWindState = 'none';
		probePoint = null;
		probePointState = 'loading';
	}

	/**
	 * How far out the map goes: until the whole globe is in view (../map/style.ts), or the
	 * whole width of the world when the flat map is chosen; in 3D no further than
	 * MIN_3D_ZOOM. Turned to 3D further out, it first eases in to there (the limit follows
	 * it in, at each rest).
	 */
	/** The free space's shorter side (px) the whole globe has to fit: the width beside the
	 *  rail, and twice the shorter way from the map's centre up to its top or down to the
	 *  open panels. */
	function globeRoom(c: HTMLElement): number {
		const w = c.clientWidth;
		const h = c.clientHeight;
		const p = map?.getPadding();
		const [top, bottom, left, right] = [p?.top, p?.bottom, p?.left, p?.right].map((v) => v ?? 0);
		const cy = top + (h - top - bottom) / 2;
		const floor = h - bottom - panelsAbove();
		const tall = 2 * Math.min(cy, floor - cy);
		return Math.max(0, Math.min(w - left - right, tall));
	}
	function limitZoom() {
		if (!map) return;
		const c = map.getContainer();
		const flat = prefs.mapGlobe === 'off';
		const out = flat ? flatMinZoom(c.clientWidth) : globeMinZoom(globeRoom(c), map.getCenter().lat);
		// The globe never zooms in by itself: when there's more room (a panel closed, a
		// bigger window) its limit rises no further than where the map is now. The flat
		// map, once chosen, fills the window's width.
		const now = map.getZoom();
		const was = map.getMinZoom();
		const free = !flat && out > was ? Math.max(was, Math.min(out, now)) : out;
		const min = terrainOn ? Math.min(MIN_3D_ZOOM, Math.max(free, now)) : free;
		// Left below its limit (the projection changing resets the zoom after the limit is
		// set): out to the limit, not past it.
		if (now < min - 0.01 && !map.isMoving()) map.easeTo({ zoom: min, duration: 300 });
		if (Math.abs(map.getMinZoom() - min) > 0.01) {
			map.setMinZoom(min);
			// The zoom buttons look again at once: Zoom out works when the limit goes further
			// out.
			zoomEnds();
		}
	}
	$effect(() => {
		void terrainOn;
		const flat = prefs.mapGlobe === 'off';
		if (!ready || !map || !radar) return;
		const m = map;
		// The globe zoomed out, or flat at every zoom (the person's choice).
		globeSw?.holdFlat(flat);
		untrack(limitZoom);
		m.on('moveend', limitZoom);
		m.on('resize', limitZoom);
		return () => {
			m.off('moveend', limitZoom);
			m.off('resize', limitZoom);
		};
	});

	// 3D: drape everything over the terrain and tilt the view; back to flat and north-up
	// when it's switched off.
	$effect(() => {
		const want = terrainOn;
		if (!ready || !map) return;
		if (want) {
			map.setTerrain({ source: 'dem', exaggeration: EXAGGERATION });
			// A quarter of the graphics memory per terrain tile on a phone (map/drape.ts).
			if (phone) setDrapeQuality(map);
			// Unless a fly-to is already tilting the view; in from the globe, if it's out there.
			const zoomIn = map.getZoom() < MIN_3D_ZOOM ? { zoom: MIN_3D_ZOOM } : {};
			if (map.getPitch() < 20 && !map.isMoving())
				map.easeTo({ pitch: 60, duration: 900, ...zoomIn });
			else if (zoomIn.zoom && !map.isMoving()) map.easeTo({ duration: 900, ...zoomIn });
		} else {
			if (map.getTerrain()) map.setTerrain(null);
			if (map.getPitch() > 0 || map.getBearing() !== 0)
				map.easeTo({ pitch: 0, bearing: 0, duration: 700 });
		}
	});

	// The full map fills the window. On phones and tablets it starts below the header (and
	// any banner) and the tab bar floats over it; on desktop it fills the whole window and
	// the navigation rail floats over its left side (open, or folded to a button).
	let fillTop = $state(0);
	$effect(() => {
		if (!radar || !wrap) return;
		const desktop = viewport.desktop;
		const main = wrap.closest('main');
		// Whole pixels: a map placed at a fractional offset blends every tile edge,
		// which draws a faint grid.
		const measure = () => {
			fillTop = desktop
				? 0
				: Math.round((main ?? wrap!).getBoundingClientRect().top + window.scrollY);
		};
		measure();
		window.addEventListener('resize', measure);
		return () => window.removeEventListener('resize', measure);
	});
	/** How far the rail (or its folded button) reaches over the map from the left. */
	const inset = $derived(
		radar && viewport.desktop ? (railUi.folded ? RAIL_FOLDED_INSET : RAIL_OPEN_INSET) : 0
	);

	// ---- The map's centre in the free space -------------------------------------------
	// The map's padding is the part the open rail and the row of tabs at the foot cover, so
	// its centre (and every fit, fly-to and "the middle of the map" this page uses) sits in
	// the space left over. The rail folding moves it sideways, smoothly; a panel opening
	// over the tabs doesn't move it at all (clicking from panel to panel, the map holds
	// still).
	let dock = $state<HTMLDivElement>();
	type Pad = { top: number; right: number; bottom: number; left: number };
	let padNow: Pad | null = null;
	function mapPadding(): Pad | null {
		if (!map || !wrap) return null;
		const box = wrap.getBoundingClientRect();
		let bottom = 0;
		const tabs = dock?.querySelector(':scope > .docktabs');
		if (tabs) {
			const top = tabs.getBoundingClientRect().top;
			if (top > 0) bottom = Math.max(0, Math.round(box.bottom - top));
		}
		// The map panel doesn't count: the map stays still when it opens, and on phones the
		// controls it covers keep their place (hidden), so nothing moves.
		const right = 0;
		// The folded button is small, like the map's own buttons: the map doesn't move for it.
		const left = radar && viewport.desktop && !railUi.folded ? RAIL_OPEN_INSET : 0;
		// Never more than half the map either way, so the centre stays on screen.
		return {
			top: 0,
			right: Math.min(right, Math.round(box.width / 2)),
			left: Math.min(left, Math.round(box.width / 2)),
			bottom: Math.min(bottom, Math.round(box.height / 2))
		};
	}
	/** How far the panels open over the row of tabs reach above it (px): extra room a fit
	 *  leaves at the foot so what it frames isn't under them. */
	function panelsAbove(): number {
		const tabs = dock?.querySelector(':scope > .docktabs');
		if (!dock || !tabs) return 0;
		const tops = [...dock.children]
			.filter((c) => !c.hasAttribute('inert'))
			.map((c) => c.getBoundingClientRect().top)
			.filter((t) => t > 0);
		return Math.max(0, Math.round(tabs.getBoundingClientRect().top - Math.min(...tops)));
	}
	function applyPadding(animate: boolean) {
		const pad = mapPadding();
		if (!pad || !map) return;
		// The panels' room changes what the whole globe has to fit.
		queueMicrotask(limitZoom);
		const old = padNow;
		const change = old
			? Math.abs(old.left - pad.left) +
				Math.abs(old.right - pad.right) +
				Math.abs(old.bottom - pad.bottom)
			: Infinity;
		if (change === 0) return;
		padNow = pad;
		// Small changes (a control's height wobbling) aren't worth moving the map for.
		if (change < 12) {
			map.setPadding(pad);
			return;
		}
		if (animate && !map.isMoving()) map.easeTo({ padding: pad, duration: 450 });
		else map.setPadding(pad);
	}
	$effect(() => {
		void inset;
		const d = dock;
		if (!ready || !radar) return;
		applyPadding(true);
		if (!d || typeof ResizeObserver === 'undefined') return;
		let t: ReturnType<typeof setTimeout>;
		const ro = new ResizeObserver(() => {
			clearTimeout(t);
			t = setTimeout(() => applyPadding(true), 60);
		});
		ro.observe(d);
		for (const c of d.children) ro.observe(c);
		// Panels come and go inside the dock.
		const mo = new MutationObserver(() => {
			for (const c of d.children) ro.observe(c);
			clearTimeout(t);
			t = setTimeout(() => applyPadding(true), 60);
		});
		mo.observe(d, { childList: true });
		const onResize = () => applyPadding(false);
		window.addEventListener('resize', onResize);
		return () => {
			clearTimeout(t);
			ro.disconnect();
			mo.disconnect();
			window.removeEventListener('resize', onResize);
		};
	});

	// ---- Weather layer ----------------------------------------------------------------
	// The server draws every picture; here we download them once and swap them.
	const on = $derived(weather !== 'off');
	// ---- The controls at the foot of the map (every screen) ------------------------------
	// One row of tabs, Base, Terrain and Weather always there (Measure when in use),
	// each saying what it shows; at most one open above it, so they never stack up over
	// the map. An open one is that type's own controls over a row of its types (None
	// first), so the types sit next to the tab they belong to. A tap on the open tab folds
	// it, leaving only the row. The open tab is remembered in this browser.
	let dockOpen = $state<string | null>(
		(() => {
			try {
				const v = localStorage.getItem('sw.dockOpen');
				return v === 'timeline' ? 'weather' : v === 'avy' ? 'terrain' : v === 'sat' ? 'base' : v;
			} catch {
				return null;
			}
		})()
	);
	$effect(() => {
		const d = dockOpen;
		try {
			if (d) localStorage.setItem('sw.dockOpen', d);
		} catch {
			// Storage off: it just isn't remembered.
		}
	});
	const docked = $derived(
		[measuring && 'measure', 'base', 'terrain', 'weather'].filter((x): x is string => !!x)
	);
	// A control opens when you choose what it controls (in Layers, or Measure).
	let lastChoice = '';
	$effect(() => {
		const choice = [prefs.mapBase, prefs.mapOverlay, prefs.mapWeather, measuring].join('|');
		const before = lastChoice;
		lastChoice = choice;
		if (!before) return;
		const [base, overlay, weather_, meas] = before.split('|');
		if (String(measuring) !== meas && measuring) dockOpen = 'measure';
		else if (prefs.mapOverlay !== overlay && prefs.mapOverlay !== 'none') dockOpen = 'terrain';
		else if (prefs.mapBase !== base && prefs.mapBase === 'recent') dockOpen = 'base';
		else if (prefs.mapWeather !== weather_ && prefs.mapWeather !== 'off') dockOpen = 'weather';
	});
	// 'none': every control folded away. With nothing remembered, Weather is open.
	const openDock = $derived(
		dockOpen === 'none' ? null : dockOpen && docked.includes(dockOpen) ? dockOpen : 'weather'
	);

	// ---- The map's buttons on phones and tablets ------------------------------------------
	// Layers beside the tab bar, the compass in the corner across from it, and Locate, 3D
	// and More in a column on Layers, beside the row of tabs (when that row leaves room).
	// While an open control would cover the column (a card, or a long row of types; Base's
	// few leave it clear), the column folds into one button where it stood; a tap fans it
	// out over the control until it's folded again or the control closes. Desktops keep
	// their column at the top left.
	/** The open control reaches over the column (measured below). */
	let toolsCovered = $state(true);
	/** The row of tabs leaves room beside it, above Layers, for the column (or its button). */
	let slotFree = $state(true);
	const toolsFolded = $derived(
		radar && !viewport.desktop && openDock !== null && (toolsCovered || !slotFree)
	);
	let toolsFanned = $state(false);
	$effect(() => {
		if (!toolsFolded) toolsFanned = false;
	});
	function foldTools() {
		toolsFanned = false;
		moreOpen = false;
	}
	/** The row slides left (px) or drops its ^ to leave that room (tabslot.ts). */
	let tabShift = $state(0);
	let tabsTight = $state(false);
	$effect(() => {
		const d = dock;
		const w = wrap;
		if (!d || !w || viewport.desktop || typeof ResizeObserver === 'undefined') return;
		const check = () => {
			const row = d.querySelector<HTMLElement>('.docktabs');
			const layers = w.querySelector('.o-layers')?.getBoundingClientRect();
			if (!row || !layers) {
				slotFree = true;
				tabShift = 0;
				tabsTight = false;
				return;
			}
			const dr = d.getBoundingClientRect();
			// The ^ that tight hides (the folded tabs'); the row's full width counts them
			// back in, so the answer doesn't depend on whether they're hidden now.
			const chevrons = row.querySelectorAll('button:not([aria-pressed="true"])').length;
			const border = row.offsetWidth - row.clientWidth;
			const width =
				row.scrollWidth + border + (untrack(() => tabsTight) ? chevrons * CHEVRON_PX : 0);
			const slot = placeTabs({
				dockLeft: dr.left,
				dockRight: dr.right,
				layersLeft: layers.left,
				width,
				chevrons
			});
			slotFree = slot.slotted;
			tabShift = slot.shift;
			tabsTight = slot.tight;
		};
		const ro = new ResizeObserver(check);
		const tabs = d.querySelector('.docktabs');
		if (tabs) ro.observe(tabs);
		ro.observe(w);
		check();
		return () => ro.disconnect();
	});
	$effect(() => {
		const d = dock;
		const w = wrap;
		if (!d || !w || !openDock || viewport.desktop || typeof ResizeObserver === 'undefined') return;
		// By its id: the one that was open may still be on its way out.
		const item = d.querySelector<HTMLElement>(`[data-dock="${openDock}"]`);
		if (!item) return;
		const check = () => {
			const layers = w.querySelector('.o-layers')?.getBoundingClientRect();
			if (!layers) return;
			const dr = d.getBoundingClientRect();
			// A row of types alone is as wide as its types; with details it's a card, all of
			// it. offsetWidth, as the control scales a little as it opens.
			const alone =
				item.children.length === 1 && item.querySelector<HTMLElement>(':scope > .types');
			toolsCovered = coversTools({
				dockLeft: dr.left,
				dockRight: dr.right,
				layersLeft: layers.left,
				width: (alone || item).offsetWidth
			});
		};
		const ro = new ResizeObserver(check);
		// The item grows when details join its types; the types when their font arrives.
		ro.observe(item);
		const types = item.querySelector(':scope > .types');
		if (types) ro.observe(types);
		ro.observe(w);
		check();
		return () => ro.disconnect();
	});
	/** The way the map faces, for the compass (whole degrees: it redraws no more than that). */
	let bearing = $state(0);
	/** A sideways-scrolling row keeps its chosen button in view. */
	// eslint-disable-next-line @typescript-eslint/no-unused-vars -- the action reruns on it
	function showPressed(node: HTMLElement, value: string) {
		const show = () =>
			node.querySelector<HTMLElement>('[aria-pressed="true"]')?.scrollIntoView?.({
				block: 'nearest',
				inline: 'nearest'
			});
		show();
		// Again when the labels change width: the first look can come before their font does.
		const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(show);
		ro?.observe(node);
		for (const b of node.querySelectorAll('button')) ro?.observe(b);
		return { update: show, destroy: () => ro?.disconnect() };
	}
	interface DockType<T> {
		id: T;
		label: string;
		name: string;
		worker?: boolean;
		/** It starts a group of its own, set a little apart from the ones before. */
		gap?: boolean;
	}
	const TERRAIN_TYPES = $derived<DockType<MapOverlay>[]>([
		{ id: 'none', label: 'None', name: 'No terrain overlay' },
		{ id: 'slope', label: 'Slope', name: 'Slope', worker: true },
		{ id: 'aspect', label: 'Aspect', name: 'Aspect', worker: true },
		{ id: 'bands', label: 'Elevation', name: 'Elevation bands' },
		{ id: 'sun', label: 'Sun', name: 'Sun & shade', worker: true },
		{ id: 'wind', label: 'Wind', name: 'Wind effect', worker: true },
		{
			id: 'avalanche',
			label: 'Avalanche',
			name: concernCfg ? 'Avalanche (experimental)' : 'Avalanche problems',
			worker: true
		}
	]);
	/** Satellite and Recent need a connection (Esri's terms keep their tiles off the
	 *  offline maps). */
	const BASE_TYPES: (DockType<MapBase> & { online?: boolean })[] = [
		{ id: 'topo', label: 'Topo', name: 'Topo map' },
		{ id: 'satellite', label: 'Satellite', name: 'Satellite (detailed, undated)', online: true },
		{ id: 'recent', label: 'Recent', name: 'Recent satellite', online: true }
	];
	/** The weather layers in three groups: the snow forecast, what's on the ground, and the
	 *  bigger picture (the wind, pressure and the weeks ahead), together at the end. */
	const WEATHER_TYPES: DockType<MapWeather>[] = [
		{ id: 'off', label: 'None', name: 'No weather layer' },
		{ id: 'radar', label: 'Radar', name: 'Radar & forecast' },
		{ id: 'totals', label: 'Snow total', name: 'Snow total' },
		{ id: 'snowlevel', label: 'Snow level', name: 'Snow level' },
		{ id: 'temp', label: 'Temp', name: 'Temperature' },
		{ id: 'ocean', label: 'Ocean temp', name: 'Ocean temperature' },
		{ id: 'clouds', label: 'Clouds', name: 'Clouds' },
		{ id: 'depth', label: 'Depth', name: 'Snow depth', gap: true },
		{ id: 'snowfall', label: 'Observed', name: 'Observed snow' },
		{ id: 'wind', label: 'Wind', name: 'Wind', gap: true },
		{ id: 'pressure', label: 'Pressure', name: 'Air pressure' },
		{
			id: 'longrange',
			label: 'Long range',
			name: "Long range (ECMWF's weeks and months ahead)"
		}
	];
	const DOCK_TITLES: Record<string, string> = {
		measure: 'Measure',
		base: 'Base',
		terrain: 'Terrain',
		weather: 'Weather'
	};
	/** What each tab shows now: a word on it, and more for screen readers and on hover. */
	const dockValue = (id: string): { value: string; status: string } => {
		switch (id) {
			case 'measure':
				return { value: '', status: measureTitle };
			case 'base': {
				const b = BASE_TYPES.find((x) => x.id === prefs.mapBase) ?? BASE_TYPES[0];
				return {
					value: b.label,
					status:
						recent && !offline
							? `${b.name} · ${satSummary(satData?.viirs_date, satSpot, sceneIndex, now)}`
							: b.name
				};
			}
			case 'terrain': {
				const t = TERRAIN_TYPES.find((x) => x.id === prefs.mapOverlay);
				return {
					value: prefs.mapOverlay === 'none' ? 'Off' : (t?.label ?? ''),
					status: prefs.mapOverlay === 'none' ? 'off' : (t?.name ?? '')
				};
			}
			default: {
				const w = WEATHER_TYPES.find((x) => x.id === weather);
				return {
					value: weather === 'off' ? 'Off' : (w?.label ?? ''),
					status:
						weather === 'off'
							? 'off'
							: `${w?.name ?? ''}${label ? ` · ${label.when}` : pick ? ` · ${pick.name}` : ''}`
				};
			}
		}
	};
	/** Every word a tab can show, so it's sized for the longest and never changes width. */
	const dockValues = (id: string): string[] =>
		id === 'base'
			? BASE_TYPES.map((b) => b.label)
			: id === 'terrain'
				? ['Off', ...TERRAIN_TYPES.map((t) => t.label).filter((l) => l !== 'None')]
				: id === 'weather'
					? ['Off', ...WEATHER_TYPES.map((w) => w.label).filter((l) => l !== 'None')]
					: [];
	/** The Measure tab is a ruler on phones, so four tabs still fit. */
	const RULER = 'M3.5 16.5l13-13 4 4-13 13zM7.5 12.5l2 2M10.5 9.5l1.5 1.5M13.5 6.5l2 2';
	const dockTabs = $derived(
		docked.map((id) => ({
			id,
			title: DOCK_TITLES[id],
			...dockValue(id),
			values: dockValues(id),
			...(id === 'measure' ? { icon: RULER } : {})
		}))
	);
	let timeline = $state.raw<Timeline | null>(null);
	/** Why the weather isn't showing, in words; null when it is. */
	let loadError = $state<string | null>(null);
	let frame = $state(0);
	/**
	 * Where the slider is, as a frame's index or between two. The radar is drawn at this
	 * (it blends the frames either side); `frame` is the nearest whole frame, for the label
	 * and the layers shown as pictures.
	 */
	let pos = $state(0);
	// Loops play by themselves, unless the device asks for less motion.
	// Radar plays by itself on wider screens; on phones it waits for Play (decoding and
	// uploading a frame every few hundred ms is the heaviest thing the map does).
	let playing = $state(
		!phone &&
			(typeof matchMedia === 'undefined' || !matchMedia('(prefers-reduced-motion: reduce)').matches)
	);
	let now = $state(Date.now());
	/** The picture on screen (file name), which lags the wanted one while it decodes. */
	let shown = $state<string | null>(null);
	/** Frames downloaded so far. */
	let ready_ = $state<Set<string>>(new Set());

	/** What the chosen layer shows: a loop of frames, or pictures picked by window. */
	const view = $derived(
		weatherView(timeline, weather, prefs.mapWind, prefs.mapLongRange, prefs.mapOcean)
	);
	const looping = $derived(view.mode === 'loop');
	const frames = $derived(view.frames);
	const count = $derived(frames.length);
	const current = $derived<Frame | undefined>(
		looping ? frames[Math.min(frame, count - 1)] : undefined
	);
	const label = $derived(
		current ? (weather === 'radar' ? frameLabel(current, now) : layerLabel(current, now)) : null
	);
	/** Each window-type layer's chosen window, in hours. */
	let picked = $state<Record<string, number>>({ totals: 24, snowfall: 24, depth: 0 });
	const pick = $derived(
		view.mode === 'pick'
			? (view.picks.find((p) => p.id === picked[weather]) ??
					view.picks[Math.min(1, view.picks.length - 1)])
			: undefined
	);
	// ---- The radar, drawn from numbers on the graphics chip (../map/precip/layer.ts) -----
	const glOk = radarGlSupported();
	/** The radar is drawn that way: the server lists each frame's numbers. */
	const glRadar = $derived(
		glOk && weather === 'radar' && looping && count > 0 && frames.every((f) => !!f.data)
	);
	let radarLayer: RadarLayer | null = null;
	/** Bumped when the radar's frames arrive or what it shows changes. */
	let radarTick = $state(0);
	const radarWaiting = $derived.by(() => {
		void radarTick;
		void pos;
		return glRadar && !!radarLayer?.waiting;
	});
	// ---- The snow total, drawn from numbers on the graphics chip (../map/precip/totallayer.ts)
	/** The snow total is drawn that way: the server lists its steps as numbers. */
	const glTotals = $derived(glOk && weather === 'totals' && on && !!timeline?.steps);
	/** The continuous slider: hours from the totals' start. */
	let totalHours = $state(24);
	let totalLayer: TotalLayer | null = null;
	/** Bumped when the snow total's steps arrive or what it shows changes. */
	let totalTick = $state(0);
	let totalNoted = false;
	function totalChanged() {
		if (totalNoted) return;
		totalNoted = true;
		queueMicrotask(() => {
			totalNoted = false;
			totalTick++;
		});
	}
	// ---- The temperature and the snow level, drawn from numbers the same way (TotalLayer,
	// TEMP_SCALE and LEVEL_SCALE): zoomed in, each pixel at its own elevation ------------
	/** One of them is drawn that way: the server lists each frame's numbers. */
	const glField = $derived(
		glOk &&
			(weather === 'temp' || weather === 'snowlevel') &&
			on &&
			count > 1 &&
			frames.every((f) => !!f.data)
	);
	/** Its continuous slider: the frames' hours and the marks (fine near, coarse far). */
	const fieldScale = $derived(glField ? tempSlider(frames, now / 1000) : null);
	/** Where that slider is: hours from the first frame. */
	let fieldHours = $state(0);
	let fieldLayer: TotalLayer | null = null;
	/** Which layer `fieldLayer` draws (each has its own scale). */
	let fieldLayerFor: MapWeather | null = null;
	let fieldTick = $state(0);
	let fieldNoted = false;
	function fieldChanged() {
		if (fieldNoted) return;
		fieldNoted = true;
		queueMicrotask(() => {
			fieldNoted = false;
			fieldTick++;
		});
	}
	// ---- The ocean's temperature, drawn the same way: one day's, no slider -----------------
	const glOcean = $derived(glOk && weather === 'ocean' && on && !!pick);
	let oceanLayer: TotalLayer | null = null;
	/** Which view `oceanLayer` draws (each has its own scale). */
	let oceanLayerFor: MapOcean | null = null;
	let oceanTick = $state(0);
	function oceanChanged() {
		queueMicrotask(() => oceanTick++);
	}
	const waiting = $derived.by(() => {
		if (glRadar) return radarWaiting;
		if (glOcean) {
			void oceanTick;
			return !!oceanLayer?.waiting;
		}
		if (glCloud) {
			void cloudTick;
			return !!cloudLayer?.waiting;
		}
		if (glTotals) {
			void totalTick;
			void totalHours;
			return !!totalLayer?.waiting;
		}
		if (glField) {
			void fieldTick;
			void fieldHours;
			return !!fieldLayer?.waiting;
		}
		return (!!current && shown !== current.file) || (!!pick && shown !== pick.file);
	});

	const store = new FrameStore();
	let overlay: PrecipLayer | null = null;
	/** The box the overlay was made for (pictureBox, as JSON). */
	let overlayBox = '';
	/**
	 * The pictures' canvas over the box the layer's pictures cover: the index's, which only
	 * changes when locations do, or the layer's own (pressure's, the world). A new box makes
	 * a new canvas, and the picture is drawn again.
	 */
	function placeOverlay(tl: Timeline): boolean {
		if (!map) return false;
		const box = pictureBox(tl, weather, prefs.mapWind, prefs.mapLongRange);
		const key = JSON.stringify(box);
		if (overlay && key === overlayBox) return false;
		overlay?.remove();
		// What lies over it goes too, and comes back over the new one.
		fineOverlay?.remove();
		fineOverlay = null;
		setStreaks(map, null);
		// Over the base map, under the satellite labels and the ski runs.
		overlay = new PrecipLayer(
			map,
			box.bounds,
			box.width,
			box.height,
			weatherOpacity(weather),
			PRECIP_BEFORE,
			pictureMaxZoom()
		);
		overlayBox = key;
		shown = null;
		return true;
	}
	// Another layer may cover another box (pressure and the wind aloft have their own).
	$effect(() => {
		const tl = timeline;
		void weather;
		void prefs.mapWind;
		void prefs.mapLongRange;
		if (!ready || !map || !tl) return;
		untrack(() => {
			const placed = placeOverlay(tl);
			if (placeFine(tl) || placed) void show();
		});
	});

	// ---- The wind aloft: the region's fine pictures over the world's, moving lines, isobars ----
	/** The height of the wind aloft on show, or null. */
	const aloft = $derived(weather === 'wind' ? windLevel(prefs.mapWind) : null);
	/** The wind on show (gusts or aloft): its colours' ramp, which the moving lines and
	 *  isobars go over; null under any other layer. */
	const windRamp = $derived(weather === 'wind' ? (aloft?.ramp ?? WIND) : null);
	/** Its frames lay the region's fine pictures over the world's coarse ones. */
	const layered = $derived(!!aloft && on && frames.some((f) => !!f.fine));
	/** The fine pictures' canvas over the index's box, over `overlay`, fading out towards
	 *  its edge so it meets the coarse picture without a seam. */
	let fineOverlay: PrecipLayer | null = null;
	let fineBox = '';
	const FINE_IDS = ['precip-fine', 'precip-fine-b'] as const;
	/** How far in from its edge the fine picture fades out (of its width). */
	const FINE_FEATHER = 0.04;
	/** The fine canvas there when it's wanted (laid after `overlay`, so over it). */
	function placeFine(tl: Timeline): boolean {
		const key = JSON.stringify([tl.bounds, tl.width, tl.height]);
		if (fineOverlay && (!map || !overlay || !layered || key !== fineBox)) {
			fineOverlay.remove();
			fineOverlay = null;
		}
		if (!map || !overlay || !layered || fineOverlay) return false;
		fineBox = key;
		// Just over the coarse picture, so under the isobars whichever came first.
		const style = map.getStyle().layers ?? [];
		const topId = overlay.topId;
		const top = style.findIndex((l) => l.id === topId);
		const above = top >= 0 ? style[top + 1]?.id : PRECIP_BEFORE;
		fineOverlay = new PrecipLayer(
			map,
			tl.bounds,
			tl.width,
			tl.height,
			weatherOpacity(weather),
			above,
			pictureMaxZoom(),
			{ feather: tl.width * FINE_FEATHER, ids: FINE_IDS }
		);
		return true;
	}
	$effect(() => {
		const tl = timeline;
		void layered;
		if (!ready || !map || !tl) return;
		untrack(() => {
			if (placeFine(tl)) void show();
		});
	});
	/** A pressure frame's isobars for a time (within 90 minutes), to draw over the wind. */
	function pressureLines(t: number): string | undefined {
		const list = timeline?.layers.pressure ?? [];
		let best: (typeof list)[number] | undefined;
		for (const f of list)
			if (
				f.lines &&
				Math.abs(f.t - t) <= 5400 &&
				(!best || Math.abs(f.t - t) < Math.abs(best.t - t))
			)
				best = f;
		return best?.lines;
	}
	// The vectors for the moving lines: each frame's small files, fetched once and kept (the last
	// few dozen).
	// eslint-disable-next-line svelte/prefer-svelte-reactivity -- a cache, not state
	const vectorAsked = new Map<string, Promise<VectorGrid | null>>();
	function loadVectors(file: string): Promise<VectorGrid | null> {
		let p = vectorAsked.get(file);
		if (!p) {
			p = fetch(`/api/precip/${file}`)
				.then((r) => (r.ok ? (r.json() as Promise<VectorsDoc>) : null))
				.then((doc) => toGrid(doc))
				.catch(() => null)
				.then((g) => {
					if (!g) vectorAsked.delete(file); // tried again next time
					return g;
				});
			vectorAsked.set(file, p);
			while (vectorAsked.size > 48) vectorAsked.delete(vectorAsked.keys().next().value!);
		}
		return p;
	}
	let streaksFor = '';
	/** The wind's moving lines (still streaks instead where motion is turned down). */
	let flow: WindFlow | null = null;
	/** The long range's Pressure view: its wind against the usual as moving lines. */
	const longWind = $derived(weather === 'longrange' && prefs.mapLongRange === 'pressure');
	/** Between two frames, the moving lines follow the wind blended between them: they're
	 *  given both frames' wind once ("earlier|later", or '' at a frame), and the slider's
	 *  place as it moves (flowShare), so they turn smoothly with it. */
	const flowBlend = $derived.by(() => {
		const b = blendAt;
		return b && b.a !== b.b ? `${b.a}|${b.b}` : '';
	});
	/** How far the slider is from the earlier frame to the later. */
	const flowShare = $derived.by(() => {
		const b = blendAt;
		return b && b.a !== b.b ? b.t : 0;
	});
	$effect(() => {
		flow?.setShare(flowShare);
	});
	$effect(() => {
		const level = windRamp;
		const anomaly = longWind;
		const list = frames;
		const at = list.findIndex((f) => f.file === shown);
		const f = (level || anomaly) && on && at >= 0 ? list[at] : undefined;
		const [ia, ib] = flowBlend ? flowBlend.split('|').map(Number) : [];
		const pair = f && flowBlend && list[ia] && list[ib] ? [list[ia], list[ib]] : null;
		const vecs = (x: Frame) => [x.fineVectors, x.vectors];
		/** The fine and the coarse vectors of the frame, or of the two either side. */
		const sets = pair ? pair.map(vecs) : f ? [vecs(f)] : [];
		const files = sets.flat().filter((x): x is string => !!x);
		void viewTick;
		if (!ready || !map) return;
		const m = map;
		const key = files.join('|');
		streaksFor = key;
		if (!(level || anomaly) || !files.length) {
			setStreaks(m, null);
			flow?.remove();
			flow = null;
			return;
		}
		const top = level ? level[level.length - 1].from : LONG_WIND_TOP_KMH;
		const calm = level ? CALM_KMH : LONG_WIND_CALM_KMH;
		const load = (x: string | undefined) => (x ? loadVectors(x) : Promise.resolve(null));
		void Promise.all(sets.map((set) => Promise.all(set.map(load)))).then((got) => {
			if (streaksFor !== key || map !== m) return;
			if (!still()) {
				setStreaks(m, null);
				flow ??= new WindFlow(m);
				// Both frames' wind, and the slider's place between them.
				const name = (x: Frame) => x.vectors ?? x.fineVectors ?? x.file;
				flow.setShare(untrack(() => flowShare));
				flow.setField(
					got[0],
					top,
					calm,
					pictureMaxZoom(),
					pair ? got[1] : null,
					pair ? [name(pair[0]), name(pair[1])] : [name(f!), null]
				);
				return;
			}
			flow?.remove();
			flow = null;
			const b = m.getBounds();
			const view: [number, number, number, number] = [
				b.getWest(),
				b.getSouth(),
				b.getEast(),
				b.getNorth()
			];
			setStreaks(
				m,
				// With less motion the wind steps a whole frame at a time: this one's.
				streakFeatures(view, m.getZoom(), got[0], top, calm),
				PRECIP_BEFORE,
				pictureMaxZoom()
			);
		});
		// The next few, so playing doesn't wait on them.
		for (const g of list.slice(at + 1, at + 3))
			for (const v of [g.fineVectors, g.vectors]) if (v) void loadVectors(v);
	});

	// The pressure layer's isobars and highs and lows, for the picture on screen: each
	// frame's small lines file (backend maps/isobars.py), fetched once and kept.
	// eslint-disable-next-line svelte/prefer-svelte-reactivity -- a cache, not state
	const isobarCache = new Map<string, GeoJSON.FeatureCollection | null>();
	// eslint-disable-next-line svelte/prefer-svelte-reactivity -- a cache, not state
	const isobarAsked = new Map<string, Promise<GeoJSON.FeatureCollection | null>>();
	function loadIsobars(file: string): Promise<GeoJSON.FeatureCollection | null> {
		let p = isobarAsked.get(file);
		if (!p) {
			p = fetch(`/api/precip/${file}`)
				.then((r) => (r.ok ? (r.json() as Promise<IsobarsDoc>) : null))
				.then((doc) => (doc ? isobarFeatures(doc) : null))
				.catch(() => null)
				.then((fc) => {
					isobarCache.set(file, fc);
					if (!fc) isobarAsked.delete(file); // tried again next time
					// The newest few dozen, like the wind's: a long play through the long
					// range and the pressure otherwise kept every frame's lines.
					while (isobarCache.size > 48) isobarCache.delete(isobarCache.keys().next().value!);
					return fc;
				});
			isobarAsked.set(file, p);
			while (isobarAsked.size > 48) isobarAsked.delete(isobarAsked.keys().next().value!);
		}
		return p;
	}
	/** The temperature or the ocean's is on show round the world. */
	const tempRound = $derived(
		!!timeline &&
			((weather === 'temp' && glField && !!wideAir(timeline, 0)) ||
				(glOcean && !!seaRef(timeline, prefs.mapOcean).wide))
	);
	// The radar, the pressure layer, the wind aloft, the temperature and the ocean's cover
	// the world: the map goes round it, so the Pacific can sit in the middle rather than at
	// an edge.
	// Every other layer covers the West, so the map stops at the world's edges as before.
	$effect(() => {
		const round = (weather === 'radar' || weather === 'pressure' || !!aloft || tempRound) && on;
		if (!ready || !map) return;
		if (map.getRenderWorldCopies() !== round) map.setRenderWorldCopies(round);
	});
	/** A frame's isobars (lines file): the pressure's and the long range's own, or over the
	 *  wind (gusts or aloft) the pressure's at its time. */
	function linesFor(f: Frame | undefined): string | undefined {
		if (!f || !on) return undefined;
		if (weather === 'pressure' || weather === 'longrange') return f.lines;
		return windRamp && prefs.mapWindIsobars === 'on' ? pressureLines(f.t) : undefined;
	}
	let isobarsOn = '';
	/** Bumped when the nearer frame's isobars are drawn, so the other's are mixed in over
	 *  them. */
	let isobarsDrawn = $state(0);
	$effect(() => {
		const list = frames;
		const at = list.findIndex((f) => f.file === shown);
		const overWind = !!windRamp && prefs.mapWindIsobars === 'on';
		const file = at >= 0 ? linesFor(list[at]) : undefined;
		const unit = pressureMapUnit(units);
		const label = {
			per: PRESSURE_UNITS[unit].per,
			digits: mapPressureDigits(unit),
			// The long range's lines are against the usual: "+4", "−2".
			signed: weather === 'longrange'
		};
		if (!ready || !map) return;
		const m = map;
		isobarsOn = file ?? '';
		if (!file) {
			setIsobars(m, null);
			return;
		}
		const draw = (fc: GeoJSON.FeatureCollection | null | undefined) => {
			if (!fc || isobarsOn !== file || map !== m) return;
			setIsobars(
				m,
				fc,
				PRECIP_BEFORE,
				goneAt(weatherOpacity(weather)),
				label,
				// The long range's divider is the usual itself; otherwise the standard's.
				label.signed ? 0 : DIVIDER_HPA,
				// Over the wind they step back, so the wind stays what you see.
				overWind
			);
			untrack(() => isobarsDrawn++);
		};
		if (isobarCache.get(file)) draw(isobarCache.get(file));
		else void loadIsobars(file).then(draw);
		// The next few, so playing doesn't wait on them.
		for (const f of list.slice(at + 1, at + 3)) {
			const next = overWind ? pressureLines(f.t) : f.lines;
			if (next) void loadIsobars(next);
		}
	});
	// Between two frames, the other frame's isobars fade in over the nearer one's as it
	// fades out (mixIsobars), so the lines flow with the colours.
	let isobarMixOn = '';
	$effect(() => {
		void isobarsDrawn;
		const b = blendAt;
		const list = frames;
		const near = b ? (b.t < 0.5 ? b.a : b.b) : -1;
		const far = b ? (b.t < 0.5 ? b.b : b.a) : -1;
		const w = b && b.a !== b.b ? Math.min(b.t, 1 - b.t) : 0;
		const nearFile = linesFor(list[near]);
		const file = w > 0 ? linesFor(list[far]) : undefined;
		if (!ready || !map) return;
		const m = map;
		if (!file || file === nearFile) {
			isobarMixOn = '';
			mixIsobars(m, null, 0);
			return;
		}
		isobarMixOn = file;
		const apply = (fc: GeoJSON.FeatureCollection | null | undefined) => {
			if (fc && isobarMixOn === file && map === m) mixIsobars(m, fc, w);
		};
		const have = isobarCache.get(file);
		if (have) apply(have);
		else void loadIsobars(file).then(apply);
	});
	/** Where the picture stops being drawn: where it has faded out, or where the snow
	 *  total's terrain-adjusted tiles take over. */
	function pictureMaxZoom(): number {
		return snowTiles ? SNOWTILES_ZOOM : goneAt(weatherOpacity(weather));
	}
	$effect(() => {
		const o = weatherOpacity(weather);
		const max = pictureMaxZoom();
		if (!ready || !map) return;
		overlay?.setOpacity(o);
		overlay?.setMaxZoom(max);
		fineOverlay?.setOpacity(o);
		fineOverlay?.setMaxZoom(max);
	});
	$effect(() => {
		const use = glRadar;
		const tl = timeline;
		const list = frames;
		if (!ready || !map || !tl) return;
		if (!use) {
			radarLayer?.remove();
			radarLayer = null;
			return;
		}
		const o = weatherOpacity('radar');
		radarLayer ??= new RadarLayer(map, {
			bounds: tl.bounds,
			width: tl.width,
			height: tl.height,
			beforeId: PRECIP_BEFORE,
			opacity: (z) => opacityAt(o, z),
			maxzoom: goneAt(o),
			lean: phone,
			gaps: untrack(() => prefs.mapRadarGaps) === 'on',
			onChange: radarChanged
		});
		radarLayer.setFrames(
			list.map((f) => ({ file: f.data!, url: dataUrl(f), full: (f.ds ?? 1) === 1 })),
			untrack(() => reach)
		);
		radarLayer.setPosition(untrack(() => pos));
	});
	$effect(() => {
		const r = reach;
		if (glRadar) radarLayer?.setReach(r);
	});
	$effect(() => {
		const p = pos;
		if (glRadar) radarLayer?.setPosition(p);
	});
	$effect(() => {
		const use = glTotals;
		const tl = timeline;
		if (!ready || !map || !tl) return;
		if (!use || !tl.steps) {
			totalLayer?.remove();
			totalLayer = null;
			return;
		}
		const o = weatherOpacity('totals');
		totalLayer ??= new TotalLayer(map, {
			bounds: tl.bounds,
			width: tl.width,
			height: tl.height,
			beforeId: PRECIP_BEFORE,
			opacity: (z) => opacityAt(o, z),
			maxzoom: goneAt(o),
			// Zoomed in, the snow at each pixel's elevation, from the terrain worker's tiles.
			elevation: analysis ? elevationTile : undefined,
			onChange: totalChanged
		});
		totalLayer.setSteps(
			tl.steps.steps.map((x) => ({ file: x.data, url: dataUrl(x), hours: x.hours }))
		);
		totalLayer.setPosition(untrack(() => totalHours));
	});
	$effect(() => {
		const use = glField;
		const tl = timeline;
		const sc = fieldScale;
		const list = frames;
		const kind = weather;
		if (!ready || !map || !tl) return;
		if (!use || !sc || (fieldLayer && fieldLayerFor !== kind)) {
			fieldLayer?.remove();
			fieldLayer = null;
			fieldLayerFor = null;
			if (!use || !sc) return;
		}
		const o = weatherOpacity(kind);
		fieldLayerFor = kind;
		fieldLayer ??= new TotalLayer(map, {
			id: kind === 'temp' ? 'temperature' : 'snowlevel-numbers',
			scale: kind === 'temp' ? TEMP_SCALE : LEVEL_SCALE,
			fromNothing: false,
			bounds: tl.bounds,
			width: tl.width,
			height: tl.height,
			beforeId: PRECIP_BEFORE,
			opacity: (z) => opacityAt(o, z),
			maxzoom: goneAt(o),
			// Zoomed in, the temperature (or rain, mix or snow) at each pixel's elevation,
			// from the terrain worker's tiles.
			elevation: analysis ? elevationTile : undefined,
			onChange: fieldChanged
		});
		if (kind === 'temp') {
			fieldLayer.setSea(coastRef(tl));
			fieldLayer.setWide(wideAir(tl, sc.t0));
		}
		fieldLayer.setSteps(
			list.map((f, i) => ({ file: f.data!, url: dataUrl(f), hours: sc.hours[i] }))
		);
		fieldLayer.setPosition(untrack(() => fieldHours));
	});
	$effect(() => {
		const use = glOcean;
		const tl = timeline;
		const kind = prefs.mapOcean;
		if (!ready || !map || !tl) return;
		if (!use || (oceanLayer && oceanLayerFor !== kind)) {
			oceanLayer?.remove();
			oceanLayer = null;
			oceanLayerFor = null;
			if (!use) return;
		}
		const o = weatherOpacity('ocean');
		oceanLayerFor = kind;
		oceanLayer ??= new TotalLayer(map, {
			id: 'ocean-temperature',
			scale: OCEAN_SCALES[kind],
			bounds: tl.bounds,
			width: tl.width,
			height: tl.height,
			beforeId: PRECIP_BEFORE,
			opacity: (z) => opacityAt(o, z),
			maxzoom: goneAt(o),
			// Zoomed in, the shore is where the ground stands at sea level.
			elevation: analysis ? elevationTile : undefined,
			onChange: oceanChanged
		});
		oceanLayer.setSea(seaRef(tl, kind));
	});
	$effect(() => {
		const h = fieldHours;
		const sc = fieldScale;
		if (!glField || !sc) return;
		fieldLayer?.setPosition(h);
		// The nearest frame stands for the slider elsewhere (its sources, tap-for-numbers).
		let near = 0;
		sc.hours.forEach((x, i) => {
			if (Math.abs(x - h) < Math.abs(sc.hours[near] - h)) near = i;
		});
		if (untrack(() => frame) !== near) frame = near;
	});
	// The temperature's slider runs to 16 days, the snow level's to 3½: keep within it.
	$effect(() => {
		const sc = fieldScale;
		if (!sc?.hours.length) return;
		const end = sc.hours[sc.hours.length - 1];
		if (untrack(() => fieldHours) > end) fieldHours = end;
	});
	/** Playing, each stretch of the temperature slider between two marks takes this long. */
	const FIELD_MARK_MS = 1800;
	// Play the temperature as one movement along its slider: as long for each stretch
	// between marks, so the first days pass slowly and the far days quickly.
	$effect(() => {
		const sc = fieldScale;
		if (!ready || !playing || !glField || !sc) return;
		const last = sc.marks.length - 1;
		let p = markPosAt(
			untrack(() => fieldHours),
			sc.marks
		);
		// It plays to the 10-day mark ("Less certain"), unless already at or past it.
		const stop = sc.stop > 0 ? sc.stop : -1;
		let end = stop > 0 && p < stop - 1e-3 ? stop : last;
		if (p >= end - 1e-3) {
			p = 0;
			end = stop > 0 ? stop : last;
		}
		let before = performance.now();
		let hold = 300;
		let loops = 0;
		let stalled = 0;
		let raf = requestAnimationFrame(function tick(t: number) {
			raf = requestAnimationFrame(tick);
			const dt = Math.min(100, t - before);
			before = t;
			if (hold > 0) return void (hold -= dt);
			if (p >= end) {
				// A few loops, then rest at the start.
				if (++loops >= 3) {
					playing = false;
					fieldHours = 0;
					return;
				}
				p = 0;
				end = stop > 0 ? stop : last;
				fieldHours = 0;
				hold = 500;
				return;
			}
			if (fieldLayer?.waiting && stalled < 3000) return void (stalled += dt);
			stalled = 0;
			p = Math.min(end, p + dt / FIELD_MARK_MS);
			fieldHours = hoursAt(p, sc.marks);
			if (p >= end) hold = 1200;
		});
		return () => cancelAnimationFrame(raf);
	});
	$effect(() => {
		const h = totalHours;
		if (!glTotals) return;
		totalLayer?.setPosition(h);
		// The window nearest the slider stands for it elsewhere (its sources, the key).
		const near = untrack(() => view.picks).reduce<number | null>(
			(best, p) => (best == null || Math.abs(p.id - h) < Math.abs(best - h) ? p.id : best),
			null
		);
		if (near != null && untrack(() => picked.totals) !== near)
			picked = { ...untrack(() => picked), totals: near };
	});
	// ---- Forecast clouds, drawn from numbers on the graphics chip (../map/precip/cloudlayer.ts)
	/** The clouds' forecast frames are drawn that way: the server lists them as numbers. */
	const glClouds = $derived(
		glOk && weather === 'clouds' && looping && frames.some((f) => !f.past && !!f.data)
	);
	/** The frame on the slider is one of them (a satellite picture is drawn as a picture). */
	const glCloud = $derived(glClouds && !!current && !current.past && !!current.data);
	let cloudLayer: CloudLayer | null = null;
	let cloudTick = $state(0);
	let cloudNoted = false;
	function cloudChanged() {
		if (cloudNoted) return;
		cloudNoted = true;
		queueMicrotask(() => {
			cloudNoted = false;
			cloudTick++;
			if (glClouds) ready_ = untrack(framesReady);
		});
	}
	$effect(() => {
		const use = glClouds;
		const tl = timeline;
		const list = frames;
		if (!ready || !map || !tl) return;
		if (!use) {
			cloudLayer?.remove();
			cloudLayer = null;
			return;
		}
		const o = CLOUD_NUMBERS_OPACITY;
		cloudLayer ??= new CloudLayer(map, {
			bounds: tl.bounds,
			width: tl.width,
			height: tl.height,
			beforeId: PRECIP_BEFORE,
			opacity: (z) => opacityAt(o, z),
			maxzoom: goneAt(o),
			// Zoomed in, the cloud against each pixel's elevation, from the terrain worker's tiles.
			elevation: analysis ? elevationTile : undefined,
			onChange: cloudChanged
		});
		cloudLayer.setFrames(
			list.filter((f) => !f.past && f.data).map((f) => ({ file: f.data!, url: dataUrl(f) }))
		);
		cloudLayer.setFrame(untrack(() => (glCloud ? current!.data! : null)));
	});
	$effect(() => {
		const f = glCloud ? current!.data! : null;
		if (glClouds) cloudLayer?.setFrame(f);
	});
	// ---- 3D clouds (Show → 3D clouds): puffs at their heights around each location -------
	const clouds3dOn = $derived(radar && glOk && prefs.mapFeatures.has('clouds3d'));
	let cloudSites = $state.raw<CloudSite[]>([]);
	let clouds3d: Clouds3dLayer | null = null;
	// The locations' cloud layers: when switched on, and again with each new timeline (the
	// forecast runs every 3 hours).
	$effect(() => {
		void timeline;
		if (!clouds3dOn) return;
		let gone = false;
		getMapClouds()
			.then((r) => {
				if (!gone) cloudSites = r.locations.map((l) => ({ ...l, clouds: l.clouds }));
			})
			.catch((e) => console.error('3D clouds', e));
		return () => (gone = true);
	});
	/** The time they show: the weather slider's when it plays through time, else now. */
	const cloudTime = $derived(looping && current ? current.valid : now / 1000);
	$effect(() => {
		const on = clouds3dOn;
		if (!ready || !map) return;
		if (!on) {
			clouds3d?.remove();
			clouds3d = null;
			return;
		}
		clouds3d ??= new Clouds3dLayer(map);
		clouds3d.setSites(cloudSites);
		clouds3d.setTime(untrack(() => cloudTime));
	});
	$effect(() => {
		const t = cloudTime;
		if (clouds3dOn) clouds3d?.setTime(t);
	});

	/** Zoomed in past where the layer has faded out. Smooth fields (totals, snow level, wind,
	 *  snow on the ground) and the clouds drawn from numbers stay on further in. */
	const shownOpacity = $derived(glCloud ? CLOUD_NUMBERS_OPACITY : weatherOpacity(weather));
	const tooClose = $derived(zoom >= goneAt(shownOpacity));
	/** Out to where the layer reads, from where it has faded away. */
	function zoomOut() {
		map?.easeTo({ zoom: readsAt(weather, shownOpacity), duration: 800 });
	}

	// The frame index follows the slider, and the slider follows a jump to a frame (a new
	// timeline, another layer, "now").
	$effect(() => {
		const f = frame;
		if (Math.round(untrack(() => pos)) !== f) pos = f;
	});
	/** The radar layer's frames arrived or what it shows changed (it may say so many times
	 *  in one go, and from inside an effect): note it once, afterwards. */
	let radarNoted = false;
	function radarChanged() {
		if (radarNoted) return;
		radarNoted = true;
		queueMicrotask(() => {
			radarNoted = false;
			radarTick++;
			ready_ = dataReady();
		});
	}
	// ---- The radar beyond the box (docs/RADAR-PLAN.md M6, M8; ../map/precip/far.ts) -----
	// Coarser loops beneath the box's own, fetched once the view reaches beyond the box:
	// radar and nowcast over most of North America, and radar then GFS round the world.
	let wide = $state.raw<Timeline | null>(null);
	let world = $state.raw<Timeline | null>(null);
	let far: FarRadar | null = null;
	let farAsked = false;
	/** The box's frames fade at their edges once there is something beneath to fade into. */
	const blendEdge = () => radarLayer?.setEdge(!!far?.beneath);
	/** The view reaches beyond the box the frames cover. */
	const beyondBox = $derived.by(() => {
		void viewTick;
		const tl = timeline;
		if (!map || !tl || !ready) return false;
		const b = map.getBounds();
		const [[s_, w], [n, e]] = tl.bounds;
		return b.getWest() < w || b.getEast() > e || b.getSouth() < s_ || b.getNorth() > n;
	});
	$effect(() => {
		if (!glRadar || !beyondBox || farAsked) return;
		farAsked = true;
		void loadWide().then((w) => (wide = w));
		void loadWorld().then((w) => (world = w));
	});
	$effect(() => {
		const [near, round] = [wide, world];
		const tl = timeline;
		if (!ready || !map || !tl) return;
		if (!glRadar || !(near || round)) {
			far?.remove();
			far = null;
			blendEdge();
			return;
		}
		const o = weatherOpacity('radar');
		far ??= new FarRadar(map, {
			home: tl.bounds,
			opacity: (z) => opacityAt(o, z),
			maxzoom: goneAt(o),
			lean: phone,
			gaps: untrack(() => prefs.mapRadarGaps) === 'on',
			onChange: blendEdge
		});
		far.setTime(untrack(() => timeAt(frames, pos)));
		far.setWide(near);
		far.setWorld(round);
	});
	// Radar's blind spots: filled from the forecast (hatched), or left out.
	$effect(() => {
		const on = prefs.mapRadarGaps === 'on';
		void radarTick;
		radarLayer?.setGaps(on);
		far?.setGaps(on);
	});
	// They follow the slider by time.
	$effect(() => {
		const t = timeAt(frames, pos);
		far?.setTime(t);
		blendEdge();
	});

	/** The frames whose numbers are on hand, by picture name (as the slider's track wants). */
	function dataReady(): Set<string> {
		const have = radarLayer?.ready() ?? new Set<string>();
		return new Set(frames.filter((f) => f.data && have.has(f.data)).map((f) => f.file));
	}
	/** A frame is on hand: its numbers in the cloud layer, or its picture downloaded. */
	function hasFrame(f: Frame | undefined): boolean {
		if (!f) return false;
		if (glClouds && !f.past && f.data) return !!cloudLayer?.has(f.data);
		return store.has(f);
	}
	/** The clouds' frames on hand: pictures for the satellite, numbers for the forecast. */
	function framesReady(): Set<string> {
		return new Set(frames.filter(hasFrame).map((f) => f.file));
	}
	const stillMotion =
		typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches;
	/** How long the picture on screen fades into the next: within a playing frame's time;
	 *  none for the slider (it follows the finger) or when asked for less motion. */
	function fadeMs(): number {
		if (stillMotion || !playing || !looping) return 0;
		const a = frames[frame];
		const b = frames[(frame + 1) % count];
		return Math.min(260, 0.6 * frameMs(a && b && b.t > a.t ? b.t - a.t : 3600));
	}

	// ---- The wind, blended from frame to frame -----------------------------------------
	/**
	 * Its pictures blend from one frame into the next as the slider moves or plays, as the
	 * radar's do, so the wind flows rather than stepping (PrecipLayer.blend): the slider
	 * moves freely, and the moving lines and the isobars over it follow. Not Pressure or
	 * the long range: their broad colours and bold lines move too far between frames, and
	 * blended they only smear; they step a whole frame at a time. Whole frames too when
	 * asked for less motion.
	 */
	const blendPics = $derived(looping && on && !stillMotion && weather === 'wind');
	/** The blend on screen: the frames either side of the slider and how far on to the later
	 *  (0: the earlier alone). */
	let blendAt = $state.raw<{ a: number; b: number; t: number } | null>(null);
	/** The frames the slider is between aren't decoded yet (playing waits a little). */
	let blendBehind = false;
	let blendToken = 0;
	/** Show the pictures blended at the slider's place, from the decoded frames on hand;
	 *  frames still to decode are asked for, and drawn when they come. */
	function showBlend() {
		if (!overlay || !count) return;
		const last = count - 1;
		const p = Math.min(Math.max(pos, 0), last);
		const i = Math.min(Math.floor(p), Math.max(0, last - 1));
		const j = Math.min(i + 1, last);
		const t = j === i ? 0 : Math.min(1, p - i);
		const fa = frames[i];
		const fb = t > 0 ? frames[j] : undefined;
		// The region's fine pictures over the world's, while both frames have one.
		const fine = !!fineOverlay && !!fa.fine && (!fb || !!fb.fine);
		const want = [
			fa,
			fb,
			fine ? { file: fa.fine! } : undefined,
			fine && fb ? { file: fb.fine! } : undefined
		];
		const bmps = want.map((f) => (f ? store.peek(f) : undefined));
		const token = ++blendToken;
		const missing = want.filter((f, k): f is { file: string } => !!f && !bmps[k]);
		blendBehind = missing.length > 0;
		if (missing.length)
			void Promise.all(missing.map((f) => store.bitmap(f))).then((got) => {
				if (token === blendToken && blendPics && got.every(Boolean)) showBlend();
			});
		// Nothing new to draw without the nearer frame: the pictures on screen stay.
		const [bA, bB, bFA, bFB] = bmps;
		const near = t < 0.5 || !fb ? 0 : 1;
		if (!(near === 0 ? bA && (!fine || bFA) : bB && (!fine || bFB))) return;
		const both = !!fb && !!bA && !!bB && (!fine || (!!bFA && !!bFB));
		// The coarse picture gives way under the fine one, so the two don't stack up.
		overlay.setHole(
			fine && timeline ? timeline.bounds : null,
			FINE_FEATHER,
			opacityAt(weatherOpacity(weather), 0)
		);
		const nearF = near === 0 ? fa : fb!;
		const nearB = (near === 0 ? bA : bB)!;
		if (both) overlay.blend({ file: fa.file, bmp: bA! }, { file: fb!.file, bmp: bB! }, t);
		else overlay.blend({ file: nearF.file, bmp: nearB }, null, 0);
		if (fine && fineOverlay) {
			if (both) fineOverlay.blend({ file: fa.fine!, bmp: bFA! }, { file: fb!.fine!, bmp: bFB! }, t);
			else fineOverlay.blend({ file: nearF.fine!, bmp: (near === 0 ? bFA : bFB)! }, null, 0);
		} else if (fineOverlay?.showing) fineOverlay.draw(null, null, 0);
		shown = nearF.file;
		blendAt = both ? { a: i, b: j, t } : { a: near === 0 ? i : j, b: near === 0 ? i : j, t: 0 };
		if (!firstFrame) {
			firstFrame = true;
			performance.mark('map:frame');
		}
		// The next ones decoded before the slider gets there.
		for (const f of frames.slice(j + 1, j + 2)) {
			void store.bitmap(f);
			if (f.fine && fineOverlay) void store.bitmap({ file: f.fine });
		}
	}
	$effect(() => {
		void pos;
		if (blendPics && ready) untrack(showBlend);
	});
	$effect(() => {
		if (!blendPics) blendAt = null;
	});

	/** Put the wanted picture on screen; the old one stays until the new one is decoded. */
	let showToken = 0;
	let firstFrame = false;
	async function show() {
		if (!map || !timeline) return;
		const want = pick ?? current;
		if (!on || !want) {
			++showToken;
			overlay?.draw(null, null, stillMotion ? 0 : 150);
			fineOverlay?.draw(null, null, stillMotion ? 0 : 150);
			shown = null;
			return;
		}
		if (glRadar || glTotals || glField || glCloud || weather === 'ocean') {
			// The radar, snow total, temperature, ocean or cloud layer draws it; the pictures stand
			// empty.
			++showToken;
			if (overlay?.showing) overlay.draw(null, null, 0);
			shown = want.file;
			return;
		}
		if (blendPics && !pick) {
			++showToken;
			showBlend();
			return;
		}
		const token = ++showToken;
		// The wind aloft: the region's fine picture at the same time, over the world's.
		const fine = fineOverlay && !pick ? (current?.fine ?? null) : null;
		let bmp: ImageBitmap | null;
		let fineBmp: ImageBitmap | null;
		try {
			[bmp, fineBmp] = await Promise.all([
				store.bitmap(want),
				fine ? store.bitmap({ file: fine }) : Promise.resolve(null)
			]);
		} catch (e) {
			console.error('weather picture', e);
			return;
		}
		if (token !== showToken || !overlay) return;
		if (!bmp) return; // not downloaded: the picture on screen stays, and it's tried again
		const fade = fadeMs();
		// Under the fine picture the coarse one gives way, so the two don't stack up.
		overlay.setHole(
			fineBmp && timeline ? timeline.bounds : null,
			FINE_FEATHER,
			// As strong as it is where the seam shows (zoomed out).
			opacityAt(weatherOpacity(weather), 0)
		);
		overlay.draw(want.file, bmp, fade);
		fineOverlay?.draw(fineBmp ? fine : null, fineBmp, fade);
		shown = want.file;
		if (bmp && !firstFrame) {
			firstFrame = true;
			performance.mark('map:frame');
		}
		// The layer's other windows, so choosing one shows it at once.
		if (pick) for (const p of view.picks) if (p.file !== want.file) void store.blob(p);
		// Have the next one decoded before it's asked for.
		const next = looping ? frames[(frame + 1) % count] : undefined;
		if (next) void store.bitmap(next);
		if (next?.fine && fineOverlay) void store.bitmap({ file: next.fine });
	}

	/**
	 * Download the loop's frames, nearest to the one on screen first. Radar frames beyond
	 * ~48 h wait until the slider reaches them or the page has sat idle 5 seconds, so the
	 * first paint stays a couple of MB.
	 */
	let fetchRun = 0;
	let extendedWanted = $state(false);
	/**
	 * Days 11–16, past the "Less certain" mark (milestone 4B), are fetched only once the
	 * slider goes past it (playing stops there): until then the loop's frames reach the one
	 * just after the mark, so the slider still blends across it.
	 */
	let farWanted = $state(false);
	const reach = $derived(
		farWanted || view.lessCertain <= 0 ? count - 1 : Math.ceil(view.lessCertain)
	);
	$effect(() => {
		const lc = view.lessCertain;
		if (looping && lc > 0 && Math.max(frame, pos) > lc) farWanted = true;
	});
	let idleTimer: ReturnType<typeof setTimeout> | undefined;
	/** Frames downloaded since the last animation frame: noted in `ready_` together, so the
	 *  timeline's buffer and what reads it update once a frame, not once per download. */
	let arrived: string[] = [];
	let arrivedRun = 0;
	function noteReady(file: string) {
		if (arrivedRun !== fetchRun) arrived = [];
		arrivedRun = fetchRun;
		if (arrived.push(file) > 1) return;
		requestAnimationFrame(() => {
			const files = arrived;
			arrived = [];
			if (arrivedRun !== fetchRun || !files.length) return;
			// eslint-disable-next-line svelte/prefer-svelte-reactivity -- replaced wholesale
			const next = new Set(ready_);
			for (const f of files) next.add(f);
			ready_ = next;
		});
	}
	async function fetchAll() {
		const run = ++fetchRun;
		if (!timeline || !looping || glRadar) return;
		const from = view.extendedFrom;
		const list = frames;
		const order = list
			.map((f, i) => ({ f, i, d: Math.abs(i - frame) + (i < frame ? 0.5 : 0) }))
			.filter((x) => extendedWanted || from < 0 || x.i < from)
			.filter((x) => x.i <= reach)
			// The cloud layer fetches its own (as numbers).
			.filter((x) => !(glClouds && !x.f.past && x.f.data))
			.sort((a, b) => a.d - b.d)
			.map((x) => x.f);
		await Promise.all(
			order.map((f) =>
				Promise.all([store.blob(f), f.fine ? store.blob({ file: f.fine }) : null]).then(() => {
					if (run === fetchRun) noteReady(f.file);
				})
			)
		);
		if (run === fetchRun && !extendedWanted && from >= 0) {
			clearTimeout(idleTimer);
			idleTimer = setTimeout(() => (extendedWanted = true), 5000);
		}
	}
	// The slider entered the extended stretch: fetch it now.
	$effect(() => {
		const from = view.extendedFrom;
		if (from >= 0 && frame >= from && looping) extendedWanted = true;
	});
	$effect(() => {
		if (extendedWanted && ready) void untrack(fetchAll);
	});
	$effect(() => {
		if (farWanted && ready) void untrack(fetchAll);
	});
	$effect(() => () => clearTimeout(idleTimer));
	// Another loop (or a new index): note what's already downloaded, fetch the rest. Only
	// this layer's pictures stay downloaded: flipping through the layers kept every one's
	// (another's come back from the browser's cache when it's picked again).
	$effect(() => {
		const list = frames;
		if (!ready) return;
		untrack(() =>
			store.keepOnly([
				...list,
				...list.flatMap((f) => (f.fine ? [{ file: f.fine }] : [])),
				...view.picks
			])
		);
		if (glRadar) {
			ready_ = untrack(dataReady);
			return;
		}
		ready_ = untrack(() =>
			glClouds ? framesReady() : new Set(list.filter((f) => store.has(f)).map((f) => f.file))
		);
		void untrack(fetchAll);
	});
	// Another layer: start it at "now" (or its first frame).
	let lastLayer = '';
	$effect(() => {
		const key = `${weather}|${prefs.mapWind}`;
		if (key === lastLayer) return;
		lastLayer = key;
		frame = Math.max(
			0,
			untrack(() => view.start)
		);
	});

	async function refresh() {
		try {
			const before = current?.t;
			const atNow = !timeline || frame === Math.max(0, view.start);
			const tl = await loadTimeline();
			loadError = null;
			if (farAsked) {
				void loadWide().then((w) => (wide = w ?? wide));
				void loadWorld().then((w) => (world = w ?? world));
			}
			const next = weatherView(tl, weather, prefs.mapWind, prefs.mapLongRange, prefs.mapOcean);
			timeline = tl;
			store.keepOnly([...tl.frames, ...tl.totals, ...Object.values(tl.layers).flat()]);
			// Keep the viewer's place if that time still exists; otherwise go to "now".
			const same = next.frames.findIndex((f) => f.t === before);
			frame = atNow || same < 0 ? Math.max(0, next.start) : same;
			placeOverlay(tl);
			placeFine(tl);
			void show();
		} catch (e) {
			loadError =
				e instanceof PrecipError
					? e.message
					: `The weather couldn't be shown (${e instanceof Error ? e.message : e}).`;
			console.error('precipitation', e);
		}
	}

	// While it isn't showing, try again every 30 seconds (the server may be mid-build).
	$effect(() => {
		if (!loadError || !ready) return;
		const id = setTimeout(refresh, 30 * 1000);
		return () => clearTimeout(id);
	});

	$effect(() => {
		void frame;
		void on;
		void current;
		void pick;
		if (ready) void show();
	});

	// Play: step when the next frame is on hand (or after a short wait), quicker through
	// observations, and hold a moment on "now" and on the last frame.
	$effect(() => {
		if (!ready || !playing || !looping || count < 2 || glRadar || glField || blendPics) return;
		let hold = 0;
		let waits = 0;
		let loops = 0;
		let id: ReturnType<typeof setTimeout>;
		// It plays to the "Less certain" mark (10 days out), unless already past it.
		const stop = view.lessCertain > 0 ? Math.floor(view.lessCertain) : -1;
		let end = stop >= 0 && untrack(() => frame) < stop ? stop : count - 1;
		const tick = () => {
			const a = frames[frame];
			const b = frames[(frame + 1) % count];
			id = setTimeout(tick, frameMs(a && b && b.t > a.t ? b.t - a.t : 3600));
			if (hold > 0) return void hold--;
			const next = frame >= end ? 0 : frame + 1;
			if ((waiting || !hasFrame(frames[next])) && waits++ < 10) return;
			waits = 0;
			if (next === 0) {
				// A few loops, then rest on "now": endless playback keeps the phone busy.
				if (++loops >= 3) {
					playing = false;
					frame = Math.max(0, view.start);
					return;
				}
				end = stop >= 0 ? stop : count - 1;
			}
			frame = next;
			if (next === end) hold = 4;
			else if (next === view.now) hold = 3;
		};
		id = setTimeout(tick, 600);
		return () => clearTimeout(id);
	});

	// The radar plays as one movement, not a frame at a time: the slider's position runs on
	// with the clock (quicker through 6- and 12-minute radar than hourly forecast), and the
	// layer blends the frames either side of it. It waits a little for frames still on
	// their way, rests on "now" and at the end, and stops after a few loops.
	// The wind plays the same way, its pictures blended.
	$effect(() => {
		const radar = glRadar;
		if (!ready || !playing || !(radar || blendPics) || count < 2) return;
		const last = count - 1;
		const nowAt = view.now;
		const rest = Math.max(0, view.start);
		let p = untrack(() => pos);
		// It plays to the "Less certain" mark (10 days out), unless already at or past it.
		const stop = view.lessCertain > 0 ? Math.floor(view.lessCertain) : -1;
		let end = stop >= 0 && p < stop ? stop : last;
		let before = performance.now();
		let hold = 400;
		let stalled = 0;
		let loops = 0;
		let wrap = false;
		let raf = requestAnimationFrame(function tick(t: number) {
			raf = requestAnimationFrame(tick);
			const dt = Math.min(100, t - before);
			before = t;
			if (hold > 0) {
				hold -= dt;
				return;
			}
			if (wrap) {
				wrap = false;
				// A few loops, then rest on "now": endless playback keeps the phone busy.
				if (++loops >= 3) {
					playing = false;
					frame = radar ? Math.max(0, nowAt) : rest;
					return;
				}
				p = 0;
				end = stop >= 0 ? stop : last;
			} else {
				if ((radar ? radarLayer?.waiting : blendBehind) && stalled < 3000) {
					stalled += dt;
					return;
				}
				stalled = 0;
				const i = Math.min(last - 1, Math.floor(p));
				const step = frames[i + 1].valid - frames[i].valid;
				const next = p + dt / frameMs(step > 0 ? step : 3600);
				if (nowAt > 0 && p < nowAt && next >= nowAt) {
					p = nowAt;
					hold = 900;
				} else if (next >= end) {
					p = end;
					hold = 1800;
					wrap = true;
				} else p = next;
			}
			// Asked for less motion: whole frames, no blending between them.
			pos = stillMotion ? Math.floor(p) : p;
			frame = Math.round(p);
		});
		return () => cancelAnimationFrame(raf);
	});

	// ---- Terrain-adjusted snow totals (Snow total, zoomed in) ----------------------------
	/** The picked total's terrain-adjusted tiles, when the server has drawn them. */
	const snowTiles = $derived(
		weather === 'totals' && on && !offline && !glTotals && pick?.tiles ? pick.tiles : null
	);
	/** They're what's on screen (zoomed in far enough), or the snow total layer's own
	 *  terrain adjustment is. */
	const adjusted = $derived.by(() => {
		if (glCloud) {
			void cloudTick;
			return !!cloudLayer?.adjusted(zoom);
		}
		if (glTotals) {
			void totalTick;
			void totalHours;
			return !!totalLayer?.adjusted(zoom);
		}
		if (glField) {
			void fieldTick;
			return !!fieldLayer?.adjusted(zoom);
		}
		return !!snowTilesUrl(snowTiles ? pick : undefined, zoom);
	});
	$effect(() => {
		const tiles = snowTiles;
		const tl = timeline;
		if (!ready || !map || !tl) return;
		setSnowTiles(map, tiles, {
			bounds: tl.bounds,
			opacity: weatherOpacity('totals'),
			beforeId: PRECIP_BEFORE
		});
	});

	// ---- The rain/snow line draped on the terrain (Snow level, zoomed in) --------------
	/** The map's forecast at the centre, for the snow level the drape uses (and the
	 *  temperature's 32 °F height, so the two can be read side by side). */
	let levelPoint = $state.raw<PointOut | null>(null);
	const lineOn = $derived(weather === 'snowlevel' && zoom >= SNOWLINE_ZOOM - 0.5 && !offline);
	const freezeOn = $derived(
		weather === 'temp' && !!fieldScale && zoom >= SNOWLINE_ZOOM - 0.5 && !offline
	);
	$effect(() => {
		const c = centre;
		if (!lineOn && !freezeOn) return;
		const have = untrack(() => levelPoint);
		if (have && distanceKm(have.lat, have.lon, c.lat, c.lon) < 3) return;
		let gone = false;
		getMapPoint(c.lat, c.lon)
			.then((p) => !gone && (levelPoint = p))
			.catch((e) => console.error('point', e));
		return () => (gone = true);
	});
	/** The snow level at the map's centre for the time on the slider. */
	const centreLevel = $derived.by(() => {
		if (!lineOn || !levelPoint) return null;
		const sc = fieldScale;
		if (glField && sc) return valueAt(levelPoint.snow_level, sc.t0 + fieldHours * 3600);
		if (!current) return null;
		const t = current.t;
		return levelPoint.snow_level.find((x) => x.t === t)?.value ?? null;
	});
	/** Where the temperature layer reaches 32 °F at the map's centre, for the time on the
	 *  slider: the line the colours cross, as a height. */
	const centreFreeze = $derived.by(() => {
		const sc = fieldScale;
		if (!freezeOn || !levelPoint || !sc) return null;
		const t = sc.t0 + fieldHours * 3600;
		return freezingHeightAt(levelPoint.temp ?? [], t, levelPoint.temp_lapse_c_per_km ?? undefined);
	});
	// Drawn from numbers, the layer itself gives each pixel rain, mix or snow; the drape (one
	// level for the whole screen) stands in for it only where the numbers aren't there.
	$effect(() => {
		const level = glField ? null : centreLevel;
		if (ready && map && radar) setSnowLine(map, level, PrecipLayer.ID);
	});

	// Stop playing when the app goes to the background. Back in front, draw the frame on
	// screen again from its download: a phone may have dropped the map's graphics, or the
	// memory behind the decoded pictures, while the app was away (the radar would
	// otherwise stay blank until a reload).
	$effect(() => {
		const onChange = () => {
			if (document.hidden) {
				playing = false;
				return;
			}
			redrawWeather();
		};
		document.addEventListener('visibilitychange', onChange);
		return () => document.removeEventListener('visibilitychange', onChange);
	});
	$effect(() => {
		if (!ready || !map) return;
		const m = map;
		let wait: ReturnType<typeof setTimeout> | undefined;
		const lost = () => {
			clearTimeout(wait);
			wait = setTimeout(() => (glLost = true), GL_LOST_MS);
		};
		const restored = () => {
			clearTimeout(wait);
			glLost = false;
			reviveTerrain(m);
			redrawWeather();
		};
		m.on('webglcontextlost', lost);
		m.on('webglcontextrestored', restored);
		return () => {
			clearTimeout(wait);
			glLost = false;
			m.off('webglcontextlost', lost);
			m.off('webglcontextrestored', restored);
		};
	});
	/** The browser took the map's graphics away (the device ran short of memory, most
	 *  often in 3D) and hasn't given them back: the map is blank until the page reloads.
	 *  Phones often never give them back, and an app on the home screen has no reload
	 *  button, so the map offers one. */
	let glLost = $state(false);
	/** How long the graphics may be gone before the map says so (a restore is quick). */
	const GL_LOST_MS = 3000;

	/** MapLibre rebuilds the 3D terrain from its style before it has a new painter for the
	 *  restored context, so the terrain draws through the lost one: grey and red smears where
	 *  the map should be. Setting it again builds it on the new painter. */
	function reviveTerrain(m: MlMap) {
		const again = () => {
			const t = m.getTerrain();
			if (!t) return;
			m.setTerrain(null);
			m.setTerrain(t);
			if (phone) setDrapeQuality(m);
		};
		if (m.isStyleLoaded()) again();
		else m.once('style.load', again);
	}
	function redrawWeather() {
		radarLayer?.revive();
		if (!overlay) return;
		store.forgetDecoded();
		void show();
	}

	$effect(() => {
		if (!radar) return;
		// Not while the page is hidden; a missed one runs when it's seen again.
		const stops = [
			visibleInterval(refresh, 5 * 60 * 1000),
			visibleInterval(() => zonesState === 'ready' && void loadZones(), 5 * 60 * 1000),
			visibleInterval(() => (now = Date.now()), 60 * 1000)
		];
		return () => stops.forEach((stop) => stop());
	});

	const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

	/** The map's pixel ratio for its size now (../map/pixels.ts). */
	const mapRatio = () =>
		budgetRatio(el?.clientWidth ?? 0, el?.clientHeight ?? 0, devicePixelRatio, MAP_PIXELS);

	$effect(() => {
		if (!el) return;
		let cancelled = false;
		/** Lets go of the terrain worker (it stops once no map holds it). */
		let releaseTerrain: (() => void) | null = null;
		let offDem: (() => void) | null = null;
		let offGlobe: (() => void) | null = null;
		import('maplibre-gl').then(async (mod) => {
			if (cancelled || !el) return;
			ml = (mod as unknown as { default?: typeof mod }).default ?? mod;
			// MapLibre 6 looks for its worker next to its own file, which bundling moves;
			// point it at the copy Vite ships.
			ml.setWorkerUrl(maplibreWorker);
			// Town names over imagery, a zoom sooner than the tiles list them.
			ml.addProtocol('places', placesProtocol);
			// The terrain worker and contours only matter on the full map.
			if (radar) releaseTerrain = retainTerrain();
			const terrain = radar ? setupTerrain(ml) : { worker: false, contours: null };
			analysis = terrain.worker;
			const ctiles = radar ? contourTiles(units) : undefined;
			contoursReady = !!ctiles;
			map = new ml.Map({
				container: el,
				style: mapStyle({
					dark,
					full: radar,
					units,
					base: prefs.mapBase,
					runs: prefs.mapFeatures.has('runs'),
					unofficial: prefs.mapFeatures.has('unofficial'),
					peaks: prefs.mapFeatures.has('peaks'),
					places: prefs.mapFeatures.has('places'),
					glaciers: prefs.mapFeatures.has('glaciers'),
					names: prefs.mapFeatures.has('names'),
					contours: contoursOn,
					shade: prefs.mapShade,
					overlay: overlayMode,
					worker: terrain.worker,
					contourTiles: ctiles
				}),
				...startCamera(),
				maxZoom: 18,
				maxPitch: 80,
				// Phones draw at 2x, not 3x: less than half the pixels, and it still looks sharp.
				// A big high-density desktop window is held to a budget (../map/pixels.ts).
				pixelRatio: mapRatio(),
				// Fewer tiles kept in memory on phones.
				maxTileCacheSize: phone ? 60 : 160,
				attributionControl: false,
				scrollZoom: radar,
				// Round the world under the radar, the pressure layer, the temperatures and
				// the wind aloft (the effect below); from the start, so the view kept from
				// last time isn't held inside one world's edges.
				renderWorldCopies:
					weather === 'radar' ||
					weather === 'pressure' ||
					weather === 'temp' ||
					weather === 'ocean' ||
					(weather === 'wind' && !!windLevel(prefs.mapWind)),
				fadeDuration: 150
			});
			// Where it opens, before it has drawn: the avalanche zone, the sun and the wind are
			// looked up there.
			setCentre(map);
			// A round globe zoomed out and flat zoomed in, never stuck part way between
			// (../map/globezoom.ts).
			if (radar) {
				const sw = (globeSw = globeSwitch(map, { holdFlat: prefs.mapGlobe === 'off' }));
				offGlobe = () => {
					sw.remove();
					globeSw = null;
				};
			}
			// The window grew or moved to another screen: its pixel budget again.
			map.on('resize', () => {
				const r = mapRatio();
				if (map && Math.abs(map.getPixelRatio() - r) > 0.01) map.setPixelRatio(r);
			});
			// The elevation's source changed (terrain/dem.ts): every tile again, from it.
			offDem = onDemSourceChange(() => {
				for (const id of ['dem', 'demshade']) if (map?.getSource(id)) map.refreshTiles(id);
			});
			map.addControl(
				new ml.AttributionControl({
					compact: true,
					customAttribution:
						'Weather: <a href="https://open-meteo.com/">Open-Meteo</a> (CC BY 4.0), NWS, NRCS SNOTEL'
				}),
				'top-right'
			);
			// Kept to the quarter zoom below: everything that reads it compares it with a
			// threshold on a quarter, so it only needs to change a few times a pinch, not
			// on every frame.
			zoomEnds();
			map.on('zoom', () => {
				const z = Math.floor(map!.getZoom() * 4) / 4;
				if (z !== zoom) zoom = z;
				zoomEnds();
			});
			// The pins pile up and spread out as the globe zooms and turns.
			map.on('move', () => {
				if (pinsThinned || map!.getZoom() < FLAT_FROM) thinPins();
			});
			// The map came to rest: the view's sun or wind picture is redone a moment later.
			let rest: ReturnType<typeof setTimeout>;
			map.on('moveend', () => {
				clearTimeout(rest);
				rest = setTimeout(() => {
					if (!map) return;
					const c = map.getCenter();
					centre = { lat: c.lat, lon: c.lng };
					viewTick++;
					// Kept, so coming back from a spot's forecast finds the map as it was.
					if (radar && fitted)
						saveView({
							lng: c.lng,
							lat: c.lat,
							zoom: map.getZoom(),
							bearing: map.getBearing(),
							pitch: map.getPitch()
						});
				}, 250);
			});
			// The "3D view" buttons inside marker popups.
			el.addEventListener('click', (e) => {
				const id = (e.target as HTMLElement).closest<HTMLElement>('[data-fly]')?.dataset.fly;
				if (id) flyTo(id);
			});
			map.on('rotate', () => {
				const b = Math.round(map!.getBearing());
				if (b !== bearing) bearing = b;
			});
			// Tilting by hand switches 3D on: a tilted flat map is just a stretched map.
			map.on('pitchend', () => {
				if (radar && map!.getPitch() > 10 && prefs.mapTerrain !== 'on') prefs.setMapTerrain(true);
			});
			// A tap on the map itself (not a marker or a popup) opens the map panel on what's
			// there (what it shows first follows the zoom: ../map/here.ts), or, while the
			// panel is open, closes it.
			/** Acts on a tap. Returns how to take back what it opened or added, if anything. */
			const onTap = (e: MapMouseEvent): (() => void) | undefined => {
				if (!radar) return;
				if (moreOpen) {
					moreOpen = false;
					return;
				}
				// With the map panel open, a tap elsewhere on the map just puts it away.
				if (tapInput && !(measuring && measureEdit)) {
					closeTap();
					return;
				}
				if (popups.some((p) => p.isOpen())) {
					for (const p of popups) p.remove();
					return;
				}
				if (panel !== 'none') {
					panel = 'none';
					return;
				}
				if (measuring && measureEdit) {
					const before = measurePts;
					measurePts = [...before, [e.lngLat.lng, e.lngLat.lat]];
					const after = measurePts;
					return () => {
						if (measurePts === after) measurePts = before;
					};
				}
				tapMap(e.point, e.lngLat);
				const opened = tapInput;
				if (opened) return () => tapInput === opened && closeTap();
			};
			// Touch: a tap waits a moment first, and a second tap in that moment (a double
			// tap to zoom in, or a double tap held and dragged to zoom with one finger) means
			// it was never a tap. A slower second tap still zooms, so it takes back what the
			// first did. Pans and pinches never count as taps. A mouse click acts at once.
			const dropTap = () => {
				pendingTap?.();
				pendingTap = undefined;
			};
			const fingers = (e: MapTouchEvent) => e.originalEvent.touches.length;
			// Judged by when the touches happened, not when a busy page got to them.
			const when = (e: MapTouchEvent | MapMouseEvent) => e.originalEvent.timeStamp;
			map.on('touchstart', (e) => {
				const second = taps.start(e.point.x, e.point.y, fingers(e), when(e));
				dropTap();
				if (second) undoTap?.();
				undoTap = undefined;
			});
			map.on('touchmove', (e) => taps.move(e.point.x, e.point.y, fingers(e)));
			map.on('touchend', (e) => taps.end(fingers(e), when(e)));
			map.on('touchcancel', (e) => taps.end(fingers(e), when(e)));
			map.on('dblclick', dropTap);
			// Forecasts anywhere: a right-click, or a long press on a touch screen, opens the
			// full forecast for that point (when the server makes them).
			let pressTimer: (() => void) | null = null;
			let pressAt: { x: number; y: number } | null = null;
			let pressedAt = 0;
			/** A finger is on the map. */
			let touching = false;
			const cancelPress = () => {
				pressTimer?.();
				pressTimer = null;
				pressAt = null;
			};
			const pressed = (lat: number, lon: number) => {
				if (!anywhere || Date.now() - pressedAt < 1500) return;
				pressedAt = Date.now();
				cancelPress();
				openSpot(lat, lon);
			};
			if (radar) {
				map.on('contextmenu', (e) => {
					e.preventDefault();
					// Under a finger, this is MapLibre's own long press (a plain timer, which a
					// busy page lets fire before the first moves of a pan arrive): the long
					// press below stands in for it.
					if (touching) return;
					pressed(e.lngLat.lat, e.lngLat.lng);
				});
				map.on('touchstart', (e) => {
					touching = true;
					cancelPress();
					if (!anywhere || fingers(e) !== 1) return;
					pressAt = { x: e.point.x, y: e.point.y };
					const ll = e.lngLat;
					// Not before the page has caught up with the finger: a pan's first moves can
					// still be queued when a plain timer fires on a busy page.
					pressTimer = whenCaughtUp(() => pressed(ll.lat, ll.lng), LONG_PRESS_MS);
				});
				map.on('touchmove', (e) => {
					if (!pressAt) return;
					const moved = Math.hypot(e.point.x - pressAt.x, e.point.y - pressAt.y);
					if (moved > 10 || fingers(e) !== 1) cancelPress();
				});
				const lifted = (e: MapTouchEvent) => {
					touching = fingers(e) > 0;
					cancelPress();
				};
				map.on('touchend', lifted);
				map.on('touchcancel', lifted);
				map.on('movestart', cancelPress);
			}
			map.on('click', (e) => {
				const verdict = taps.click(when(e));
				if (verdict === 'now') return void onTap(e);
				dropTap();
				if (verdict === 'drop') return;
				pendingTap = whenOneTap(() => {
					pendingTap = undefined;
					undoTap = onTap(e);
					const left = DOUBLE_TAP_MS - (performance.now() - when(e));
					clearTimeout(throughTimer);
					tapThrough = left > 0;
					if (tapThrough) throughTimer = setTimeout(() => (tapThrough = false), left);
				});
			});
			// The peaks' dot, made here (the style has no sprite); asked for again if a
			// style change drops it.
			map.on('styleimagemissing', (e: { id: string }) => {
				if (e.id === PEAK_DOT && !map?.hasImage(PEAK_DOT))
					map?.addImage(PEAK_DOT, peakDot(), { sdf: true, pixelRatio: 2 });
				if (e.id === WIND_ARROW && !map?.hasImage(WIND_ARROW))
					map?.addImage(WIND_ARROW, windArrow(), { sdf: true, pixelRatio: 2 });
				if (e.id === EXTREME_STRIPES && !map?.hasImage(EXTREME_STRIPES))
					map?.addImage(EXTREME_STRIPES, extremeStripes(), { pixelRatio: 2 });
			});
			map.on('load', () => {
				if (cancelled) return;
				// Read by e2e/perf.spec.ts, and in DevTools on a phone.
				performance.mark('map:load');
				// Credits start folded to their (i) button, which opens them.
				el?.querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show');
				zoom = Math.floor(map!.getZoom() * 4) / 4;
				if (radar && canLocate) {
					loc = new UserLocation(map!, ml!);
					loc.onChange = (st) => (locState = st);
				}
				if (radar && analysis) {
					// Over the terrain overlays, under the precipitation (added later, above it).
					analysisLayer = new AnalysisLayer(map!, PRECIP_BEFORE);
					// The whole-view layers run in their own worker, made when first needed.
					runner = new AreaRunner(jobsClient, analysisLayer);
					runner.onstate = (st) => {
						areaState = st;
						// Not read here: this can run inside the effect that asks for the picture.
						if (st === 'idle') areaTick = untrack(() => areaTick) + 1;
					};
				}
				// The free space first, so framing the locations lands beside the rail.
				if (radar) applyPadding(false);
				ready = true;
				draw();
				setCentre(map!);
				if (radar) refresh();
				// Contours, if maplibre-contour arrived after the map was made.
				if (radar && !contoursReady)
					void terrain.contours?.then(() => {
						if (cancelled || !map) return;
						const d = dark;
						contoursReady = addContours(map, { units, dark: d, on: contoursOn });
					});
			});
		});
		return () => {
			cancelled = true;
			pendingTap?.();
			clearTimeout(throughTimer);
			loc?.stop();
			loc = null;
			ready = false;
			fetchRun++;
			runner?.stop();
			runner = null;
			analysisLayer = null;
			overlay = null;
			fineOverlay = null;
			overlayBox = '';
			store.clear();
			for (const m of markers) m.remove();
			markers = [];
			probeMarker?.remove();
			probeMarker = null;
			offDem?.();
			offDem = null;
			offGlobe?.();
			offGlobe = null;
			flow?.remove();
			flow = null;
			// The GL layers' own remove() ends their frame loaders' workers; map.remove()
			// alone only forgets the layers (onRemove), leaving a worker per visit.
			radarLayer?.remove();
			radarLayer = null;
			far?.remove();
			far = null;
			totalLayer?.remove();
			totalLayer = null;
			oceanLayer?.remove();
			oceanLayer = null;
			fieldLayer?.remove();
			fieldLayer = null;
			cloudLayer?.remove();
			cloudLayer = null;
			clouds3d?.remove();
			clouds3d = null;
			map?.remove();
			map = null;
			releaseTerrain?.();
			releaseTerrain = null;
		};
	});

	$effect(() => {
		void rows;
		void units;
		draw();
	});

	/** A location with a place on the map, by id. */
	/**
	 * Where the full map opens, given to MapLibre when it's made so the first frame is
	 * already there (moving it afterwards showed the default view for a moment): from a
	 * location's Map button, on that location, flat; else the view this tab last left the
	 * map at (Back from a spot, or a spot's Map button when the spot is in it); else a
	 * spot's point; else flat over Washington, home for this site.
	 */
	/** The map opened on the default view, fitted to Washington once its pins are drawn. */
	let home = false;
	function startCamera(): {
		center?: [number, number];
		zoom?: number;
		pitch?: number;
		bearing?: number;
	} {
		if (!radar) return { center: [-120.8, 47.3], zoom: 5, pitch: 0 };
		const f = focus ? placedRow(focus) : null;
		if (f) return { center: [f.lon, f.lat], zoom: 11.5, pitch: 0, bearing: 0 };
		const kept = lastView();
		if (kept && (!focusPoint || near(kept, focusPoint)))
			return {
				center: [kept.lng, kept.lat],
				zoom: kept.zoom,
				pitch: kept.pitch,
				bearing: kept.bearing
			};
		if (focusPoint)
			return { center: [focusPoint.lon, focusPoint.lat], zoom: 12, pitch: 0, bearing: 0 };
		// Fitted to Washington once laid out (draw), as before: nothing to flash from.
		home = true;
		return { center: [-120.8, 47.3], zoom: 6, pitch: 0 };
	}

	function placedRow(id: string) {
		const r = rows.find((x) => x.id === id);
		return r && r.lat != null && r.lon != null
			? (r as OverviewRow & { lat: number; lon: number })
			: null;
	}

	/** Each location's 3D view (../map/viewpoint.ts), worked out once a session, from when
	 *  its popup first opens, so it's usually ready by the time "3D view" is pressed. */
	// eslint-disable-next-line svelte/prefer-svelte-reactivity -- a cache, never drawn
	const viewpoints = new Map<string, Promise<Viewpoint | null>>();
	function viewOf(r: { id: string; lat: number; lon: number }): Promise<Viewpoint | null> {
		let v = viewpoints.get(r.id);
		if (!v) {
			const at: [number, number] = [r.lon, r.lat];
			const c = terrainClient();
			v = !c
				? Promise.resolve(null)
				: loadSki()
						.then((fc) =>
							viewpoint(at, nearbyRuns(fc, at), async (pts) =>
								pts.length ? (await c.profile(pts, ANALYSIS_ZOOM)).elev : []
							)
						)
						.catch((e) => {
							console.error('3D view', e);
							viewpoints.delete(r.id);
							return null;
						});
			viewpoints.set(r.id, v);
		}
		return v;
	}
	/** The latest "3D view" press, so a slow answer for an earlier one is dropped. */
	let flying = 0;
	/** Fly to a location, tilted, in 3D, facing its runs or its slopes (../map/viewpoint.ts):
	 *  the quickest way to look at its terrain. */
	async function flyTo(id: string) {
		const r = placedRow(id);
		if (!map || !r) return;
		prefs.setMapTerrain(true);
		for (const p of popups) p.remove();
		const mine = ++flying;
		// Waits a moment at most: a heading that comes late isn't worth a stalled button.
		let timer: ReturnType<typeof setTimeout> | undefined;
		const late = new Promise<null>((res) => (timer = setTimeout(() => res(null), 1500)));
		const v = await Promise.race([viewOf(r), late]).finally(() => clearTimeout(timer));
		if (!map || mine !== flying) return;
		map.flyTo({
			center: v?.center ?? [r.lon, r.lat],
			zoom: v?.zoom ?? VIEW_ZOOM,
			pitch: 65,
			bearing: v?.bearing ?? DEFAULT_BEARING,
			duration: 2600
			// Not "essential": MapLibre then jumps instead when the device asks for less motion.
		});
	}

	/** Pins closer than this (px) pile up: a little more than a pin's width. */
	const PIN_GAP = 36;
	let thinQueued = false;
	/** Some pins are hidden or counting others: they need spreading out again. */
	let pinsThinned = false;
	/** Zoomed out on the globe, only the snowiest pin of each pile shows, with how many it
	 *  covers (../map/declutter.ts); on the flat map every pin shows. Once a frame at most. */
	function thinPins() {
		if (thinQueued) return;
		thinQueued = true;
		requestAnimationFrame(() => {
			thinQueued = false;
			if (!map) return;
			const flat = map.getZoom() >= FLAT_FROM;
			const counts = flat
				? markers.map(() => 1)
				: declutter(
						markers.map((m, i) => {
							const p = map!.project(m.getLngLat());
							return { x: p.x, y: p.y, rank: pinRanks[i]?.rank ?? -1 };
						}),
						PIN_GAP
					);
			pinsThinned = counts.some((n) => n !== 1);
			counts.forEach((n, i) => {
				const el = pinRanks[i]?.el;
				if (!el) return;
				el.classList.toggle('hid', n === 0);
				el.tabIndex = n === 0 ? -1 : 0;
				if (n === 0) el.setAttribute('aria-hidden', 'true');
				else el.removeAttribute('aria-hidden');
				if (n > 1) el.dataset.more = `+${n - 1}`;
				else delete el.dataset.more;
			});
		});
	}

	let fitted = false;
	/** Washington State ([west, south], [east, north]): where the full map opens. */
	const HOME_BOUNDS: [[number, number], [number, number]] = [
		[-124.8, 45.5],
		[-116.9, 49.05]
	];
	function draw() {
		if (!map || !ml || !ready) return;
		// An open popup stays open, with the new numbers (and the focus, if it was inside).
		const open = Object.keys(popupOf).find((id) => popupOf[id].isOpen());
		const focused = !!open && popupOf[open].getElement().contains(document.activeElement);
		for (const m of markers) m.remove();
		for (const p of popups) p.remove();
		markers = [];
		pinRanks = [];
		popups = [];
		popupOf = {};
		const placed = rows.filter((r) => r.lat !== null && r.lat !== undefined && r.lon != null);
		const elev = BAND_WORD[prefs.band];
		for (const r of placed) {
			const b = bucket(r.next5_cm);
			const danger = r.danger?.status === 'current' && r.danger.level ? r.danger.level : 0;
			const label = snowNum(r.next5_cm, units);
			// The pin opens its own popup (click, Enter or Space): MapLibre's built-in
			// toggle listens for map clicks, which don't arrive reliably over markers.
			const pin = document.createElement('div');
			pin.className = 'snowpin';
			pin.tabIndex = 0;
			pin.setAttribute('role', 'button');
			pin.title = r.name;
			pin.setAttribute(
				'aria-label',
				`${r.name}: ${label} ${units === 'imperial' ? 'in' : 'cm'}, ${elev}`
			);
			pin.innerHTML = `<span class="dot b${b}${danger ? ` ring d${danger}` : ''}">${esc(label)}</span>`;
			const unit = units === 'imperial' ? 'in' : 'cm';
			const dangerLine = danger ? `<div>Avalanche ${danger} · ${dangerWord(danger)}</div>` : '';
			const popup = new ml.Popup({ offset: 20, maxWidth: '240px' }).setHTML(
				`<strong>${esc(r.name)}</strong><div>${esc(label)} ${unit} · next 5 days · ${elev}</div>` +
					`${dangerLine}<div class="pop-actions"><a href="${esc(href(r.id))}">Open forecast →</a>` +
					`<button type="button" data-fly="${esc(r.id)}">3D view</button></div>`
			);
			popups.push(popup);
			popupOf[r.id] = popup;
			const toggle = () => {
				if (popup.isOpen()) popup.remove();
				else {
					for (const other of popups) other.remove();
					popup.setLngLat([r.lon!, r.lat!]).addTo(map!);
					// Worked out now, so "3D view" can go at once.
					void viewOf({ id: r.id, lat: r.lat!, lon: r.lon! });
				}
			};
			pin.addEventListener('click', (e) => {
				e.stopPropagation();
				toggle();
			});
			pin.addEventListener('keydown', (e) => {
				if (e.key === 'Enter' || e.key === ' ') {
					e.preventDefault();
					toggle();
				}
			});
			markers.push(
				// Always fully shown: in 3D, MapLibre would dim a marker it thinks a ridge hides.
				new ml.Marker({ element: pin, opacityWhenCovered: '1' })
					.setLngLat([r.lon!, r.lat!])
					.addTo(map)
			);
			pinRanks.push({ el: pin, rank: r.next5_cm ?? -1 });
			if (r.id === open) {
				popup.options.focusAfterOpen = focused;
				popup.setLngLat([r.lon!, r.lat!]).addTo(map);
				popup.options.focusAfterOpen = true;
			}
		}
		thinPins();
		// The full map opened where startCamera put it; a location's popup opens now that
		// its pin exists.
		if (radar && !fitted) {
			fitted = true;
			const f = focus ? placedRow(focus) : null;
			if (f) popupOf[f.id]?.setLngLat([f.lon, f.lat]).addTo(map);
			else if (home) map.fitBounds(HOME_BOUNDS, { padding: 30, animate: false });
			// Back from a spot's forecast: its panel again, once the map has settled (so what's
			// under the point can be found), if the point is in view.
			const back = f ? null : takeSpot();
			if (back && map.getBounds().contains([back.lon, back.lat]))
				map.once('idle', () => {
					if (!map || tapInput) return;
					tapMap(map.project([back.lon, back.lat]), { lat: back.lat, lng: back.lon });
				});
		}
		// The small overview map frames the locations once; after that the view is the viewer's.
		if (placed.length && !fitted) {
			fitted = true;
			const lons = placed.map((r) => r.lon!);
			const lats = placed.map((r) => r.lat!);
			map.fitBounds(
				[
					[Math.min(...lons), Math.min(...lats)],
					[Math.max(...lons), Math.max(...lats)]
				],
				{ padding: 70, maxZoom: 9, animate: false }
			);
		}
	}

	const unit = $derived(units === 'imperial' ? 'in' : 'cm');
	const source = $derived(
		weather === 'radar'
			? current
				? frameSource(current)
				: ''
			: looping
				? layerSource(
						weather,
						prefs.mapWind,
						current,
						units,
						prefs.mapLongRange,
						timeline?.enso ?? null
					)
				: (pick?.sources ?? '')
	);
	const radarShown = $derived(!!current && current.kind !== 'forecast');

	// ---- The long range's full key ----------------------------------------------------
	// Popped up above the panel from its key; open until closed by its key, its head or
	// Escape (panning the map, or switching view, leaves it open), and never remembered.
	const fullKey = $derived(
		radar && on && weather === 'longrange' ? longRangeLegend(prefs.mapLongRange, units) : null
	);
	let keyPop = $state(false);
	$effect(() => {
		void weather;
		keyPop = false;
	});
</script>

<svelte:window
	onkeydown={(e) =>
		e.key === 'Escape' &&
		(keyPop
			? (keyPop = false)
			: askAck
				? prefs.setMapOverlay('none')
				: moreOpen
					? (moreOpen = false)
					: toolsFanned
						? (toolsFanned = false)
						: targets.length
							? closeTap()
							: panel !== 'none'
								? (panel = 'none')
								: measuring && stopMeasure())}
/>

<div
	class="wrap"
	class:fill={radar}
	class:desk={radar && viewport.desktop}
	class:dark
	bind:this={wrap}
	class:sheet={!!target && !viewport.desktop}
	class:slotted={slotFree}
	class:folded={toolsFolded && !toolsFanned}
	class:fanned={toolsFolded && toolsFanned}
	style:--fill-top="{fillTop}px"
	style:--map-inset="{inset}px"
	style:--dock-lift="{dockH + 10}px"
	style:--map-drop="{radar && viewport.desktop && railUi.folded ? RAIL_FOLDED_DROP : 0}px"
	style:--map-panel="{radar && viewport.desktop && target ? 370 : 0}px"
>
	<div
		class="map"
		bind:this={el}
		role="region"
		aria-label="Map of locations"
		aria-busy={!ready}
	></div>

	{#if radar}
		<div class="tools" id="map-tools">
			{#if viewport.desktop}
				<!-- Desktop: the compass and zoom at the top of the column (phones pinch, and
				     their compass stands at the foot). -->
				{@render compassButton()}
				<div class="zoom" role="group" aria-label="Zoom">
					<button
						onclick={() => map?.zoomIn()}
						disabled={zoomLimit.hi}
						title="Zoom in"
						aria-label="Zoom in"
					>
						<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
							<path d="M12 6v12M6 12h12" />
						</svg>
					</button>
					<button
						onclick={() => map?.zoomOut()}
						disabled={zoomLimit.lo}
						title="Zoom out"
						aria-label="Zoom out"
					>
						<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
							<path d="M6 12h12" />
						</svg>
					</button>
				</div>
			{/if}
			{#if canLocate}
				<button
					class="tool o-locate"
					class:active={locState === 'following'}
					class:shown={locState === 'shown' || locState === 'locating'}
					aria-pressed={locState === 'following' || locState === 'shown'}
					onclick={() => loc?.toggle()}
					title={locState === 'following'
						? 'Stop showing your location'
						: locState === 'shown'
							? 'Back to your location'
							: 'Show your location'}
					aria-label="Your location"
				>
					<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
						<path d="M20 4L4 11l7 2 2 7 7-16z" class:fill={locState === 'following'} />
					</svg>
				</button>
			{/if}
			<button
				class="tool three o-3d"
				class:active={terrainOn}
				aria-pressed={terrainOn}
				onclick={() => prefs.setMapTerrain(!terrainOn)}
				title={terrainOn
					? 'Back to a flat map'
					: '3D terrain: tilt with two fingers or right-drag, turn by twisting or Ctrl-drag'}
				aria-label="3D terrain"
			>
				3D
			</button>
			{#if viewport.desktop}
				{@render layersButton()}
				<button
					class="tool"
					class:active={measuring}
					aria-pressed={measuring}
					onclick={() => (measuring ? stopMeasure() : startMeasure())}
					title={measuring
						? 'Stop measuring'
						: 'Measure a line: distance, climb and its profile. Or open a GPX track.'}
					aria-label="Measure"
				>
					<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
						<path d="M3.5 16.5l13-13 4 4-13 13zM7.5 12.5l2 2M10.5 9.5l1.5 1.5M13.5 6.5l2 2" />
					</svg>
				</button>
				<button
					class="tool"
					class:active={panel === 'offline'}
					aria-haspopup="dialog"
					onclick={() => togglePanel('offline')}
					title="Save maps for use with no signal"
					aria-label="Offline maps"
				>
					<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
						<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 19h14" />
					</svg>
				</button>
				<button
					class="tool"
					class:active={panel === 'info'}
					aria-haspopup="dialog"
					onclick={() => togglePanel('info')}
					aria-label="About this map"
				>
					<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
						<circle cx="12" cy="12" r="9" /><path d="M12 11v6M12 7.5v.5" />
					</svg>
				</button>
			{:else}
				<!-- Phones and tablets: the tools used now and then, behind one button. -->
				<div class="morewrap o-more">
					<button
						class="tool"
						class:active={moreOpen}
						aria-expanded={moreOpen}
						aria-controls="map-more"
						onclick={() => (moreOpen = !moreOpen)}
						aria-label="More map tools"
						title="Measure, offline maps, about this map"
					>
						<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
							<circle cx="5" cy="12" r="1.4" /><circle cx="12" cy="12" r="1.4" /><circle
								cx="19"
								cy="12"
								r="1.4"
							/>
						</svg>
					</button>
					<!-- Picking a tool puts the buttons away too (not just this menu): fanned out,
					     they would sit over the panel the tool opens (Measure's Done). -->
					{#if moreOpen}
						<div
							class="moremenu glass"
							id="map-more"
							role="group"
							aria-label="More map tools"
							transition:pop={{ origin: 'bottom right', scale: 0.9 }}
						>
							<button
								aria-pressed={measuring}
								aria-label="Measure"
								onclick={() => {
									foldTools();
									if (measuring) stopMeasure();
									else startMeasure();
								}}
							>
								<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
									<path d="M3.5 16.5l13-13 4 4-13 13zM7.5 12.5l2 2M10.5 9.5l1.5 1.5M13.5 6.5l2 2" />
								</svg>
								{measuring ? 'Stop measuring' : 'Measure'}
							</button>
							<button
								aria-label="Offline maps"
								onclick={() => {
									foldTools();
									togglePanel('offline');
								}}
							>
								<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
									<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 19h14" />
								</svg>
								Offline maps
							</button>
							<button
								aria-label="About this map"
								onclick={() => {
									foldTools();
									togglePanel('info');
								}}
							>
								<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
									<circle cx="12" cy="12" r="9" /><path d="M12 11v6M12 7.5v.5" />
								</svg>
								About this map
							</button>
						</div>
					{/if}
				</div>
			{/if}
		</div>

		{#snippet layersButton()}
			<button
				class="tool o-layers"
				class:active={layersOpen}
				aria-expanded={layersOpen}
				aria-controls="map-layers"
				onclick={() => togglePanel('layers')}
				title={layersOpen ? 'Close Layers' : "Base map, weather, terrain and what's shown"}
				aria-label="Layers"
			>
				<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
					<path d="M12 3l9 5-9 5-9-5 9-5zM3 13l9 5 9-5M3 17.5l9 5 9-5" />
				</svg>
			</button>
		{/snippet}
		<!-- Phones and tablets: Layers, the most used, on its own beside the tab bar, the
		     easiest place to reach; it stays there while Layers is open, to close it. The
		     compass across from it, always there; and, while an open control would cover the
		     column above Layers, the button it folds into. -->
		{#snippet compassButton()}
			<button
				class="tool o-compass"
				onclick={() => map?.resetNorthPitch()}
				title="Facing {headingName(bearing)}: {viewport.desktop ? 'click' : 'tap'} for north up"
				aria-label="Compass: facing {headingName(bearing)}. Reset to north"
			>
				<CompassDial {bearing} />
			</button>
		{/snippet}
		{#if !viewport.desktop}
			{@render layersButton()}
			{@render compassButton()}
			{#if toolsFolded}
				<button
					class="tool o-fold"
					aria-expanded={toolsFanned}
					aria-controls="map-tools"
					onclick={() => (toolsFanned ? foldTools() : (toolsFanned = true))}
					title={toolsFanned ? 'Hide the map buttons' : 'Location, 3D and more'}
					aria-label="Map buttons"
				>
					<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
						<path d={toolsFanned ? 'M6 6l12 12M18 6L6 18' : 'M7 13l5-5 5 5M7 18l5-5 5 5'} />
					</svg>
				</button>
			{/if}
		{/if}

		{#if layersOpen}
			<LayersSheet
				{analysis}
				contours={contoursReady}
				{offline}
				concern={!!concernCfg}
				ates={!!atesData}
				clouds3d={glOk}
				onclose={() => (panel = 'none')}
			/>
		{/if}

		{#if panel === 'offline'}
			<OfflineMaps
				places={rows
					.filter((r) => r.lat != null && r.lon != null)
					.map((r) => ({ id: r.id, name: r.name, lat: r.lat!, lon: r.lon! }))}
				onclose={() => (panel = 'none')}
			/>
		{/if}

		{#if target && head}
			<MapPanel
				kind={head.kind}
				title={head.title}
				chips={targets.map((t) => t.chip)}
				{active}
				onchip={(i) => (chosen = targetKey(targets[i]))}
				onclose={closeTap}
				through={tapThrough}
				sub={target.kind === 'spot' && tapAt ? coordsLine : undefined}
			>
				{#if target.kind === 'station'}
					<StationCard station={target.station} {units} />
				{:else if target.kind === 'report'}
					<ReportCard report={target.report} {units} />
				{:else if target.kind === 'feature'}
					{@const item = target.item}
					<FeatureCard
						{item}
						{units}
						glacier={item.type === 'glacier' ? glacier : null}
						onprofile={() => void profileRun(item)}
					/>
				{:else if target.kind === 'zone'}
					<ZoneCard zone={target.zone} />
				{:else}
					<Inspector
						lat={tapAt?.lat ?? 0}
						forecastHref={anywhere && tapAt
							? resolve('/spot') + spotSearch(tapAt.lat, tapAt.lon)
							: null}
						facts={probe ? facts : null}
						error={probe ? factsError : null}
						{units}
						sun={probeSun}
						sunState={probe ? probeSunState : 'loading'}
						wind={probeWind}
						windState={probe ? probeWindState : windOn ? 'loading' : 'none'}
						avy={probeAvy}
						avalanche={avyOn ? (avyProbe ? probeAvySpot : null) : false}
						point={probePoint}
						pointState={probe ? probePointState : 'loading'}
						onzone={() => showZone(probeZone)}
						glacier={spotGlacier ? { name: spotGlacier.name, area: spotGlacierArea } : null}
						onglacier={() => showFeature(spotGlacier)}
						ates={spotAtes}
						longView={weather === 'longrange' ? prefs.mapLongRange : null}
					/>
				{/if}
			</MapPanel>
		{/if}
		{#snippet coordsLine()}
			<button class="coords" onclick={copyCoords} title="Copy the coordinates">
				{copied ? 'Copied' : coordsText}<svg
					viewBox="0 0 24 24"
					width="12"
					height="12"
					aria-hidden="true"
				>
					<rect x="8" y="8" width="12" height="12" rx="2" /><path
						d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"
					/>
				</svg>
			</button>
		{/snippet}

		{#if askAck && concernCfg}
			<AvalancheAck
				caption={concernCfg.caption}
				onaccept={() => prefs.acceptAvalanche()}
				oncancel={() => prefs.setMapOverlay('none')}
			/>
		{/if}

		<Legend overlay={overlayMode} {units} {zoom} />

		<div class="top">
			{#if glLost}
				<p class="note glass gl-lost" role="alert" transition:rise={{ y: -8 }}>
					The map ran out of graphics memory and stopped drawing.
					<button class="reload" onclick={() => location.reload()}>Reload map</button>
				</p>
			{/if}
			{#if locState === 'locating' || locState === 'denied' || locState === 'unavailable' || offline || (on && tooClose)}
				<p class="note glass" role="status" transition:rise={{ y: -8 }}>
					{#if on && tooClose && !offline && locState !== 'locating' && locState !== 'denied' && locState !== 'unavailable'}
						<button
							class="zoomout"
							onclick={zoomOut}
							aria-label="Zoom out to see {WEATHER_WORDS[weather]}"
						>
							Zoom out
						</button>
					{/if}
					{#if offline}
						Offline: showing saved maps.
					{/if}
					{#if locState === 'locating'}
						Finding you…
					{:else if locState === 'denied'}
						Location is off for this site. On iPhone: Settings → Privacy & Security → Location
						Services → Safari Websites → While Using.
					{:else if locState === 'unavailable'}
						No GPS fix yet. Keep the phone where it can see the sky.
					{/if}
				</p>
			{/if}
		</div>

		{#if panel === 'info'}
			<PopupWindow title="About this map" onclose={() => (panel = 'none')}>
				<div class="info">
					<p class="item">
						<span class="pin" aria-hidden="true">1.2</span> Next 5 days of snow ({unit}) · {BAND_WORD[
							prefs.band
						]}. Tap one for details.
					</p>
					<p class="item">
						<span class="pin ring" aria-hidden="true"></span> Ring: avalanche danger, when rated.
					</p>
					{#if weather === 'radar'}
						<p>{radarShown ? `${source} ${RADAR_GAPS}` : source}</p>
						<p>
							Darkest shades: snow {rampTop(RAMPS.snow, units)}, rain {rampTop(RAMPS.rain, units)}.
						</p>
						<p class="faint">
							Snow per hour assumes about 10 parts snow to 1 part water. Beyond about two days the
							frames are 3- and 6-hour averages, and forecasts get rougher the further out they go.
						</p>
					{:else if weather === 'totals'}
						<p>
							Snow total: Canadian models in Canada (HRDPS, then RDPS, then GDPS), with the snow
							ratio from the forecast temperature; NOAA's National Blend of Models in the US;
							blended across the border.
						</p>
						{#if source}<p class="faint">{source}</p>{/if}
						{#if pick?.tiles}
							<p class="faint">
								{TERRAIN_NOTE} Zoomed in, the map shows it that way; tap a spot for the snow at a few
								heights.
							</p>
						{/if}
					{:else if on && source}
						<p>{source}</p>
						{#if weather === 'snowfall'}
							<p class="faint">
								Snow that fell, analysed from observers' reports and radar. There is no such
								analysis for Canada.
							</p>
						{:else if weather === 'depth'}
							<p class="faint">
								Snow on the ground as modelled daily from observations: 1 km in the US, 2.5 km in
								Canada, so a single slope can differ a lot.
							</p>
						{:else if weather === 'pressure'}
							<p class="faint">
								Every 3 hours to 3½ days, every 6 hours to 16 days, then twice a day to about 5
								weeks. Tap the map for the numbers there.
							</p>
						{:else if weather === 'longrange'}
							<p class="faint">
								A picture a week for six weeks, Monday to Sunday, from ECMWF's newest run; it opens
								at the third, where the forecast ends. Tap the map for the area's weeks in numbers.
							</p>
						{:else if aloft}
							<p class="faint">
								Round the world every 3 hours to 3½ days, then every 6 hours to 16 days; sharper
								over the map's area for the first 3½ days. The colours are its strength; the moving
								lines drift the way it blows, faster the stronger it is. Tap the map for the numbers
								there.
							</p>
						{:else if weather !== 'clouds'}
							<p class="faint">
								Every 3 hours to about 3½ days. Tap the map for the numbers there.
							</p>
						{/if}
					{/if}
					<p class="faint">
						Terrain: elevation from Mapterhorn (US lidar to 1 m, Canadian lidar to 2 m, 10–30 m
						elsewhere). Slope and aspect are worked out on this device from about 10 m terrain, so
						small features like cornices and gully walls don't show. Tap the map for the numbers at
						a spot.
					</p>
					<p class="faint">
						Recent satellite: NOAA-20's daily VIIRS mosaic everywhere (375 m), and Sentinel-2 (10 m)
						with Landsat 8 and 9 (30 m) over the 24 km round each saved location. First the newest
						clear view, stitched: each outlined part is from the newest pass that saw the ground
						there, dated on the map (Landsat's marked). Then the newest whole scenes that see the
						area clearly. Contains modified Copernicus Sentinel data; Landsat imagery courtesy of
						the U.S. Geological Survey. Satellite (undated) is Esri's detailed mosaic.
					</p>
					<p class="faint">
						Sun & shade: the sun's position by NOAA's formulas, and shadows cast by terrain up to 15
						km away. Wind effect: how sheltered each slope is from the forecast wind at the nearest
						location's summit, weighted by the snow that wind could move. Both are estimates from
						the shape of the ground, not observations, and say nothing about how stable the snow is.
					</p>
					<p class="faint">
						Huts, trailheads, passes, glaciers, cliffs and ski routes from OpenStreetMap, as mapped
						by volunteers. Weather and snow stations: ski areas, avalanche centers and others near
						them through NOAA; NRCS SNOTEL; BC River Forecast Centre snow pillows; Alberta's at
						Sunshine through Iowa State University; and in Canada, Environment and Climate Change
						Canada with BC's highways, BC Wildfire Service, BC Agriculture, NAV CANADA and Parks
						Canada (contains information licenced under the Data Server End-use Licence of
						Environment and Climate Change Canada). Field reports: Avalanche Canada's Mountain
						Information Network and NWAC's observations (read from its observations page), the last
						two weeks, as people sent them (other US centers' observations need a key: see each
						center's site).
						{#if atesData}ATES ratings: from files this site's owner downloaded from Avalanche
							Canada's trip planner, as published there.{/if}
						Measure: tap out a line, tap a run or route and choose Profile, or open a GPX track (it stays
						on this device).
					</p>
					<p class="faint">
						Avalanche danger zones and ratings exactly as published by avalanche.org's centers and
						Avalanche Canada. An expired rating stays, marked as expired, until the next bulletin
						comes in (grey if none has a day later). {#if concernCfg}Avalanche shows start zones and
							runouts: this app's own experimental arithmetic on the bulletin and the terrain, using
							approximate treeline numbers. It isn't a forecast, and ground it leaves clear isn't
							safe ground. Trees, cornices and small gullies don't show, and slides can run further.
							Runouts follow Flow-Py (D'Amboise and others, 2022).{:else}Avalanche shows the terrain
							a bulletin's problems describe, using approximate treeline numbers. It doesn't rate
							any slope.{/if}
					</p>
				</div>
			</PopupWindow>
		{/if}

		{#snippet typeRow<T extends string>(
			name: string,
			types: {
				id: T;
				label: string;
				name: string;
				worker?: boolean;
				online?: boolean;
				gap?: boolean;
			}[],
			value: T,
			pickType: (id: T) => void,
			noWorker: boolean
		)}
			<div
				class="types seg sideways glass"
				role="group"
				use:glide
				aria-label={name}
				use:hscroll
				use:dragscroll
				use:showPressed={value}
			>
				{#each types as t (t.id)}
					<button
						class:gap={t.gap}
						aria-pressed={value === t.id}
						aria-label={t.name}
						title={t.worker && noWorker
							? 'Needs a newer browser'
							: t.online && offline
								? 'Needs a connection'
								: t.name}
						disabled={(t.worker && noWorker) || (t.online && offline)}
						onclick={() => pickType(t.id)}
					>
						{t.label}
					</button>
				{/each}
			</div>
		{/snippet}
		<div
			class="dock"
			class:tight={tabsTight}
			bind:this={dock}
			bind:clientHeight={dockH}
			style:--tabs-shift="{tabShift}px"
		>
			{#if measuring}
				<DockItem id="measure" open={openDock === 'measure'} ontouch={() => (dockOpen = 'measure')}>
					<Measure
						title={measureTitle}
						note={measureNote}
						{units}
						editing={measureEdit}
						points={measurePts.length}
						samples={measureSamples}
						exposure={exposed ? measureExposure : undefined}
						status={gpxError ? 'failed' : measureState}
						error={gpxError ?? measureError}
						onundo={() => (measurePts = measurePts.slice(0, -1))}
						onclear={() => (measurePts = [])}
						ongpx={(f) => void openGpx(f)}
						onhover={(i) => (measureHover = i)}
						onclose={stopMeasure}
					/>
				</DockItem>
			{/if}
			<DockItem id="base" open={openDock === 'base'} ontouch={() => (dockOpen = 'base')}>
				{#if recent && !offline}
					<SatControls
						data={satData}
						loadState={satState}
						spot={satSpot}
						bind:index={sceneIndex}
						bands={prefs.satBands}
						{zoom}
						{now}
						onbands={(b) => prefs.setSatBands(b)}
					/>
				{/if}
				{@render typeRow(
					'Base map type',
					BASE_TYPES,
					prefs.mapBase,
					(id) => prefs.setMapBase(id),
					false
				)}
			</DockItem>
			<DockItem id="terrain" open={openDock === 'terrain'} ontouch={() => (dockOpen = 'terrain')}>
				{#if avyOverlay && analysis}
					<AvalancheControls
						{zonesState}
						zone={centreZone}
						tooFar={avyOn ? areaTooFar : zoom < OVERLAY_MIN_ZOOM}
						state={areaState}
						estimate={avyOn}
						bind:day={avyDay}
						bind:pick={problemPick}
						bind:runouts
						onzone={() => centreZone && openTap({ zone: centreZone, spot: false }, null)}
					/>
				{:else if (sunOn || windOn) && analysis}
					<TerrainControls
						overlay={sunOn ? 'sun' : 'wind'}
						{units}
						tooFar={areaTooFar}
						state={areaState}
						{offline}
						bind:sunMode
						bind:sunDate
						bind:sunTime
						{day}
						position={sunPos}
						bind:windWindow
						{wind}
						{windLoaded}
						{pointTried}
					/>
				{/if}
				{@render typeRow(
					'Terrain type',
					TERRAIN_TYPES,
					prefs.mapOverlay,
					(id) => prefs.setMapOverlay(id),
					!analysis
				)}
			</DockItem>
			<DockItem id="weather" open={openDock === 'weather'} ontouch={() => (dockOpen = 'weather')}>
				{#if on}
					<TimelineControls
						{view}
						{weather}
						{units}
						bind:frame
						bind:pos
						smooth={glRadar || blendPics}
						bind:playing
						bind:pickId={() => pick?.id ?? 0, (v) => (picked = { ...picked, [weather]: v })}
						{pick}
						{current}
						{label}
						{waiting}
						snowLine={centreLevel}
						freezeLine={centreFreeze}
						{adjusted}
						continuous={glTotals}
						bind:totalHours
						field={fieldScale}
						bind:fieldHours
						ready={ready_}
						{loadError}
						{fullKey}
						keyOpen={keyPop}
						onkey={fullKey ? () => (keyPop = !keyPop) : undefined}
						compactKey={!viewport.desktop}
					/>
				{/if}
				{@render typeRow(
					'Weather type',
					WEATHER_TYPES,
					weather,
					(id) => prefs.setMapWeather(id),
					false
				)}
			</DockItem>
			<DockTabs tabs={dockTabs} open={openDock} onpick={(id) => (dockOpen = id ?? 'none')} />
		</div>
	{/if}
</div>
{#if !radar}
	<p class="faint small legend">
		<span class="item">
			<span class="pin" aria-hidden="true">1.2</span> Next 5 days of snow ({unit}) · {BAND_WORD[
				prefs.band
			]}
		</span>
		<span class="item">
			<span class="pin ring" aria-hidden="true"></span> Ring: avalanche danger, when rated
		</span>
	</p>
{/if}

<style>
	.wrap {
		--ease-slide: 320ms cubic-bezier(0.2, 0.8, 0.2, 1);
		position: relative;
		/* Keep the map's layers inside, under the floating tab bar. */
		isolation: isolate;
		z-index: 0;
		--buffered: color-mix(in srgb, var(--accent) 28%, transparent);
	}
	.map {
		height: min(70vh, 560px);
		border-radius: var(--radius);
		overflow: hidden;
		border: 1px solid var(--border);
	}
	/* The full map: the whole window below the header, edge to edge. */
	.wrap.fill {
		position: fixed;
		top: var(--fill-top);
		left: 0;
		right: 0;
		bottom: 0;
	}
	.fill .map {
		height: 100%;
		border-radius: 0;
		border: 0;
	}
	/* Desktop: the whole window; the rail floats over the left side. Controls on the left
	   move clear of it (--map-inset). */
	.wrap.fill.desk {
		top: 0;
	}
	/* MapLibre's controls: credits as a small (i) in the top-right, and room for our
	   buttons under the zoom and compass. */
	.map :global(.maplibregl-ctrl-attrib) {
		font-size: var(--fs-2xs);
	}
	/* The credits step left of the map panel while it's open (desktop). */
	.map :global(.maplibregl-ctrl-top-right) {
		right: var(--map-panel, 0px);
		transition: right var(--ease-slide);
	}
	/* A pin's label, pointing at it: the popups' look (theme.css), in small. */
	.map :global(.maplibregl-popup-content) {
		font: inherit;
		font-size: var(--fs-sm);
		border-radius: 16px;
		border: 1px solid var(--glass-border);
		padding: 12px 14px;
		background: var(--surface);
		color: var(--text);
		box-shadow: var(--glass-shadow);
	}
	/* Clear of the ✕. */
	.map :global(.maplibregl-popup-content > strong) {
		display: block;
		padding-right: 32px;
		font-family: var(--font-num);
		font-size: var(--fs-md);
		letter-spacing: -0.01em;
	}
	.map :global(.maplibregl-popup-anchor-bottom .maplibregl-popup-tip),
	.map :global(.maplibregl-popup-anchor-bottom-left .maplibregl-popup-tip),
	.map :global(.maplibregl-popup-anchor-bottom-right .maplibregl-popup-tip) {
		border-top-color: var(--surface);
	}
	.map :global(.maplibregl-popup-anchor-top .maplibregl-popup-tip),
	.map :global(.maplibregl-popup-anchor-top-left .maplibregl-popup-tip),
	.map :global(.maplibregl-popup-anchor-top-right .maplibregl-popup-tip) {
		border-bottom-color: var(--surface);
	}
	.map :global(.maplibregl-popup-anchor-left .maplibregl-popup-tip) {
		border-right-color: var(--surface);
	}
	.map :global(.maplibregl-popup-anchor-right .maplibregl-popup-tip) {
		border-left-color: var(--surface);
	}
	.map :global(.maplibregl-popup-close-button) {
		top: 8px;
		right: 8px;
		width: 28px;
		height: 28px;
		padding: 0;
		border-radius: 50%;
		background: var(--surface-2);
		color: var(--text-2);
		font-size: var(--fs-md);
		line-height: 1;
	}
	.map :global(.maplibregl-popup-close-button:hover) {
		background: var(--hover);
	}
	.map :global(.maplibregl-popup-content a) {
		color: var(--accent-ink);
		font-weight: 600;
	}
	.map :global(.pop-actions) {
		display: flex;
		align-items: center;
		gap: 10px;
		margin-top: 6px;
	}
	.map :global(.pop-actions button) {
		border: 0;
		border-radius: 999px;
		padding: 4px 10px;
		background: var(--accent);
		color: var(--on-accent);
		font: 600 0.8rem/1.2 inherit;
		cursor: pointer;
	}

	/* The controls at the foot of the map: terrain (when its layer has any) over weather. */
	.dock {
		position: absolute;
		left: calc(var(--map-inset, 0px) + 10px);
		transition: left var(--ease-slide);
		right: 10px;
		bottom: 10px;
		z-index: 1000;
		display: grid;
		/* One column no wider than the dock, so a long row of tabs scrolls rather than
		   spilling past the screen's edges. */
		grid-template-columns: minmax(0, 1fr);
		grid-template-rows: auto auto;
		justify-items: center;
		pointer-events: none;
	}
	.dock > :global(*) {
		grid-column: 1;
		width: 100%;
		max-width: 640px;
		pointer-events: auto;
	}
	/* The open control stands on the row of tabs. One on its way out (inert) gives up its
	   room at once and goes from where it stood, so the next opens in its own place rather
	   than on top of it. */
	.dock > :global(.item) {
		grid-row: 1 / 2;
		margin-bottom: 8px;
	}
	.dock > :global(.item[inert]) {
		position: absolute;
		bottom: 0;
	}
	/* A row of types alone: the space beside it is the map's, and its buttons'. */
	.dock > :global(.item:not(:has(> :nth-child(2)))) {
		pointer-events: none;
	}
	.dock > :global(.item) > :global(*) {
		pointer-events: auto;
	}
	/* Desktop: a control with a row of types is wide enough to show them all, if the
	   window is (else the row scrolls, by mouse too: ../dragscroll.ts). */
	@media (min-width: 1100px) {
		.dock > :global(:has(> .types)) {
			max-width: 840px;
		}
	}
	/* The row of tabs no wider than the dock: on the narrowest phones it scrolls. On phones
	   and tablets it moves left, or drops the folded tabs' ^, rather than crowd the map's
	   buttons off Layers (tabslot.ts). At once, not animated: a label that grows grows at
	   once, and a slide after it would pass over the buttons on its way. */
	.dock > :global(.docktabs) {
		grid-row: 2;
		max-width: 100%;
		translate: var(--tabs-shift, 0px) 0;
	}
	.dock.tight :global(.docktabs button:not([aria-pressed='true']) > svg:last-child) {
		display: none;
	}
	/* An open control's types, None first: one row, sideways-scrolling if it must. */
	.types {
		justify-self: center;
		width: auto !important;
		max-width: 100%;
		display: flex;
		padding: 3px;
		overflow-x: auto;
		scrollbar-width: none;
		/* The chosen one is scrolled clear of the faded edges. */
		scroll-padding-inline: 32px 40px;
		background: color-mix(in srgb, var(--surface) 88%, transparent);
	}
	.types::-webkit-scrollbar {
		display: none;
	}
	/* Scrolled along, the start fades too: there's more back that way. */
	.types:global([data-scrolled]) {
		-webkit-mask-image: linear-gradient(to right, transparent, #000 28px);
		mask-image: linear-gradient(to right, transparent, #000 28px);
	}
	.types:global([data-scrolled][data-more]) {
		-webkit-mask-image: linear-gradient(
			to right,
			transparent,
			#000 28px,
			#000 calc(100% - 36px),
			transparent
		);
		mask-image: linear-gradient(
			to right,
			transparent,
			#000 28px,
			#000 calc(100% - 36px),
			transparent
		);
	}
	/* A mouse drags it sideways (../dragscroll.ts). */
	@media (hover: hover) and (pointer: fine) {
		.types:global([data-more]),
		.types:global([data-scrolled]) {
			cursor: grab;
		}
	}
	.types:global([data-dragging]),
	.types:global([data-dragging]) button {
		cursor: grabbing;
		user-select: none;
	}
	.types button {
		flex: none;
		font-size: var(--fs-xs);
		padding: 4px 11px;
	}
	/* A group's first, set apart by a faint divider in the gap before it. */
	.types button.gap {
		position: relative;
		margin-left: 9px;
	}
	.types button.gap::before {
		content: '';
		position: absolute;
		left: -6.5px;
		top: 25%;
		bottom: 25%;
		border-left: 1px solid var(--border);
		pointer-events: none;
	}
	.types button:disabled {
		opacity: 0.4;
		cursor: not-allowed;
	}
	/* Clear the floating tab bar on phones. While the map panel is up as a sheet, the
	   controls at the foot hide under it (keeping their place, so the map doesn't move). */
	@media (max-width: 1099px) {
		.dock {
			left: calc(10px + env(safe-area-inset-left));
			right: calc(10px + env(safe-area-inset-right));
			bottom: calc(84px + env(safe-area-inset-bottom));
		}
		.wrap.sheet .dock {
			visibility: hidden;
		}
	}
	.tools {
		position: absolute;
		top: calc(10px + var(--map-drop, 0px));
		left: calc(var(--map-inset, 0px) + 10px);
		transition:
			left var(--ease-slide),
			top var(--ease-slide);
		z-index: 1000;
		display: grid;
		gap: 8px;
	}
	/* Phones and tablets: the map's buttons at the foot, under the thumb, bigger, and
	   centred in the gaps between the tab bar (--tabbar-compact wide on the map, centred)
	   and the edges. Layers, the most used, level with the tab bar on the right; the
	   compass across from it on the left. Both stay put whatever opens above them.
	   Locate, 3D and More stand in a column on Layers, beside the row of tabs at the foot
	   (.slotted: when the row leaves room; else above it). While an open control would cover it, the
	   column folds into one button where it stood (.folded), which fans it out over the
	   control's card (.fanned). The zoom buttons are left to pinch and double tap, and
	   MapLibre's compass gives way to ours. Everything is out of the way while the map
	   panel is up. */
	@media (max-width: 1099px) {
		.wrap {
			--tool: 48px;
			--tool-right: max(
				clamp(4px, calc((100vw - var(--tabbar-compact)) / 4 - var(--tool) / 2), 40px),
				calc(4px + max(env(safe-area-inset-left), env(safe-area-inset-right)))
			);
			--tool-foot: calc(14px + env(safe-area-inset-bottom) + (56px - var(--tool)) / 2);
			/* Where the column (or its folded button) stands: above the row of tabs and any
			   control open over it, or, with room beside the row, right on Layers. */
			--tools-foot: calc(84px + env(safe-area-inset-bottom) + var(--dock-lift, 0px));
		}
		.wrap.slotted {
			--tools-foot: calc(var(--tool-foot) + var(--tool) + 8px);
		}
		/* Round, like the tab bar's pill and the compass. */
		.wrap .tool {
			width: var(--tool);
			height: var(--tool);
			border-radius: 50%;
		}
		.wrap .tool svg {
			width: 22px;
			height: 22px;
		}
		.wrap .tool.three {
			font-size: var(--fs-sm);
		}
		.tools {
			top: auto;
			left: auto;
			right: var(--tool-right);
			bottom: var(--tools-foot);
			display: flex;
			flex-direction: column;
			transition: bottom var(--ease-slide);
		}
		.tools .o-more {
			order: 1;
		}
		.tools .o-3d {
			order: 2;
		}
		.tools .o-locate {
			order: 3;
		}
		.wrap.folded .tools {
			visibility: hidden;
		}
		/* Fanned out over the open control: above its card, and solid, to read over it. */
		.wrap.fanned .tools {
			z-index: 1002;
			bottom: calc(var(--tools-foot) + var(--tool) + 8px);
		}
		.wrap.fanned .tools > .tool:not(.active),
		.wrap.fanned .tools > .morewrap > .tool:not(.active) {
			background: var(--surface);
			box-shadow: var(--glass-shadow);
		}
		.o-layers,
		.o-compass,
		.o-fold {
			position: absolute;
			z-index: 1000;
			bottom: var(--tool-foot);
		}
		.o-layers {
			right: var(--tool-right);
		}
		.o-compass {
			left: var(--tool-right);
			padding: 3px;
		}
		.o-fold {
			z-index: 1002;
			right: var(--tool-right);
			bottom: var(--tools-foot);
			transition: bottom var(--ease-slide);
		}
		.wrap.sheet .tools,
		.wrap.sheet .o-compass,
		.wrap.sheet .o-fold {
			visibility: hidden;
		}
		.wrap .top {
			top: calc(10px + env(safe-area-inset-top));
			left: calc(10px + env(safe-area-inset-left));
			right: calc(54px + env(safe-area-inset-right));
		}
	}
	/* The narrowest phones: a little smaller, so Layers still fits beside the tab bar. */
	@media (max-width: 359px) {
		.wrap {
			--tool: 42px;
		}
	}
	.morewrap {
		position: relative;
	}
	/* Beside the More button, opening upwards from its foot, clear of the row of tabs
	   and any open control below. */
	.moremenu {
		position: absolute;
		right: calc(100% + 8px);
		bottom: 0;
		z-index: 2;
		display: grid;
		min-width: 190px;
		padding: 4px;
		border-radius: 16px;
		background: color-mix(in srgb, var(--surface) 94%, transparent);
	}
	.moremenu button {
		display: flex;
		align-items: center;
		gap: 10px;
		height: 42px;
		padding: 0 12px;
		border: 0;
		border-radius: 12px;
		background: transparent;
		color: var(--text);
		font: inherit;
		font-size: var(--fs-sm);
		text-align: left;
		cursor: pointer;
	}
	.moremenu button:hover,
	.moremenu button[aria-pressed='true'] {
		background: var(--hover);
	}
	.moremenu svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	/* Our own map buttons: glass tiles that light up in the accent when on. */
	/* Round, as on phones (a little smaller: there's a pointer, not a thumb). */
	.tool {
		width: 44px;
		height: 44px;
		display: grid;
		place-items: center;
		border-radius: 50%;
		border: 1px solid var(--glass-border);
		background: var(--glass);
		box-shadow: var(--glass-shadow-sm);
		backdrop-filter: var(--blur-glass);
		color: var(--text);
		cursor: pointer;
		transition:
			background-color var(--ease),
			transform 260ms var(--ease-spring);
	}
	/* Only where there's a pointer to hover: on touch a tapped button would keep it. */
	@media (hover: hover) {
		.tool:hover {
			background-color: var(--hover);
		}
	}
	.tool:active {
		transform: scale(0.92);
		transition-duration: 60ms;
	}
	.tool.three {
		font: 700 0.8rem/1 var(--font-num, sans-serif);
	}
	.tool.active {
		background: var(--accent);
		border-color: transparent;
		color: var(--on-accent);
	}
	.tool.shown {
		color: var(--accent-ink);
	}
	.tool svg .fill {
		fill: currentColor;
	}
	.tools > .o-compass {
		padding: 3px;
	}
	/* Zoom in over zoom out, one pill as wide as a button. */
	.zoom {
		display: grid;
		box-sizing: border-box;
		width: 44px;
		border-radius: 22px;
		overflow: hidden;
		border: 1px solid var(--glass-border);
		background: var(--glass);
		box-shadow: var(--glass-shadow-sm);
		backdrop-filter: var(--blur-glass);
	}
	.zoom button {
		height: 42px;
		display: grid;
		place-items: center;
		padding: 0;
		border: 0;
		background: none;
		color: var(--text);
		cursor: pointer;
		transition: background-color var(--ease);
	}
	.zoom button + button {
		border-top: 1px solid var(--grid);
	}
	.zoom button:hover:not(:disabled) {
		background-color: var(--hover);
	}
	.zoom button:disabled {
		color: var(--text-3);
		cursor: default;
	}
	.zoom svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
	}
	/* Notes: a column at the top centre, clear of the side controls and the map panel. */
	.top {
		position: absolute;
		top: 10px;
		left: calc(var(--map-inset, 0px) + 60px);
		right: calc(54px + var(--map-panel, 0px));
		transition:
			left var(--ease-slide),
			right var(--ease-slide);
		z-index: 1001;
		display: grid;
		justify-items: center;
		gap: 8px;
		pointer-events: none;
	}
	.note {
		max-width: 420px;
		margin: 0;
		padding: 8px 12px;
		border-radius: 12px;
		font-size: var(--fs-xs);
		text-align: center;
		color: var(--text);
		pointer-events: auto;
	}
	.gl-lost {
		display: flex;
		align-items: center;
		gap: 10px;
		text-align: left;
	}
	.reload,
	.zoomout {
		flex: none;
		padding: 6px 12px;
		border: 0;
		border-radius: 999px;
		background: var(--accent);
		color: var(--on-accent);
		font: inherit;
		font-weight: 600;
		cursor: pointer;
	}
	/* The spot's coordinates in the map panel's header: a tap copies them. */
	.coords {
		justify-self: start;
		border: 0;
		padding: 0;
		background: transparent;
		color: var(--text-2);
		font: inherit;
		font-size: var(--fs-2xs);
		font-variant-numeric: tabular-nums;
		cursor: copy;
	}
	.coords:hover {
		color: var(--text);
	}
	.coords svg {
		margin-left: 5px;
		vertical-align: -1px;
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
	}
	/* The spot the map panel is describing. */
	:global(.probe) {
		width: 16px;
		height: 16px;
		border-radius: 50%;
		background: var(--accent);
		border: 3px solid #fff;
		box-shadow: 0 1px 4px rgb(0 0 0 / 0.45);
	}
	:global(.userloc) {
		width: 22px;
		height: 22px;
		position: relative;
	}
	:global(.userloc .me) {
		position: absolute;
		inset: 3px;
		border-radius: 50%;
		background: #1a73e8;
		border: 2.5px solid #fff;
		box-shadow: 0 1px 4px rgb(0 0 0 / 0.4);
	}
	/* The way you're facing: a soft wedge pointing up, turned with the marker. */
	:global(.userloc .cone) {
		display: none;
		position: absolute;
		left: -19px;
		top: -49px;
		width: 60px;
		height: 60px;
		background: conic-gradient(
			from -30deg at 50% 100%,
			rgb(26 115 232 / 0.45),
			rgb(26 115 232 / 0) 60deg,
			transparent 60deg
		);
		clip-path: polygon(50% 100%, 0 0, 100% 0);
		mask: radial-gradient(circle at 50% 100%, #000 30%, transparent 100%);
	}
	:global(.userloc.has-heading .cone) {
		display: block;
	}
	.tool svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	.info {
		font-size: var(--fs-xs);
		display: grid;
		gap: 6px;
	}
	.info p {
		margin: 0;
	}

	.legend {
		margin: 8px 0 0;
		font-size: var(--fs-xs);
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 4px 6px;
	}
	.item {
		display: inline-flex;
		align-items: center;
		gap: 6px;
	}
	.legend .item {
		margin-right: 10px;
	}
	.pin {
		display: inline-grid;
		place-items: center;
		flex-shrink: 0;
		min-width: 20px;
		height: 20px;
		padding: 0 3px;
		border-radius: 999px;
		background: var(--c2);
		color: var(--c-ink-light);
		border: 2px solid #fff;
		box-shadow: 0 1px 2px rgb(0 0 0 / 0.3);
		font: 600 10px/1 var(--font-num, sans-serif);
	}
	.pin.ring {
		background: var(--c0);
		border: 3px solid var(--d3);
	}
	:global(.snowpin) {
		border: 0;
		padding: 0;
		background: none;
		cursor: pointer;
	}
	:global(.snowpin.hid) {
		visibility: hidden;
		pointer-events: none;
	}
	/* How many more pins the one shown over a pile covers. */
	:global(.snowpin[data-more]::after) {
		content: attr(data-more);
		position: absolute;
		top: -6px;
		right: -10px;
		min-width: 18px;
		padding: 1px 4px;
		border-radius: 999px;
		background: var(--surface);
		color: var(--text);
		font: 600 10px/14px var(--font-num, sans-serif);
		text-align: center;
		box-shadow: 0 1px 2px rgb(0 0 0 / 0.3);
		pointer-events: none;
	}
	:global(.snowpin .dot) {
		display: grid;
		place-items: center;
		width: 34px;
		height: 34px;
		border-radius: 50%;
		font: 600 12px/1 var(--font-num, sans-serif);
		box-shadow: 0 1px 3px rgb(0 0 0 / 0.35);
		border: 2px solid #fff;
	}
	:global(.snowpin .dot.ring) {
		border-width: 4px;
	}
	:global(.snowpin .b0) {
		background: var(--c0);
		color: var(--text);
	}
	:global(.snowpin .b1) {
		background: var(--c1);
		color: var(--c-ink-light);
	}
	:global(.snowpin .b2) {
		background: var(--c2);
		color: var(--c-ink-light);
	}
	:global(.snowpin .b3) {
		background: var(--c3);
		color: var(--c-ink-dark);
	}
	:global(.snowpin .b4) {
		background: var(--c4);
		color: var(--c-ink-dark);
	}
	:global(.snowpin .b5) {
		background: var(--c5);
		color: var(--c-ink-dark);
	}
	:global(.snowpin .d1) {
		border-color: var(--d1);
	}
	:global(.snowpin .d2) {
		border-color: var(--d2);
	}
	:global(.snowpin .d3) {
		border-color: var(--d3);
	}
	:global(.snowpin .d4) {
		border-color: var(--d4);
	}
	:global(.snowpin .d5) {
		border-color: var(--d5);
		/* Black alone is lost on a dark map: a red edge, as the danger chip has. */
		box-shadow:
			0 0 0 2px var(--d4),
			0 1px 4px 2px rgb(0 0 0 / 0.35);
	}
</style>
