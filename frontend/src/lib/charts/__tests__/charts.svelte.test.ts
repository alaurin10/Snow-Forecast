// Every chart rendered from a real snapshot (Whistler: snowy; Crystal: mostly
// dry), checking that every data mark stays inside its plot area.
import { describe, expect, it, afterEach } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { expectMarksInside } from './marks';
import whistler from '../../fixtures/whistler.json';
import crystal from '../../fixtures/crystal.json';
import type { Snapshot } from '../../types.gen';
import { crosshair } from '../../crosshair.svelte';
import ForecastChart from '../ForecastChart.svelte';
import ModelAgreement from '../ModelAgreement.svelte';
import ModelDays from '../ModelDays.svelte';
import { dayReads } from '../../confidence';
import TrendChart from '../TrendChart.svelte';
import CompareChart from '../CompareChart.svelte';
import rainy from '../../fixtures/rainy.json';
import { buildTimeline, COMPARE_RANGES, METRICS, windowFor, type Comparison } from '../../compare';
import { pathPoints } from './marks';
import { prefs } from '../../prefs.svelte';
import type { Metric } from '../forecast';

const snowy = whistler as unknown as Snapshot;
const dry = crystal as unknown as Snapshot;

afterEach(() => {
	cleanup();
	crosshair.reset();
	prefs.setChartOverlay('none');
});

/** The forecast chart draws in a 1000-wide viewBox per plot: nothing may fall outside. */
function expectInViewBox(container: HTMLElement, slack = 1) {
	const svgs = [...container.querySelectorAll<SVGSVGElement>('svg[viewBox^="0 0 1000"]')];
	expect(svgs.length).toBeGreaterThan(0);
	let checked = 0;
	for (const svg of svgs) {
		const [, , w, h] = (svg.getAttribute('viewBox') ?? '').split(' ').map(Number);
		for (const el of svg.querySelectorAll('path')) {
			for (const [x, y] of pathPoints(el.getAttribute('d') ?? '')) {
				expect(x).toBeGreaterThanOrEqual(-slack);
				expect(x).toBeLessThanOrEqual(w + slack);
				expect(y).toBeGreaterThanOrEqual(-slack);
				expect(y).toBeLessThanOrEqual(h + slack);
				checked++;
			}
		}
		for (const el of svg.querySelectorAll('rect')) {
			const x = Number(el.getAttribute('x') ?? 0);
			const y = Number(el.getAttribute('y') ?? 0);
			expect(x).toBeGreaterThanOrEqual(-slack);
			expect(y).toBeGreaterThanOrEqual(-slack);
			expect(x + Number(el.getAttribute('width') ?? 0)).toBeLessThanOrEqual(w + slack);
			expect(y + Number(el.getAttribute('height') ?? 0)).toBeLessThanOrEqual(h + slack);
			checked++;
		}
	}
	expect(checked).toBeGreaterThan(0);
}

