// The theme's colours, checked as the eye meets them: text on a frosted panel over every
// sky (each weather, day to night, light and dark, and the fixed themes), the snow ramp's
// cells and their numbers, and the cells that mean "nothing", "a little snow" and "rain"
// told apart. Reads the tokens from theme.css, so a change there is checked here.
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { skyPaint } from './skypaint';
import type { Weather } from './sky';

const css = readFileSync(new URL('./theme.css', import.meta.url), 'utf8');

/** The custom properties set in the first block whose selector is exactly `sel`. */
function block(sel: string): Record<string, string> {
	const at = css.indexOf(`${sel} {`);
	if (at < 0) throw new Error(`no ${sel} block`);
	const body = css.slice(at, css.indexOf('\n}', at));
	const out: Record<string, string> = {};
	for (const m of body.matchAll(/(--[\w-]+):\s*([^;]+);/g)) out[m[1]] = m[2].trim();
	return out;
}
const LIGHT = block(':root');
const DARK = { ...LIGHT, ...block(":root[data-mode='dark']") };

type RGBA = [number, number, number, number];
function parse(c: string): RGBA {
	const h = c.match(/^#([0-9a-f]{6})$/i);
	if (h) {
		const n = parseInt(h[1], 16);
		return [(n >> 16) & 255, (n >> 8) & 255, n & 255, 1];
	}
	const r = c.match(/^rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)$/);
	if (r) return [+r[1], +r[2], +r[3], r[4] === undefined ? 1 : +r[4]];
	throw new Error(`can't read colour ${c}`);
}
/** `top` laid over the opaque `under`. */
function over(top: string, under: string): string {
	const [r, g, b, a] = parse(top);
	const [R, G, B] = parse(under);
	const m = (x: number, y: number) => Math.round(x * a + y * (1 - a));
	return `rgb(${m(r, R)}, ${m(g, G)}, ${m(b, B)})`;
}
function lum(c: string): number {
	const [r, g, b] = parse(c).map((v, i) => {
		if (i === 3) return 0;
		const s = v / 255;
		return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
	});
	return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contrast(a: string, b: string): number {
	const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
	return (x + 0.05) / (y + 0.05);
}

const WEATHERS: Weather[] = [
	'clear',
	'partly',
	'overcast',
	'fog',
	'drizzle',
	'rain',
	'storm',
	'mixed',
	'snow',
	'heavy',
	'blowing'
];
/** Every sky colour a panel can sit on, in one mode. */
function skies(dark: boolean): string[] {
	const out: string[] = [];
	for (const weather of WEATHERS)
		for (const alt of [-1, -0.4, -0.1, 0.05, 0.3, 1]) {
			const p = skyPaint({ weather, alt }, dark);
			out.push(p.k1, p.k2, p.k3);
		}
	// The fixed themes' still skies (Sky.svelte).
	if (dark) out.push('#2b2548', '#7a4a5c', '#1a2a44', '#2f5a8a', '#2b2620', '#5a4622', '#3d434d');
	else out.push('#e7c3da', '#bcd9f3', '#f0d596', '#cfd5dc', '#fbf6ea');
	return out;
}

describe.each([
	['light', LIGHT, false],
	['dark', DARK, true]
] as const)('%s mode', (_, t, dark) => {
	const panels = skies(dark).map((s) => over(t['--panel'], s));

	it.each(['--text', '--text-2', '--text-3'])('%s reads on a panel over every sky', (ink) => {
		const worst = Math.min(...panels.map((p) => contrast(t[ink], p)));
		expect(worst).toBeGreaterThanOrEqual(4.5);
	});

	it('the three inks are three steps, not two', () => {
		// Each level is visibly lighter (or darker) than the one before, on a typical panel.
		const p = over(t['--panel'], dark ? '#27609f' : '#93c8f6');
		const c = ['--text', '--text-2', '--text-3'].map((k) => contrast(t[k], p));
		expect(c[0] / c[1]).toBeGreaterThan(1.25);
		expect(c[1] / c[2]).toBeGreaterThan(1.2);
	});

	it('every snow cell’s number reads on it', () => {
		const p = over(t['--panel'], dark ? '#27609f' : '#93c8f6');
		// Dark mode swaps the ramp, so c3 takes the dark ink there.
		const inkFor = (i: number) =>
			(dark ? i <= 2 : i <= 3) ? t['--c-ink-light'] : t['--c-ink-dark'];
		for (let i = 1; i <= 5; i++) {
			const cell = over(t[`--c${i}`], p);
			expect(contrast(inkFor(i), cell), `c${i}`).toBeGreaterThanOrEqual(4.5);
		}
		expect(contrast(t['--rain-cell-ink'], over(t['--rain-cell'], p))).toBeGreaterThanOrEqual(4.5);
	});

	it('nothing, a little snow and rain are three different cells', () => {
		// Next to each other in a row of cells: far enough apart in lightness or hue to
		// tell at a glance (colour distance in sRGB, 0–441).
		const p = over(t['--panel'], dark ? '#27609f' : '#93c8f6');
		const rgb = (c: string) => parse(c).slice(0, 3);
		const dist = (a: string, b: string) => Math.hypot(...rgb(a).map((v, i) => v - rgb(b)[i]));
		const empty = over(t['--c0'], p);
		const light = over(t['--c1'], p);
		const rain = over(t['--rain-cell'], p);
		expect(dist(empty, light), 'empty vs a little snow').toBeGreaterThan(40);
		expect(dist(empty, rain), 'empty vs rain').toBeGreaterThan(40);
		expect(dist(light, rain), 'a little snow vs rain').toBeGreaterThan(40);
	});
});
