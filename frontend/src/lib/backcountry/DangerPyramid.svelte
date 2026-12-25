<!--
  The avalanche center's danger rating, exactly as published: today and tomorrow
  by elevation (alpine on top), the problems and the bottom line, with a
  prominent link to the full forecast. The API applies the expiry against the clock:
  an expired bulletin stays on show, marked as expired, until the next one comes in
  (`held`), then shows as Expired.
-->
<script lang="ts">
	import { safeHref } from '../links';
	import type { AvalancheView } from '../types.gen';
	import { dangerWord } from '../conditions';
	import { weekday } from '../time';
	import type { LoadState } from '../load';
	import ProblemRose from './ProblemRose.svelte';

	interface Props {
		view: AvalancheView | null;
		/** The location's timezone, for issue and expiry times. */
		tz: string;
		/** Today's date at the location (YYYY-MM-DD). */
		today: string;
		/** One line for the top of the Forecast tab instead of the full card. */
		compact?: boolean;
		/** Whether `view` has arrived: a request still in flight, or one that failed, must
		 * never read as "no zone" on a safety panel. */
		load?: LoadState;
	}

	let { view, tz, today, compact = false, load = 'ready' }: Props = $props();

	const doc = $derived(view?.doc ?? null);
	const status = $derived(view?.status ?? 'none');
	const held = $derived(status === 'current' && !!view?.held);
	const center = $derived(
		doc?.center_id && doc.center_id !== 'avcan' ? doc.center_id : doc?.center
	);
	const TIERS = [
		{ key: 'alpine', name: 'Alpine', width: 62 },
		{ key: 'treeline', name: 'Treeline', width: 81 },
		{ key: 'below', name: 'Below treeline', width: 100 }
	] as const;

	function when(iso: string | null | undefined): string {
		if (!iso) return '–';
		return new Date(iso).toLocaleString('en-US', {
			timeZone: tz,
			weekday: 'short',
			hour: 'numeric',
			minute: '2-digit'
		});
	}
	const dayName = (date: string) => (date === today ? 'Today' : weekday(date));
	const todayDay = $derived(
		(doc?.days ?? []).find((d) => d.date === today) ?? doc?.days?.[0] ?? null
	);
</script>

