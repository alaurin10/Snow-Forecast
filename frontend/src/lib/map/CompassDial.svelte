<!--
  The face of the compass at the foot of the map on phones and tablets: a ring of ticks
  that turns with the map, a red mark at north, and the way the map faces in the middle
  ("W"), upright. Just the drawing: MapView's button around it resets north.
-->
<script lang="ts">
	import { heading } from './compass';

	interface Props {
		/** MapLibre's bearing: degrees clockwise from north. */
		bearing: number;
	}

	let { bearing }: Props = $props();

	const TICKS = Array.from({ length: 24 }, (_, i) => i * 15);
	const label = $derived(heading(bearing));
</script>

<svg class="dial" viewBox="0 0 100 100" aria-hidden="true">
	<g style:transform="rotate({-bearing}deg)">
		{#each TICKS as a (a)}
			<line
				class:major={a % 90 === 0}
				x1="50"
				y1={a % 90 === 0 ? 13 : 14}
				x2="50"
				y2={a % 90 === 0 ? 22 : 19}
				transform="rotate({a} 50 50)"
			/>
		{/each}
		<path class="north" d="M50 1.5 57 11.5H43z" />
	</g>
	<text x="50" y="51" class:two={label.length > 1}>{label}</text>
</svg>

<style>
	.dial {
		width: 100%;
		height: 100%;
		overflow: visible;
	}
	g {
		transform-origin: 50px 50px;
	}
	line {
		stroke: currentColor;
		stroke-opacity: 0.45;
		stroke-width: 2.2;
		stroke-linecap: round;
	}
	line.major {
		stroke-opacity: 0.95;
		stroke-width: 3;
	}
	.north {
		fill: #ff453a;
	}
	text {
		fill: currentColor;
		font: 650 32px/1 var(--font-num, system-ui, sans-serif);
		text-anchor: middle;
		dominant-baseline: central;
	}
	text.two {
		font-size: 25px;
	}
</style>
