<!-- A legend's mark, drawn as the plot draws it: one set for every chart. Its
     classes are its own (k-), apart from the plot's (chart.css). -->
<script lang="ts">
	import type { MarkKind } from './key';

	let { kind, color }: { kind: MarkKind; color?: string } = $props();
</script>

<i class="swatch k-{kind}" style:--sw={color ?? null} aria-hidden="true"></i>

<style>
	.swatch {
		--c: var(--sw, var(--text-3));
		flex: none;
		display: block;
		box-sizing: border-box;
		width: 14px;
		height: 10px;
		border-radius: 3px;
	}
	.k-bar {
		width: 9px;
		background: var(--c);
	}
	.k-line {
		height: 3px;
		border-radius: 2px;
		background: var(--c);
	}
	/* Two dashes: a border's own fall differently at every width. */
	.k-dash {
		height: 2.5px;
		border-radius: 0;
		background: linear-gradient(90deg, var(--c) 0 38%, transparent 38% 62%, var(--c) 62%);
	}
	.k-dots {
		height: 0;
		border-radius: 0;
		border-top: 2.5px dotted var(--c);
	}
	.k-ref {
		height: 0;
		border-radius: 0;
		border-top: 1px dashed var(--sw, var(--text-2));
	}
	.k-tick {
		height: 4px;
		border-radius: 0 2px 2px 0;
		background: var(--c);
	}
	.k-dot {
		width: 9px;
		height: 9px;
		border-radius: 50%;
		background: var(--c);
	}
	.k-band {
		background: color-mix(in srgb, var(--c) 26%, transparent);
	}
	.k-night {
		background: var(--night);
		box-shadow: inset 0 0 0 1px var(--border);
	}
	.k-fade {
		width: 18px;
		background: linear-gradient(90deg, var(--c), color-mix(in srgb, var(--c) 14%, transparent));
	}
	.k-dense {
		width: 22px;
		background: linear-gradient(90deg, rgb(var(--cloud) / 0.12), rgb(var(--cloud) / 0.7));
	}
	.k-zones {
		background: linear-gradient(
			90deg,
			color-mix(in srgb, var(--mix) 30%, var(--surface)) 0 25%,
			color-mix(in srgb, var(--snow) 22%, var(--surface)) 25% 50%,
			color-mix(in srgb, var(--snow) 40%, var(--surface)) 50% 75%,
			color-mix(in srgb, var(--snow) 62%, var(--surface)) 75%
		);
	}
</style>
