<script lang="ts">
	import { glide } from '../../lib/glide';
	import { resolve } from '$app/paths';
	import { getHealth, getMe, getMeta, getRuns, type Health } from '../../lib/api';
	import { friendlyError } from '../../lib/errors';
	import { ago } from '../../lib/time';
	import {
		prefs,
		THEME_FAMILIES,
		type BandName,
		type Motion,
		type Theme,
		type ThemeFamily
	} from '../../lib/prefs.svelte';
	import type { MetaOut, RunOut } from '../../lib/types.gen';
	import AlertsSettings from '../../lib/components/AlertsSettings.svelte';
	import SettingRow from '../../lib/components/SettingRow.svelte';
	import { installHint } from '../../lib/device';
	import { APP_VERSION, outOfDate, shortCommit } from '../../lib/version';
	import { PHASE_LABEL, PREVIEW_SKIES, WEATHER_LABEL } from '../../lib/sky';
	import { skyState } from '../../lib/skystate.svelte';
	import { PRESSURE_CHOICES, pressureUnit, type PressureChoice } from '../../lib/units';

	const PRESSURE_NAMES: Record<Exclude<PressureChoice, 'auto'>, string> = {
		hPa: 'hPa',
		mb: 'mb (millibars)',
		inHg: 'inHg',
		mmHg: 'mmHg',
		kPa: 'kPa'
	};

	let health = $state<Health | null>(null);
	let runs = $state<RunOut[]>([]);
	let meta = $state<MetaOut | null>(null);
	let metaFailed = $state(false);
	let manage = $state(false);
	let statusError = $state<string | null>(null);

	$effect(() => {
		getHealth()
			.then((h) => (health = h))
			.catch((e) => (statusError = friendlyError(e)));
		getRuns(50)
			.then((r) => (runs = r))
			.catch(() => {}); // the usage figure is optional
		getMeta()
			.then((m) => (meta = m))
			.catch(() => (metaFailed = true));
		getMe()
			.then((m) => (manage = m.is_owner || m.owner_login_enabled))
			.catch(() => {}); // no Manage link when the server can't say
	});

	// Runs are stamped in UTC; count today's (UTC) calls.
	const usedToday = $derived.by(() => {
		const today = new Date().toISOString().slice(0, 10);
		return Math.round(
			runs.filter((r) => r.started_at.slice(0, 10) === today).reduce((a, r) => a + r.api_weight, 0)
		);
	});
	const themes: [Theme, string][] = [
		['auto', 'Auto'],
		['light', 'Light'],
		['dark', 'Dark']
	];
	const FAMILY: Record<ThemeFamily, { name: string; note: string }> = {
		sky: { name: 'Live Sky', note: 'The weather, live' },
		alpenglow: { name: 'Alpenglow', note: 'Rose and violet' },
		glacier: { name: 'Glacier', note: 'Ice blue' },
		larch: { name: 'Larch', note: 'Amber' },
		granite: { name: 'Granite', note: 'Patrol red' }
	};
	const motions: [Motion, string][] = [
		['full', 'Full'],
		['subtle', 'Subtle'],
		['off', 'Off']
	];
	// Live Sky preview: step through the skies (or play them), then back to the live one.
	let previewAt = $state<number | null>(null);
	let playing = $state(false);
	const previewing = $derived(previewAt !== null ? PREVIEW_SKIES[previewAt] : null);
	$effect(() => {
		skyState.preview = previewing;
	});
	$effect(() => () => (skyState.preview = null));
	$effect(() => {
		if (!playing) return;
		const t = setInterval(() => step(1), 3000);
		return () => clearInterval(t);
	});
	function step(by: number) {
		const n = PREVIEW_SKIES.length;
		previewAt = previewAt === null ? (by > 0 ? 0 : n - 1) : (previewAt + by + n) % n;
	}
	function stopPreview() {
		playing = false;
		previewAt = null;
	}
	const previewText = $derived(
		previewing
			? `${WEATHER_LABEL[previewing.weather]} · ${PHASE_LABEL[previewing.phase]}`
			: 'The sky now'
	);
	// Shown only in a browser tab (not once installed), with this device's one way.
	const install = installHint();
	const dataState = $derived(
		statusError
			? 'Unavailable'
			: !health
				? 'Checking…'
				: [
						health.status === 'ok'
							? 'Up to date'
							: health.status === 'stale'
								? 'Out of date'
								: 'No data yet',
						health.last_run ? ago(health.last_run.finished_at) : null
					]
						.filter(Boolean)
						.join(' · ')
	);
	const calls = $derived(
		meta
			? `Open-Meteo: ${usedToday.toLocaleString('en-US')} of ${meta.open_meteo_daily_budget.toLocaleString('en-US')} calls today`
			: undefined
	);
	const server = $derived(
		meta
			? `Server ${meta.version}${shortCommit(meta.commit) ? ` · build ${shortCommit(meta.commit)}` : ''}`
			: metaFailed
				? 'Server unavailable'
				: 'Checking the server…'
	);
	const bands: [BandName, string][] = [
		['base', 'Base'],
		['mid', 'Mid'],
		['summit', 'Summit']
	];
