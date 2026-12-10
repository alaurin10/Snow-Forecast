// The Confidence tab's pieces, rendered from real snapshots (Whistler: snowy; Crystal: dry).
import { afterEach, describe, expect, it } from 'vitest';
import { tick } from 'svelte';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import whistler from '../fixtures/whistler.json';
import crystal from '../fixtures/crystal.json';
import type { Snapshot, TrendOut, VerificationOut } from '../types.gen';
import { expectMarksInside } from '../charts/__tests__/marks';
import { dayReads, windowRead } from '../confidence';
import ConfidenceTab from './ConfidenceTab.svelte';
import ConfidenceMeter from './ConfidenceMeter.svelte';
import WindowRange from './WindowRange.svelte';
import ModelSpread from './ModelSpread.svelte';
import DayStrip from './DayStrip.svelte';
import ChanceLadder from './ChanceLadder.svelte';
import ModelTable from './ModelTable.svelte';
import TrackRecord from './TrackRecord.svelte';

const snowy = whistler as unknown as Snapshot;
const dry = crystal as unknown as Snapshot;

afterEach(cleanup);

describe('confidence meter', () => {
	it('lights one bar per level and says the word', () => {
		for (const [level, bars, word] of [
			['high', 3, 'High'],
			['medium', 2, 'Medium'],
			['low', 1, 'Low'],
			[null, 0, 'Unknown']
		] as const) {
			const { container } = render(ConfidenceMeter, { level });
			expect(container.querySelectorAll('.bars i.on').length).toBe(bars);
			expect(container.textContent).toMatch(new RegExp(`${word}\\s+confidence`));
			cleanup();
		}
	});
	it('has a big answer and a bars-only size', () => {
		const hero = render(ConfidenceMeter, { level: 'medium', variant: 'hero' });
		expect(hero.container.querySelectorAll('.bars i.on').length).toBe(2);
		expect(hero.container.querySelector('strong')?.textContent).toBe('Medium');
		expect(hero.container.textContent).toMatch(/Medium\s+confidence/);
		cleanup();
		const bars = render(ConfidenceMeter, { level: 'low', variant: 'bars' });
		expect(bars.container.querySelectorAll('.bars i.on').length).toBe(1);
		expect(bars.container.textContent?.trim()).toBe('');
		expect(bars.container.querySelector('.meter')?.getAttribute('aria-hidden')).toBe('true');
	});
});

describe('window range', () => {
	it('draws the range and the expected total inside the line, with every number on it', () => {
		for (const width of [320, 520]) {
			const read = windowRead(snowy.bands[1], 'next5');
			const { container } = render(WindowRange, { read, max: read.hi!, units: 'imperial', width });
			expect(container.querySelectorAll('rect.band').length).toBe(1);
			expect(container.querySelectorAll('line.cons').length).toBe(1);
			// No model dots: those are in the details.
			expect(container.querySelectorAll('circle').length).toBe(0);
			const texts = [...container.querySelectorAll('text')].map((t) => t.textContent);
			expect(texts).toEqual(['9', '26', '21 in']);
			expectMarksInside(container);
			cleanup();
		}
	});
	it('names every number for a screen reader', () => {
		const read = windowRead(snowy.bands[1], 'next5');
		const { getByRole } = render(WindowRange, { read, max: 80, units: 'metric', width: 400 });
		expect(getByRole('img').getAttribute('aria-label')).toMatch(
			/^Next 5 days: about \d+ cm, 8 in 10 chance of \d+ to \d+ cm$/
		);
	});
	it('drops the ends when they round to the same amount', () => {
		const read = windowRead(dry.bands[1], 'next5');
		const tiny = { ...read, lo: 0, hi: 0.3, snow_cm: 0 };
		const { container } = render(WindowRange, { read: tiny, max: 10, units: 'metric', width: 300 });
		expect([...container.querySelectorAll('text')].map((t) => t.textContent)).toEqual(['0 cm']);
	});
});

