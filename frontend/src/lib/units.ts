// The API is metric only; the browser converts for display.

export type UnitSystem = 'imperial' | 'metric';

export const cmToIn = (cm: number): number => cm / 2.54;
export const mmToIn = (mm: number): number => mm / 25.4;
export const cToF = (c: number): number => (c * 9) / 5 + 32;
export const mToFt = (m: number): number => m * 3.28084;
export const kmhToMph = (kmh: number): number => kmh * 0.621371;
/** Air pressure: hectopascals (= millibars) to inches of mercury, as US forecasts give it. */
export const hpaToInHg = (hpa: number): number => hpa * 0.0295300586;

/** The air pressure's unit, chosen on its own in Settings; "auto" follows the units (inHg
 *  for in/°F, hPa for cm/°C). hPa and mb are the same number. */
export type PressureChoice = 'auto' | 'hPa' | 'mb' | 'inHg' | 'mmHg' | 'kPa';
export const PRESSURE_CHOICES: readonly PressureChoice[] = [
	'auto',
	'hPa',
	'mb',
	'inHg',
	'mmHg',
	'kPa'
] as const;
export type PressureUnit = Exclude<PressureChoice, 'auto'>;

/** Each unit: how many to a hectopascal and the digits it's shown to. */
export const PRESSURE_UNITS: Record<PressureUnit, { per: number; digits: number }> = {
	hPa: { per: 1, digits: 0 },
	mb: { per: 1, digits: 0 },
	inHg: { per: 0.0295300586, digits: 2 },
	mmHg: { per: 0.750061683, digits: 0 },
	kPa: { per: 0.1, digits: 1 }
};

// Where the choice is read from: prefs registers its own (a reactive read, so what shows
// a pressure follows a change); "auto" until then (tests, the server).
let pressureChoice: () => PressureChoice = () => 'auto';
export function readPressureChoiceFrom(get: () => PressureChoice): void {
	pressureChoice = get;
}
/** The pressure unit chosen in Settings ("auto": none). */
export const chosenPressure = (): PressureChoice => pressureChoice();

/** The pressure unit in use: the one chosen, or the units' own. */
export function pressureUnit(
	units: UnitSystem,
	choice: PressureChoice = pressureChoice()
): PressureUnit {
	if (choice !== 'auto') return choice;
	return units === 'imperial' ? 'inHg' : 'hPa';
}

/** A pressure (hPa) in a unit. */
export const hpaTo = (hpa: number, unit: PressureUnit): number => hpa * PRESSURE_UNITS[unit].per;

/** Round to a step, e.g. elevations to the nearest 50 ft. */
export const roundTo = (value: number, step: number): number => Math.round(value / step) * step;

// Numeric converters for chart scales (null stays null).
type Conv = (v: number | null | undefined) => number | null;
const conv =
	(f: (v: number) => number): Conv =>
	(v) =>
		v === null || v === undefined ? null : f(v);

export function converters(units: UnitSystem) {
	const imp = units === 'imperial';
	const pu = pressureUnit(units);
	return {
		snow: conv((cm) => (imp ? cmToIn(cm) : cm)),
		water: conv((mm) => (imp ? mmToIn(mm) : mm)),
		temp: conv((c) => (imp ? cToF(c) : c)),
		height: conv((m) => (imp ? mToFt(m) : m)),
		speed: conv((kmh) => (imp ? kmhToMph(kmh) : kmh)),
		pressure: conv((hpa) => hpaTo(hpa, pu)),
		snowUnit: imp ? 'in' : 'cm',
		waterUnit: imp ? 'in' : 'mm',
		tempUnit: imp ? '°F' : '°C',
		heightUnit: imp ? 'ft' : 'm',
		speedUnit: imp ? 'mph' : 'km/h',
		pressureUnit: pu as string,
		pressureDigits: PRESSURE_UNITS[pu].digits,
		freezing: imp ? 32 : 0,
		snowDigits: imp ? 1 : 0,
		waterDigits: imp ? 2 : 1
	};
}

export function snow(cm: number | null | undefined, units: UnitSystem): string {
	if (cm === null || cm === undefined) return '–';
	return units === 'imperial' ? `${cmToIn(cm).toFixed(1)} in` : `${cm.toFixed(0)} cm`;
}

export function temperature(c: number | null | undefined, units: UnitSystem): string {
	if (c === null || c === undefined) return '–';
	return units === 'imperial' ? `${Math.round(cToF(c))}°F` : `${Math.round(c)}°C`;
}

export function elevation(m: number | null | undefined, units: UnitSystem): string {
	if (m === null || m === undefined) return '–';
	return units === 'imperial'
		? `${roundTo(mToFt(m), 50).toLocaleString('en-US')} ft`
		: `${roundTo(m, 10).toLocaleString('en-US')} m`;
}

/** A short distance on the ground: "600 m", "1.2 km", or "0.4 mi", "2.5 mi". */
export function distance(km: number | null | undefined, units: UnitSystem): string {
	if (km === null || km === undefined) return '–';
	if (units === 'imperial') {
		const mi = km * 0.621371;
		return mi < 10 ? `${Math.max(0.1, roundTo(mi, 0.1)).toFixed(1)} mi` : `${Math.round(mi)} mi`;
	}
	if (km < 1) return `${Math.max(100, roundTo(km * 1000, 100))} m`;
	return km < 10 ? `${roundTo(km, 0.1).toFixed(1)} km` : `${Math.round(km)} km`;
}

export function speed(kmh: number | null | undefined, units: UnitSystem): string {
	if (kmh === null || kmh === undefined) return '–';
	return units === 'imperial' ? `${Math.round(kmhToMph(kmh))} mph` : `${Math.round(kmh)} km/h`;
}

/** Air pressure in the unit in use: "1016 hPa", "30.00 inHg", "762 mmHg", "101.6 kPa". */
export function pressure(
	hpa: number | null | undefined,
	units: UnitSystem,
	unit: PressureUnit = pressureUnit(units)
): string {
	if (hpa === null || hpa === undefined) return '–';
	return `${hpaTo(hpa, unit).toFixed(PRESSURE_UNITS[unit].digits)} ${unit}`;
}

/** A change in air pressure, signed: "+2 hPa" or "−0.06 inHg" ("0 hPa" when steady). */
export function pressureChange(
	dHpa: number,
	units: UnitSystem,
	unit: PressureUnit = pressureUnit(units)
): string {
	const v = hpaTo(dHpa, unit);
	const shown = v.toFixed(PRESSURE_UNITS[unit].digits);
	const zero = Number(shown) === 0;
	const sign = zero ? '' : v > 0 ? '+' : '−';
	return `${sign}${shown.replace('-', '')} ${unit}`;
}

export function water(mm: number | null | undefined, units: UnitSystem): string {
	if (mm === null || mm === undefined) return '–';
	return units === 'imperial' ? `${mmToIn(mm).toFixed(2)} in` : `${mm.toFixed(1)} mm`;
}

/** A snow amount without its unit, at display precision. */
export function snowNum(cm: number | null | undefined, units: UnitSystem): string {
	if (cm === null || cm === undefined) return '–';
	return units === 'imperial' ? cmToIn(cm).toFixed(1) : cm.toFixed(0);
}
