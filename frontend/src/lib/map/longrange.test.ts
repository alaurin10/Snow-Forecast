// The Long range layer: ECMWF's weeks ahead, from the index to the slider and a tap. Its
// controls under the slider: Timeline.svelte.test.ts.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { toTimeline } from '../radar';
import type { LongRangeMonth, LongRangeWeek } from '../types.gen';
import {
	cpcSnowWords,
	cpcValues,
	cpcWords,
	daySpan,
	ensoWords,
	inkOn,
	longCell,
	isMonth,
	longLabel,
	monthModelsWords,
	systemName,
	LONG_PRECIP,
	LONG_PRESSURE,
	LONG_TEMP,
	LONG_VIEWS,
	monthName,
	monthsAhead,
	monthTick,
	LONG_SNOW,
	LONG_SNOW_GRADIENT,
	longLayer,
	longLegend,
	longSnowColor,
	longSource,
	longWeekWords,
	openingFrame,
	patternOf,
	rampColor,
	PATTERN_CELLS,
	percentOfUsual,
	weekSpan,
	weeksAhead
} from './longrange';
import { layerLabel, layerName, layerSource, pictureBox, weatherView } from './weather';
import { weatherOpacity } from './style';

const DAY = 86400;
const at = (y: number, m: number, d: number) => Date.UTC(y, m - 1, d) / 1000;
/** Mondays, 00 UTC. */
const MON = at(2026, 12, 7);
const RUN = at(2026, 12, 5);
/** Sunday 6 Dec, noon UTC: the next Monday is tomorrow. */
const NOW = at(2026, 12, 6) + 12 * 3600;

const week = (over: Partial<LongRangeWeek> = {}): LongRangeWeek => ({
	start: MON,
	snow_mm: 30,
	snow_usual_mm: 25,
	t_anom_c: 0,
	t_warmer_pct: 50,
	precip_mm: 35,
	precip_usual_mm: 30,
	precip_wetter_pct: 70,
	msl_anom_hpa: -1.5,
	...over
});

const frames = (prefix: string) =>
	[0, 1, 2, 3, 4, 5].map((i) => ({
		t: MON + i * 7 * DAY,
		file: `${prefix}${i}.webp`,
		kind: 'forecast' as const,
		src: { north: 'ec46', south: 'ec46' },
		runs: { ec46: RUN },
		span_h: 168,
		bounds: [
			[31, -134],
			[57, -102]
		] as [[number, number], [number, number]],
		size: [720, 640] as [number, number]
	}));

/** SEAS5's months after the weeks: February to June 2027. */
const RUN5 = at(2026, 12, 1);
const MONTHS = [2, 3, 4, 5, 6].map((m) => at(2027, m, 1));
const months = (prefix: string) =>
	MONTHS.map((t, i) => ({
		t,
		file: `${prefix}m${i}.webp`,
		kind: 'forecast' as const,
		src: { north: 'seas5', south: 'seas5' },
		runs: { seas5: RUN5 },
		span_h: (at(2027, i + 3, 1) - t) / 3600,
		bounds: [
			[31, -134],
			[57, -102]
		] as [[number, number], [number, number]],
		size: [720, 640] as [number, number]
	}));

const tl = toTimeline({
	generated: '',
	bounds: [
		[30, -140],
		[60, -100]
	],
	width: 10,
	height: 10,
	frames: [],
	layers: {
		longsnow: { frames: [...frames('ls'), ...months('ls')] },
		longpattern: { frames: frames('lp') },
		longtemp: { frames: [...frames('lt'), ...months('lt')] },
		longpressure: {
			frames: frames('lm').map((f, i) => ({ ...f, lines: `lm${i}l.json`, vectors: `lv${i}.json` }))
		}
	}
});

describe('the weeks', () => {
	it('writes a week from its Monday', () => {
		expect(weekSpan(at(2026, 12, 21))).toBe('Dec 21–27');
		expect(weekSpan(at(2026, 12, 28))).toBe('Dec 28 – Jan 3');
	});

	it('counts weeks from the Monday of this one', () => {
		const wed = at(2026, 12, 9) + 15 * 3600;
		expect(weeksAhead(MON, wed)).toBe('this week');
		expect(weeksAhead(MON + 7 * DAY, wed)).toBe('next week');
		expect(weeksAhead(MON + 21 * DAY, wed)).toBe('in 3 weeks');
		// On a Sunday, tomorrow's week is next week.
		expect(weeksAhead(MON, NOW)).toBe('next week');
	});

	it('opens at the first week past the forecast, else the last', () => {
		const f = [0, 1, 2, 3].map((i) => ({ t: MON + i * 7 * DAY }));
		// 13 days on from Sunday is Saturday the 19th: the week of the 21st.
		expect(openingFrame(f, NOW)).toBe(2);
		expect(openingFrame(f, NOW + 30 * DAY)).toBe(3);
		expect(openingFrame([], NOW)).toBe(-1);
	});
});