describe('model spread', () => {
	it('puts every model on the line and says how they line up', () => {
		const read = windowRead(snowy.bands[1], 'next5');
		const { container } = render(ModelSpread, {
			read,
			max: 60,
			units: 'imperial',
			width: 360
		});
		expect(container.querySelectorAll('circle.dot').length).toBe(read.models.length);
		expect(container.querySelectorAll('.mlist li').length).toBe(read.models.length);
		expect(container.querySelector('svg')?.getAttribute('aria-label')).toMatch(/GFS \d+\.\d in/);
		expect(container.querySelector('.note')?.textContent).toMatch(
			/^The other three are within \d+–\d+ in; GEM is \d+ in lower\.$/
		);
		expectMarksInside(container);
	});
	it('gives the models’ spread when none stands apart', () => {
		const read = windowRead(snowy.bands[1], 'd6_10');
		const { container } = render(ModelSpread, { read, max: 160, units: 'metric', width: 360 });
		expect(container.querySelector('.note')?.textContent).toMatch(
			/^All three models fall between \d+ and \d+ cm, \d+ cm apart\.$/
		);
	});
});

describe('day strip', () => {
	it('shows the next ten days in two rows of five, each with its range and confidence', () => {
		const { container, getAllByRole } = render(DayStrip, {
			days: dayReads(snowy.daily),
			units: 'imperial'
		});
		expect(getAllByRole('heading').map((h) => h.textContent)).toEqual(['Next 5 days', 'Days 6–10']);
		const items = container.querySelectorAll('li');
		expect(items.length).toBe(10);
		expect(items[0].querySelector('.wd')?.textContent).toBe('Today');
		// Each day is read out whole: amount, likely range, confidence.
		expect(items[2].querySelector('.sr-only')?.textContent).toMatch(
			/^\d+\.\d in, likely \d+\.\d to \d+\.\d in, (High|Medium|Low) confidence$/
		);
		expect(container.querySelectorAll('.cap').length).toBe(10);
		expect(container.querySelectorAll('.dot').length).toBe(10);
	});
});

describe('chance ladder', () => {
	it('gives the share of members at or above each amount', () => {
		const { container } = render(ChanceLadder, {
			next5: [0, 10, 20, 40],
			d6_10: [],
			units: 'metric'
		});
		const rows = [...container.querySelectorAll('tbody tr')].map((tr) =>
			tr.textContent?.replace(/\s+/g, ' ').trim()
		);
		expect(rows).toEqual([
			'2 cm 75%–',
			'5 cm 75%–',
			'15 cm 50%–',
			'30 cm 25%–',
			'45 cm 0%–',
			'60 cm 0%–'
		]);
	});
	it('uses round inches, and says when there is no ensemble', () => {
		const a = render(ChanceLadder, { next5: [30.48], d6_10: [2.54], units: 'imperial' });
		expect(a.container.querySelector('tbody tr:nth-child(4)')?.textContent).toMatch(
			/12 in\s*100%\s*0%/
		);
		cleanup();
		const b = render(ChanceLadder, { next5: [], d6_10: [], units: 'imperial' });
		expect(b.container.textContent).toMatch(/No ensemble data/);
	});
});

describe('model table', () => {
	it('has a row per model, the range above and the median below', () => {
		const days = dayReads(snowy.daily);
		const { container, getByText } = render(ModelTable, {
			days,
			models: snowy.models,
			units: 'imperial'
		});
		// Label, every day (16 since milestone 4B; the fixture's run has 16), total.
		expect(container.querySelectorAll('thead th').length).toBe(days.length + 2);
		expect(days.length).toBe(16);
		expect(getByText('10-day total')).toBeTruthy();
		expect(getByText('Ensembles 10–90%')).toBeTruthy();
		expect(getByText('Models’ median')).toBeTruthy();
		expect(getByText('GFS')).toBeTruthy();
		// A model that stops before day ten has no total.
		const icon = getByText('ICON').closest('tr')!;
		expect(icon.querySelector('td.tot')?.textContent).toBe('–');
		const gfs = getByText('GFS').closest('tr')!;
		expect(gfs.querySelector('td.tot')?.textContent).toMatch(/^\d+\.\d$/);
		expect(gfs.querySelectorAll('.heat').length).toBeGreaterThanOrEqual(15);
	});
});

