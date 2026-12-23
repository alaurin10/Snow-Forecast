import { describe, expect, it } from 'vitest';
import whistler from './fixtures/whistler.json';
import crystal from './fixtures/crystal.json';
import rainy from './fixtures/rainy.json';
import type { Snapshot } from './types.gen';
import {
	addGroup,
	addLocation,
	align,
	boardRows,
	buildTimeline,
	daysSummary,
	rankOrder,
	rankValue,
	chartAxes,
	chartLines,
	lineValues,
	summaryText,
	tickText,
	clean,
	cleanName,
	dayCells,
	dayStart,
	dayStarts,
	windowSpan,
	emptyComparison,
	findGroup,
	fromQuery,
	levelSide,
	hoursAhead,
	MAX_GROUPS,
	moveGroup,
	pickBand,
	readGroups,
	removeGroup,
	removeLocation,
	renameGroup,
	restoreGroup,
	stepValue,
	summarizeSteps,
	windowTotals,
	toQuery,
	updateGroup,
	windowDays,
	windowFor,
	type Comparison,
	type Group
} from './compare';
import { buildSteps } from './charts/forecast';
import { dateOf } from './time';

const W = whistler as unknown as Snapshot;
const C = crystal as unknown as Snapshot;
const R = rainy as unknown as Snapshot;

const cmp = (locs: string[], on?: (string | null)[]): Comparison => ({
	...emptyComparison(),
	locs,
	on: on ?? locs.slice(0, 4)
});

describe('editing a comparison', () => {
	it('gives each location its own colour, and holds at most four, never one twice', () => {
		let c = emptyComparison();
		for (const id of ['a', 'b', 'c', 'd', 'e', 'a']) c = addLocation(c, id);
		expect(c.locs).toEqual(['a', 'b', 'c', 'd']);
		expect(c.on).toEqual(['a', 'b', 'c', 'd']);
	});

	it('removing a location frees its colour; the others keep theirs', () => {
		const c = removeLocation(cmp(['a', 'b', 'c']), 'c');
		expect(c.locs).toEqual(['a', 'b']);
		expect(c.on).toEqual(['a', 'b']);
		const gap = removeLocation(cmp(['a', 'b', 'c']), 'b');
		expect(gap.on).toEqual(['a', null, 'c']);
		// A new location takes the free colour in the middle, not the next one along.
		expect(addLocation(gap, 'd').on).toEqual(['a', 'd', 'c']);
	});
});

describe('the URL', () => {
	it('round-trips a comparison and its group name', () => {
		const c: Comparison = {
			locs: ['rainy', 'crystal', 'whistler'],
			on: ['rainy', 'whistler', null, 'crystal'],
			band: 'summit',
			metric: 'fl',
			range: 10,
			view: 'stacked'
		};
		const q = toQuery(c, 'Washington touring');
		const back = fromQuery(new URLSearchParams(q));
		expect(back?.cmp).toEqual(c);
		expect(back?.name).toBe('Washington touring');
		expect(q).toContain('loc=rainy,crystal,whistler');
	});

	it('opens links from before the view existed on one plot, and leaves the view out then', () => {
		const old = fromQuery(new URLSearchParams('loc=a,b&on=a,b&band=mid&metric=snow&range=5'))!;
		expect(old.cmp.view).toBe('together');
		expect(toQuery(old.cmp)).not.toContain('view');
		expect(fromQuery(new URLSearchParams('loc=a&view=sideways'))!.cmp.view).toBe('together');
		// Groups saved then, too.
		const saved = JSON.stringify([{ name: 'A', locs: ['a'], on: ['a'] }]);
		expect(readGroups(saved)[0].view).toBe('together');
	});

	it('is null without locations, and an empty comparison with an empty list', () => {
		expect(fromQuery(new URLSearchParams('band=mid'))).toBeNull();
		expect(fromQuery(new URLSearchParams('loc='))?.cmp.locs).toEqual([]);
	});

	it('drops unknown ids, repeats and bad values, and colours every location', () => {
		const known = new Set(['a', 'b', 'c']);
		const got = fromQuery(
			new URLSearchParams('loc=a,zz,a,b,c&on=a,a,,b&band=top&metric=x&range=7'),
			known
		)!;
		expect(got.cmp.locs).toEqual(['a', 'b', 'c']);
		expect(got.cmp.on).toEqual(['a', 'c', null, 'b']);
		expect(got.cmp.band).toBe('mid');
		expect(got.cmp.metric).toBe('snow');
		// Any whole number of days from 1 to 15 (the timeline's handles stretch the window).
		expect(got.cmp.range).toBe(7);
		for (const bad of ['0', '16', '2.5', 'x'])
			expect(fromQuery(new URLSearchParams(`loc=a&range=${bad}`))!.cmp.range).toBe(5);
	});

	it('keeps the first four when the link says nothing about colours', () => {
		const got = fromQuery(new URLSearchParams('loc=a,b,c,d,e'))!;
		expect(got.cmp.locs).toEqual(['a', 'b', 'c', 'd']);
		expect(got.cmp.on).toEqual(['a', 'b', 'c', 'd']);
	});

	it('opens an old eight-location link with the four it drew', () => {
		const got = fromQuery(new URLSearchParams('loc=a,b,c,d,e,f,g,h&on=f,,b,h'))!;
		expect(got.cmp.locs).toEqual(['a', 'b', 'f', 'h']);
		expect(got.cmp.on).toEqual(['f', 'a', 'b', 'h']);
	});

	it('rejects ids that could break out of the URL', () => {
		expect(clean({ locs: ['ok', '../x', 'a b', '<b>'] }).locs).toEqual(['ok']);
	});
});

