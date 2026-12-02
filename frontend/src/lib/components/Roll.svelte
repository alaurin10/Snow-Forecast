<!-- A number that rolls to its new value: switch the elevation and the totals count up or
     down to the new ones instead of jumping. With `fromZero`, it also counts up when it
     first appears. Motion Full only (Settings: "Subtle: no falling snow or count-ups"); a
     roll is about half a second, and the final value is the text the rest of the time.
     It rolls the raw value, so `format` (units, rounding) is right on every frame. -->
<script lang="ts">
	import { untrack } from 'svelte';
	import { lively } from '../motion';

	interface Props {
		value: number | null | undefined;
		format: (v: number | null | undefined) => string;
		/** Count up from zero when it first shows. */
		fromZero?: boolean;
		/** Wait this long (ms) before rolling: to land with other things moving. */
		delay?: number;
		duration?: number;
	}

	let { value, format, fromZero = false, delay = 0, duration = 650 }: Props = $props();

	// What's on screen: the value itself, except while rolling.
	let shown = $state<number | null | undefined>(null);
	let started = false;

	$effect(() => {
		const to = value;
		// From wherever it is now (mid-roll, if the value changed again), not from the old end.
		const from = started ? untrack(() => shown) : fromZero ? 0 : to;
		started = true;
		if (
			to == null ||
			from == null ||
			!Number.isFinite(to) ||
			!Number.isFinite(from) ||
			Math.abs(to - from) < 1e-6 ||
			!lively()
		) {
			shown = to;
			return;
		}
		let raf = 0;
		let t0: number | null = null;
		shown = from;
		const tick = (now: number) => {
			t0 ??= now + delay;
			const p = Math.min(1, Math.max(0, (now - t0) / duration));
			// Ease out: quick at first, settling on the number.
			const e = 1 - Math.pow(1 - p, 3);
			shown = p >= 1 ? to : from + (to - from) * e;
			if (p < 1) raf = requestAnimationFrame(tick);
		};
		raf = requestAnimationFrame(tick);
		return () => cancelAnimationFrame(raf);
	});
</script>

{format(shown === null && value != null ? value : shown)}
