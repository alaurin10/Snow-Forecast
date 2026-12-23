import { describe, expect, it } from 'vitest';
import {
	amount,
	apart,
	bars,
	charted,
	dayEnds,
	daySum,
	dayWind,
	heard,
	lastBy,
	nearestRow,
	path,
	peaks,
	pits,
	readRow,
	readWind,
	roomFor,
	shortName,
	spread,
	sum,
	total
} from './board';
import { board, NOW, row, upTo } from './board.fixture';

describe('what fell', () => {
	it('adds up a stretch, a day and all of it', () => {
		const r = row();
		expect(daySum(r.new_cm, 0, NOW)).toEqual({ v: 0, atLeast: false });
		expect(daySum(r.new_cm, 1, NOW)!.v).toBeCloseTo(25.4);
		expect(daySum(r.new_cm, 4, NOW)).toEqual({ v: 0, atLeast: false });
		expect(total(r.new_cm, NOW, NOW)!.v).toBeCloseTo(25.4);
		// Up to an hour in the storm: what had fallen by then.
		expect(total(r.new_cm, 29, NOW)!.v).toBeCloseTo(12.7);
	});

	it('says nothing of a day nobody knows of, and "at least" of what includes it', () => {
		const dark = upTo((k) => (k >= 48 && k < 72 ? null : k === 30 ? 5 : 0), NOW - 1);
		expect(daySum(dark, 2, NOW)).toBeNull();
		expect(total(dark, NOW, NOW)).toEqual({ v: 5, atLeast: true });
		const part = upTo((k) => (k >= 48 && k < 53 ? null : 0), NOW - 1);
		expect(daySum(part, 2, NOW)).toEqual({ v: 0, atLeast: true });
		expect(
			total(
				upTo(() => null),
				NOW,
				NOW
			)
		).toBeNull();
	});

	it('takes the last hours of today as on their way, not as unknown', () => {
		const late = upTo(() => 1, NOW - 4);
		expect(daySum(late, 4, NOW)).toEqual({ v: 7, atLeast: false });
		expect(sum(late, 96, 96, NOW)).toBeNull(); // just past midnight
	});

	it('puts three hours in a bar: what fell, or the strongest', () => {
		const b = bars(row().new_cm);
		expect(b).toHaveLength(40);
		expect(b[8]).toBeCloseTo(7.62);
		expect(b[11]).toBeCloseTo(2.54);
		expect(b.at(-1)).toBeNull();
		expect(peaks(board().wind!.gust_kmh).slice(15, 18)).toEqual([50, 100, 50]);
	});

	it('writes snow whole, though a little of it isn’t none', () => {
		const inches = (cm: number | null) => Object.values(amount(cm, 'imperial')).join('');
		expect([0, 0.1, 0.5, 2.4, 25.4].map(inches)).toEqual(['0″', '0″', '0.2″', '0.9″', '10″']);
		expect(inches(null)).toBe('–');
		expect(amount(12.4, 'metric')).toEqual({ n: '12', u: ' cm' });
	});
});