{#if compact}
	<div class="strip" aria-label="Avalanche danger">
		<span class="lead">Avalanche</span>
		{#if load === 'loading'}
			<span class="faint">Loading…</span>
		{:else if load === 'error'}
			<span class="danger d0">Couldn’t load</span>
		{:else if status === 'current' && todayDay}
			<span class="faint">{dayName(todayDay.date)}</span>
			{#each TIERS as t (t.key)}
				{@const lvl = todayDay[t.key]}
				<span class="danger d{lvl ?? 0}" title={`${t.name}: ${lvl ?? '–'} ${dangerWord(lvl)}`}>
					{t.name.split(' ')[0]}
					{lvl ?? '–'}{lvl ? ` · ${dangerWord(lvl)}` : ''}
				</span>
			{/each}
			{#if held}
				<span
					class="faint"
					title={`Expired ${when(doc?.expires_at)}; shown until the next bulletin`}
				>
					(expired, until the next)
				</span>
			{/if}
		{:else if status === 'expired'}
			<span class="danger d0">Expired</span>
		{:else if status === 'no_rating'}
			<span class="danger d0">No rating</span>
		{:else}
			<span class="danger d0">No zone</span>
		{/if}
		{#if doc?.link}
			<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
			<a href={safeHref(doc.link)} target="_blank" rel="noopener noreferrer">
				{center ?? 'Forecast'} ↗
			</a>
		{/if}
	</div>
{:else}
	<div class="avy">
		<header>
			<h2>Avalanche danger</h2>
			{#if doc}
				<div class="muted small">
					{doc.center}{doc.zone ? ` · ${doc.zone}` : ''}
				</div>
			{/if}
		</header>

		{#if status === 'current' && doc}
			{#if held}
				<p class="muted small held" role="note">
					This bulletin expired {when(doc.expires_at)}. Its rating stays here until {doc.center}
					publishes the next one: check {center} for the latest.
				</p>
			{/if}
			<div class="bulletin">
				<div class="days">
					{#each doc.days ?? [] as d (d.date)}
						<figure class="pyramid">
							<figcaption>{dayName(d.date)}</figcaption>
							{#each TIERS as t (t.key)}
								{@const lvl = d[t.key]}
								<div class="tier">
									<span class="tname">{t.name}</span>
									<span class="bar danger d{lvl ?? 0}" style="width: {t.width}%">
										{lvl ?? '–'} · {dangerWord(lvl)}
									</span>
								</div>
							{/each}
						</figure>
					{/each}
				</div>
				{#if doc.problems?.length}
					<div class="probwrap">
						<h3>Avalanche problems</h3>
						<ul class="problems">
							{#each doc.problems ?? [] as p, i (i)}
								<li>
									{#if p.aspects?.length}
										<ProblemRose aspects={p.aspects} elevations={p.elevations ?? []} />
									{/if}
									<span class="ptext">
										<strong>{p.name}</strong>
										<span class="muted">
											{[
												p.likelihood,
												p.size ? `size ${p.size}` : null,
												p.aspects?.length ? p.aspects.join(' ') : null,
												p.elevations?.length ? p.elevations.join(', ') : null
											]
												.filter(Boolean)
												.join(' · ')}
										</span>
									</span>
								</li>
							{/each}
						</ul>
					</div>
				{/if}
			</div>
			{#if doc.summary}
				<blockquote class="summary">{doc.summary}</blockquote>
			{/if}
			<p class="faint small">
				Issued {when(doc.issued_at)} · {held ? 'expired' : 'expires'}
				{when(doc.expires_at)}. Shown as published by {doc.center}.
			</p>
		{:else if status === 'expired' && doc}
			<p class="state"><span class="danger d0">Expired</span></p>
			<p class="muted small">
				The last forecast expired {when(doc.expires_at)}. Check {doc.center} for the current one.
			</p>
		{:else if status === 'no_rating' && doc}
			<p class="state"><span class="danger d0">No rating</span></p>
			<p class="muted small">
				{doc.center} has no danger rating for this zone right now{doc.off_season
					? ' (outside its forecast season)'
					: ''}. Conditions can still be dangerous wherever there is enough snow to slide.
			</p>
			{#if doc.summary}<blockquote class="summary">{doc.summary}</blockquote>{/if}
		{:else if load === 'loading'}
			<p class="muted small" aria-live="polite">Loading the avalanche forecast…</p>
		{:else if load === 'error'}
			<p class="muted small" role="alert">
				Couldn’t load the avalanche forecast. Check the avalanche center directly, or try again in a
				moment.
			</p>
		{:else}
			<p class="muted small">No avalanche forecast zone is set for this location.</p>
		{/if}

		{#if doc?.link}
			<!-- External site: resolve() is only for routes in this app. -->
			<!-- eslint-disable svelte/no-navigation-without-resolve -->
			<a
				class="btn primary full"
				href={safeHref(doc.link)}
				target="_blank"
				rel="noopener noreferrer"
			>
				Full forecast at {center} ↗
			</a>
			<!-- eslint-enable svelte/no-navigation-without-resolve -->
		{/if}
	</div>
{/if}

<style>
	.avy header {
		margin-bottom: 8px;
	}
	h2 {
		margin: 0;
	}
	h3 {
		font-size: var(--fs-sm);
		margin: 12px 0 4px;
	}
	.small {
		font-size: var(--fs-sm);
	}
	.bulletin {
		display: grid;
		gap: 14px 28px;
	}
	/* Wide: the ratings on the left, the problems beside them. */
	@media (min-width: 900px) {
		.bulletin:has(.probwrap) {
			grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
			align-items: start;
		}
	}
	.days {
		display: grid;
		gap: 14px;
		grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
	}
	.probwrap h3 {
		margin-top: 0;
	}
	.pyramid {
		margin: 0;
		display: grid;
		gap: 4px;
	}
	figcaption {
		font-weight: 600;
		font-size: var(--fs-sm);
	}
	.tier {
		display: grid;
		grid-template-columns: 96px 1fr;
		align-items: center;
		gap: 8px;
		font-size: var(--fs-xs);
	}
	.tname {
		color: var(--text-2);
	}
	.bar {
		justify-content: center;
		border-radius: 6px;
		padding: 4px 6px;
		margin: 0 auto;
		box-sizing: border-box;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.problems {
		margin: 0;
		padding: 0;
		list-style: none;
		font-size: var(--fs-sm);
		display: grid;
		gap: 8px;
	}
	.problems li {
		display: flex;
		align-items: center;
		gap: 10px;
		min-width: 0;
	}
	.ptext {
		display: grid;
		min-width: 0;
	}
	.summary {
		margin: 10px 0 6px;
		padding: 6px 10px;
		border-left: 3px solid var(--border);
		font-size: var(--fs-sm);
		white-space: pre-line;
		color: var(--text);
	}
	.state {
		margin: 6px 0;
	}
	.held {
		margin: 4px 0 8px;
		padding: 4px 8px;
		border-left: 3px solid var(--border);
	}
	.full {
		display: block;
		text-align: center;
		margin-top: 10px;
		text-decoration: none;
	}
	.strip {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 6px;
		font-size: var(--fs-sm);
	}
	.lead {
		font-weight: 600;
	}
	.strip a {
		color: var(--text-2);
		margin-left: auto;
	}
</style>
