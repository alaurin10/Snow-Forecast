<!-- A yes-or-no question in the app's popup, in place of the browser's own box. -->
<script lang="ts">
	import Popup from './Popup.svelte';

	interface Props {
		title: string;
		text?: string;
		/** The button that goes ahead: "Remove". */
		action: string;
		onaccept: () => void;
		oncancel: () => void;
	}

	let { title, text = '', action, onaccept, oncancel }: Props = $props();
</script>

<Popup {title} ask onclose={oncancel}>
	{#if text}<p>{text}</p>{/if}
	<div class="actions">
		<button class="btn" onclick={oncancel}>Cancel</button>
		<button class="btn primary" onclick={onaccept}>{action}</button>
	</div>
</Popup>

<style>
	p {
		margin: 0;
		font-size: var(--fs-sm);
	}
	.actions {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
	}
</style>
