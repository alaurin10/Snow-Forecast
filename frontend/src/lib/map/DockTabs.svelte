<!--
  One row naming the controls at the foot of the map, each with what it shows now
  ("Terrain · Slope", "Weather · Off"; on phones just "Slope" once something is chosen). A tap opens that control above the row (and folds
  the one that was open); a tap on the open one folds it, leaving just this row.
  The open one names its control ("Weather"), not its choice: the choice is raised in its
  row of types just above, so the tab doesn't say it twice. Its screen-reader name still
  says both ("Weather: Radar & forecast").
-->
<script lang="ts">
	import { glide } from '../glide';
	import { dragscroll } from '../dragscroll';
	interface Tab {
		id: string;
		title: string;
		/** What it shows now, in a word, on the tab ("Slope", "Off"); may be empty. */
		value: string;
		/** More of the same, for screen readers and on hover. */
		status: string;
		/** An icon (an SVG path on a 24 px grid) shown in place of the name on phones. */
		icon?: string;
	}

	interface Props {
		tabs: Tab[];
		open: string | null;
		onpick: (id: string | null) => void;
	}

	let { tabs, open, onpick }: Props = $props();
</script>

<div class="docktabs glass" role="group" aria-label="Map controls" use:glide use:dragscroll>
	{#each tabs as t (t.id)}
		{@const isOpen = open === t.id}
		<button
			class:chosen={!!t.value && t.value !== 'Off' && !isOpen}
			class:iconic={!!t.icon}
			aria-pressed={open === t.id}
			aria-label="{t.title}: {t.status}"
			title="{t.title}: {t.status}"
			onclick={() => onpick(open === t.id ? null : t.id)}
		>
			{#if t.icon}<svg class="icon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"
					><path d={t.icon} /></svg
				>{/if}<span>{t.title}</span>{#if t.value && !isOpen}<b class:off={t.value === 'Off'}
					>{t.value}</b
				>{/if}
			<svg
				class="chev"
				class:down={open === t.id}
				viewBox="0 0 24 24"
				width="13"
				height="13"
				aria-hidden="true"><path d="M6 15l6-6 6 6" /></svg
			>
		</button>
	{/each}
</div>

<style>
	.docktabs {
		justify-self: center;
		width: auto !important;
		max-width: 100%;
		display: flex;
		gap: 2px;
		padding: 3px;
		border-radius: 999px;
		background: color-mix(in srgb, var(--surface) 88%, transparent);
		overflow-x: auto;
		scrollbar-width: none;
	}
	.docktabs::-webkit-scrollbar {
		display: none;
	}
	button {
		flex: none;
		display: inline-flex;
		align-items: center;
		gap: 5px;
		height: 32px;
		padding: 0 12px;
		border: 0;
		border-radius: 999px;
		background: transparent;
		color: var(--text-2);
		font: inherit;
		font-size: var(--fs-xs);
		font-weight: 500;
		white-space: nowrap;
		cursor: pointer;
		transition:
			background-color var(--ease),
			box-shadow var(--ease),
			color var(--ease);
	}
	button[aria-pressed='true'] {
		background: var(--sel);
		color: var(--text);
		box-shadow: var(--sel-shadow);
	}
	b {
		font-weight: 650;
		color: var(--text);
	}
	b.off {
		font-weight: 500;
		color: var(--text-3);
	}
	/* Phones: a tab with something chosen shows just that ("Satellite", "Snow total"),
	   so Base, Terrain and Weather fit one row; an Off tab keeps its name. */
	@media (max-width: 640px) {
		/* Tight enough that the row, with the open tab's name, still leaves room beside it
		   for the map's buttons (MapView's slotFree). */
		button {
			gap: 3px;
			padding: 0 8px;
		}
		button.chosen span,
		button.iconic span {
			display: none;
		}
	}
	.icon {
		display: none;
	}
	/* Up when folded (it opens upward), down when open: it turns rather than swapping. */
	.chev {
		transition: transform 300ms var(--ease-spring);
	}
	.chev.down {
		transform: rotate(180deg);
	}
	@media (max-width: 640px) {
		.icon {
			display: block;
		}
	}
	svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2.2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
</style>
