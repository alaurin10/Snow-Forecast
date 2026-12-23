<!--
  What lies on the older snow, station by station: what is left of each day's snow, the
  newest on top, in the colour of the air it fell in, with a line where the surface thawed
  and froze again. All on one scale, over the same line: the snow these days fell on.
-->
<script lang="ts">
	import type { SnowLayer } from '../types.gen';
	import { tempColor } from '../map/precip/totalgl';
	import { weekday } from '../time';
	import { converters, distance, elevation, type UnitSystem } from '../units';
	import { spread, type Pit } from './board';

	interface Props {
		pits: Pit[];
		/** The board's five days. */
		dates: string[];
		units: UnitSystem;
	}

	let { pits, dates, units }: Props = $props();
	const c = $derived(converters(units));

	const LABEL = 18; // px, a line of text
	const most = $derived(
		Math.max(20, ...pits.map((p) => p.layers.reduce((a, x) => a + (x.cm ?? 0), 0)))
	);
	/** The new snow's plot (px): deeper with more of it, with room for every label. */
	const H = $derived(
		Math.max(Math.min(168, most * 3.2), ...pits.map((p) => (p.layers.length + 0.5) * LABEL))
	);
	const amount = (cm: number) => {
		const v = c.snow(cm) ?? 0;
		return `${v < 0.95 && units === 'imperial' ? v.toFixed(1) : Math.round(v)}`;
	};
	const deg = (t: number) => `${Math.round(c.temp(t) ?? 0) || 0}°`;

	interface Drawn extends SnowLayer {
		y: number;
		h: number;
		label: number;
	}
	/** Each layer's place from the top of the plot, sitting on the old snow at its foot. */
	const drawn = $derived(
		pits.map((p) => {
			const px = (cm: number) => (cm / most) * H;
			let y = H - px(p.layers.reduce((a, x) => a + (x.cm ?? 0), 0));
			const at = p.layers.map((x) => {
				const h = px(x.cm ?? 0);
				y += h;
				return { ...x, y: y - h, h };
			});
			const labels = spread(
				at.map((x) => x.y + x.h / 2),
				LABEL,
				LABEL / 2,
				H - LABEL / 2
			);
			return { ...p, layers: at.map((x, i): Drawn => ({ ...x, label: labels[i] })) };
		})
	);
	const spoken = (x: SnowLayer) =>
		x.crust
			? `Crust, ${weekday(dates[x.day])}`
			: `${amount(x.cm ?? 0)} ${c.snowUnit}, ${weekday(dates[x.day])}`;
</script>

<section class="card lay" aria-labelledby="lay-h">
	<div class="top">
		<h2 id="lay-h">Layers</h2>
		<span>{c.snowUnit}</span>
	</div>
	<div class="pits" style:--n={pits.length}>
		{#each drawn as p (p.id)}
			<div class="pit">
				<div class="name">
					<b>{p.name}</b>
					<span class="num"
						>{elevation(p.elev_m, units)}{p.km === null ? '' : ` · ${distance(p.km, units)}`}</span
					>
				</div>
				<div class="hole" style:height="{H}px">
					{#each p.layers as x, i (i)}
						{#if x.crust}
							<i class="crust" style:top="{x.y}px"></i>
						{:else}
							<i
								class="snow"
								style:top="{x.y}px"
								style:height="{Math.max(2, x.h - 1)}px"
								style:background={x.temp_c == null
									? 'var(--snow)'
									: `rgb(${tempColor(x.temp_c).join(',')})`}
							></i>
						{/if}
						<span class="lb num" class:cr={x.crust} style:top="{x.label}px" title={spoken(x)}>
							{#if x.crust}
								<b>Crust</b> <small>{weekday(dates[x.day])}</small>
							{:else}
								<b>{amount(x.cm ?? 0)}</b> <small>{weekday(dates[x.day])}</small>
								{#if x.temp_c != null}<small class="t">{deg(x.temp_c)}</small>{/if}
							{/if}
						</span>
					{/each}
				</div>
				<div class="old num">
					<i></i>
					<span><b>{amount(p.old_cm)}</b> <small>Older</small></span>
				</div>
			</div>
		{/each}
	</div>
</section>

<style>
	.lay {
		display: grid;
		gap: 12px;
	}
	.top {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		height: 24px;
		font-size: var(--fs-xs);
		color: var(--text-3);
	}
	h2 {
		margin: 0;
		color: var(--text);
	}
	.pits {
		display: grid;
		grid-template-columns: repeat(var(--n), minmax(0, 340px));
		gap: 0 18px;
	}
	.pit {
		--bar: 64px;
		min-width: 0;
	}
	.name {
		display: grid;
		align-content: start;
		height: 44px;
	}
	.name b {
		overflow: hidden;
		font-size: var(--fs-sm);
		font-weight: 650;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.name span {
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.hole {
		position: relative;
	}
	.hole i {
		position: absolute;
		left: 0;
		width: var(--bar);
	}
	.hole .snow {
		border-radius: 2px;
		box-shadow: inset 0 0 0 1px rgb(13 27 48 / 0.12);
	}
	.hole .crust {
		z-index: 1;
		height: 4px;
		margin-top: -2px;
		border-radius: 2px;
		background: var(--ice);
	}
	.lb,
	.old span {
		font-size: var(--fs-sm);
		line-height: 18px;
		white-space: nowrap;
	}
	.lb {
		position: absolute;
		left: calc(var(--bar) + 10px);
		transform: translateY(-50%);
	}
	b {
		font-weight: 700;
	}
	small {
		margin-left: 3px;
		font-size: var(--fs-xs);
		color: var(--text-2);
	}
	.cr b {
		color: var(--ice-ink);
	}
	.old {
		display: grid;
		grid-template-columns: var(--bar) minmax(0, 1fr);
		gap: 10px;
		align-items: center;
		height: 44px;
		margin-top: 1px;
	}
	/* The old snow goes on down: its foot is torn off. */
	.old i {
		height: 100%;
		background: color-mix(in srgb, var(--text-3) 34%, transparent);
		clip-path: polygon(
			0 0,
			100% 0,
			100% 82%,
			83% 100%,
			67% 82%,
			50% 100%,
			33% 82%,
			17% 100%,
			0 82%
		);
	}
	@media (max-width: 760px) {
		.pits {
			grid-template-columns: repeat(min(var(--n), 3), minmax(0, 1fr));
			gap: 14px 8px;
		}
		.pit {
			--bar: 28px;
		}
		.name {
			height: 56px;
		}
		.name b {
			display: -webkit-box;
			-webkit-box-orient: vertical;
			-webkit-line-clamp: 2;
			line-clamp: 2;
			font-size: var(--fs-xs);
			line-height: 16px;
			white-space: normal;
		}
		.lb {
			left: calc(var(--bar) + 6px);
		}
		.lb,
		.old span {
			font-size: var(--fs-xs);
		}
		.old {
			gap: 6px;
		}
		small {
			margin-left: 1px;
			font-size: var(--fs-2xs);
		}
	}
</style>