describe('groups', () => {
	const g = (name: string): Group => ({ ...cmp(['a']), name });

	it('cleans names and refuses empty or repeated ones (any case)', () => {
		expect(cleanName('  Washington   touring ')).toBe('Washington touring');
		expect(cleanName('   ')).toBeNull();
		expect(cleanName('x'.repeat(60))).toHaveLength(40);
		expect(addGroup([], ' ', cmp(['a'])).error).toBe('name');
		expect(addGroup([g('Touring')], 'touring', cmp(['a'])).error).toBe('exists');
	});

	it('stops at 20 groups', () => {
		const many = Array.from({ length: MAX_GROUPS }, (_, i) => g(`G${i}`));
		expect(addGroup(many, 'One more', cmp(['a'])).error).toBe('full');
	});

	it('keeps an open group’s changes under its own name', () => {
		const groups = updateGroup([g('Touring')], 'touring', { ...cmp(['a', 'b']), band: 'summit' });
		expect(groups[0]).toMatchObject({ name: 'Touring', locs: ['a', 'b'], band: 'summit' });
	});

	it('renames, refusing a name another group has', () => {
		const groups = [g('A'), g('B')];
		expect(renameGroup(groups, 'A', 'B').error).toBe('exists');
		expect(renameGroup(groups, 'A', 'a').groups.map((x) => x.name)).toEqual(['a', 'B']);
	});

	it('removes a group and puts it back where it was', () => {
		const groups = [g('A'), g('B'), g('C')];
		const r = removeGroup(groups, 'b');
		expect(r.groups.map((x) => x.name)).toEqual(['A', 'C']);
		expect(restoreGroup(r.groups, r.removed!).map((x) => x.name)).toEqual(['A', 'B', 'C']);
	});

	it('reorders', () => {
		expect(moveGroup([g('A'), g('B')], 'B', -1).map((x) => x.name)).toEqual(['B', 'A']);
	});

	it('reads back what was saved, and survives bad or old data', () => {
		const saved = JSON.stringify([
			{
				name: 'Touring',
				locs: ['rainy', 'crystal'],
				on: ['rainy'],
				band: 'summit',
				metric: 'snow',
				range: 10
			},
			{ name: 'touring', locs: ['x'] },
			{ name: '', locs: ['x'] },
			null,
			'junk',
			{ name: 'Old', locs: ['a', 'a', 'b'], band: 'peak' }
		]);
		const groups = readGroups(saved);
		expect(groups.map((x) => x.name)).toEqual(['Touring', 'Old']);
		expect(findGroup(groups, 'TOURING')?.range).toBe(10);
		expect(groups[1]).toMatchObject({ locs: ['a', 'b'], on: ['a', 'b'], band: 'mid' });
		expect(readGroups('{not json')).toEqual([]);
		expect(readGroups('{"a":1}')).toEqual([]);
		expect(readGroups(null)).toEqual([]);
	});
});

