<!--
  The storm day by day at one station, then what the weather has done since: each step a
  short title and its numbers, on a line from the first day to now. `where` names the
  station and its height: rain at one elevation can be snow at another.
-->
<script lang="ts">
	import type { StormStep } from './read';

	let { steps, where = '' }: { steps: StormStep[]; where?: string } = $props();
</script>

<section class="card" aria-labelledby="storm-h">
	<h2 id="storm-h">Storm timeline</h2>
	{#if where}<p class="where">{where}</p>{/if}
	<ol>
		{#each steps as s, i (i)}
			<li class={s.kind}>
				<span class="when">{s.when}</span>
				<span class="rail" aria-hidden="true"><i class="dot"></i><i class="line"></i></span>
				<span class="what">
					<strong>{s.title}</strong>
					{#if s.chips.length}
						<span class="chips">
							{#each s.chips as c (c)}<span class="chip">{c}</span>{/each}
						</span>
					{/if}
				</span>
			</li>
		{/each}
	</ol>
</section>

<style>
	h2 {
		margin-bottom: 14px;
	}
	.where {
		margin: -10px 0 14px;
		font-size: var(--fs-xs);
		font-weight: 600;
		color: var(--text-2);
	}
	ol {
		margin: 0;
		padding: 0;
		list-style: none;
	}
	li {
		display: grid;
		grid-template-columns: 50px 14px minmax(0, 1fr);
		gap: 0 12px;
	}
	.when {
		padding-top: 1px;
		font-size: var(--fs-sm);
		font-weight: 600;
		white-space: nowrap;
	}
	.rail {
		display: flex;
		flex-direction: column;
		align-items: center;
	}
	.dot {
		display: block;
		width: 12px;
		height: 12px;
		margin-top: 4px;
		border-radius: 50%;
		background: var(--snow);
		box-shadow: 0 0 0 3px var(--surface);
	}
	.rain .dot,
	.mix .dot {
		background: var(--rain);
	}
	.dry .dot {
		background: var(--text-3);
	}
	.now .dot {
		background: var(--text);
	}
	.line {
		display: block;
		flex: 1;
		width: 2px;
		margin: 4px 0;
		background: var(--grid);
	}
	li:last-child .line {
		visibility: hidden;
	}
	.what {
		display: flex;
		flex-direction: column;
		gap: 7px;
		min-width: 0;
		padding-bottom: 16px;
	}
	li:last-child .what {
		padding-bottom: 0;
	}
	strong {
		font-size: var(--fs-md);
		line-height: 1.3;
	}
	.chips {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.chip {
		padding: 4px 10px;
		border-radius: 999px;
		background: var(--surface-2);
		font-size: var(--fs-xs);
		font-weight: 600;
		line-height: 1.2;
		white-space: nowrap;
	}
</style>
