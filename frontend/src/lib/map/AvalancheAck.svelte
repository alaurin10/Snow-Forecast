<!--
  Shown once per device before the Avalanche layer is first drawn: what it is, what it
  isn't, and an explicit "I understand" before anything shows. Escape, ✕ or a tap off it
  means Cancel.
-->
<script lang="ts">
	import Popup from '../components/Popup.svelte';

	interface Props {
		caption: string;
		onaccept: () => void;
		oncancel: () => void;
	}

	let { caption, onaccept, oncancel }: Props = $props();
</script>

<Popup title="Avalanche (experimental)" ask onclose={oncancel}>
	<div class="text">
		<p><strong>{caption}</strong></p>
		<ul>
			<li>
				Start zones are this app's own arithmetic: the published danger for each elevation band,
				adjusted by slope angle, the bulletin's listed problems, likely wind loading and sun. No
				forecaster made it, and no avalanche center endorses it.
			</li>
			<li>
				Runouts are a rough guide to how far slides of the listed sizes could go. A real one can run
				further, or somewhere else.
			</li>
			<li>
				Elevation bands use approximate treeline numbers. Slopes are smoothed over about 50 m, so
				trees, cornices, rollovers and small steep pitches don't show.
			</li>
			<li>
				It can't tell you a slope is safe. Read the full bulletin, and travel with the training and
				gear to make your own decisions.
			</li>
		</ul>
	</div>
	<div class="actions">
		<button class="btn" onclick={oncancel}>Cancel</button>
		<button class="btn primary" onclick={onaccept}>I understand</button>
	</div>
</Popup>

<style>
	.text {
		font-size: var(--fs-sm);
	}
	p {
		margin: 0 0 6px;
	}
	ul {
		margin: 0;
		padding-left: 18px;
		display: grid;
		gap: 4px;
	}
	.actions {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
	}
</style>
