<!-- The strip under the forecast chart: every day of the forecast in miniature (its snow in
     6-hour bars, its date), with a window over the days the chart shows. The strip picks
     what the chart shows; the chart only reads it.
     Drag the window to move it (a flick coasts), drag a handle beside it to show more or
     fewer days, or tap a day. It follows the finger, then settles on midnight. The handles
     sit outside the window and the window always has a 44 px grab area, so even a one-day
     window drags rather than resizes. A funnel joins the window to the plot above.
     Positions are hours from today's midnight ("strip hours"). A bin can instead hold a
     bar for each of several series side by side, each in its own colour (Compare: each
     location's snow by day). -->
<script module lang="ts">
	export interface StripBin {
		/** Strip hours. */
		a: number;
		b: number;
		/** Height, 0–1 of the tallest bin. */
		h: number;
		kind: 'snow' | 'mix' | 'rain';
		/** Bars side by side in place of the one (heights 0–1, each in its colour). */
		parts?: { key: string; h: number; color: string }[];
	}
	export interface StripDay {
		/** Strip hours: midnight (today: 0) to the next midnight. */
		a: number;
		b: number;
		letter: string;
		num: string;
		/** The day's snow, for wide screens ("3.5"), or "". */
		amount: string;
		today: boolean;
	}
</script>

<script lang="ts">
	import { untrack } from 'svelte';
	import { clampWindow, nearest, windowStarts } from './forecast';

	interface Props {
		/** Hours the strip covers, from today's midnight to the end of the forecast. */
		end: number;
		/** Hours from today's midnight to now: the part of today already gone. */
		now: number;
		/** The hatched hours, if not the part of today already gone ([0, now]). */
		hatch?: [number, number];
		bins: StripBin[];
		days: StripDay[];
		/** The window the chart shows, in strip hours. */
		view: { a: number; b: number };
		/** Where a window this many hours long may start and end (its first and last bar). */
		bounds: (span: number) => [number, number];
		/** The plot, so the funnel can meet its edges (no funnel without it). */
		plot?: HTMLElement | null;
		showAmounts?: boolean;
		/** Read aloud for the slider: "From Wed Dec 2, 5 days". */
		valuetext: string;
		/** The window moved or changed size (strip hours); `done` once it has settled. */
		onchange: (a: number, span: number, done: boolean) => void;
	}
	let {
		end,
		now,
		hatch,
		bins,
		days,
		view,
		bounds,
		plot = null,
		showAmounts = false,
		valuetext,
		onchange
	}: Props = $props();

	const uid = $props.id();
	const MIN_GRAB = 44; // px: the least a window offers to drag
	const HANDLE_REACH = 28; // px beyond the grab area that still takes a handle
	const MIN_SPAN = 18; // hours, while stretching (it settles on whole days)
	// px inside each end of the track: the handles of a window at either end stay on the
	// strip, clear of the screen's edge (where a swipe goes back a page).
	const PAD = 18;
	const reduce =
		typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches;

	let W = $state(0);
	let root = $state<HTMLElement | null>(null);
	// The window as drawn: it follows the chart's window, except while a finger has it or
	// it is gliding, coasting or settling.
	let va = $state(untrack(() => view.a));
	let span = $state(untrack(() => view.b - view.a));
	let drag: {
		mode: 'move' | 'l' | 'r' | 'tap';
		h0: number;
		a0: number;
		anchor: number;
		off: number;
		moved: boolean;
		samples: { t: number; h: number }[];
	} | null = null;
	let anim: {
		t0: number;
		d: number;
		a0: number;
		a1: number;
		s0: number;
		s1: number;
		own: boolean;
	} | null = null;
	let vel = 0; // strip hours per ms, while coasting
	let raf = 0;
	let last = 0;

	/** The track's width between its insets. */
	const TW = $derived(Math.max(1, W - 2 * PAD));
	const x = (h: number) => PAD + (h / Math.max(1, end)) * TW;
	const clampA = (a: number, s: number) => clampWindow(a, s, bounds(s));
	const starts = (s: number) =>
		windowStarts(
			bounds(s),
			days.map((d) => d.a),
			s
		);
	/** Where a window's edge may land: its first bar, each midnight, the end. */
	const edges = (s: number) => {
		const [lo, hi] = bounds(s);
		return [lo, ...days.map((d) => d.a).filter((h) => h > lo && h < hi), hi];
	};

	// The chart's window changed (a range button, the page): glide to it, unless this strip
	// is the one moving it.
	$effect(() => {
		const a = view.a;
		const b = view.b;
		untrack(() => {
			if (drag || vel || anim?.own) return;
			if (!W || reduce) {
				va = a;
				span = b - a;
				anim = null;
				return;
			}
			if (Math.abs(va - a) > 0.01 || Math.abs(span - (b - a)) > 0.01) glide(a, b - a, 320, false);
		});
	});
	$effect(() => () => cancelAnimationFrame(raf));

	function kick() {
		if (!raf && typeof requestAnimationFrame !== 'undefined') {
			last = performance.now();
			raf = requestAnimationFrame(frame);
		}
	}
	function emit(done: boolean) {
		onchange(va, span, done);
	}
	/** Move the drawn window to (a1, s1); `own` when this strip chose it, so it tells the chart. */
	function glide(a1: number, s1: number, d = 320, own = true) {
		s1 = Math.max(MIN_SPAN, s1);
		a1 = clampA(a1, s1);
		if (reduce || !W) {
			va = a1;
			span = s1;
			anim = null;
			if (own) emit(true);
			return;
		}
		anim = { t0: performance.now(), d, a0: va, a1, s0: span, s1, own };
		kick();
	}
	function settle() {
		glide(nearest(clampA(va, span), starts(span)), span, 300);
	}
	function frame(t: number) {
		raf = 0;
		// (A frame's time can be a little before the moment that asked for it.)
		const dt = Math.max(0, Math.min(40, t - last));
		last = t;
		let more = false;
		if (anim) {
			// Never below 0: going backwards from 15 days to 1 would draw the window several times
			// the strip's width, and a phone zooms the whole page out to fit it.
			const p = Math.max(0, Math.min(1, (t - anim.t0) / anim.d));
			const e = 1 - Math.pow(1 - p, 3);
			va = anim.a0 + (anim.a1 - anim.a0) * e;
			span = anim.s0 * Math.pow(anim.s1 / anim.s0, e);
			const own = anim.own;
			if (p < 1) {
				more = true;
				if (own) emit(false);
			} else {
				anim = null;
				if (own) emit(true);
			}
		} else if (vel && !drag) {
			va += vel * dt;
			vel *= Math.pow(0.93, dt / 16);
			const c = clampA(va, span);
			if (c !== va) {
				va = c;
				vel = 0;
			}
			emit(false);
			if (Math.abs(vel) * (TW / Math.max(1, end)) < 0.02) {
				vel = 0;
				settle();
			} else more = true;
		}
		if (more) raf = requestAnimationFrame(frame);
	}

	const hourAt = (e: PointerEvent) =>
		((e.clientX - (root?.getBoundingClientRect().left ?? 0) - PAD) / TW) * end;

	function down(e: PointerEvent) {
		if (!W) return;
		(e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
		anim = null;
		vel = 0;
		const px = (e.clientX - (root?.getBoundingClientRect().left ?? 0)) as number;
		const xa = x(va);
		const xb = x(va + span);
		const mid = (xa + xb) / 2;
		const half = Math.max(MIN_GRAB / 2, (xb - xa) / 2);
		const wide = xb - xa >= 88;
		let mode: 'move' | 'l' | 'r' | 'tap';
		if (px >= mid - half && px <= mid + half)
			mode = wide && px < xa + 8 ? 'l' : wide && px > xb - 8 ? 'r' : 'move';
		else if (px < mid - half && px >= mid - half - HANDLE_REACH) mode = 'l';
		else if (px > mid + half && px <= mid + half + HANDLE_REACH) mode = 'r';
		else mode = 'tap';
		const h = hourAt(e);
		drag = {
			mode,
			h0: h,
			a0: va,
			anchor: mode === 'l' ? va + span : va,
			off: mode === 'l' ? va - h : mode === 'r' ? va + span - h : 0,
			moved: false,
			samples: [{ t: performance.now(), h }]
		};
	}
	function move(e: PointerEvent) {
		if (!drag) return;
		const h = hourAt(e);
		const t = performance.now();
		if (Math.abs(h - drag.h0) > (5 / TW) * end) drag.moved = true;
		drag.samples.push({ t, h });
		drag.samples = drag.samples.filter((q) => t - q.t < 100);
		if (drag.mode === 'tap' && drag.moved) {
			// A drag that starts off the window brings the window to the finger.
			drag.mode = 'move';
			drag.a0 = h - span / 2;
			drag.h0 = h;
		}
		if (drag.mode === 'move') va = clampA(drag.a0 + (h - drag.h0), span);
		else if (drag.mode === 'l') {
			const edge = h + drag.off;
			const [lo] = bounds(Math.max(MIN_SPAN, drag.anchor - edge));
			const a = Math.max(lo, Math.min(drag.anchor - MIN_SPAN, edge));
			span = drag.anchor - a;
			va = a;
		} else if (drag.mode === 'r') {
			const edge = h + drag.off;
			const [, hi] = bounds(Math.max(MIN_SPAN, edge - drag.anchor));
			const b = Math.min(hi, Math.max(drag.anchor + MIN_SPAN, edge));
			span = b - drag.anchor;
			va = drag.anchor;
		} else return;
		emit(false);
	}
	function up() {
		const d = drag;
		drag = null;
		if (!d) return;
		if (d.mode === 'tap') {
			// Centre the window on the day tapped (today: from now).
			const k = days.findIndex((q) => d.h0 >= q.a && d.h0 < q.b);
			const day = days[Math.max(0, k)];
			const n = Math.max(1, Math.round(span / 24));
			const target = day.today ? -Infinity : day.a - Math.floor((n - 1) / 2) * 24;
			glide(nearest(clampA(target, span), starts(span)), span, 420);
			return;
		}
		if (d.mode === 'l' || d.mode === 'r') {
			const c = edges(span);
			let a = va;
			let b = va + span;
			if (d.mode === 'l') {
				a = nearest(a, c);
				if (b - a < 24) a = Math.max(c[0], b - 24);
			} else {
				b = nearest(b, c);
				if (b - a < 24) b = Math.min(c[c.length - 1], a + 24);
			}
			glide(a, b - a, 300);
			return;
		}
		if (!d.moved) return settle();
		// A flick coasts: the speed of the last 80 ms (none if the finger stopped first).
		const t = performance.now();
		const s = d.samples.filter((q) => t - q.t < 80);
		const v = s.length > 1 ? (s[s.length - 1].h - s[0].h) / (s[s.length - 1].t - s[0].t || 1) : 0;
		if (reduce || Math.abs(v) * (TW / Math.max(1, end)) < 0.08) return settle();
		vel = v;
		kick();
	}
	function key(e: KeyboardEvent) {
		// Count from where a glide already under way is heading, so quick presses add up.
		const a = anim?.own ? anim.a1 : va;
		const s = anim?.own ? anim.s1 : span;
		const n = Math.max(1, Math.round(s / 24));
		const c = starts(s);
		if (e.key === 'ArrowRight') glide(c.find((h) => h > a + 0.5) ?? c[c.length - 1], s);
		else if (e.key === 'ArrowLeft') glide([...c].reverse().find((h) => h < a - 0.5) ?? c[0], s);
		else if (e.key === '+' || e.key === '=') glide(a, (n + 1) * 24);
		else if (e.key === '-' && n > 1) glide(a, (n - 1) * 24);
		else if (e.key === 'Home') glide(-Infinity, s);
		else if (e.key === 'End') glide(Infinity, s);
		else return;
		e.preventDefault();
	}

	// The funnel meets the plot's edges; none while the plot is out of sight.
	let inset = $state<{ l: number; r: number } | null>(null);
	$effect(() => {
		const p = plot;
		const r = root;
		if (!p || !r) return;
		const measure = () => {
			const a = p.getBoundingClientRect();
			const b = r.getBoundingClientRect();
			inset = a.width > 0 ? { l: a.left - b.left, r: b.right - a.right } : null;
		};
		measure();
		if (typeof ResizeObserver === 'undefined') return;
		const ro = new ResizeObserver(measure);
		ro.observe(p);
		ro.observe(r);
		return () => ro.disconnect();
	});

	const xa = $derived(x(va));
	const xb = $derived(x(va + span));
	/** How far the handles stand off a window narrower than its grab area. */
	const ext = $derived(Math.max(0, MIN_GRAB / 2 - (xb - xa) / 2));
	const BAR_TOP = $derived(showAmounts ? 16 : 8);
	const BARS_H = 46;
	const binW = $derived(bins.length ? x(bins[0].b) - x(bins[0].a) : 0);
	const inWin = (a: number, b: number) => (a + b) / 2 >= va && (a + b) / 2 <= va + span;
</script>

<div class="lens" bind:this={root} bind:clientWidth={W}>
	{#if inset && W}
		<svg class="funnel" width={W} height="20" aria-hidden="true">
			<path d="M{inset.l} 0H{W - inset.r}L{xb} 20H{xa}Z" class="ffill" />
			<path d="M{inset.l} 0L{xa} 20M{W - inset.r} 0L{xb} 20" class="fedge" />
		</svg>
	{/if}
	<div
		class="strack"
		role="slider"
		tabindex="0"
		aria-label="Days the chart shows"
		aria-valuemin={0}
		aria-valuemax={Math.max(0, days.length - 1)}
		aria-valuenow={Math.max(
			0,
			days.findIndex((d) => va + 1 >= d.a && va + 1 < d.b)
		)}
		aria-valuetext={valuetext}
		onpointerdown={down}
		onpointermove={move}
		onpointerup={up}
		onpointercancel={up}
		onkeydown={key}
	>
		{#if W}
			<svg
				class="sbars"
				width={W}
				viewBox="0 0 {W} {BARS_H}"
				preserveAspectRatio="none"
				aria-hidden="true"
			>
				<defs>
					<pattern
						id="gone-{uid}"
						width="5"
						height="5"
						patternUnits="userSpaceOnUse"
						patternTransform="rotate(45)"><rect width="2" height="5" class="hatch" /></pattern
					>
				</defs>
				<rect
					x={x(hatch?.[0] ?? 0)}
					y="0"
					width={Math.max(0, x(hatch?.[1] ?? now) - x(hatch?.[0] ?? 0))}
					height={BARS_H}
					fill="url(#gone-{uid})"
				/>
				{#each days.slice(1) as d (d.a)}
					<path d="M{x(d.a)} {BAR_TOP}V{BARS_H - 6}" class="sep" />
				{/each}
				{#each bins as b (b.a)}
					{#if b.parts}
						{@const n = b.parts.length}
						{@const room = x(b.b) - x(b.a)}
						{@const pw = Math.max(1.5, Math.min(8, (room * 0.72) / Math.max(1, n) - 1))}
						{@const gap = n > 1 ? Math.min(2, (room * 0.72 - n * pw) / (n - 1)) : 0}
						{@const x0 = (x(b.a) + x(b.b)) / 2 - (n * pw + (n - 1) * gap) / 2}
						{#each b.parts as p, j (p.key)}
							{#if p.h > 0}
								{@const hh = Math.max(1.5, p.h * (BARS_H - 6 - BAR_TOP - 2))}
								<rect
									x={x0 + j * (pw + gap)}
									y={BARS_H - 6 - hh}
									width={pw}
									height={hh}
									rx="1"
									class="part"
									class:in={inWin(b.a, b.b)}
									style:fill={p.color}
								/>
							{/if}
						{/each}
					{:else if b.h > 0}
						{@const hh = Math.max(1.5, b.h * (BARS_H - 6 - BAR_TOP - 2))}
						<rect
							x={x(b.a) + binW * 0.18}
							y={BARS_H - 6 - hh}
							width={binW * 0.64}
							height={hh}
							rx="1"
							class="k-{b.kind}"
							class:in={inWin(b.a, b.b)}
						/>
					{/if}
				{/each}
			</svg>
			{#if showAmounts}
				{#each days as d (d.a)}
					{#if d.amount}<em
							class="samt num"
							style:left="{x(d.a)}px"
							style:width="{x(d.b) - x(d.a)}px">{d.amount}</em
						>{/if}
				{/each}
			{/if}
			<span class="sdim l" style:width="{xa}px"></span>
			<span class="sdim r" style:width="{Math.max(0, W - xb)}px"></span>
			<span class="swin" style:left="{xa}px" style:width="{xb - xa}px" style:--ext="{ext}px"
				><i class="hd l"></i><i class="hd r"></i></span
			>
		{/if}
		{#each days as d (d.a)}
			<span
				class="sday"
				class:in={d.b > va + 2 && d.a < va + span - 2}
				class:today={d.today}
				style:left="{x(d.a)}px"
				style:width="{x(d.b) - x(d.a)}px"><small>{d.letter}</small><b class="num">{d.num}</b></span
			>
		{/each}
	</div>
</div>

<style>
	.lens {
		position: relative;
		display: grid;
		gap: 0;
		min-width: 0;
	}
	.funnel {
		display: block;
		margin: -4px 0 0;
		pointer-events: none;
	}
	.ffill {
		fill: color-mix(in srgb, var(--accent) 9%, transparent);
	}
	.fedge {
		fill: none;
		stroke: color-mix(in srgb, var(--accent) 45%, transparent);
		stroke-width: 1.2;
	}
	/* --short (chart.css): how much shorter it is on a small phone. */
	.strack {
		--bars: calc(46px - var(--short, 0px));
		position: relative;
		height: calc(var(--bars) + 26px);
		border-radius: 14px;
		background: var(--surface-2);
		touch-action: none;
		cursor: pointer;
		user-select: none;
		-webkit-user-select: none;
	}
	/* The handles stand outside the window: take presses a little beyond the strip too. */
	.strack::before {
		content: '';
		position: absolute;
		inset: -6px -14px -4px;
	}
	.sbars {
		position: absolute;
		left: 0;
		top: 0;
		height: var(--bars);
		pointer-events: none;
	}
	.hatch {
		fill: color-mix(in srgb, var(--text) 9%, transparent);
	}
	.sep {
		stroke: var(--grid);
	}
	.sbars rect[class^='k-'] {
		fill: var(--text-3);
		opacity: 0.55;
	}
	.sbars rect.in {
		opacity: 1;
	}
	.sbars rect.k-snow.in {
		fill: var(--snow);
	}
	.sbars rect.k-mix.in {
		fill: var(--mix);
	}
	.sbars rect.k-rain.in {
		fill: var(--rain);
	}
	.sbars rect.part {
		opacity: 0.35;
	}
	.sbars rect.part.in {
		opacity: 1;
	}
	.samt {
		position: absolute;
		top: 3px;
		text-align: center;
		font-style: normal;
		font-size: var(--fs-2xs);
		font-weight: 700;
		color: var(--text-2);
		pointer-events: none;
	}
	.sdim {
		position: absolute;
		top: 0;
		height: var(--bars);
		background: color-mix(in srgb, var(--surface) 55%, transparent);
		pointer-events: none;
	}
	.sdim.l {
		left: 0;
		border-top-left-radius: 14px;
	}
	.sdim.r {
		right: 0;
		border-top-right-radius: 14px;
	}
	.swin {
		position: absolute;
		top: 0;
		height: var(--bars);
		box-sizing: border-box;
		border: 2px solid var(--text);
		border-radius: 12px;
		pointer-events: none;
	}
	.hd {
		position: absolute;
		top: 50%;
		width: 8px;
		height: 24px;
		margin-top: -12px;
		border-radius: 4px;
		background: var(--text);
		box-shadow: 0 1px 5px rgba(0, 0, 0, 0.35);
	}
	.hd::after {
		content: '';
		position: absolute;
		left: 3px;
		top: 7px;
		bottom: 7px;
		width: 2px;
		border-radius: 1px;
		background: var(--surface-2);
	}
	.hd.l {
		right: calc(100% + 3px + var(--ext, 0px));
	}
	.hd.r {
		left: calc(100% + 3px + var(--ext, 0px));
	}
	.sday {
		position: absolute;
		bottom: 4px;
		display: grid;
		justify-items: center;
		line-height: 1.05;
		pointer-events: none;
	}
	.sday small {
		font-size: var(--fs-3xs);
		font-weight: 500;
		color: var(--text-3);
	}
	.sday b {
		font-size: var(--fs-2xs);
		font-weight: 700;
		color: var(--text-3);
	}
	.sday.in b {
		color: var(--text);
	}
	.sday.today b {
		color: var(--accent-ink);
	}
	.strack:focus-visible {
		outline: 2px solid var(--focus);
		outline-offset: 2px;
	}
</style>
