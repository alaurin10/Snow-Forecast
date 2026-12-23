// A board for the tests: Crystal's own stations over a storm (made-up numbers).
import type { BoardOut, BoardRow } from '../types.gen';
import { SLOTS, type Values } from './board';

export const NOW = 4 * 24 + 10; // today, 10 AM

/** One value an hour up to now. */
export const upTo = (f: (k: number) => number | null, last = NOW): Values =>
	Array.from({ length: SLOTS }, (_, k) => (k <= last ? f(k) : null));

export const row = (over: Partial<BoardRow> = {}): BoardRow => ({
	id: 'CCB59',
	name: 'Crystal - Campbell Basin',
	network: 'Northwest Avalanche Center',
	url: null,
	elev_m: 1811,
	km: 2,
	group: 'on',
	// 2.54 cm an hour for the second day's first ten hours: 10 inches.
	new_cm: upTo((k) => (k >= 24 && k < 34 ? 2.54 : 0), NOW - 1),
	depth_cm: upTo((k) => (k < 24 ? 127 : 152.4)),
	temp_c: upTo((k) => (k < 24 ? 2 : -10)),
	rain_mm: null,
	layers: [{ crust: false, day: 1, cm: 20.3, temp_c: -10 }],
	old_cm: 132.1,
	...over
});

export const board = (over: Partial<BoardOut> = {}): BoardOut => ({
	dates: ['2026-12-19', '2026-12-20', '2026-12-21', '2026-12-22', '2026-12-23'],
	now: NOW,
	wind: {
		id: 'CMT69',
		name: 'Crystal Summit',
		network: 'Northwest Avalanche Center',
		url: null,
		elev_m: 2082,
		km: 1.9,
		group: 'on',
		wind_kmh: upTo((k) => (k === 50 ? 60 : 30)),
		gust_kmh: upTo((k) => (k === 50 ? 100 : 50), NOW - 1),
		wind_dir: upTo((k) => (k === 51 ? 180 : 270))
	},
	rows: [
		row({ id: 'GRN62', name: 'Crystal - Green Valley', elev_m: 1899, km: 1.5 }),
		row(),
		row({ id: 'CMT46', name: 'Crystal Base', elev_m: 1384, km: 0.5 }),
		row({
			id: '642:WA:SNTL',
			name: 'Morse Lake',
			network: 'SNOTEL',
			elev_m: 1646,
			km: 3.3,
			group: 'near',
			rain_mm: upTo((k) => (k < 5 ? 2.54 : 0), NOW - 1)
		})
	],
	forecast: { elev_m: 1800, snow_cm: [0, 20.3, 0.5, null, null] },
	...over
});