describe('one timeline for every location', () => {
	const locs = [
		{ id: 'crystal', name: 'Crystal', snap: C },
		{ id: 'whistler', name: 'Whistler', snap: W },
		{ id: 'rainy', name: 'Rainy', snap: R }
	];

	it('knows Whistler’s clock is an hour ahead of Crystal’s here', () => {
		const t = buildTimeline(locs, 'summit', 5);
		const off = Object.fromEntries(t.tracks.map((x) => [x.id, x.offset]));
		expect(off).toEqual({ crystal: '-08:00', whistler: '-07:00', rainy: '-08:00' });
		expect(hoursAhead(off.whistler, off.crystal)).toBe(1);
	});

	it('lines up 6-hour steps an hour apart, one step per slot, in time order', () => {
		const t = buildTimeline(locs, 'summit', 5);
		const wh = t.tracks.find((x) => x.id === 'whistler')!;
		const placed = wh.steps.filter((s) => s !== null);
		expect(placed.length).toBeGreaterThan(t.slots.length - 3);
		t.slots.forEach((slot, k) => {
			const s = wh.steps[k];
			if (!s) return;
			// Within half a step of the slot (an hour here).
			expect(Math.abs(Date.parse(s.t) - Date.parse(slot.t))).toBeLessThan(3 * 3600e3);
		});
		const times = placed.map((s) => Date.parse(s!.t));
		expect(new Set(times).size).toBe(times.length);
		expect([...times].sort((a, b) => a - b)).toEqual(times);
	});

	it('lines up hourly steps exactly by time', () => {
		const t = buildTimeline(locs, 'mid', 1);
		const wh = t.tracks.find((x) => x.id === 'whistler')!;
		t.slots.forEach((slot, k) => {
			if (wh.steps[k]) expect(Date.parse(wh.steps[k]!.t)).toBe(Date.parse(slot.t));
		});
	});

	it('lines up day and night halves by the location’s own date', () => {
		const t = buildTimeline(locs, 'mid', 10);
		const wh = t.tracks.find((x) => x.id === 'whistler')!;
		t.slots.forEach((slot, k) => {
			const s = wh.steps[k];
			if (!s) return;
			expect(dateOf(s.t)).toBe(dateOf(slot.t));
			expect(s.night).toBe(slot.night);
		});
	});

	it('takes the slots from the freshest forecast', () => {
		const older = { ...W, generated_at: '2026-11-04T09:00:00+00:00' };
		const t = buildTimeline(
			[
				{ id: 'whistler', name: 'Whistler', snap: older },
				{ id: 'crystal', name: 'Crystal', snap: C }
			],
			'mid',
			3
		);
		expect(t.ref?.id).toBe('crystal');
	});

	it('reads times on the viewer’s clock: the location there, or nearest it', () => {
		const newer = { ...W, generated_at: '2099-01-01T00:00:00+00:00' };
		const locs = [
			{ id: 'whistler', name: 'Whistler', snap: newer },
			{ id: 'crystal', name: 'Crystal', snap: C }
		];
		// Whistler is UTC−7 here and Crystal UTC−8.
		expect(buildTimeline(locs, 'mid', 3, -480).ref?.id).toBe('crystal');
		expect(buildTimeline(locs, 'mid', 3, -420).ref?.id).toBe('whistler');
		expect(buildTimeline(locs, 'mid', 3, -600).ref?.id).toBe('crystal');
		expect(buildTimeline(locs, 'mid', 3, 60).ref?.id).toBe('whistler');
		expect(buildTimeline(locs, 'mid', 3).ref?.id).toBe('whistler');
	});

	it('leaves gaps rather than shifting a step that has no partner', () => {
		const slots = buildSteps(C.bands[1].hourly, 3, true);
		// A location whose data starts a day late.
		const late = slots.slice(8);
		const got = align(slots, late);
		expect(got.slice(0, 8).every((s) => s === null)).toBe(true);
		expect(got[8]).toBe(late[0]);
	});

	it('falls back to mid when a band is missing', () => {
		const one = { ...C, bands: [C.bands[0], C.bands[1]] } as Snapshot;
		expect(pickBand(one, 'summit').band).toBe('mid');
	});

	it('has the reference location’s days, at most 10', () => {
		const t = buildTimeline(locs, 'mid', 5);
		expect(t.dates.length).toBeGreaterThan(5);
		expect(t.dates.length).toBeLessThanOrEqual(10);
		expect(t.dates[0]).toBe(dateOf(C.bands[1].hourly.t[0]));
	});

	it('draws snow as the running total, wind as gusts', () => {
		const st = buildSteps(W.bands[2].hourly, 5, true)[3];
		expect(stepValue(st, 'snow')).toBe(st.cum);
		expect(stepValue(st, 'wind')).toBe(st.gust);
		expect(stepValue(null, 'temp')).toBeNull();
	});
});

