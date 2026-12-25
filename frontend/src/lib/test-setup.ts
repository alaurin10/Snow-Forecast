// jsdom has no ResizeObserver (Svelte's bind:clientWidth uses it). Charts in
// tests get a fixed width prop, so a no-op observer is enough.
class NoopResizeObserver {
	observe() {}
	unobserve() {}
	disconnect() {}
}
globalThis.ResizeObserver ??= NoopResizeObserver as unknown as typeof ResizeObserver;
// jsdom answers media queries, but can't animate (no element.animate). Without matchMedia
// the app holds still and shows final states (motion.ts), at its desktop layout.
Reflect.deleteProperty(window, 'matchMedia');
// Nor does it take a made-up pointer event's pointer as one it can capture.
Element.prototype.setPointerCapture = () => {};
