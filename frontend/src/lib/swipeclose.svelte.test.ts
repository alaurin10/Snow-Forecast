// Runs in jsdom (the ".svelte.test" name picks the browser test project).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { swipeClose } from './swipeclose';

/** A touch on `el`, moved down by `dy` and lifted. */
function pull(el: Element, dy: number) {
	const send = (type: string, y: number, at: number) => {
		const e = new Event(type, { bubbles: true, cancelable: true });
		Object.defineProperty(e, 'touches', {
			value: type === 'touchend' ? [] : [{ clientX: 50, clientY: y }]
		});
		Object.defineProperty(e, 'timeStamp', { value: at });
		el.dispatchEvent(e);
	};
	send('touchstart', 100, 0);
	send('touchmove', 100 + dy / 2, 400);
	send('touchmove', 100 + dy, 800);
	send('touchend', 100 + dy, 800);
}

describe('swipeClose', () => {
	beforeEach(() => void vi.useFakeTimers());
	afterEach(() => {
		vi.useRealTimers();
		document.body.innerHTML = '';
	});

	function setup() {
		document.body.innerHTML =
			'<div id="card"><header>Title</header><div id="body"><ul id="list"><li id="row">Row</li></ul></div></div>';
		const card = document.getElementById('card')!;
		Object.defineProperty(card, 'offsetHeight', { value: 600 });
		const onclose = vi.fn();
		swipeClose(card, { onclose });
		return { onclose, at: (id: string) => document.getElementById(id)! };
	}

	it('closes from anywhere on it while nothing is scrolled', () => {
		const { onclose, at } = setup();
		pull(at('row'), 120);
		vi.runAllTimers();
		expect(onclose).toHaveBeenCalledOnce();
	});

	it('leaves a list or content that is scrolled down to scroll back up', () => {
		const { onclose, at } = setup();
		at('list').scrollTop = 40;
		pull(at('row'), 120);
		at('list').scrollTop = 0;
		at('body').scrollTop = 40;
		pull(at('row'), 120);
		vi.runAllTimers();
		expect(onclose).not.toHaveBeenCalled();
		// Its header still does.
		pull(document.querySelector('header')!, 120);
		vi.runAllTimers();
		expect(onclose).toHaveBeenCalledOnce();
	});
});
