// The map's colours are kept twice: here (radar.ts, weather.ts) for the keys and what
// the browser draws, and in the server's palette.py for the pictures it draws. They must
// be the same colours at the same steps.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { RAMPS, TOTAL } from './radar';
import { MIX_BAND_M, SNOWLINE_KINDS } from './map/weather';

const PY = readFileSync(
	fileURLToPath(new URL('../../../backend/snowwatch/maps/palette.py', import.meta.url)),
	'utf8'
);

/** A ramp from palette.py: `NAME = [(from, "#hex"), …]` as [from, hex] pairs. */
function pyRamp(name: string): [number, string][] {
	const m = new RegExp(`^${name}(?::[^=]*)? = \\[([\\s\\S]*?)\\]$`, 'm').exec(PY);
	if (!m) throw new Error(`${name} not found in palette.py`);
	return [...m[1].matchAll(/\(\s*([-\w.]+)\s*,\s*"(#[0-9a-f]{6})"\s*\)/gi)].map((x) => [
		Number(x[1].replace('MIX_BAND_M', String(MIX_BAND_M))),
		x[2].toLowerCase()
	]);
}
const ts = (steps: { from: number; color: string }[]) =>
	steps.map((s) => [s.from, s.color.toLowerCase()]);

describe('the map colours here and on the server', () => {
	it('have the same snow, mix and rain ramps', () => {
		expect(ts(RAMPS.snow.steps)).toEqual(pyRamp('SNOW'));
		expect(ts(RAMPS.mix.steps)).toEqual(pyRamp('MIX'));
		expect(ts(RAMPS.rain.steps)).toEqual(pyRamp('RAIN'));
	});

	it('have the same snow totals', () => {
		expect(ts(TOTAL)).toEqual(pyRamp('TOTAL'));
	});

	it("colour the snow level's rain, mix and snow alike", () => {
		const py = pyRamp('SNOWLINE').map(([, c]) => c);
		expect(SNOWLINE_KINDS.map((k) => k.color.toLowerCase())).toEqual(py);
	});

	it('use one colour for the mix everywhere: the charts’ purple', () => {
		const css = readFileSync(fileURLToPath(new URL('./theme.css', import.meta.url)), 'utf8');
		const mix = /--mix:\s*(#[0-9a-f]{6})/i.exec(css)![1].toLowerCase();
		expect(RAMPS.mix.steps.at(-1)!.color).toBe(mix);
		expect(SNOWLINE_KINDS.find((k) => k.kind === 'mix')!.color).toBe(mix);
	});
});
