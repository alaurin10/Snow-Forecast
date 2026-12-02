<!--
  Where each model stands for one window: a dot per model in its own colour over the
  ensembles' likely range, the app's forecast as a tick, then each model's total in
  words and one sentence on how they line up. Windows shown together share one scale.
-->
<script lang="ts">
	import { scaleLinear } from 'd3-scale';
	import { countWord, modelName, outlierOf, roughSnow, type WindowRead } from '../confidence';
	import { MODEL_NAMES, modelColor } from '../models';
	import { converters, snow, snowNum, type UnitSystem } from '../units';

	interface Props {
		read: WindowRead;
		/** The scale's top, in cm. */
		max: number;
		units: UnitSystem;
		width?: number;
	}

	let { read, max, units, width: fixedWidth }: Props = $props();
	let measured = $state(0);
	const W = $derived(fixedWidth ?? measured);
	const c = $derived(converters(units));
	const M = { top: 4, right: 8, bottom: 4, left: 8 };
	const H = 30;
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
	const label = $derived(
		read.models.map((m) => `${MODEL_NAMES[m.model] ?? m.model} ${snow(m.cm, units)}`).join(', ')
	);
	const r = (cm: number) => roughSnow(cm, units);
	const note = $derived.by(() => {
		const ms = read.models;
		if (ms.length < 2) return 'Too few models reach the end of this window to compare.';
		const odd = outlierOf(ms);
		if (odd) {
			const others = `${r(odd.lo)}–${r(odd.hi)} ${c.snowUnit}`;
			const gap = odd.side === 'less' ? odd.lo - ms[0].cm : ms[ms.length - 1].cm - odd.hi;
			return `The other ${countWord(odd.agree)} are within ${others}; ${modelName(odd.model)} is ${r(gap)} ${c.snowUnit} ${odd.side === 'less' ? 'lower' : 'higher'}.`;
		}
		const lo = ms[0].cm;
		const hi = ms[ms.length - 1].cm;
		const n = ms.length === 2 ? 'Both' : `All ${countWord(ms.length)}`;
		return r(lo) === r(hi)
			? `${n} models agree on about ${r(lo)} ${c.snowUnit}.`
			: `${n} models fall between ${r(lo)} and ${r(hi)} ${c.snowUnit}, ${r(hi - lo)} ${c.snowUnit} apart.`;
	});
</script>

<div class="spread">
	<div class="plotbox" bind:clientWidth={measured}>
		{#if W > 0 && read.models.length}
			<svg width={W} height={H} role="img" aria-label={label}>
				<g class="plot" transform="translate({M.left},{M.top})" data-iw={iw} data-ih={ih}>
					<line class="track" x1="0" x2={iw} y1={cy} y2={cy} />
					{#if read.lo !== null && read.hi !== null}
						<rect
							class="mark band"
							x={px(read.lo)}
							y={cy - 9}
							width={Math.max(4, px(read.hi) - px(read.lo))}
							height="18"
							rx="9"
						/>
					{/if}
					{#if read.snow_cm !== null}
						<line
							class="mark cons"
							x1={px(read.snow_cm)}
							x2={px(read.snow_cm)}
							y1={1}
							y2={ih - 1}
						/>
					{/if}
					{#each read.models as m (m.model)}
						<circle class="mark dot" cx={px(m.cm)} {cy} r="6" fill={modelColor(m.model)} />
					{/each}
				</g>
			</svg>
		{/if}
	</div>
	{#if read.models.length}
		<ul class="mlist">
			{#each read.models as m (m.model)}
				<li>
					<i class="key" style="background: {modelColor(m.model)}"></i>{MODEL_NAMES[m.model] ??
						m.model}
					<span class="num">{snowNum(m.cm, units)}</span>
				</li>
			{/each}
		</ul>
	{/if}
	<p class="note">{note}</p>
</div>

<style>
	.spread {
		display: grid;
		gap: 8px;
		min-width: 0;
	}
	.plotbox {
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
	.band {
		fill: color-mix(in srgb, var(--snow) 18%, transparent);
	}
	.cons {
		stroke: var(--text);
		stroke-width: 2.5;
		stroke-linecap: round;
	}
	.dot {
		stroke: var(--surface);
		stroke-width: 2;
	}
	.mlist {
		display: flex;
		flex-wrap: wrap;
		gap: 2px 14px;
		margin: 0;
		padding: 0;
		list-style: none;
		font-size: var(--fs-sm);
		color: var(--text-2);
	}
	.mlist .num {
		color: var(--text);
		font-weight: 600;
		margin-left: 3px;
	}
	.key {
		display: inline-block;
		width: 9px;
		height: 9px;
		border-radius: 50%;
		margin-right: 5px;
	}
	.note {
		margin: 0;
		font-size: var(--fs-sm);
	}
</style>
