/**
 * Every weather layer's full key, in one place: the map's legend card (LegendCard.svelte)
 * and the bottom panel's one-line key (Timeline.svelte) both read it, so they can't
 * disagree.
 */
import type { MapLongRange, MapWeather, MapWind } from '../prefs.svelte';
import { RAMPS, TOTAL, totalTick, type Ramp, type RampStep } from '../radar';
import type { UnitSystem } from '../units';
import { longLegend, type LegendRow } from './longrange';
import {
	DEPTH,
	depthTick,
	PRESSURE,
	pressureMapUnit,
	pressureTick,
	SNOWLINE_KINDS,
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
export function cellsKey(weather: MapWeather, units: UnitSystem, wind: MapWind): CellsKey | null {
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
	if (weather === 'pressure') {
		const unit = pressureMapUnit(units);
		return { steps: PRESSURE, tick: (v) => pressureTick(v, unit), unit };
	}
	return null;
}

/** One column of colours, lowest first, each with the text at its lower edge. */
export interface LegendScale {
	name?: string;
	unit?: string;
	steps: { color: string; label: string }[];
}

/** A row of the card: a swatch (null: clear), or the radar's hatching for its gaps. */
export type CardRow = LegendRow & { hatch?: boolean };

export interface WeatherLegend {
	title: string;
	unit?: string;
	scales?: LegendScale[];
	rows?: CardRow[];
	/** The long range's storm pattern: drawn as its 3×3 grid. */
	pattern?: boolean;
}

export interface LegendContext {
	units: UnitSystem;
	wind: MapWind;
	longRange: MapLongRange;
	/** The radar's gaps are hatched from the forecast (and the frame is the radar's). */
	gaps?: boolean;
	/** The clouds show the satellite's pictures (past), which have no key: a title only. */
	satellite?: boolean;
}

/** "0.4", "3", "0.04" or "0.004": short, but never 0. */
const tidy = (n: number) => String(Number(n.toFixed(n < 0.01 ? 3 : n < 0.1 ? 2 : 1)));

/** The radar's rates for one kind, in its unit. */
function rateScale(ramp: Ramp, units: UnitSystem): LegendScale {
	const snow = ramp.kind === 'snow';
	const per = units === 'imperial' ? (snow ? 2.54 : 25.4) : 1;
	const unit = units === 'imperial' ? 'in/h' : snow ? 'cm/h' : 'mm/h';
	return {
		name: ramp.kind === 'mix' ? 'Mix' : ramp.label,
		unit,
		steps: ramp.steps.map((s) => ({ color: s.color, label: tidy(s.from / per) }))
	};
}

/** The cloud cover's greys over the map, as the pictures draw them (cloudgl.ts
 *  coverColor). */
export function coverColor(c: number): string {
	const f = Math.min(Math.max((c * 100 - 5) / 95, 0), 1);
	const a = f > 0 ? (0.3 + 0.62 * f ** 0.8) * Math.min(1, f / 0.05) : 0;
	const rgb = [238 - 96 * f, 241 - 90 * f, 245 - 78 * f].map(Math.round);
	return `rgb(${rgb.join(' ')} / ${a.toFixed(2)})`;
}
const COVER_STEPS = [5, 25, 50, 75];

const TITLES: Partial<Record<MapWeather, string>> = {
	totals: 'Snow total',
	snowfall: 'Snowfall',
	depth: 'Snow depth',
	temp: 'Temperature',
	pressure: 'Pressure'
};

/** A weather layer's full key, or null for none (off). */
export function weatherLegend(weather: MapWeather, ctx: LegendContext): WeatherLegend | null {
	const { units } = ctx;
	if (weather === 'off') return null;
	if (weather === 'radar')
		return {
			title: 'Precip rate',
			scales: [RAMPS.snow, RAMPS.mix, RAMPS.rain].map((r) => rateScale(r, units)),
			rows: ctx.gaps ? [{ color: null, label: 'No radar', hatch: true }] : undefined
		};
	if (weather === 'snowlevel')
		return {
			title: 'At the ground',
			rows: [...SNOWLINE_KINDS].reverse().map((k) => ({ color: k.color, label: k.label }))
		};
	if (weather === 'clouds') {
		// The satellite's own pictures have no key; the card stays, so scrubbing between
		// them and the forecast doesn't make it come and go.
		if (ctx.satellite) return { title: 'Satellite' };
		return {
			title: 'Cloud cover',
			unit: '%',
			scales: [
				{
					steps: COVER_STEPS.map((c, i) => ({
						color: coverColor((c + (COVER_STEPS[i + 1] ?? 100)) / 2 / 100),
						label: String(c)
					}))
				}
			]
		};
	}
	if (weather === 'longrange') {
		const lk = longLegend(ctx.longRange, units);
		return { title: lk.title, rows: lk.rows, pattern: ctx.longRange === 'pattern' };
	}
	const cells = cellsKey(weather, units, ctx.wind);
	if (!cells) return null;
	const title =
		weather === 'wind' ? (ctx.wind === 'gust' ? 'Gusts' : 'Wind') : (TITLES[weather] ?? '');
	return {
		title,
		unit: cells.unit,
		scales: [{ steps: cells.steps.map((s) => ({ color: s.color, label: cells.tick(s.from) })) }]
	};
}
