import { still } from './motion';

/**
 * use:fadein — a picture that's still loading fades in when it arrives, instead of
 * popping in. Only the first time: a webcam that refreshes keeps its old frame until the
 * new one is ready, so there's nothing to fade.
 */
export function fadein(img: HTMLImageElement) {
	if (img.complete || still()) return;
	img.style.opacity = '0';
	const show = () => {
		done();
		img.style.opacity = '';
		img.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 320, easing: 'ease-out' });
	};
	const done = () => {
		img.removeEventListener('load', show);
		img.removeEventListener('error', done);
		img.style.opacity = '';
	};
	img.addEventListener('load', show);
	// A broken picture shows straight away (its own fallback takes over).
	img.addEventListener('error', done);
	return { destroy: done };
}