describe('reading a row', () => {
	it('now, and at an hour', () => {
		const r = row();
		const now = readRow(r, NOW, null);
		expect([now.day!.v, now.depth, now.temp]).toEqual([0, 152.4, -10]);
		const then = readRow(r, NOW, 36);
		expect(then.day!.v).toBeCloseTo(25.4);
		expect(readRow(r, NOW, 12)).toMatchObject({ day: null, depth: 127, temp: 2 });
	});

	it('takes a reading a few hours old for now, and none for a day-old one', () => {
		const r = row({ temp_c: upTo(() => -5, NOW - 4), depth_cm: upTo(() => 100, NOW - 20) });
		expect(readRow(r, NOW, null)).toMatchObject({ temp: -5, depth: 100 });
		expect(readRow(r, NOW, NOW)).toMatchObject({ temp: null, depth: null });
		expect(lastBy(null, 5, 5)).toBeNull();
	});

	it('reads the wind, the gust of the hour before, and each day’s strongest', () => {
		const w = board().wind!;
		expect(readWind(w, NOW, null)).toEqual({ wind: 30, gust: 50, dir: 270 });
		expect(readWind(w, NOW, 51)).toEqual({ wind: 30, gust: 100, dir: 180 });
		expect(dayWind(w, 2)).toEqual({ v: 100, dir: 180 });
		expect(dayWind({ ...w, gust_kmh: upTo(() => null) }, 2)).toEqual({ v: 60, dir: 270 });
		expect(dayWind({ ...w, gust_kmh: upTo(() => null), wind_kmh: upTo(() => null) }, 0)).toBeNull();
	});

	it('finds each day’s highest and lowest, and lines cross short gaps only', () => {
		const t = upTo((k) => (k < 5 ? -3 : k === 5 || k === 6 ? null : k < 10 ? -3.2 : null));
		expect(dayEnds(t)).toEqual([{ hi: 0, lo: 7 }]);
		expect(dayEnds(upTo(() => null))).toEqual([]);
		const at = (v: (number | null)[]) =>
			path(
				v,
				(k) => k,
				(q) => q
			);
		expect(at([1, null, null, 2])).toBe('M0.0,1.0L3.0,2.0');
		expect(at([1, ...Array<null>(7).fill(null), 2])).toBe('M0.0,1.0h0.01M8.0,2.0h0.01');
	});

	it('knows the hours there’s anything to read', () => {
		const h = heard(
			board({
				rows: [row({ depth_cm: upTo((k) => (k % 2 ? null : 1)), temp_c: null })],
				wind: null
			})
		);
		expect(h.slice(0, 3)).toEqual([0, 2, 4]);
		expect(h.at(-1)).toBe(NOW);
	});
});

describe('the stations', () => {
	it('drops the place from their names', () => {
		expect(shortName('Crystal - Campbell Basin', 'Crystal Mountain')).toBe('Campbell Basin');
		expect(shortName('Crystal Base', 'Crystal Mountain')).toBe('Base');
		expect(shortName('Snoqualmie Pass', 'Snoqualmie Pass')).toBe('Snoqualmie Pass');
		expect(shortName('Morse Lake', '')).toBe('Morse Lake');
	});

	it('finds the row nearest an elevation, of the mountain’s own', () => {
		const rows = board().rows!;
		expect(nearestRow(rows, 1800)).toBe('CCB59');
		expect(nearestRow(rows, 1650)).toBe('CCB59');
		expect(nearestRow(rows, 900)).toBe('CMT46');
		expect(nearestRow(rows, null)).toBeNull();
		expect(nearestRow([rows[3]], 1650)).toBeNull();
	});

	it('digs at the mountain’s stations, and nearby where it has few', () => {
		const got = pits(board(), 'Crystal Mountain');
		expect(got.map((p) => p.name)).toEqual(['Green Valley', 'Campbell Basin', 'Base']);
		expect(got[0].km).toBeNull();
		expect(charted(board()).map((r) => r.id)).toEqual(['GRN62', 'CCB59', 'CMT46']);
		const [, one, , lake] = board().rows!;
		const few = pits(board({ rows: [one, lake, { ...lake, id: 'X', old_cm: null }] }), '');
		expect(few.map((p) => [p.id, p.km])).toEqual([
			['CCB59', null],
			['642:WA:SNTL', 3.3]
		]);
	});

	it('numbers the marks that have room, the first ones first', () => {
		const at = (x: number, y: number, up: boolean, text = '20°') => ({ x, y, up, text });
		const marks = [at(100, 50, true), at(110, 52, true), at(105, 70, false), at(200, 190, false)];
		expect(roomFor(marks, 200)).toEqual([marks[0], marks[2]]);
		expect(roomFor([marks[3]], 220)).toEqual([marks[3]]);
		expect(roomFor([at(60, 80, true), at(64, 82, false)], 200)).toHaveLength(1);
	});

	it('keeps labels apart and inside', () => {
		expect(spread([10, 12, 60], 18, 9, 100)).toEqual([10, 28, 60]);
		expect(spread([95, 96, 97], 18, 9, 100)).toEqual([64, 82, 100]);
		expect(spread([], 18, 9, 100)).toEqual([]);
		expect(apart([20, 60, 66, 200], 24, 10, 190)).toEqual([20, 51, 75, 190]);
	});
});