describe.each([
	['snowy', snowy],
	['dry', dry]
])('%s snapshot', (_name, snap) => {
	const band = snap.bands[1];

	it('forecast chart keeps every mark inside its plot', () => {
		const { container } = render(ForecastChart, {
			props: { band, bands: snap.bands, units: 'imperial' }
		});
		expectInViewBox(container);
	});

	it('forecast chart keeps words off the plot', () => {
		const { container } = render(ForecastChart, {
			props: { band, bands: snap.bands, units: 'imperial', range: 15 }
		});
		// Each scale's metric is named over it, with its unit; the axes carry numbers only.
		const names = [...container.querySelectorAll('.key .name')].map((e) => e.textContent);
		expect(names).toEqual(['Snow in', 'Total in']);
		// The plot's other marks, right over it.
		const marks = container.querySelector('.legend')!;
		for (const w of ['Heavy', 'Mixed', 'Rain', 'Less certain'])
			expect(marks.textContent).toContain(w);
		expect(marks.nextElementSibling!.classList.contains('plotrow')).toBe(true);
		const ticks = [...container.querySelectorAll('.plotrow .yaxis span')].map(
			(e) => e.textContent!
		);
		expect(ticks.length).toBeGreaterThan(4);
		for (const t of ticks) expect(t).toMatch(/^[\d.]+$/);
		// The zones are a shade and a tick, without words; no cloud and chance panel.
		const zones = [...container.querySelectorAll('.conf')];
		expect(zones.length).toBeGreaterThan(0);
		for (const z of zones) expect(z.textContent).toBe('');
		expect(container.querySelector('.lower')).toBeNull();
		// The strip picks the days, with a caption of what's shown.
		expect(
			container.querySelector('[role="slider"][aria-label="Days the chart shows"]')
		).not.toBeNull();
		expect(container.querySelector('.scap')!.textContent).toMatch(/ in · 12-hour bars$/);
	});

	const ALL: Metric[] = ['precip', 'temp', 'wind', 'cloud', 'fl', 'slr'];
	const KEY: Record<Metric, string> = {
		precip: 'Snow in',
		temp: 'Temp °F',
		wind: 'Wind mph',
		cloud: 'Cloud %',
		fl: 'Snow level ft',
		slr: 'Snow ratio'
	};
	it.each(ALL.flatMap((m) => ALL.filter((o) => o !== m).map((o) => [m, o] as const)))(
		'a second metric on the right: %s with %s',
		(metric, second) => {
			prefs.setChartOverlay(second);
			const { container } = render(ForecastChart, {
				props: { band, bands: snap.bands, units: 'imperial', metric, range: 5 }
			});
			expectInViewBox(container);
			// Its mark: snow's bars, or a line.
			const mark =
				second === 'precip'
					? ['.b-snow', '.b-heavy', '.b-mix'].map((q) =>
							container.querySelector(q)!.getAttribute('d')
						)
					: [...container.querySelectorAll('.ovline')].map((e) => e.getAttribute('d'));
			if (second !== 'precip' || snap === snowy) expect(mark.join('')).not.toBe('');
			// Its scale on the right, numbers only, in its own colour.
			const right = container.querySelector('.yaxis.right')!;
			expect(right.classList.contains('ovaxis')).toBe(true);
			const ticks = [...right.querySelectorAll('span')].map((e) => e.textContent!);
			expect(ticks.length).toBeGreaterThanOrEqual(4);
			for (const t of ticks) expect(t).toMatch(/^-?[\d.]+(°|k|:1)?$/);
			// Named over its scale, in the snow total's place.
			const key = container.querySelector('.key')!.textContent!;
			expect(key).toContain(KEY[second]);
			expect(key).not.toContain('Total');
			if (metric === 'precip')
				expect(container.querySelector('.line.m-precip')!.getAttribute('d')).toBe('');
			// The dashed second line gives way.
			expect(container.querySelector('.line2')!.getAttribute('d')).toBe('');
			// Its card is ringed.
			expect(container.querySelector('.mcard.ov')).not.toBeNull();
		}
	);

	it.each(ALL.filter((m) => m !== 'slr'))(
		'the snow ratio on the right keeps its own scale, as one line: over %s',
		(metric) => {
			prefs.setChartOverlay('slr');
			const { container } = render(ForecastChart, {
				props: { band, bands: snap.bands, units: 'imperial', metric, range: 5 }
			});
			const ticks = [...container.querySelectorAll('.yaxis.right span')].map((e) => e.textContent);
			expect(ticks).toEqual(['5:1', '8:1', '11:1', '14:1', '17:1', '20:1']);
			const lines = container.querySelectorAll('.ovline');
			expect(lines).toHaveLength(1);
			expect(lines[0].getAttribute('d')).toMatch(/^M/);
		}
	);

	describe("a second metric brings its guides, and the chart's own step aside", () => {
		const draw = (metric: Metric, second: Metric | 'none') => {
			prefs.setChartOverlay(second);
			return render(ForecastChart, {
				props: { band, bands: snap.bands, units: 'imperial', metric, range: 5 }
			}).container;
		};
		const refs = (el: HTMLElement) =>
			[...el.querySelectorAll('.reflbl')].map((e) => e.textContent!);
		const legend = (el: HTMLElement) => el.querySelector('.legend')!.textContent!;

		it('the snow ratio: its zones, faint, named in one swatch', () => {
			const el = draw('precip', 'slr');
			expectInViewBox(el);
			const zones = el.querySelectorAll('rect.zone');
			expect(zones).toHaveLength(4);
			for (const z of zones) expect(z.classList.contains('ov')).toBe(true);
			expect(el.querySelector('.zonename')).toBeNull();
			expect(legend(el)).toContain('Wet–dry');
		});
		it('the snow level: the elevations, on its scale', () => {
			const el = draw('precip', 'fl');
			expect(el.querySelectorAll('.ref')).toHaveLength(snap.bands.length);
			// Each named, or at least its height (a name is dropped where it can't keep clear).
			expect(refs(el)).toHaveLength(snap.bands.length);
			for (const r of refs(el)) expect(r).toMatch(/\d,?\d{3}/);
			expect(legend(el)).not.toContain('Elevations');
		});
		it('the temperature: the labelled freezing line', () => {
			const el = draw('precip', 'temp');
			expect(refs(el)).toEqual(['32°F']);
			expect(el.querySelectorAll('.ref')).toHaveLength(1);
		});
		it("over the temperature, the snow level's elevations replace the freezing line", () => {
			const el = draw('temp', 'fl');
			expect(refs(el)).not.toContain('32°F');
			expect(el.querySelectorAll('.ref')).toHaveLength(snap.bands.length);
		});
		it("over the snow level, the temperature's freezing line replaces the elevations", () => {
			const el = draw('fl', 'temp');
			expect(refs(el)).toEqual(['32°F']);
		});
		it("over the snow ratio, the temperature's freezing line replaces the zones", () => {
			const el = draw('slr', 'temp');
			expect(el.querySelectorAll('rect.zone')).toHaveLength(0);
			expect(el.querySelector('.zonename')).toBeNull();
		});
		it('without guides of its own, a second metric leaves the chart its own', () => {
			const el = draw('fl', 'wind');
			expect(el.querySelectorAll('.ref')).toHaveLength(snap.bands.length);
			expect(refs(el)).toHaveLength(snap.bands.length);
			const ratio = draw('slr', 'none');
			expect(ratio.querySelectorAll('rect.zone:not(.ov)').length).toBeGreaterThanOrEqual(4);
			expect(ratio.querySelectorAll('.zonename').length).toBeGreaterThanOrEqual(4);
		});
	});

	it('the second metric comes off with its card, and its name swaps the two', async () => {
		prefs.setChartOverlay('temp');
		const { container } = render(ForecastChart, {
			props: { band, bands: snap.bands, units: 'imperial' }
		});
		const names = () => [...container.querySelectorAll('.key .name')].map((e) => e.textContent);
		expect(names()).toEqual(['Snow in', 'Temp °F']);
		// Its name leads the other way: snow goes to the right-hand scale.
		await fireEvent.click(screen.getByRole('button', { name: 'Swap Snow and Temp' }));
		expect(prefs.chartOverlay).toBe('precip');
		expect(container.querySelector('.mcard.on')!.textContent).toContain('Temperature');
		expect(names()).toEqual(['Temp °F', 'Snow in']);
		// Its own card takes it off; the chart keeps its metric.
		await fireEvent.click(container.querySelector('.mcard.ov')!);
		expect(prefs.chartOverlay).toBe('none');
		expect(container.querySelector('.mcard.on')!.textContent).toContain('Temperature');
		expect(names()).toEqual(['Temp °F']);
		expect(container.querySelector('.yaxis.right')!.classList.contains('ovaxis')).toBe(false);
		expect(container.querySelector('.mcard.ov')).toBeNull();
		// Shift+Enter on a card puts it on.
		const wind = [...container.querySelectorAll<HTMLElement>('.mcard')].find((b) =>
			b.textContent!.includes('Wind')
		)!;
		await fireEvent.keyDown(wind, { key: 'Enter', shiftKey: true });
		expect(prefs.chartOverlay).toBe('wind');
		// And off again.
		await fireEvent.keyDown(wind, { key: 'Enter', shiftKey: true });
		expect(prefs.chartOverlay).toBe('none');
	});

	it('a popup chart keeps to one metric', () => {
		prefs.setChartOverlay('temp');
		const { container } = render(ForecastChart, {
			props: { band, bands: snap.bands, units: 'imperial', embedded: true }
		});
		expect(container.querySelector('.ovline')).toBeNull();
		expect(container.querySelector('.mcard.ov')).toBeNull();
	});

	it('model agreement keeps marks in bounds', () => {
		const { container } = render(ModelAgreement, {
			props: { daily: snap.daily, models: snap.models, units: 'imperial', width: 360 }
		});
		expectMarksInside(container);
	});

	it('the model dot plot keeps marks in bounds, wide and narrow', () => {
		for (const width of [900, 340]) {
			const { container } = render(ModelDays, {
				props: { days: dayReads(snap.daily), models: snap.models, units: 'imperial', width }
			});
			expectMarksInside(container);
			// One range bar per day with an ensemble: every day when wide, ten on a phone.
			const bars = container.querySelectorAll('rect.band').length;
			expect(bars).toBeLessThanOrEqual(width < 520 ? 10 : snap.daily.length);
			cleanup();
		}
	});
});

