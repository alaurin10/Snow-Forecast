// Phones and tablets: where the row of map tabs (Base, Terrain, Weather) stands, so the
// map's buttons (Locate, 3D and More, or the one button they fold into) always keep their
// place right on Layers, beside the row, with no gap above Layers.
//
// The row is centred over the tab bar when it fits. When it's too wide for that, it slides
// left, just far enough to clear the buttons. When it's too wide even from the dock's left
// edge, the folded tabs drop their small ^ (tight). Only a row too wide for both leaves
// the buttons to stand above it.

/** A tab's ^ (13 px) and the gap before it, at phone sizes (DockTabs.svelte). */
export const CHEVRON_PX = 16;
/** The least room between the row and the buttons. */
export const SLOT_GAP = 6;

export interface TabSlotInput {
	/** The dock's left and right edges (px, window coordinates). */
	dockLeft: number;
	dockRight: number;
	/** Layers' left edge: the buttons' column stands on it. */
	layersLeft: number;
	/** The row's full width, with every ^ shown. */
	width: number;
	/** How many ^ tight would hide (the folded tabs'). */
	chevrons: number;
}

export interface TabSlot {
	/** How far to move the row from the centre (px; 0 or negative, to the left). */
	shift: number;
	/** Hide the folded tabs' ^. */
	tight: boolean;
	/** The buttons stand on Layers beside the row (else above it). */
	slotted: boolean;
}

/** Whether an open control this wide (centred in the dock) would cover the buttons' column. */
export function coversTools(
	i: Pick<TabSlotInput, 'dockLeft' | 'dockRight' | 'layersLeft' | 'width'>
) {
	return (i.dockLeft + i.dockRight + i.width) / 2 > i.layersLeft - SLOT_GAP;
}

export function placeTabs(i: TabSlotInput): TabSlot {
	const right = i.layersLeft - SLOT_GAP;
	const centre = (i.dockLeft + i.dockRight) / 2;
	// The shift that puts a row this wide clear of the buttons, or null if none can.
	const fit = (w: number): number | null => {
		if (centre + w / 2 <= right) return 0;
		if (i.dockLeft + w <= right) return Math.floor(right - (centre + w / 2));
		return null;
	};
	const full = fit(i.width);
	if (full !== null) return { shift: full, tight: false, slotted: true };
	const tight = fit(i.width - i.chevrons * CHEVRON_PX);
	if (tight !== null) return { shift: tight, tight: true, slotted: true };
	return { shift: 0, tight: false, slotted: false };
}
