import { describe, expect, it } from 'vitest';
import { ago, datesFrom, dayHour, instant, took, weekday } from './time';

describe('time helpers', () => {
	const now = Date.parse('2026-11-09T12:00:00Z');

	it('says how long ago, never negative', () => {
		expect(ago('2026-11-09T11:55:00Z', now)).toBe('5 min ago');
		expect(ago('2026-11-09T09:00:00Z', now)).toBe('3 h ago');
		expect(ago('2026-11-06T12:00:00Z', now)).toBe('3 days ago');
		expect(ago('2026-11-09T12:10:00Z', now)).toBe('0 min ago'); // clock skew
		expect(ago(null, now)).toBe('never');
	});

	it('says how long something took', () => {
		expect([0.4, 41.2, 59.6, 130, 3569, 5400].map(took)).toEqual([
			'0 s',
			'41 s',
			'1 min',
			'2 min',
			'59 min',
			'1.5 h'
		]);
	});

	it('names the zone of an instant', () => {
		expect(instant('2026-11-09T22:00:00Z', 'America/Los_Angeles')).toBe('Nov 9, 2:00 PM PST');
		expect(instant(null)).toBe('–');
	});

	it('lists dates from today on this device’s clock', () => {
		// Late on New Year's Eve here, whatever the date is in UTC.
		expect(datesFrom(new Date(2026, 11, 31, 23, 30), 3)).toEqual([
			'2026-12-31',
			'2027-01-01',
			'2027-01-02'
		]);
	});

	it('reads wall-clock labels straight from local ISO strings', () => {
		expect(weekday('2026-11-09')).toBe('Mon');
		expect(dayHour('2026-11-09T14:00-08:00')).toBe('Mon 2 PM');
	});
});