describe('the window and the days', () => {
	const t = buildTimeline([{ id: 'crystal', name: 'Crystal', snap: C }], 'mid', 3);

	it('starts now, moves by day, and stays inside the data', () => {
		const w0 = windowFor(t.slots, 3, null);
		expect(w0.off).toBe(0);
		expect(w0.n).toBe(24);
		const start = dayStart(t.slots, t.dates, 2);
		const w = windowFor(t.slots, 3, start);
		expect(dateOf(t.slots[w.off].t)).toBe(t.dates[2]);
		expect(windowDays(t.slots, w, t.dates).from).toBe(2);
		expect(windowFor(t.slots, 3, Date.parse('2030-01-01')).off).toBe(w0.maxOff);
	});

	it('places the window on the timeline in days, fractions included', () => {
		const starts = dayStarts(t.ref!.band.hourly.t, t.dates);
		expect(starts[0]).toBe(Date.parse(t.ref!.band.hourly.t[0]));
		expect(new Date(starts[1]).toISOString()).toMatch(/T08:00:00/); // midnight, UTC−8
		const now = windowSpan(t.slots, windowFor(t.slots, 3, null), starts);
		expect(now.from).toBe(0);
		// Today's column is only what's left of today (from 1 PM here), so 72 hours from
		// now end part-way through the fourth column.
		expect(now.to).toBeGreaterThan(3);
		expect(now.to).toBeLessThan(4);
		const later = windowSpan(t.slots, windowFor(t.slots, 3, dayStart(t.slots, t.dates, 2)), starts);
		expect(later.from).toBeCloseTo(2, 5);
		expect(later.to - later.from).toBeCloseTo(3, 5);
		const end = windowFor(t.slots, 3, Date.parse('2030-01-01'));
		expect(windowSpan(t.slots, end, starts).to).toBe(t.dates.length);
	});

	it('adds up each day like the Calendar', () => {
		const band = C.bands[1];
		const cells = dayCells(band, t.dates);
		const d0 = t.dates[0];
		const snow = band.periods
			.filter((p) => p.date === d0)
			.reduce((a, p) => a + (p.snow_cm ?? 0), 0);
		expect(cells[0].snow).toBeCloseTo(snow, 6);
		expect(cells[1].flMin).toBe(
			Math.min(
				...band.hourly.t
					.map((x, i) => (dateOf(x) === t.dates[1] ? band.hourly.fl_m[i] : null))
					.filter((v): v is number => v !== null)
			)
		);
		expect(dayCells(band, ['1999-01-01'])[0].has).toBe(false);
	});

	it('sums the window from the steps the chart draws, so a row and its line agree', () => {
		const wt = buildTimeline([{ id: 'whistler', name: 'Whistler', snap: W }], 'summit', 5);
		const w = windowFor(wt.slots, 5, null);
		const inView = wt.tracks[0].steps.slice(w.off, w.off + w.n);
		const run = windowTotals(inView);
		const s = summarizeSteps(inView);
		expect(s.snow).toBeCloseTo(run[run.length - 1]!, 6);
		expect(s.gust).toBe(Math.max(...inView.map((x) => x!.gust!)));
		expect(windowTotals([null, inView[0]])[0]).toBeNull();
	});
});

describe('the snow level against a location', () => {
	it('says snow below, near the snow line within 150 m, too warm above it', () => {
		expect(levelSide(1500, 2000)).toEqual({ diff: -500, word: 'snow' });
		expect(levelSide(1900, 2000)?.word).toBe('near');
		expect(levelSide(2150, 2000)?.word).toBe('near');
		expect(levelSide(2400, 2000)?.word).toBe('warm');
		expect(levelSide(null, 2000)).toBeNull();
	});

	it('is what the snow level metric draws, the freezing level where there is none', () => {
		const st = buildSteps(W.bands[1].hourly, 5)[0];
		expect(stepValue(st, 'fl')).toBe(st.snowLevel);
		expect(stepValue({ ...st, snowLevel: null }, 'fl')).toBe(st.fl);
	});
});

