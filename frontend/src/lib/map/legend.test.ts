// Every weather layer's full key (the map's legend card and the panel's one-line key).
import { describe, expect, it } from 'vitest';
import { MAP_LONG_RANGES, MAP_WEATHER, type MapWeather } from '../prefs.svelte';
import { TOTAL } from '../radar';
import { cellsKey, weatherLegend, type LegendContext } from './legend';
import { longLegend } from './longrange';

const ctx: LegendContext = { units: 'imperial', wind: 'gust', longRange: 'snow' };

describe('weatherLegend', () => {
	it('gives every shown layer a titled key with colours', () => {
		for (const w of MAP_WEATHER.filter((w) => w !== 'off') as MapWeather[]) {
			const lg = weatherLegend(w, ctx);
			expect(lg, w).not.toBeNull();
			expect(lg!.title.length, w).toBeGreaterThan(0);
			const colours = [
				...(lg!.scales ?? []).flatMap((s) => s.steps.map((x) => x.color)),
				...(lg!.rows ?? []).map((r) => r.color).filter(Boolean)
			];
			expect(colours.length, w).toBeGreaterThan(1);
			// Within a scale, no two steps alike.
			for (const s of lg!.scales ?? [])
				expect(new Set(s.steps.map((x) => x.color)).size, w).toBe(s.steps.length);
		}
	});

	it('has none for off, and only a title for the satellite pictures', () => {
		expect(weatherLegend('off', ctx)).toBeNull();
		expect(weatherLegend('clouds', { ...ctx, satellite: true })).toEqual({ title: 'Satellite' });
	});

	it('puts the unit with the title', () => {
		expect(weatherLegend('totals', ctx)).toMatchObject({ title: 'Snow total', unit: 'in' });
		expect(weatherLegend('totals', { ...ctx, units: 'metric' })!.unit).toBe('cm');
		expect(weatherLegend('wind', ctx)).toMatchObject({ title: 'Gusts', unit: 'mph' });
		expect(weatherLegend('wind', { ...ctx, wind: 'high' })!.title).toBe('Wind');
	});

	it('labels the snow total at every step, in inches', () => {
		const s = weatherLegend('totals', ctx)!.scales![0];
		expect(s.steps.map((x) => x.label)).toEqual(['1', '3', '6', '9', '12', '18', '24', '36', '48']);
		expect(s.steps.map((x) => x.color)).toEqual(TOTAL.map((x) => x.color));
	});

	it('gives the radar a column a kind, and the hatching with its gaps', () => {
		const r = weatherLegend('radar', ctx)!;
		expect(r.scales!.map((s) => s.name)).toEqual(['Snow', 'Mix', 'Rain']);
		expect(r.scales![0].unit).toBe('in/h');
		expect(r.rows).toBeUndefined();
		expect(weatherLegend('radar', { ...ctx, gaps: true })!.rows).toEqual([
			{ color: null, label: 'No radar', hatch: true }
		]);
	});

	it('gives each long range view its full key, the pattern as a grid', () => {
		for (const v of MAP_LONG_RANGES) {
			const lg = weatherLegend('longrange', { ...ctx, longRange: v })!;
			const full = longLegend(v, 'imperial');
			expect(lg.title).toBe(full.title);
			expect(lg.rows).toEqual(full.rows);
			expect(!!lg.pattern).toBe(v === 'pattern');
		}
	});

	it('shares its steps with the panel key', () => {
		expect(cellsKey('temp', 'metric', 'gust')!.unit).toBe('°C');
		expect(cellsKey('radar', 'metric', 'gust')).toBeNull();
	});
});

describe('the radar in inches', () => {
	it('never rounds a rate to 0', () => {
		const r = weatherLegend('radar', ctx)!;
		for (const s of r.scales!)
			for (const x of s.steps) expect(Number(x.label), s.name).toBeGreaterThan(0);
		expect(r.scales![2].steps.map((x) => x.label)).toEqual([
			'0.004',
			'0.02',
			'0.04',
			'0.1',
			'0.2',
			'0.4'
		]);
	});
});