describe('the colours', () => {
	it("blends the snow's % of usual as palette.py does, held at the ends", () => {
		expect(longSnowColor(25)).toBe(LONG_SNOW[0][1]);
		expect(longSnowColor(5)).toBe(LONG_SNOW[0][1]);
		expect(longSnowColor(400)).toBe(LONG_SNOW[LONG_SNOW.length - 1][1]);
		expect(longSnowColor(2000)).toBe(LONG_SNOW[LONG_SNOW.length - 1][1]);
		// Usual sits half-way between the two near-white stops.
		expect(longSnowColor(100)).toBe('#eceae6');
		expect(LONG_SNOW_GRADIENT).toMatch(/^linear-gradient\(90deg, #7f3b08 0%, .* #3f007d 100%\)$/);
	});

	it('puts a week in one of the nine pattern classes', () => {
		expect(PATTERN_CELLS).toHaveLength(9);
		expect(patternOf(week({ t_anom_c: -1, precip_mm: 40, precip_usual_mm: 30 }))?.label).toBe(
			'Cold and wet: snowy'
		);
		expect(patternOf(week({ t_anom_c: 1.2, precip_mm: 40, precip_usual_mm: 30 }))?.label).toBe(
			'Wet but mild: a high snow line'
		);
		expect(patternOf(week({ t_anom_c: 2, precip_mm: 10, precip_usual_mm: 30 }))?.label).toBe(
			'Warm and dry'
		);
		const near = patternOf(week({ t_anom_c: 0.5, precip_mm: 32, precip_usual_mm: 30 }));
		expect(near?.label).toBe('Near usual');
		expect(near?.color).toBeNull();
		// Where little usually falls, only the temperature counts.
		expect(patternOf(week({ t_anom_c: -1, precip_mm: 1.5, precip_usual_mm: 0.5 }))?.label).toBe(
			'Colder'
		);
		expect(patternOf(week({ t_anom_c: null }))).toBeNull();
	});
});

describe('a tapped spot', () => {
	it('gives a share of the usual only where enough usually falls', () => {
		expect(percentOfUsual(30, 25, 3)).toBe(120);
		expect(percentOfUsual(-0.1, 25, 3)).toBe(0);
		expect(percentOfUsual(2, 1, 3)).toBeNull();
		expect(percentOfUsual(null, 25, 3)).toBeNull();
	});

	it('says a week in words, in either units', () => {
		expect(longWeekWords(week(), 'metric')).toBe(
			'Snowfall about 120% of usual · 0 °C against the usual, a 50% chance of milder · rain and snow 117% of usual · pressure 2 hPa below usual'
		);
		const cold = week({ t_anom_c: -1, t_warmer_pct: 20, snow_usual_mm: 1, msl_anom_hpa: 0.2 });
		expect(longWeekWords(cold, 'imperial')).toBe(
			'Little snow usually falls · −1.8 °F against the usual, an 80% chance of colder · rain and snow 117% of usual'
		);
		// "an" where the number is said with a vowel.
		const chance = (pct: number) =>
			longWeekWords(week({ t_warmer_pct: pct }), 'metric').match(/, (an? \d+)% chance/)?.[1];
		expect([71, 11, 92, 18, 82].map(chance)).toEqual(['a 71', 'an 89', 'a 92', 'an 82', 'an 82']);
	});

	it("shows a week as the layer's view does, in its colours", () => {
		const w = week({ t_anom_c: -1.3, msl_anom_hpa: -4 });
		expect(longCell(w, 'snow', 'metric')).toEqual({ text: '120%', color: longSnowColor(120) });
		expect(longCell(w, 'temp', 'metric')).toEqual({
			text: '−1°',
			color: rampColor(LONG_TEMP, -1.3)
		});
		expect(longCell(w, 'temp', 'imperial').text).toBe('−2°');
		expect(longCell(w, 'precip', 'metric').text).toBe('117%');
		expect(longCell(w, 'pressure', 'metric')).toEqual({
			text: '−4',
			color: rampColor(LONG_PRESSURE, -4)
		});
		expect(longCell(w, 'pattern', 'metric')).toEqual({
			text: 'Cold wet',
			color: patternOf(w)!.color
		});
		expect(longCell(week({ t_anom_c: 0, precip_mm: 30 }), 'pattern', 'metric').text).toBe('Usual');
		expect(longCell(week({ t_anom_c: null }), 'temp', 'metric')).toEqual({
			text: '–',
			color: null
		});
	});

	it('picks text that reads on each fill', () => {
		expect(inkOn('#f2f0ec')).toBe('#1b1d24');
		expect(inkOn('#2b2f8c')).toBe('#fff');
		expect(inkOn('transparent')).toBe('var(--text)');
	});
});

describe('the months', () => {
	it('names and counts them', () => {
		expect(monthName(MONTHS[0], NOW)).toBe('February');
		expect(monthName(at(2028, 1, 1), NOW)).toBe('January 2028');
		expect(monthTick(MONTHS[1])).toBe('Mar');
		expect(monthsAhead(MONTHS[0], NOW)).toBe('in 2 months');
		expect(monthsAhead(at(2027, 1, 1), NOW)).toBe('next month');
		expect(monthsAhead(at(2026, 12, 1), NOW)).toBe('this month');
	});

	it('words a month without chances', () => {
		const m: LongRangeMonth = {
			start: MONTHS[0],
			end: MONTHS[1],
			snow_mm: 60,
			snow_usual_mm: 50,
			t_anom_c: -0.8,
			precip_mm: 150,
			precip_usual_mm: 120,
			msl_anom_hpa: -2.4
		};
		expect(longWeekWords(m, 'metric')).toBe(
			'Snowfall about 120% of usual · −0.8 °C against the usual · rain and snow 125% of usual · pressure 2 hPa below usual'
		);
		expect(patternOf(m)?.label).toBe('Cold and wet: snowy');
	});

	it("keeps the new views' colours in step with the server's", () => {
		// palette.py's LONG_TEMP, LONG_PRECIP and LONG_PRESSURE: their ends and middles.
		expect([LONG_TEMP[0], LONG_TEMP[3], LONG_TEMP[6]]).toEqual([
			[-4, '#2b2f8c'],
			[0, '#f2f0ec'],
			[4, '#8c1d2f']
		]);
		expect([LONG_PRECIP[0][0], LONG_PRECIP[6][0]]).toEqual([-2, 2]);
		expect([LONG_PRESSURE[0][0], LONG_PRESSURE[6][0]]).toEqual([-12, 12]);
	});
});

describe('the legend box', () => {
	it('puts every colour of a view in words, most above usual first', () => {
		const snow = longLegend('snow', 'metric');
		expect(snow.title).toBe('Snowfall vs usual');
		expect(snow.rows.map((r) => r.label)).toEqual([
			'400%',
			'260%',
			'200%',
			'150%',
			'Usual',
			'66%',
			'44%',
			'25%'
		]);
		expect(snow.rows[0]).toEqual({
			color: longSnowColor(400),
			label: '400%',
			note: 'much snowier'
		});
		expect(snow).not.toHaveProperty('notes'); // just the colours: no sentences below
		// The pattern's eight colours by name, and clear for near usual both ways.
		const pattern = longLegend('pattern', 'metric');
		expect(pattern.rows).toHaveLength(9);
		expect(pattern.rows[0]).toEqual({
			color: '#2142a2',
			label: 'Cold and wet: snowy',
			group: 'Colder than usual'
		});
		expect(pattern.rows.map((r) => r.label)).toEqual([
			'Cold and wet: snowy',
			'Colder',
			'Cold and dry',
			'Wetter',
			'Drier',
			'Wet but mild: a high snow line',
			'Milder',
			'Warm and dry',
			'Near usual'
		]);
		expect(pattern.rows.filter((r) => r.group).map((r) => r.group)).toEqual([
			'Colder than usual',
			'Usual warmth',
			'Milder than usual'
		]);
		expect(new Set(pattern.rows.map((r) => r.color)).size).toBe(9);
		expect(pattern.rows[8]).toEqual({ color: null, label: 'Near usual', note: 'clear' });
	});

	it('gives the temperature in the units chosen and the pressure its lines and arrows', () => {
		expect(longLegend('temp', 'metric').rows.map((r) => r.label)).toEqual([
			'+4 °C',
			'+2.5 °C',
			'+1.2 °C',
			'Usual',
			'−1.2 °C',
			'−2.5 °C',
			'−4 °C'
		]);
		expect(longLegend('temp', 'imperial').rows[0].label).toBe('+7 °F');
		const p = longLegend('pressure', 'metric');
		expect(p.rows[0]).toEqual({ color: '#8a2433', label: '+12 hPa', note: 'fair' });
		expect(p.rows[3].color).toBeNull();
		expect(longLegend('precip', 'metric').rows[3]).toEqual({
			color: null,
			label: 'Usual',
			note: 'clear'
		});
	});
});

describe('the layer on the map', () => {
	beforeEach(() => {
		vi.useFakeTimers();
		vi.setSystemTime(NOW * 1000);
	});
	afterEach(() => {
		vi.useRealTimers();
	});

	it('reads each view from its own layer', () => {
		expect(longLayer('snow')).toBe('longsnow');
		expect(longLayer('pattern')).toBe('longpattern');
		expect(layerName('longrange', 'gust', 'pattern')).toBe('longpattern');
		const snow = weatherView(tl, 'longrange', 'gust');
		expect(snow.mode).toBe('loop');
		expect(snow.frames.map((f) => f.file)).toEqual([
			...[0, 1, 2, 3, 4, 5].map((i) => `ls${i}.webp`),
			...[0, 1, 2, 3, 4].map((i) => `lsm${i}.webp`)
		]);
		expect(weatherView(tl, 'longrange', 'gust', 'pattern').frames[0].file).toBe('lp0.webp');
	});

	it('opens at week 3 rather than now, and carries the run', () => {
		const v = weatherView(tl, 'longrange', 'gust');
		expect(v.now).toBe(-1);
		expect(v.start).toBe(2);
		expect(v.frames[0].run).toBe(RUN);
		// All of it is past the forecast: no "Less certain" mark on its slider.
		const marked = toTimeline({
			generated: '',
			bounds: tl.bounds,
			width: 10,
			height: 10,
			frames: [],
			layers: { longsnow: { frames: frames('ls') } },
			less_certain_from: NOW + 10 * DAY
		});
		expect(marked.lessCertainAt).toBe(NOW + 10 * DAY);
		expect(weatherView(marked, 'longrange', 'gust').lessCertain).toBe(-1);
		expect(pictureBox(tl, 'longrange').width).toBe(720);
	});

	it('labels its weeks and says where they come from', () => {
		const v = weatherView(tl, 'longrange', 'gust');
		expect(layerLabel(v.frames[2], NOW * 1000)).toEqual({
			when: 'Dec 21–27',
			rel: 'ECMWF · in 3 weeks'
		});
		const words = layerSource('longrange', 'gust', v.frames[2]);
		expect(words).toContain('EC46');
		expect(words).toContain('started Dec 5');
		expect(words).toBe(longSource('snow', RUN));
		expect(layerSource('longrange', 'gust', v.frames[2], 'metric', 'pattern')).toContain(
			'storm pattern'
		);
	});

	it('has six views, each its own layer', () => {
		expect(LONG_VIEWS.map((v) => v.id)).toEqual([
			'snow',
			'pattern',
			'temp',
			'precip',
			'pressure',
			'sst'
		]);
		expect(longLayer('sst')).toBe('longsst');
		expect(layerName('longrange', 'gust', 'temp')).toBe('longtemp');
		expect(layerName('longrange', 'gust', 'precip')).toBe('longprecip');
		expect(weatherView(tl, 'longrange', 'gust', 'temp').frames[0].file).toBe('lt0.webp');
		// The pressure's frames carry their lines and the wind's arrows.
		const p = weatherView(tl, 'longrange', 'gust', 'pressure').frames[0];
		expect([p.lines, p.vectors]).toEqual(['lm0l.json', 'lv0.json']);
		// Each view says what it shows.
		const f = weatherView(tl, 'longrange', 'gust').frames[0];
		expect(layerSource('longrange', 'gust', f, 'metric', 'temp')).toContain('blue colder');
		expect(layerSource('longrange', 'gust', f, 'metric', 'precip')).toContain('wetter');
		expect(layerSource('longrange', 'gust', f, 'metric', 'pressure')).toContain('dashed below');
	});

	it("follows the weeks with SEAS5's months, labelled as months", () => {
		const v = weatherView(tl, 'longrange', 'gust', 'temp');
		const feb = v.frames[6];
		expect(isMonth(feb) && !isMonth(v.frames[5])).toBe(true);
		expect(feb.run).toBe(RUN5);
		expect(layerLabel(feb, NOW * 1000)).toEqual({
			when: 'February',
			rel: 'ECMWF · in 2 months'
		});
		const words = layerSource('longrange', 'gust', feb, 'metric', 'temp');
		expect(words).toContain('SEAS5');
		expect(words).toContain('started Dec 1');
		expect(words).toContain('one strength');
		// The opening is still week 3.
		expect(v.start).toBe(2);
	});

	it('fades as the map zooms in to a valley', () => {
		expect(weatherOpacity('longrange')).toContain(12);
	});
});

describe("NMME's models beside SEAS5", () => {
	const month = (over: Partial<LongRangeMonth> = {}): LongRangeMonth => ({
		start: MONTHS[0],
		end: MONTHS[1],
		snow_mm: 60,
		snow_usual_mm: 50,
		t_anom_c: 1.6,
		precip_mm: 80,
		precip_usual_mm: 100,
		msl_anom_hpa: 1,
		...over
	});
	const sys = (name: string, t: number, pct: number) => ({
		name,
		centre: 'NOAA',
		t_anom_c: t,
		precip_mm: pct,
		precip_usual_mm: 100
	});

	it('names each model by who runs it', () => {
		expect(systemName('nmme-cfsv2')).toBe("NOAA's CFSv2");
		expect(systemName('nmme-gem52nemo')).toBe("Environment Canada's GEM5.2-NEMO");
		expect(systemName('nmme-newone')).toBe('newone');
	});

	it('words the models together: their average and how many lean each way', () => {
		const m = month({
			systems: [
				sys('CFSv2', 1.2, 90),
				sys('CanESM5', 1.8, 70),
				sys('GEM5.2-NEMO', 0.1, 100),
				sys('CCSM4', 1.4, 85),
				sys('CESM1', 1.9, 120)
			]
		});
		const words = monthModelsWords(m, 'metric');
		expect(words).toMatch(
			/^6 models: \+1\.3 °C on average, 5 of 6 milder; rain and snow \d+% of usual, 4 of 6 drier$/
		);
		expect(monthModelsWords(m, 'imperial')).toContain('°F on average');
		// Split when no side has most of them; nothing without NMME's.
		const split = month({
			t_anom_c: 1,
			systems: [sys('A', -1, 100), sys('B', 0, 100), sys('C', 1, 100), sys('D', -1, 100)]
		});
		expect(monthModelsWords(split, 'metric')).toContain('on average, split');
		expect(monthModelsWords(month(), 'metric')).toBe('');
	});

	it('labels a month by how many models make it', () => {
		const m0 = weatherView(tl, 'longrange', 'gust', 'temp').frames[6];
		const f = { ...m0, systems: ['nmme-cfsv2', 'nmme-ccsm4'] };
		expect(longLabel(f, NOW * 1000).rel).toBe('3 models · in 2 months');
		expect(longLabel(m0, NOW * 1000).rel).toBe('ECMWF · in 2 months');
	});

	it('says in the info panel that the colour is their average, as strong as they agree', () => {
		const words = longSource('temp', RUN5, true, ['nmme-cfsv2', 'nmme-canesm5']);
		expect(words).toContain('3 seasonal models together');
		expect(words).toContain("NOAA's CFSv2 and Environment Canada's CanESM5");
		expect(words).toContain('as strong as they agree');
		// Snow and pressure stay SEAS5's own.
		expect(longSource('snow', RUN5, true, ['nmme-cfsv2'])).not.toContain('together');
	});
});

describe("NOAA's forecasters", () => {
	it('words their outlooks and heavy-snow risk', () => {
		expect(daySpan('2026-12-15', '2026-12-21')).toBe('Dec 15–21');
		expect(daySpan('2026-12-28', '2027-01-03')).toBe('Dec 28 – Jan 3');
		const o = {
			kind: '814',
			label: '8–14 days',
			issued: '2026-12-07',
			start: '2026-12-15',
			end: '2026-12-21',
			temp: { cat: 'above' as const, prob: 50 },
			precip: { cat: 'below' as const, prob: 40 }
		};
		expect(cpcWords(o)).toBe('50% chance of milder than usual · 40% chance of drier');
		expect(
			cpcWords({ ...o, temp: { cat: 'equal', prob: 33 }, precip: { cat: 'normal', prob: 40 } })
		).toBe('Mild or cold: equal chances · 40% chance of near usual');
		expect(cpcWords({ ...o, temp: null, precip: null })).toBe('');
		expect(cpcSnowWords({ risk: 'slight', start: '2026-12-17', end: '2026-12-21' })).toBe(
			'Slight risk of heavy snow, Dec 17–21'
		);
		expect(cpcValues(o)).toBe('Milder 50% · Drier 40%');
		expect(
			cpcValues({ ...o, temp: { cat: 'equal', prob: 33 }, precip: { cat: 'normal', prob: 40 } })
		).toBe('Even · Usual 40%');
		expect(cpcValues({ ...o, temp: { cat: 'below', prob: 60 }, precip: null })).toBe('Colder 60%');
	});

	it("adds El Niño's status, and nothing when neither is on", () => {
		const enso = {
			status: 'El Niño Advisory',
			synopsis: 'El Niño is expected to continue through winter.',
			issued: '2026-11-12',
			phase: 'el_nino' as const
		};
		expect(ensoWords(enso)).toBe(
			'NOAA: El Niño Advisory (Nov 12). El Niño is expected to continue through winter. ' +
				'El Niño winters often lean milder and drier across the Pacific Northwest, BC and the northern Rockies, and wetter across California and the southern US.'
		);
		expect(ensoWords({ ...enso, phase: null })).toBe('');
		expect(longSource('snow', RUN, false, [], enso)).toMatch(/El Niño Advisory/);
		const t = toTimeline({
			generated: '',
			bounds: tl.bounds,
			width: 10,
			height: 10,
			frames: [],
			enso
		});
		expect(t.enso).toEqual(enso);
		expect(
			toTimeline({
				generated: '',
				bounds: tl.bounds,
				width: 10,
				height: 10,
				frames: [],
				enso: { status: 1 }
			} as never).enso
		).toBeNull();
	});
});

describe("the sea's temperature", () => {
	const sea = (t: number) => ({
		t,
		file: `lo${t}.webp`,
		kind: 'forecast' as const,
		src: { north: 'nmme', south: 'nmme', with: 'nmme' },
		runs: { 'nmme-cfsv2': RUN5, 'nmme-canesm5': RUN5, 'nmme-ccsm4': RUN5 },
		span_h: 744,
		bounds: [
			[-15, -180],
			[72, -75]
		] as [[number, number], [number, number]],
		size: [1050, 1200] as [number, number]
	});
	const seaTl = toTimeline({
		generated: '',
		bounds: tl.bounds,
		width: 10,
		height: 10,
		frames: [],
		layers: { longsst: { frames: [at(2026, 12, 1), ...MONTHS].map(sea) } }
	});

	it("is NOAA's months alone, labelled by how many models", () => {
		const v = weatherView(seaTl, 'longrange', 'gust', 'sst');
		expect(v.frames).toHaveLength(6);
		expect(isMonth(v.frames[0])).toBe(true);
		expect(v.frames[0].systems).toEqual(['nmme-cfsv2', 'nmme-canesm5', 'nmme-ccsm4']);
		expect(longLabel(v.frames[1], NOW * 1000)).toEqual({
			when: 'February',
			rel: '3 models · in 2 months'
		});
		// Opens two weeks or more ahead: February here (December has begun).
		expect(v.frames[openingFrame(v.frames, NOW)].t).toBe(MONTHS[0]);
	});

	it('says what it shows, from whom, and leaves out land and ice', () => {
		const f = weatherView(seaTl, 'longrange', 'gust', 'sst').frames[1];
		const words = layerSource('longrange', 'gust', f, 'metric', 'sst');
		expect(words).toContain("The sea's surface temperature each month");
		expect(words).toContain('over land and sea ice');
		expect(words).toContain("NOAA's CFSv2, Environment Canada's CanESM5 and NCAR's CCSM4");
		expect(words).toContain('El Niño is the warm band along the equator');
		expect(words).not.toContain('ECMWF');
		const key = longLegend('sst', 'metric');
		expect(key.title).toBe('Sea temperature vs usual');
		expect(key.rows[0]).toEqual({ color: LONG_TEMP[6][1], label: '+4 °C', note: 'warmer' });
		expect(key.rows.at(-1)).toEqual({ color: null, label: 'Land and sea ice', note: 'clear' });
		expect(longLegend('sst', 'imperial').rows[0].label).toBe('+7 °F');
	});

	it("says so where NOAA's models go on past ECMWF's area", () => {
		const together = longSource('temp', RUN5, true, ['nmme-cfsv2'], null, true);
		expect(together).toContain("past ECMWF's area, NOAA's models go on alone");
		expect(longSource('temp', RUN5, true, ['nmme-cfsv2'])).not.toContain('go on alone');
	});
});
