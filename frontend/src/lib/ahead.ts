// A location's forecast starts loading once its link has been pointed at, or touched, for a
// moment, so it's there by the time the click or the tap lands (its page uses the same copy).
// A pointer crossing a list, or a finger scrolling it, doesn't fetch every row on its way.
//   <a href={…} use:ahead={id}>
import { getSnapshot } from './api';

const WAIT_MS = 100;

/** `id`: the location the link opens; null for none. */
export function ahead(node: HTMLElement, id: string | null) {
	let timer: ReturnType<typeof setTimeout> | undefined;
	const stop = () => clearTimeout(timer);
	const start = () => {
		stop();
		timer = setTimeout(() => id && void getSnapshot(id).catch(() => {}), WAIT_MS);
	};
	for (const e of ['pointerenter', 'focus']) node.addEventListener(e, start);
	for (const e of ['pointerleave', 'blur']) node.addEventListener(e, stop);
	// A finger that moves is most likely scrolling.
	node.addEventListener('pointermove', (e) => e.pointerType === 'touch' && stop());
	return {
		update: (next: string | null) => void (id = next),
		destroy: stop
	};
}