</script>

<svelte:head><title>Settings · Snow Watch</title></svelte:head>

<header class="pagehead">
	<h1>Settings</h1>
	<p>Saved on this device.</p>
</header>

<div class="grid">
	<section class="card wide" aria-labelledby="look-title">
		<h2 id="look-title">Appearance</h2>
		<SettingRow
			label="Mode"
			sub={prefs.themeFamily === 'sky'
				? 'Auto: dark from dusk to dawn'
				: 'Auto follows your device'}
		>
			<div class="seg" role="group" use:glide aria-label="Mode">
				{#each themes as [t, label] (t)}
					<button aria-pressed={prefs.theme === t} onclick={() => prefs.setTheme(t)}>{label}</button
					>
				{/each}
			</div>
		</SettingRow>
		<SettingRow label="Theme" id="theme-label" stack>
			<div class="families" role="group" aria-labelledby="theme-label">
				{#each THEME_FAMILIES as f (f)}
					<button
						class="family"
						aria-pressed={prefs.themeFamily === f}
						onclick={() => prefs.setThemeFamily(f)}
					>
						<i class="swatch s-{f}" aria-hidden="true"></i>
						<strong>{FAMILY[f].name}</strong>
						<small>{FAMILY[f].note}</small>
					</button>
				{/each}
			</div>
		</SettingRow>
		{#if prefs.themeFamily === 'sky'}
			<SettingRow label="Sky preview" id="preview-label">
				<div class="preview" role="group" aria-labelledby="preview-label">
					<button class="btn small pstep" onclick={() => step(-1)} aria-label="Previous sky"
						>‹</button
					>
					<span class="ptext" aria-live="polite" title={previewText}>{previewText}</span>
					<button class="btn small pstep" onclick={() => step(1)} aria-label="Next sky">›</button>
					<!-- Play; while playing, Stop; after stepping by hand, back to Live. -->
					<button
						class="btn small pplay"
						aria-pressed={playing}
						onclick={() =>
							playing || previewAt !== null ? stopPreview() : ((playing = true), step(1))}
						>{playing ? 'Stop' : previewAt !== null ? 'Live' : 'Play'}</button
					>
				</div>
			</SettingRow>
		{/if}
		<SettingRow label="Motion" sub="Subtle: no falling snow">
			<div class="seg" role="group" use:glide aria-label="Motion">
				{#each motions as [m, label] (m)}
					<button aria-pressed={prefs.motion === m} onclick={() => prefs.setMotion(m)}
						>{label}</button
					>
				{/each}
			</div>
		</SettingRow>
	</section>

	<section class="card" aria-labelledby="forecast-title">
		<h2 id="forecast-title">Forecast</h2>
		<SettingRow label="Units">
			<div class="seg" role="group" use:glide aria-label="Units">
				<button aria-pressed={prefs.units === 'imperial'} onclick={() => prefs.setUnits('imperial')}
					>in, °F, ft</button
				>
				<button aria-pressed={prefs.units === 'metric'} onclick={() => prefs.setUnits('metric')}
					>cm, °C, m</button
				>
			</div>
		</SettingRow>
		<SettingRow label="Pressure" sub="Its own unit, or as above" id="pressure-unit">
			<select
				aria-labelledby="pressure-unit"
				class="pick"
				value={prefs.pressureUnit}
				onchange={(e) => prefs.setPressureUnit(e.currentTarget.value as PressureChoice)}
			>
				{#each PRESSURE_CHOICES as u (u)}
					<option value={u}
						>{u === 'auto'
							? `Auto (${pressureUnit(prefs.units, 'auto')})`
							: PRESSURE_NAMES[u]}</option
					>
				{/each}
			</select>
		</SettingRow>
		<SettingRow label="Elevation" sub="Where forecasts open">
			<div class="seg" role="group" use:glide aria-label="Default elevation">
				{#each bands as [b, label] (b)}
					<button aria-pressed={prefs.band === b} onclick={() => prefs.setBand(b)}>{label}</button>
				{/each}
			</div>
		</SettingRow>
		<SettingRow label="Chart snow total" sub="Running, or the days shown">
			<div
				class="seg"
				role="group"
				use:glide
				aria-label="Snow total on the forecast and Compare charts"
			>
				<button aria-pressed={prefs.snowTotal === 'run'} onclick={() => prefs.setSnowTotal('run')}
					>From now</button
				>
				<button
					aria-pressed={prefs.snowTotal === 'window'}
					onclick={() => prefs.setSnowTotal('window')}>In view</button
				>
			</div>
		</SettingRow>
		<SettingRow label="Day timeline" sub="Under the charts">
			<div
				class="seg"
				role="group"
				use:glide
				aria-label="Timeline under the forecast and Compare charts"
			>
				<button
					aria-pressed={prefs.showTimeline === 'on'}
					onclick={() => prefs.setShowTimeline(true)}>Show</button
				>
				<button
					aria-pressed={prefs.showTimeline === 'off'}
					onclick={() => prefs.setShowTimeline(false)}>Hide</button
				>
			</div>
		</SettingRow>
	</section>

	<AlertsSettings />

	<section class="card" aria-labelledby="app-title">
		<h2 id="app-title">App</h2>
		{#if manage}
			<SettingRow
				label="Manage locations"
				sub="Add, reorder, pause or remove"
				href={resolve('/admin')}
			/>
		{/if}
		<SettingRow label="Data" sub={calls} href={resolve('/status')}>
			<span aria-live="polite">{dataState}</span>
		</SettingRow>
		<SettingRow label="Version" sub={server}>
			<span class="num">Snow Watch {APP_VERSION}</span>
		</SettingRow>
		{#if meta && outOfDate(meta.version)}
			<p class="update" role="status">
				The server has version {meta.version}.
				<button class="btn small" onclick={() => location.reload()}>Reload to update</button>
			</p>
		{/if}
		{#if install}
			<SettingRow label="Install the app" sub={install} />
		{/if}
		<SettingRow label="About, sources and privacy" href={resolve('/about')} />
	</section>
</div>

<style>
	.pick {
		font-size: var(--fs-sm);
		padding: 5px 10px;
		border-radius: 999px;
	}
	.grid {
		display: grid;
		gap: 12px;
	}
	.update {
		display: flex;
		align-items: center;
		gap: 8px;
		flex-wrap: wrap;
		margin: 0 0 10px;
		font-size: var(--fs-sm);
		color: var(--text-2);
	}
	/* Two columns that balance their heights (CSS columns, not grid rows, which leave a
	   hole beside the shorter card), read down the first column and then the second. */
	@media (min-width: 900px) {
		.grid {
			display: block;
			columns: 2;
			column-gap: 12px;
		}
		.grid > :global(*) {
			break-inside: avoid;
			margin: 0 0 12px;
		}
		.wide {
			column-span: all;
		}
	}
	.families {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(96px, 1fr));
		gap: 8px;
	}
	.family {
		display: grid;
		gap: 2px;
		justify-items: start;
		text-align: left;
		padding: 8px 8px 10px;
		border: 1px solid var(--border);
		border-radius: 18px;
		background: var(--surface-2);
		cursor: pointer;
		transition:
			background-color var(--ease),
			box-shadow var(--ease);
	}
	.family:hover {
		background: var(--hover);
	}
	.family[aria-pressed='true'] {
		background: var(--sel);
		border-color: var(--accent);
		box-shadow:
			0 0 0 1px var(--accent),
			var(--sel-shadow);
	}
	.family strong {
		font-size: var(--fs-sm);
		font-weight: 600;
		margin-top: 6px;
	}
	.family small {
		font-size: var(--fs-2xs);
		color: var(--text-2);
	}
	.swatch {
		display: block;
		width: 100%;
		height: 38px;
		border-radius: 12px;
		box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.06);
	}
	.s-sky {
		background:
			radial-gradient(circle at 78% 30%, #fff6c9 0 9%, transparent 10%),
			linear-gradient(160deg, #6f9fdc, #a9c8ee 55%, #e3eef9);
	}
	.s-alpenglow {
		background: linear-gradient(160deg, #6b4c8c, #c98aa6 55%, #f5dccd);
	}
	.s-glacier {
		background: linear-gradient(160deg, #2f5a8a, #9cc7ee 55%, #f5fafe);
	}
	.s-larch {
		background: linear-gradient(160deg, #8a6420, #e2b860 55%, #fbf6ea);
	}
	.s-granite {
		background: linear-gradient(160deg, #3d434d, #a7afb9 55%, #f5f6f8);
	}
	/* Fixed widths, so nothing moves as the preview's words change. */
	.preview {
		display: flex;
		align-items: center;
		gap: 6px;
		min-width: 0;
	}
	.pstep {
		width: 36px;
		padding: 0;
		justify-content: center;
	}
	.pplay {
		width: 56px;
		padding: 0;
		justify-content: center;
	}
	.ptext {
		width: 14ch;
		font-size: var(--fs-sm);
		text-align: center;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
</style>