const scores: VerificationOut = {
	location_id: 'whistler',
	station: 'x',
	station_name: 'Callaghan Creek',
	station_elev_m: 1040,
	band_elev_m: 1850,
	since: '2026-10-05',
	n_days: 30,
	ready: true,
	needs_days: 0,
	headline: 'cons_slr',
	rows: [
		{ source: 'cons', n: 30, bias_cm: -2.5, mae_cm: 3.5, hits: 2, misses: 1, false_alarms: 0 },
		{ source: 'cons_slr', n: 30, bias_cm: 1.2, mae_cm: 2.1, hits: 3, misses: 0, false_alarms: 1 },
		{
			source: 'ecmwf_ifs025',
			n: 30,
			bias_cm: -0.01,
			mae_cm: 1.6,
			hits: 3,
			misses: 0,
			false_alarms: 0
		},
		{ source: 'gfs_seamless', n: 3, bias_cm: 0, mae_cm: 0.1, hits: 0, misses: 0, false_alarms: 0 }
	],
	pairs: []
};

describe('track record', () => {
	const history = [
		{
			model: 'gfs_seamless',
			n_days: 933,
			n_wet: 684,
			n_run: 20,
			bias: 0.53,
			mae_mm: 7.6,
			hit_rate: 0.49,
			factor: 1.6,
			weight: 0.99,
			first_day: '2021-11-01',
			last_day: '2026-11-26'
		},
		{
			model: 'gfs_global',
			n_days: 780,
			n_wet: 593,
			n_run: 20,
			bias: 0.98,
			mae_mm: 6.8,
			hit_rate: 0.74,
			factor: 1.02,
			weight: 1.02,
			first_day: '2021-11-01',
			last_day: '2026-11-26'
		}
	];
	it('shows past winters from day one, until the scorecard is ready', () => {
		const data = {
			...scores,
			ready: false,
			n_days: 2,
			needs_days: 5,
			history,
			calibration: 'score' as const
		};
		const { container, getByText } = render(TrackRecord, { data, units: 'metric' });
		expect(getByText('Past winters')).toBeTruthy();
		const text = container.textContent?.replace(/\s+/g, ' ') ?? '';
		expect(text).toMatch(/From past seasons, short-range model data/);
		expect(text).toMatch(/since Nov 1 2021/);
		const row = getByText('GFS, first 2 days').closest('tr')!;
		expect([...row.querySelectorAll('td')].map((td) => td.textContent?.trim())).toEqual([
			'47% low',
			'7.6',
			'49%',
			'×0.99',
			'684'
		]);
		expect(getByText('GFS, from day 3').closest('tr')?.textContent).toMatch(/about right/);
		expect(text).toMatch(/is scored next to the app's own/);
	});
	it('folds past winters away once live scores are ready', () => {
		const { container } = render(TrackRecord, {
			data: { ...scores, history, calibration: 'apply' as const },
			units: 'metric'
		});
		const details = container.querySelector('details.how');
		expect(details?.querySelector('summary')?.textContent).toBe(
			'Past winters (short-range model data)'
		);
		expect(details?.textContent).toMatch(/The app's snow totals use a consensus corrected/);
		expect(container.textContent).not.toMatch(/^Past winters$/m);
	});
	it('says nothing of past winters before calibration', () => {
		const { container } = render(TrackRecord, {
			data: { ...scores, ready: false },
			units: 'metric'
		});
		expect(container.textContent).not.toMatch(/Past winters/);
	});
	it('sums up the app’s own forecast and names the closest source', () => {
		const { container, getByText } = render(TrackRecord, { data: scores, units: 'metric' });
		expect(container.querySelector('.lede')?.textContent).toBe(
			'Day to day, the app’s forecast misses by 2 cm on average and runs 1 cm high. ECMWF has been closest (2 cm).'
		);
		// GFS has too few days to be called closest, whatever its score.
		expect(container.querySelectorAll('.bar i.best').length).toBe(1);
		expect(getByText('ECMWF').closest('tr')?.querySelector('.best')).toBeTruthy();
		const row = getByText('Consensus (temperature-based depth) · the app’s totals');
		expect(row.closest('tr')?.classList.contains('hl')).toBe(true);
		expect(container.textContent).toMatch(/temperature-based depth is closer/);
	});
	it('scores precipitation against the gauge and says which days the depth left out', () => {
		const data = {
			...scores,
			n_water_days: 30,
			skipped_warm: 3,
			water_rows: [
				{ source: 'cons', n: 30, bias_mm: 2.5, mae_mm: 4, hits: 2, misses: 1, false_alarms: 2 },
				{
					source: 'gfs_seamless',
					n: 30,
					bias_mm: 6,
					mae_mm: 7,
					hits: 1,
					misses: 1,
					false_alarms: 4
				}
			]
		};
		const { container, getByText } = render(TrackRecord, { data, units: 'metric' });
		const ledes = [...container.querySelectorAll('.lede')].map((p) => p.textContent);
		expect(ledes[1]).toBe(
			'Against the gauge, the consensus’s precipitation misses by 4.0 mm a day on average and runs 2.5 mm high.'
		);
		const row = getByText('Consensus at mid-mountain').closest('tr')!;
		expect(row.classList.contains('hl')).toBe(true);
		expect(row.querySelector('.best')).toBeTruthy();
		expect([...row.querySelectorAll('td')].map((td) => td.textContent?.trim())).toEqual([
			'4.0',
			'+2.5',
			'2 / 1 / 2',
			'30'
		]);
		expect(container.textContent?.replace(/\s+/g, ' ')).toMatch(
			/3 days with no snowpack or above freezing all day are left out/
		);
	});

	it('sums up the precipitation forecast at the station once it has a week', () => {
		const data = {
			...scores,
			n_water_days: 9,
			water_rows: [
				{ source: 'cons', n: 9, bias_mm: 6, mae_mm: 7, hits: 0, misses: 0, false_alarms: 2 },
				{ source: 'stn_cons', n: 8, bias_mm: -0.4, mae_mm: 3, hits: 0, misses: 0, false_alarms: 0 }
			]
		};
		const { container, getByText } = render(TrackRecord, { data, units: 'metric' });
		const ledes = [...container.querySelectorAll('.lede')].map((p) => p.textContent);
		expect(ledes[1]).toBe(
			'Against the gauge, the precipitation forecast for the station’s own elevation misses by 3.0 mm a day on average with no lean either way.'
		);
		const row = getByText('Consensus at the station’s elevation').closest('tr')!;
		expect(row.classList.contains('hl')).toBe(true);
		expect(getByText('Consensus at mid-mountain').closest('tr')!.classList.contains('hl')).toBe(
			false
		);
	});

	it('never shows a signed zero', () => {
		const { getByText } = render(TrackRecord, { data: scores, units: 'imperial' });
		const cells = [...getByText('ECMWF').closest('tr')!.querySelectorAll('td')];
		expect(cells[1].textContent).toBe('0.0');
	});
	it('waits for a week of forecasts, and says when it cannot load', () => {
		const a = render(TrackRecord, {
			data: { ...scores, ready: false, n_days: 3, needs_days: 4, rows: [] },
			units: 'imperial'
		});
		expect(a.getByText(/fills in after about a week/)).toBeTruthy();
		cleanup();
		const b = render(TrackRecord, { data: null, units: 'imperial', load: 'error' });
		expect(b.getByRole('alert')).toBeTruthy();
	});
});

const trend: TrendOut = {
	location_id: 'whistler',
	runs: [
		{
			run_id: 1,
			issued_at: '2026-11-03T03:30:00+00:00',
			next5_cm: 30,
			daily: { '2026-11-04': 10, '2026-11-05': 20 }
		},
		{
			run_id: 2,
			issued_at: '2026-11-04T21:30:00+00:00',
			next5_cm: 45,
			daily: { '2026-11-04': 15, '2026-11-05': 30 }
		}
	]
};

const tab = (props: Partial<Record<string, unknown>> = {}) =>
	render(ConfidenceTab, {
		snap: snowy,
		band: snowy.bands[1],
		trend,
		scores,
		units: 'imperial',
		width: 380,
		...props
	});

/** Open a folded detail by its title. */
async function unfold(container: HTMLElement, title: string) {
	const summary = [...container.querySelectorAll('details.fold > summary')].find(
		(s) => s.querySelector('.ftitle')?.textContent === title
	) as HTMLElement;
	expect(summary, title).toBeTruthy();
	await fireEvent.click(summary);
	expect((summary.parentElement as HTMLDetailsElement).open).toBe(true);
	// The browser fires "toggle" a task later; the detail draws on it.
	await new Promise((resolve) => setTimeout(resolve, 0));
	await tick();
}

describe('confidence tab', () => {
	it('answers first: each window’s confidence, a sentence and its likely range', () => {
		const { container, getByRole } = tab();
		for (const title of ['How sure is this forecast?', 'Day by day', 'The details'])
			expect(getByRole('heading', { name: title })).toBeTruthy();
		const text = container.textContent?.replace(/\s+/g, ' ') ?? '';
		expect(text).toMatch(
			/Medium confidence Expect about 21 in\. Three of the four models agree; GEM has much less\./
		);
		expect(text).toMatch(/Low confidence Expect about 22 in\. How much is uncertain/);
		// The bar carries the range; no caption repeats it.
		expect(text).not.toMatch(/8 in 10 chance/);
		expectMarksInside(container);
	});

	it('folds the details away, each saying what it found', () => {
		const { container } = tab();
		const rows = [...container.querySelectorAll('details.fold > summary')].map((s) => [
			s.querySelector('.ftitle')?.textContent,
			s.querySelector('.fsum')?.textContent
		]);
		expect(rows).toEqual([
			['What each model says', 'GEM 9 in; the other three 21–23 in'],
			['Chance of at least…', '12 in or more: 81% in the next 5 days'],
			['How the forecast has moved', expect.stringMatching(/^Up 5\.9 in since /)],
			['Track record here', 'Misses by 0.8 in a day on average']
		]);
		// Closed, nothing inside is drawn.
		expect(container.querySelectorAll('.fbody').length).toBe(0);
	});

	it('opens each detail with its charts and tables in bounds', async () => {
		const { container, getByText } = tab();
		await unfold(container, 'What each model says');
		expect(getByText('Each model, day by day')).toBeTruthy();
		expect(container.querySelectorAll('circle.dot').length).toBeGreaterThan(0);
		await unfold(container, 'Chance of at least…');
		expect(getByText('The share of ensemble members with at least that much.')).toBeTruthy();
		await unfold(container, 'How the forecast has moved');
		expect(container.textContent).toMatch(/Up 5\.9 in since 1 run ago/);
		await unfold(container, 'Track record here');
		expect(container.textContent).toMatch(/Day to day, the app’s forecast misses by/);
		expectMarksInside(container);
	});

	it('leaves out the trend and the scorecard for a spot (no history)', () => {
		const { container, getByRole } = tab({ trend: null, scores: null, history: false });
		expect(getByRole('heading', { name: 'How sure is this forecast?' })).toBeTruthy();
		const titles = [...container.querySelectorAll('.ftitle')].map((t) => t.textContent);
		expect(titles).toEqual(['What each model says', 'Chance of at least…']);
	});

	it('switches the model chart between each day and the running total', async () => {
		const { getByRole, container } = tab({ trend: null, scores: null });
		await unfold(container, 'What each model says');
		expect(container.textContent).toMatch(/Each day, model by model/);
		await fireEvent.click(getByRole('button', { name: 'Running total' }));
		expect(container.textContent).toMatch(/Do the models agree\?/);
		expect(getByRole('button', { name: 'Running total' }).getAttribute('aria-pressed')).toBe(
			'true'
		);
		expectMarksInside(container);
	});

	it('is sure about a dry forecast, and follows the chosen elevation', () => {
		const { container } = tab({ snap: dry, band: dry.bands[2], trend: null, scores: null });
		expect(container.textContent).toMatch(/High\s+confidence/);
		expect(container.textContent).toMatch(/Little or no snow, and the models agree on that/);
		expect(container.textContent).toMatch(new RegExp(`At ${dry.bands[2].label} `));
		// An estimated range is marked in its slot, which is kept (hidden) otherwise.
		const est = [...container.querySelectorAll('.est')];
		expect(est.some((e) => e.classList.contains('on'))).toBe(true);
		expect(est.find((e) => e.classList.contains('on'))!.getAttribute('title')).toBe(
			'Range estimated from the mid-mountain ensemble'
		);
	});

	it('says what it’s waiting for in the folded rows', () => {
		const { container } = tab({ trend: null, scores: null, scoresLoad: 'loading' });
		const sums = [...container.querySelectorAll('.fsum')].map((s) => s.textContent);
		expect(sums.slice(2)).toEqual(['Shows once there are two or more runs', 'Loading…']);
	});
});