describe('what the chart draws', () => {
	const t = buildTimeline(
		[
			{ id: 'whistler', name: 'Whistler', snap: W },
			{ id: 'crystal', name: 'Crystal', snap: C }
		],
		'summit',
		5
	);
	const cmp: Comparison = {
		...emptyComparison(),
		locs: ['crystal'],
		on: [null, 'crystal']
	};

	it('draws each location in its own colour, only those in the comparison', () => {
		expect(chartLines(t, cmp).map((l) => [l.slot, l.track.id])).toEqual([[1, 'crystal']]);
	});

	it('runs snow as a total from the window’s start, in the viewer’s units', () => {
		const w = windowFor(t.slots, 5, null);
		const wh = t.tracks.find((x) => x.id === 'whistler')!;
		const inches = lineValues(wh, 'snow', w, 'imperial');
		const cm = lineValues(wh, 'snow', w, 'metric');
		const last = (xs: (number | null)[]) => xs.filter((v) => v !== null).at(-1)!;
		expect(last(inches)).toBeCloseTo(last(cm) / 2.54, 6);
		expect(last(cm)).toBeCloseTo(summarizeSteps(wh.steps.slice(w.off, w.off + w.n)).snow, 6);
	});

	it('scales freezing level to take in each location’s elevation', () => {
		const w = windowFor(t.slots, 5, null);
		const ax = chartAxes(t.tracks, 'fl', w, 'metric').left;
		for (const tr of t.tracks) {
			expect(ax.min).toBeLessThanOrEqual(tr.band.elev_m);
			expect(ax.max).toBeGreaterThanOrEqual(tr.band.elev_m);
		}
		expect(chartAxes(t.tracks, 'cloud', w, 'metric').left).toEqual({
			min: 0,
			max: 100,
			ticks: [0, 25, 50, 75, 100]
		});
	});

	it('words ticks and summaries in the viewer’s units', () => {
		// Numbers only: the key row above the plot gives the units.
		expect(tickText(7500, 'fl', 'imperial')).toBe('7.5k');
		expect(tickText(0, 'fl', 'imperial')).toBe('0');
		expect(tickText(1500, 'fl', 'metric')).toBe('1,500');
		expect(tickText(50, 'cloud', 'metric')).toBe('50');
		const s = summarizeSteps(t.tracks[0].steps.slice(0, 20));
		expect(summaryText(s, 'snow', 'imperial')).toMatch(/^\d+\.\d in$/);
		expect(summaryText(s, 'snow', 'imperial', true)).toMatch(/^\d+\.\d$/);
		expect(summaryText(s, 'temp', 'imperial')).toMatch(/^-?\d+°\/-?\d+°$/);
		expect(summaryText(null, 'wind', 'metric')).toBe('');
	});
});

describe('snow totals: from now or from the first day shown', () => {
	const t = buildTimeline([{ id: 'whistler', name: 'Whistler', snap: W }], 'summit', 3);
	const wh = t.tracks[0];
	const later = windowFor(t.slots, 3, dayStart(t.slots, t.dates, 3));
	const last = (xs: (number | null)[]) => xs.filter((v) => v !== null).at(-1)!;

	it('agree while the window starts now', () => {
		const now = windowFor(t.slots, 3, null);
		expect(last(lineValues(wh, 'snow', now, 'metric', 'run'))).toBeCloseTo(
			last(lineValues(wh, 'snow', now, 'metric', 'window')),
			6
		);
	});

	it('differ once it moves: from now keeps counting, the window starts at its first step', () => {
		const run = lineValues(wh, 'snow', later, 'metric', 'run');
		const win = lineValues(wh, 'snow', later, 'metric', 'window');
		const inView = wh.steps.slice(later.off, later.off + later.n);
		expect(last(win)).toBeCloseTo(summarizeSteps(inView).snow, 6);
		expect(run[0]).toBeCloseTo(inView[0]!.cum, 6);
		expect(last(run) - last(win)).toBeCloseTo(inView[0]!.cum - inView[0]!.snow, 6);
	});

	it('scale to the lines in view: from now runs higher once the window moves', () => {
		const run = chartAxes([wh], 'snow', later, 'metric', 'run').right!;
		const win = chartAxes([wh], 'snow', later, 'metric', 'window').right!;
		expect(run.max).toBeGreaterThanOrEqual(last(lineValues(wh, 'snow', later, 'metric', 'run')));
		expect(win.max).toBeGreaterThanOrEqual(last(lineValues(wh, 'snow', later, 'metric', 'window')));
		expect(win.max).toBeLessThanOrEqual(run.max);
		// Fit to the window, not the whole run.
		const all = Math.max(...wh.steps.map((s) => s!.cum));
		const first = windowFor(t.slots, 1, null);
		expect(chartAxes([wh], 'snow', first, 'metric', 'run').right!.max).toBeLessThan(all);
	});
});

