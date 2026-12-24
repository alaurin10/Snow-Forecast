/**
 * The map's keys: the steps the bottom panel's one-line key draws (Timeline.svelte), and
 * the long range's full key, which pops up from it (LegendCard.svelte).
 */
import type { MapLongRange, MapOcean, MapWeather, MapWind } from '../prefs.svelte';
import { TOTAL, totalTick, type RampStep } from '../radar';
import type { UnitSystem } from '../units';
import { longLegend, type LegendRow } from './longrange';
import {
	anomalyTick,
	DEPTH,
	depthTick,
	OCEAN,
	OCEAN_ANOMALY,
	PRESSURE,
	pressureMapUnit,
	pressureTick,
	TEMP,
	tempTick,
	WIND,
	windLevel,
	windTick
} from './weather';

/** A layer drawn in steps: its colours, the text at each step's lower bound ('' for none)
 *  and its unit. */
export interface CellsKey {
	steps: RampStep[];
	tick: (v: number) => string;
	unit: string;
}

/** The steps of the layers drawn in cells, or null for the others. */
export function cellsKey(
	weather: MapWeather,
	units: UnitSystem,
	wind: MapWind,
	ocean: MapOcean = 'actual'
): CellsKey | null {
	const imp = units === 'imperial';
	if (weather === 'totals' || weather === 'snowfall')
		return { steps: TOTAL, tick: (v) => totalTick(v, units), unit: imp ? 'in' : 'cm' };
	if (weather === 'depth')
		return { steps: DEPTH, tick: (v) => depthTick(v, units), unit: imp ? 'in' : 'cm' };
	if (weather === 'wind')
		return {
			// The jet stream has its own colours: it runs two or three times faster.
			steps: windLevel(wind)?.ramp ?? WIND,
			tick: (v) => windTick(v, units),
			unit: imp ? 'mph' : 'km/h'
		};
	if (weather === 'temp')
		return { steps: TEMP, tick: (v) => tempTick(v, units), unit: imp ? '°F' : '°C' };
	if (weather === 'ocean')
		return {
			...(ocean === 'anomaly'
				? { steps: OCEAN_ANOMALY, tick: (v: number) => anomalyTick(v, units) }
				: { steps: OCEAN, tick: (v: number) => tempTick(v, units) }),
			unit: imp ? '°F' : '°C'
		};
	if (weather === 'pressure') {
		const unit = pressureMapUnit(units);
		return { steps: PRESSURE, tick: (v) => pressureTick(v, unit), unit };
	}
	return null;
}

/** A long range view's full key: every colour in words, the storm pattern as its grid. */
export interface WeatherLegend {
	title: string;
	rows: LegendRow[];
	/** The storm pattern: drawn as its 3×3 grid. */
	pattern: boolean;
}

export function longRangeLegend(view: MapLongRange, units: UnitSystem): WeatherLegend {
	const lk = longLegend(view, units);
	return { title: lk.title, rows: lk.rows, pattern: view === 'pattern' };
}
