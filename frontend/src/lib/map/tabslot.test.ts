import { describe, expect, it } from 'vitest';
import { CHEVRON_PX, coversTools, placeTabs, SLOT_GAP } from './tabslot';

// A 390 px phone: the dock spans 10–380, Layers starts at 331.
const phone = { dockLeft: 10, dockRight: 380, layersLeft: 331, chevrons: 3 };
const right = phone.layersLeft - SLOT_GAP;

describe('placeTabs', () => {
	it('keeps a row that fits centred', () => {
		expect(placeTabs({ ...phone, width: 254 })).toEqual({ shift: 0, tight: false, slotted: true });
	});

	it('slides a wider row left, just clear of the buttons', () => {
		// "Satellite · Terrain Off · Weather Off": too wide to centre.
		const s = placeTabs({ ...phone, width: 307 });
		expect(s.tight).toBe(false);
		expect(s.slotted).toBe(true);
		expect(s.shift).toBeLessThan(0);
		const rowRight = 195 + 307 / 2 + s.shift;
		expect(rowRight).toBeLessThanOrEqual(right);
		expect(right - rowRight).toBeLessThan(1);
		expect(195 - 307 / 2 + s.shift).toBeGreaterThanOrEqual(phone.dockLeft);
	});

	it('drops the folded tabs’ ^ when sliding alone is not enough', () => {
		// A 360 px phone: 292 px from the dock's edge to the buttons.
		const narrow = { dockLeft: 10, dockRight: 350, layersLeft: 308, chevrons: 3 };
		const s = placeTabs({ ...narrow, width: 307 });
		expect(s).toMatchObject({ tight: true, slotted: true });
		const w = 307 - 3 * CHEVRON_PX;
		expect(180 + w / 2 + s.shift).toBeLessThanOrEqual(narrow.layersLeft - SLOT_GAP);
	});

	it('leaves the buttons above a row too wide for both', () => {
		expect(placeTabs({ ...phone, width: 400 })).toEqual({
			shift: 0,
			tight: false,
			slotted: false
		});
	});
});

describe('coversTools', () => {
	it('is clear for a short control (Base), covering for one as wide as the dock', () => {
		expect(coversTools({ ...phone, width: 170 })).toBe(false);
		expect(coversTools({ ...phone, width: 370 })).toBe(true);
	});

	it('keeps the gap to the buttons', () => {
		const widest = 2 * (right - 195);
		expect(coversTools({ ...phone, width: widest })).toBe(false);
		expect(coversTools({ ...phone, width: widest + 1 })).toBe(true);
	});
});
