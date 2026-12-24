<!-- The app's one popup window, whatever opens it: a card in the middle of the screen, a
     little low (nearer the thumb), over the dimmed page, which is inert until it closes.
     A tap off it, its ✕, Escape or a swipe down (from its header, or anywhere once its
     content is at the top) drops it away. The header stays put and the content scrolls.
     Its look (.popcard and the rest) is in theme.css, shared with the map's panels.

     Nothing jumps: it never gets shorter while it's open (a filtered list, a smaller
     choice), and once it's been touched, anything that makes it taller grows it downward,
     so its header stays where it is until there's no more room below. -->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { modal } from '../modal';
	import { portal } from '../portal';
	import { dropaway, popup, scrim } from '../motion';
	import { swipeClose } from '../swipeclose';

	interface Props {
		title: string;
		sub?: string;
		/** Room for a chart on wider screens. */
		wide?: boolean;
		/** A question to answer first: the popup itself takes the focus, so neither answer
		 *  is picked for you. */
		ask?: boolean;
		onclose: () => void;
		children: Snippet;
	}

	let { title, sub = '', wide = false, ask = false, onclose, children }: Props = $props();
	const id = `popup-${Math.random().toString(36).slice(2, 8)}`;
	let layer = $state<HTMLElement>();
	let card = $state<HTMLElement>();
	let content = $state<HTMLElement>();

	/** Touched: its top stays where it is from here on. */
	function hold() {
		if (!layer || !card || layer.style.getPropertyValue('--top')) return;
		const above = layer.querySelector<HTMLElement>('.above')!;
		layer.style.setProperty('--top', `${above.getBoundingClientRect().height}px`);
	}

	// Never shorter than it has been, at this width.
	$effect(() => {
		const el = content;
		if (!el || typeof ResizeObserver === 'undefined') return;
		let width = el.offsetWidth;
		let most = 0;
		const ro = new ResizeObserver(([e]) => {
			if (el.offsetWidth !== width) {
				width = el.offsetWidth;
				most = 0;
				el.style.minHeight = '';
				layer?.style.removeProperty('--top');
			}
			// Its exact height (offsetHeight is rounded, which would nudge it).
			const h = e.borderBoxSize[0].blockSize;
			if (h <= most) return;
			most = h;
			el.style.minHeight = `${most}px`;
		});
		ro.observe(el);
		return () => ro.disconnect();
	});

	// A phone's keyboard covers the foot of the page without shrinking it: keep to the part
	// that still shows.
	$effect(() => {
		const vv = window.visualViewport;
		const el = layer;
		if (!vv || !el) return;
		const fit = () => {
			const keyboard = vv.scale === 1 && window.innerHeight - vv.height > 120;
			if (keyboard) el.style.removeProperty('--top');
			el.style.top = keyboard ? `${vv.offsetTop}px` : '';
			el.style.height = keyboard ? `${vv.height}px` : '';
		};
		fit();
		vv.addEventListener('resize', fit);
		vv.addEventListener('scroll', fit);
		return () => {
			vv.removeEventListener('resize', fit);
			vv.removeEventListener('scroll', fit);
		};
	});
</script>

<div
	class="layer"
	bind:this={layer}
	use:portal
	use:modal={{ onclose }}
	onpointerdowncapture={hold}
	onkeydowncapture={hold}
	role="presentation"
>
	<div class="scrim" role="presentation" onclick={onclose} transition:scrim></div>
	<div class="above"></div>
	<div
		class="popcard"
		class:wide
		bind:this={card}
		in:popup
		out:dropaway
		use:swipeClose={{ onclose }}
		role={ask ? 'alertdialog' : 'dialog'}
		aria-modal="true"
		aria-labelledby={id}
		aria-describedby={ask ? `${id}-body` : undefined}
		tabindex="-1"
		data-autofocus={ask ? '' : undefined}
	>
		<header class="pophead">
			<span class="popgrab" aria-hidden="true"></span>
			<div class="popnames">
				<h3 {id} class="poptitle">{title}</h3>
				{#if sub}<div class="popsub">{sub}</div>{/if}
			</div>
			<button class="popx" onclick={onclose} aria-label="Close">✕</button>
		</header>
		<div class="popbody">
			<div class="content" id="{id}-body" bind:this={content}>{@render children()}</div>
		</div>
	</div>
	<div class="below"></div>
</div>

<style>
	.layer {
		position: fixed;
		inset: 0;
		z-index: 40;
		box-sizing: border-box;
		display: flex;
		flex-direction: column;
		align-items: center;
		/* However tall it is, a strip of the page above it is left to tap. */
		padding: calc(48px + env(safe-area-inset-top)) 8px calc(8px + env(safe-area-inset-bottom));
	}
	.scrim {
		position: fixed;
		inset: 0;
		/* An image, not a background colour: iPhones paint the strip behind the clock in the
		   colour of whatever covers the page, and take a moment to clear it afterwards. */
		background: linear-gradient(rgb(8 14 28 / 0.42), rgb(8 14 28 / 0.42));
		/* Without it, iPhones don't send taps on a plain element. */
		cursor: pointer;
		-webkit-tap-highlight-color: transparent;
		touch-action: none;
	}
	/* The space around it, more above than below; once held, the space above is fixed, and
	   gives way only when there's none left below. */
	.above {
		flex: 3 1000 var(--top, 0px);
		max-height: var(--top, none);
	}
	.below {
		flex: 2 1 0px;
	}
	.popcard {
		position: relative;
		flex: 0 1 auto;
		min-height: 0;
		width: 100%;
		max-width: 560px;
	}
	.popcard.wide {
		max-width: 780px;
	}
	.popcard:focus {
		outline: none;
	}
	.content {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		align-content: start;
		gap: 12px;
	}
	@media (min-width: 641px) {
		.layer {
			padding: 24px;
		}
	}
</style>
