<!-- The elevation the numbers on a page are at. Each tap steps to the next one up (and from
     the summit back to the base) for the whole app, like a pick on a location's page. -->
<script lang="ts">
	import { BANDS, BAND_WORD, nextBand } from '../bands';
	import { prefs } from '../prefs.svelte';

	interface Props {
		/** Over a column of numbers: what they are, as a line under the elevation. Without it,
		 *  a pill by itself. */
		unit?: string;
	}
	let { unit }: Props = $props();
</script>

<button
	class={unit ? 'over' : 'pill glass'}
	onclick={() => prefs.setBand(nextBand(prefs.band))}
	aria-label="Elevation: {BAND_WORD[prefs.band]}. Change."
>
	<span class="pick">
		<!-- All three in one place, so the button is the same size whichever shows. -->
		<span class="words"
			>{#each BANDS as b (b)}<span class:on={b === prefs.band}>{BAND_WORD[b]}</span>{/each}</span
		>
		<svg viewBox="0 0 24 24" width={unit ? 12 : 15} height={unit ? 12 : 15} aria-hidden="true"
			><path d="M8 5v14M8 19l-3-3M8 19l3-3M16 19V5M16 5l-3 3M16 5l3 3" /></svg
		>
	</span>
	{#if unit}<span>{unit}</span>{/if}
</button>

<style>
	button {
		border: 0;
		color: inherit;
		font: inherit;
		white-space: nowrap;
		cursor: pointer;
	}
	/* The column's full width and the header's full height take the tap. */
	.over {
		display: flex;
		flex-direction: column;
		justify-content: center;
		align-items: flex-end;
		width: 100%;
		height: 44px;
		padding: 0;
		background: none;
	}
	.pill {
		position: relative;
		padding: 6px 14px;
		border-radius: 999px;
	}
	/* A finger's room above and below the pill. */
	.pill::after {
		content: '';
		position: absolute;
		inset: -7px 0;
	}
	.pick {
		display: flex;
		align-items: center;
		gap: 6px;
		color: var(--text);
		font-size: var(--fs-sm);
		font-weight: 600;
	}
	.over .pick {
		gap: 2px;
		line-height: 1.2;
	}
	svg {
		flex: none;
		fill: none;
		stroke: var(--accent);
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
	.words {
		display: grid;
	}
	.words span {
		grid-area: 1 / 1;
		visibility: hidden;
	}
	.words .on {
		visibility: visible;
	}
	.over .words {
		text-align: right;
	}
	.pill .words {
		text-align: left;
	}
</style>
