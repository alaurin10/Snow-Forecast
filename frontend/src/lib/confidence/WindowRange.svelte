<!--
  One window's answer on a line: the likely range as a capsule with its low and high
  ends written beside it, and the expected total as a tick with its amount above. Every
  number is on the bar itself, so it needs no axis or legend. Both windows share one
  scale (`max`), so their ranges compare by eye. The models' own totals are in
  ModelSpread, under the tab's details.
-->
<script lang="ts">
	import { scaleLinear } from 'd3-scale';
	import { roughSnow, type WindowRead } from '../confidence';
	import { converters, type UnitSystem } from '../units';

	interface Props {
		read: WindowRead;
		/** The scale's top, in cm (the same for every window shown together). */
		max: number;
		units: UnitSystem;
		width?: number;
	}

	let { read, max, units, width: fixedWidth }: Props = $props();
	let measured = $state(0);
	const W = $derived(fixedWidth ?? measured);
	const c = $derived(converters(units));
	// The side margins hold the low and high labels, so a range starting at 0 still has
	// room for its "0" to the left.
	const M = { top: 24, right: 34, bottom: 2, left: 34 };
	const H = 58;
	const ih = H - M.top - M.bottom;
	const cy = ih / 2;
	const iw = $derived(Math.max(0, W - M.left - M.right));
	const x = $derived(
		scaleLinear()
			.domain([0, Math.max(c.snow(max) ?? 1, units === 'imperial' ? 2 : 5)])
			.range([0, iw])
			.clamp(true)
	);
	const px = (cm: number | null) => x(c.snow(cm) ?? 0);
	const r = (cm: number | null) => roughSnow(cm, units);
	const hasRange = $derived(read.lo !== null && read.hi !== null);
	// Both ends round to the same number ("0–0"): the tick says it all.
	const ends = $derived(hasRange && r(read.lo) !== r(read.hi));
	const expText = $derived(`${r(read.snow_cm)} ${c.snowUnit}`);
	// About 8 px a character at this size.
	const textW = (t: string) => t.length * 8;
	const loX = $derived(px(read.lo));
	const hiX = $derived(Math.max(px(read.hi), loX + 4));
	// Where the end labels sit, so the track breaks around them instead of running through.
	const gaps = $derived<[number, number][]>(
		ends
			? [
					[loX - 12 - textW(r(read.lo)), loX - 4],
					[hiX + 4, hiX + 12 + textW(r(read.hi))]
				]
			: []
	);
	const track = $derived.by(() => {
		const out: [number, number][] = [];
		let at = 0;
		for (const [a, b] of gaps) {
			if (a > at) out.push([at, Math.min(a, iw)]);
			at = Math.max(at, b);
		}
		if (at < iw) out.push([at, iw]);
		return out;
	});
	// The total well outside its range: a dashed link from the range to the tick shows
	// the gap between them.
	const link = $derived.by((): [number, number] | null => {
		if (!hasRange || read.snow_cm === null || !read.apart) return null;
		const t = px(read.snow_cm);
		return read.apart === 'more'
			? [ends ? gaps[1][1] : hiX + 4, t - 6]
			: [t + 6, ends ? gaps[0][0] : loX - 4];
	});
	// Keep the expected label on the card: its middle no closer to an edge than half its
	// width (about 8 px a character at this size).
	const expX = $derived.by(() => {
		const half = (expText.length * 8) / 2;
		return Math.min(Math.max(px(read.snow_cm), half - M.left), iw + M.right - half);
	});
	const label = $derived(
		`${read.label}: about ${expText}` +
			(hasRange
				? read.basis === 'ensemble'
					? `, 8 in 10 chance of ${r(read.lo)} to ${r(read.hi)} ${c.snowUnit}`
					: `, the models range from ${r(read.lo)} to ${r(read.hi)} ${c.snowUnit}`
				: '')
	);
</script>

<div class="range" bind:clientWidth={measured}>
	{#if W > 0}
		<svg width={W} height={H} role="img" aria-label={label}>
			<g class="plot" transform="translate({M.left},{M.top})" data-iw={iw} data-ih={ih}>
				{#each track as [a, b], i (i)}
					<line class="track" x1={a} x2={b} y1={cy} y2={cy} />
				{/each}
				{#if link && link[1] > link[0]}
					<line class="mark link" x1={link[0]} x2={link[1]} y1={cy} y2={cy} />
				{/if}
				{#if hasRange}
					<rect class="mark band" x={loX} y={cy - 10} width={hiX - loX} height="20" rx="10" />
					{#if ends}
						<text class="end" x={loX - 8} y={cy + 5} text-anchor="end">{r(read.lo)}</text>
						<text class="end" x={hiX + 8} y={cy + 5}>{r(read.hi)}</text>
					{/if}
				{/if}
				{#if read.snow_cm !== null}
					<line class="mark cons" x1={px(read.snow_cm)} x2={px(read.snow_cm)} y1={1} y2={ih - 1} />
					<text class="exp" x={expX} y={-8} text-anchor="middle">{expText}</text>
				{/if}
			</g>
		</svg>
	{/if}
</div>

<style>
	.range {
		min-width: 0;
	}
	svg {
		display: block;
		overflow: visible;
	}
	.track {
		stroke: var(--grid);
		stroke-width: 4;
		stroke-linecap: round;
	}
	.link {
		stroke: var(--warn);
		stroke-width: 2;
		stroke-dasharray: 3 5;
		stroke-linecap: round;
	}
	.band {
		fill: color-mix(in srgb, var(--snow) 32%, transparent);
	}
	.cons {
		stroke: var(--text);
		stroke-width: 4;
		stroke-linecap: round;
	}
	.exp {
		fill: var(--text);
		font-size: 14px;
		font-weight: 700;
		font-variant-numeric: tabular-nums;
	}
	.end {
		fill: var(--text-2);
		font-size: 14px;
		font-weight: 600;
		font-variant-numeric: tabular-nums;
	}
</style>
