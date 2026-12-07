// A sideways-scrolling row a mouse can drag and wheel along.
import { describe, expect, it, vi } from 'vitest';
import { dragscroll } from './dragscroll';

/** A row 200 px wide holding 500 px of buttons (jsdom lays nothing out). */
function row() {
	const node = document.createElement('div');
	const button = document.createElement('button');
	node.append(button);
	document.body.append(node);
	let left = 0;
	Object.defineProperties(node, {
		scrollWidth: { get: () => 500 },
		clientWidth: { get: () => 200 },
		scrollLeft: {
			get: () => left,
			set: (v: number) => (left = Math.max(0, Math.min(300, v)))
		}
	});
	const action = dragscroll(node);
	return { node, button, action };
}

const pointer = (type: string, x: number, pointerType = 'mouse') =>
	new PointerEvent(type, { clientX: x, pointerId: 1, pointerType, button: 0, bubbles: true });

describe('dragscroll', () => {
	it('drags the row along with the mouse, and the drag is not a click', () => {
		const { node, button, action } = row();
		const clicked = vi.fn();
		button.addEventListener('click', clicked);
		button.dispatchEvent(pointer('pointerdown', 300));
		button.dispatchEvent(pointer('pointermove', 250));
		button.dispatchEvent(pointer('pointermove', 180));
		expect(node.scrollLeft).toBe(120);
		button.dispatchEvent(pointer('pointerup', 180));
		button.dispatchEvent(new MouseEvent('click', { bubbles: true }));
		expect(clicked).not.toHaveBeenCalled();
		action.destroy();
	});

	it('leaves a click a click', () => {
		const { node, button, action } = row();
		const clicked = vi.fn();
		button.addEventListener('click', clicked);
		button.dispatchEvent(pointer('pointerdown', 100));
		button.dispatchEvent(pointer('pointermove', 102));
		button.dispatchEvent(pointer('pointerup', 102));
		button.dispatchEvent(new MouseEvent('click', { bubbles: true }));
		expect(clicked).toHaveBeenCalledOnce();
		expect(node.scrollLeft).toBe(0);
		action.destroy();
	});

	it('leaves touch to the browser', () => {
		const { node, button, action } = row();
		button.dispatchEvent(pointer('pointerdown', 300, 'touch'));
		button.dispatchEvent(pointer('pointermove', 100, 'touch'));
		expect(node.scrollLeft).toBe(0);
		action.destroy();
	});

	it('turns the up-and-down wheel sideways, until the end', () => {
		const { node, action } = row();
		const down = new WheelEvent('wheel', { deltaY: 100, cancelable: true });
		node.dispatchEvent(down);
		expect(node.scrollLeft).toBe(100);
		expect(down.defaultPrevented).toBe(true);
		node.scrollLeft = 300;
		const past = new WheelEvent('wheel', { deltaY: 100, cancelable: true });
		node.dispatchEvent(past);
		// At the end, the page gets it.
		expect(past.defaultPrevented).toBe(false);
		action.destroy();
	});
});