it('empty states render without errors', () => {
	const t = render(TrendChart, { props: { runs: [], units: 'imperial', width: 300 } });
	expect(t.container.textContent).toContain('two or more runs');
});

describe('compare chart', () => {
	const locs = [
		{ id: 'whistler', name: 'Whistler', snap: snowy },
		{ id: 'crystal', name: 'Crystal Mountain', snap: dry },
		{ id: 'rainy', name: 'Heather–Maple / Rainy Pass', snap: rainy as unknown as Snapshot }
	];

	const VIEWS = ['together', 'stacked'] as const;

	it.each(
		COMPARE_RANGES.flatMap((r) => VIEWS.flatMap((v) => METRICS.map((m) => [m, r, v] as const)))
	)(
		'keeps every mark inside its plot: %s, %i days, %s, 1 to 3 locations',
		(metric, range, view) => {
			for (const band of ['base', 'summit'] as const) {
				const timeline = buildTimeline(locs, band, range);
				for (const on of [
					['whistler'],
					['whistler', null, 'rainy'],
					['crystal', 'whistler', 'rainy']
				]) {
					const cmp: Comparison = { locs: locs.map((l) => l.id), on, band, metric, range, view };
					for (const startMs of [null, Date.parse(timeline.slots[timeline.slots.length - 1].t)])
						for (const selected of [null, 'whistler']) {
							const win = windowFor(timeline.slots, range, startMs);
							const { container } = render(CompareChart, {
								props: {
									timeline,
									cmp,
									units: 'imperial',
									win,
									selected,
									hl: selected,
									onmetric: () => {}
								}
							});
							expectInViewBox(container);
							const drawn = on.filter(Boolean).length;
							expect(container.querySelectorAll('.plot g.lines')).toHaveLength(drawn);
							expect(container.querySelectorAll('.plot .tag')).toHaveLength(
								view === 'stacked' ? drawn : 0
							);
							cleanup();
						}
				}
			}
		}
	);

	const base: Comparison = {
		locs: locs.map((l) => l.id),
		on: ['whistler', 'crystal', 'rainy'],
		band: 'mid',
		metric: 'snow',
		range: 5,
		view: 'together'
	};
	const timeline = buildTimeline(locs, 'mid', 5);
	const win = windowFor(timeline.slots, 5, null);
	const show = (over: Partial<Comparison> = {}, props: Record<string, unknown> = {}) =>
		render(CompareChart, {
			props: {
				timeline,
				cmp: { ...base, ...over },
				units: 'imperial' as const,
				win,
				onmetric: () => {},
				...props
			}
		}).container;

	it('names units over the plot and leaves the axis to numbers, as the forecast chart does', () => {
		const keys: [Comparison['metric'], string][] = [
			['snow', 'Total in'],
			['temp', 'Temp °F'],
			['wind', 'Gusts mph'],
			['cloud', 'Cloud %'],
			['fl', 'Level ft'],
			['slr', 'Ratio']
		];
		for (const [metric, key] of keys) {
			const el = show({ metric });
			expect(el.querySelector('.key')?.textContent).toContain(key);
			const ticks = el.querySelectorAll('.yaxis.left span');
			expect(ticks.length).toBeGreaterThan(1);
			for (const tick of ticks) expect(tick.textContent).toMatch(/^-?[\d.,]+(k|°|:1)?$/);
			cleanup();
		}
	});

	it('draws snow as bars and a total for each location, on two scales', () => {
		const el = show();
		expect(el.querySelectorAll('.plot path.gbar')).toHaveLength(3);
		expect(el.querySelectorAll('.plot path.line')).toHaveLength(3);
		expect(el.querySelectorAll('.yaxis.right span').length).toBeGreaterThan(1);
	});

	it('draws the picked location in full, as its own forecast chart does', () => {
		const el = show({}, { selected: 'whistler', hl: 'whistler' });
		expect(el.querySelectorAll('.plot path.gbar')).toHaveLength(0);
		expect(el.querySelector('.plot path.b-snow')?.getAttribute('d')).toBeTruthy();
		expect(el.querySelectorAll('.plot g.lines.faded')).toHaveLength(2);
		cleanup();
		const wind = show({ metric: 'wind' }, { selected: 'whistler', hl: 'whistler' });
		expect(wind.querySelectorAll('.plot path.line2')).toHaveLength(1);
	});

	it('picking a location never moves the scale', () => {
		const ticks = (el: Element) => [...el.querySelectorAll('.yaxis span')].map((e) => e.outerHTML);
		for (const metric of METRICS) {
			const before = ticks(show({ metric }));
			cleanup();
			expect(ticks(show({ metric }, { selected: 'whistler', hl: 'whistler' })).map(bare)).toEqual(
				before.map(bare)
			);
			cleanup();
		}
	});
	const bare = (html: string) => html.replace(/ class="[^"]*"/, '');

	it('stacks a plot per location in the forecast’s own marks, each named', () => {
		const el = show({ view: 'stacked' });
		expect(el.querySelectorAll('.plot path.m-precip')).toHaveLength(3);
		expect(el.querySelectorAll('.plot path.b-snow')).toHaveLength(3);
		expect([...el.querySelectorAll('.plot .tag')].map((e) => e.textContent)).toEqual([
			'Whistler',
			'Crystal',
			'Heather–Maple'
		]);
	});

	it('reads the days at rest, then a time from the keys; Escape goes back', async () => {
		const el = show();
		const when = () => el.querySelector('.when')!.textContent;
		const days = when();
		const plot = el.querySelector('.plot')!;
		expect(el.querySelector('.cursor')).toBeNull();
		await fireEvent.keyDown(plot, { key: 'ArrowRight' });
		expect(when()).not.toBe(days);
		expect(el.querySelector('.cursor')).toBeTruthy();
		expect(el.querySelectorAll('.dot')).toHaveLength(3);
		// Shift and an arrow drag out a stretch.
		await fireEvent.keyDown(plot, { key: 'ArrowRight', shiftKey: true });
		expect(el.querySelector('.held')).toBeTruthy();
		await fireEvent.keyDown(plot, { key: 'Escape' });
		expect(when()).toBe(days);
		expect(el.querySelector('.held')).toBeNull();
	});

	it('holds a row, and a plot, for a location still loading', () => {
		const some = buildTimeline(locs.slice(0, 1), 'mid', 5);
		const el = show(
			{ on: ['whistler', 'crystal'], view: 'stacked' },
			{
				timeline: some,
				win: windowFor(some.slots, 5, null),
				others: [{ id: 'crystal', name: 'Crystal Mountain', slot: 1, note: 'Loading…' }]
			}
		);
		expect(el.querySelectorAll('.board tbody tr')).toHaveLength(4);
		expect(el.querySelector('tr.idle')?.textContent).toContain('Loading…');
		expect(el.querySelectorAll('.plot .tag')).toHaveLength(2);
		expect(el.querySelectorAll('.plot g.lines')).toHaveLength(1);
	});
});
