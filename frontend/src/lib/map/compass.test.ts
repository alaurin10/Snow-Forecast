import { describe, expect, it } from 'vitest';
import { heading, headingName } from './compass';

describe('heading', () => {
	it('names the nearest of eight points', () => {
		expect(heading(0)).toBe('N');
		expect(heading(22)).toBe('N');
		expect(heading(23)).toBe('NE');
		expect(heading(90)).toBe('E');
		expect(heading(180)).toBe('S');
		expect(heading(285)).toBe('W');
		expect(heading(338)).toBe('N');
	});
	it('takes bearings below zero and past a full turn', () => {
		expect(heading(-75)).toBe('W');
		expect(heading(-180)).toBe('S');
		expect(heading(450)).toBe('E');
	});
	it('says it in words', () => {
		expect(headingName(-45)).toBe('northwest');
		expect(headingName(135)).toBe('southeast');
	});
});