describe('the board', () => {
	const t = buildTimeline(
		[
			{ id: 'whistler', name: 'Whistler', snap: W },
			{ id: 'crystal', name: 'Crystal Mountain', snap: C },
			{ id: 'rainy', name: 'Rainy Pass', snap: R }
		],
		'summit',
		3
	);
	const w = windowFor(t.slots, 3, dayStart(t.slots, t.dates, 1));
	const c = cmp(['whistler', 'crystal', 'rainy']);
	const inView = (i: number) => t.tracks[i].steps.slice(w.off, w.off + w.n);
	const num = (v: string) => Number(v.replace(/[^\d.-]/g, ''));

	it('totals the days in view: each row’s snow is where its line ends', () => {
		const rows = boardRows(t, c, w, { kind: 'days' }, 'metric');
		expect(rows.map((r) => r.id)).toEqual(['whistler', 'crystal', 'rainy']);
		rows.forEach((r, i) => {
			const ends = lineValues(t.tracks[i], 'snow', w, 'metric', 'window').at(-1)!;
			expect(num(r.cells.snow.v)).toBeCloseTo(ends, 0);
			expect(r.by).toBeNull();
		});
	});

	it('marks the best where better is plain: most snow, lightest gusts, least cloud', () => {
		const rows = boardRows(t, c, w, { kind: 'days' }, 'metric');
		const of = (m: 'snow' | 'wind' | 'cloud') => rows.map((r) => num(r.cells[m].v));
		for (const [m, best] of [
			['snow', Math.max(...of('snow'))],
			['wind', Math.min(...of('wind'))],
			['cloud', Math.min(...of('cloud'))]
		] as const)
			for (const r of rows) expect(!!r.cells[m].best).toBe(num(r.cells[m].v) === best);
		expect(rows.some((r) => r.cells.temp.best || r.cells.fl.best || r.cells.slr.best)).toBe(false);
		// Alone, nothing is best.
		const one = boardRows(t, cmp(['whistler']), w, { kind: 'days' }, 'metric');
		expect(one[0].cells.snow.best).toBeFalsy();
	});

	it('reads one step, with the total by then', () => {
		for (const k of [0, 7, w.n - 1]) {
			const rows = boardRows(t, c, w, { kind: 'time', k }, 'metric', 'window');
			rows.forEach((r, i) => {
				const st = inView(i)[k]!;
				if (!r.cells.snow.rain) expect(num(r.cells.snow.v)).toBeCloseTo(st.snow, 1);
				expect(Number(r.by)).toBeCloseTo(windowTotals(inView(i))[k]!, 0);
				expect(num(r.cells.temp.v)).toBe(Math.round(st.temp!));
				expect(num(r.cells.wind.v)).toBe(Math.round(st.gust!));
				expect(r.cells.snow.best).toBeFalsy();
			});
		}
	});

	it('totals a stretch, either way round, and its rain', () => {
		const a = boardRows(t, c, w, { kind: 'stretch', a: 4, b: 9 }, 'metric');
		expect(boardRows(t, c, w, { kind: 'stretch', a: 9, b: 4 }, 'metric')).toEqual(a);
		a.forEach((r, i) => {
			const s = summarizeSteps(inView(i).slice(4, 10));
			expect(num(r.cells.snow.v)).toBeCloseTo(s.snow, 0);
			expect(Number(r.rain ?? 0)).toBeCloseTo(s.rain, 1);
		});
	});

	it('says how far a clock is from the chart’s, and dashes where there’s no forecast', () => {
		const rows = boardRows(t, c, w, { kind: 'days' }, 'metric');
		const other = rows.filter((r) => r.ahead);
		expect(other.map((r) => r.ahead!.text).every((x) => /^[+−]1 h$/.test(x))).toBe(true);
		expect(other.length).toBeGreaterThan(0);
		const gone = {
			...t,
			tracks: t.tracks.map((x) => ({ ...x, steps: x.steps.map(() => null) }))
		};
		const none = boardRows(gone, c, w, { kind: 'time', k: 0 }, 'metric');
		expect(Object.values(none[0].cells).map((x) => x.v)).toEqual(Array(6).fill('–'));
	});
});

describe('the chart’s scales', () => {
	const t = buildTimeline([{ id: 'whistler', name: 'Whistler', snap: W }], 'summit', 5);
	const w = windowFor(t.slots, 5, null);
	const steps = t.tracks[0].steps.slice(w.off, w.off + w.n).map((s) => s!);

	it('give snow two on the same gridlines: each step’s, and the total’s', () => {
		const { left, right } = chartAxes(t.tracks, 'snow', w, 'metric');
		expect(right!.ticks).toHaveLength(left.ticks.length);
		expect(left.max).toBeGreaterThanOrEqual(Math.max(...steps.map((s) => s.snow)));
		expect(right!.max).toBeGreaterThanOrEqual(steps.at(-1)!.cum);
		expect(chartAxes(t.tracks, 'temp', w, 'metric').right).toBeNull();
	});

	it('already hold what picking a location adds', () => {
		const temp = chartAxes(t.tracks, 'temp', w, 'metric').left;
		const fl = chartAxes(t.tracks, 'fl', w, 'metric').left;
		for (const s of steps) {
			for (const v of [s.tempLo, s.tempHi, s.wetbulb])
				if (v !== null) expect(v >= temp.min && v <= temp.max).toBe(true);
			for (const v of [s.flLo, s.flHi, s.fl])
				if (v !== null) expect(v >= fl.min && v <= fl.max).toBe(true);
		}
	});
});

describe('ranking every location for the Add list', () => {
	const day = (date: string, o: Partial<import('./types.gen').CompareDay> = {}) => ({
		date,
		snow_cm: 0,
		rain_mm: 0,
		tmax_c: 0,
		tmin_c: -5,
		gust_kmh: 20,
		fl_min_m: 1500,
		sl_min_m: 1200,
		slr: null,
		cloud: 50,
		...o
	});
	const days = [
		day('2026-11-05', { snow_cm: 4, gust_kmh: 30 }),
		day('2026-11-06', { snow_cm: 6, fl_min_m: 900, sl_min_m: 600, slr: 14 }),
		day('2026-11-07', { snow_cm: 10 }),
		day('2026-11-08'),
		day('2026-11-09'),
		day('2026-11-10', { snow_cm: 50 })
	];

	it('sums the chart’s days, or the first five without them', () => {
		expect(daysSummary(days, ['2026-11-06', '2026-11-07']).snow).toBe(16);
		expect(daysSummary(days, null).snow).toBe(20);
		const s = daysSummary(days, null);
		expect(s.flMin).toBe(900);
		// The snow level ranks the snow level metric (the freezing level without one).
		expect(s.slMin).toBe(600);
		expect(rankValue(s, 'fl')).toBe(600);
		expect(daysSummary([day('2026-11-05', { sl_min_m: null })], null).slMin).toBe(1500);
		expect(s.gust).toBe(30);
		expect(s.slr).toBe(14);
	});

	it('puts the best first for each metric, and those without a value last', () => {
		const items = [
			{ id: 'a', v: 5 },
			{ id: 'b', v: null },
			{ id: 'c', v: 9 },
			{ id: 'd', v: 1 }
		];
		const ids = (m: Parameters<typeof rankOrder>[2]) =>
			rankOrder(items, (x) => x.v, m).map((x) => x.id);
		expect(ids('snow')).toEqual(['c', 'a', 'd', 'b']);
		expect(ids('fl')).toEqual(['d', 'a', 'c', 'b']);
		expect(rankValue(daysSummary(days, null), 'wind')).toBe(30);
		expect(rankValue(null, 'snow')).toBeNull();
	});
});
