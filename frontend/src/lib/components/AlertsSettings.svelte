<!--
  Push alerts for this device: one briefing a day at the time it picks, only when there's
  something new (the server's snowwatch/briefing.py). Turning them on asks the browser for
  permission (it must follow a tap), subscribes through the app's service worker and saves
  the choices. Once on, every change saves itself. On iPhone this only works from the app
  added to the Home Screen.
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import { getLocations, getMeta } from '../api';
	import { glide } from '../glide';
	import { prefs } from '../prefs.svelte';
	import {
		clock,
		currentSubscription,
		DEFAULT_SEND_AT,
		deviceTimeZone,
		pushSupport,
		saveChoices,
		savedChoices,
		sendTest,
		serverKey,
		turnOff,
		turnOn,
		type AlertChoices,
		type PushSupport
	} from '../push';
	import type { LocationSummary, MetaOut } from '../types.gen';
	import SettingRow from './SettingRow.svelte';

	const TYPES: [string, string][] = [
		['powder_day', 'Powder days'],
		['storm_incoming', 'Storm heads-ups'],
		['wind_hold', 'Lift holds'],
		['freezing_rain', 'Freezing rain'],
		['avalanche_danger', 'Avalanche High+']
	];
	// When the briefing can come: 5 am to 10 pm, on the hour.
	const HOURS = Array.from({ length: 18 }, (_, i) => `${String(i + 5).padStart(2, '0')}:00`);

	let meta = $state<MetaOut | null>(null);
	let support = $state<PushSupport>('unsupported');
	let key = $state<string | null | undefined>(undefined); // undefined = still checking
	let on = $state(false);
	let busy = $state(false);
	let message = $state<string | null>(null);
	let locations = $state<LocationSummary[]>([]);
	let listError = $state(false);

	let picked = $state<string[]>([]); // empty = all
	let types = $state<string[]>(['powder_day', 'storm_incoming']);
	let sendAt = $state(DEFAULT_SEND_AT);
	let minCm = $state<number | null>(null); // null = the server's

	// How much snow makes a powder day: three steps in the viewer's units, from the
	// server's own amount up. Stored in cm; the first step is stored as null, so it follows
	// the server's.
	const steps = $derived.by(() => {
		const floor = meta?.powder_cm ?? 15;
		const raw =
			prefs.units === 'imperial'
				? [6, 10, 14].map((inch) => ({ cm: inch * 2.54, label: `${inch} in` }))
				: [15, 25, 35].map((cm) => ({ cm, label: `${cm} cm` }));
		const kept = raw.filter((s) => s.cm >= floor - 0.5);
		return kept.length ? kept : raw.slice(-1);
	});
	const step = $derived.by(() => {
		if (minCm === null) return 0;
		let best = 0;
		steps.forEach((s, i) => {
			if (Math.abs(s.cm - minCm!) < Math.abs(steps[best].cm - minCm!)) best = i;
		});
		return best;
	});
	const amount = (cm: number) =>
		prefs.units === 'imperial' ? `${Math.round(cm / 2.54)} in` : `${Math.round(cm)} cm`;
	const stormFrom = $derived(amount(2 * Math.max(steps[step]?.cm ?? 15, meta?.powder_cm ?? 15)));

	$effect(() => {
		support = pushSupport();
		serverKey()
			.then((k) => (key = k))
			.catch(() => (key = null));
		getLocations()
			.then((l) => (locations = l))
			.catch(() => (listError = true));
		getMeta()
			.then((m) => (meta = m))
			.catch(() => {}); // the steps fall back to the usual amounts
		if (support === 'ok') {
			currentSubscription()
				.then(async (s) => {
					on = s !== null;
					const saved = on ? await savedChoices() : null;
					if (saved) {
						picked = saved.locations;
						types = saved.types;
						sendAt = saved.send_at ?? DEFAULT_SEND_AT;
						minCm = saved.min_cm ?? null;
						// Saved before briefings, or the device moved: tell the server its time zone.
						if (saved.tz !== deviceTimeZone()) queueSave();
					}
				})
				.catch(() => {});
		}
	});

	const choices = (): AlertChoices => ({
		locations: picked,
		types,
		units: prefs.units,
		tz: deviceTimeZone(),
		send_at: sendAt,
		min_cm: minCm
	});

	async function run(action: () => Promise<{ ok: boolean; detail?: string | null }>, done: string) {
		busy = true;
		message = null;
		try {
			const res = await action();
			message = res.ok ? done : (res.detail ?? 'That didn’t work.');
			return res.ok;
		} catch (e) {
			message = `This device couldn’t sign up for alerts (${(e as Error).message}). Try again in a moment.`;
			return false;
		} finally {
			busy = false;
		}
	}

	const enable = async () => {
		if (!key) return;
		if (await run(() => turnOn(key!, choices()), 'Alerts are on.')) on = true;
		support = pushSupport();
	};
	const disable = async () => {
		if (await run(turnOff, 'Alerts are off.')) on = false;
	};
	const toggle = (list: string[], v: string) =>
		list.includes(v) ? list.filter((x) => x !== v) : [...list, v];

	// While alerts are on, a change saves itself a moment after the last tap.
	let saveState = $state<'idle' | 'saving' | 'saved' | 'failed'>('idle');
	let saveTimer: ReturnType<typeof setTimeout> | undefined;
	function queueSave() {
		if (!on) return;
		clearTimeout(saveTimer);
		if (!types.length) {
			saveState = 'idle';
			return;
		}
		saveState = 'saving';
		saveTimer = setTimeout(async () => {
			try {
				const res = await saveChoices(choices());
				saveState = res.ok ? 'saved' : 'failed';
				if (!res.ok) message = res.detail ?? 'Your changes couldn’t be saved. Try again.';
			} catch {
				saveState = 'failed';
				message = 'Your changes couldn’t be saved. Check your connection and try again.';
			}
		}, 600);
	}
	$effect(() => () => clearTimeout(saveTimer));
	// Alerts are written in the chosen units, so a change of units saves too.
	let lastUnits = untrack(() => prefs.units);
	$effect(() => {
		const u = prefs.units;
		if (u === lastUnits) return;
		lastUnits = u;
		untrack(queueSave);
	});

	const ready = $derived(support === 'ok' && !!key);
	const where = $derived(
		picked.length === 0 || picked.length >= locations.length
			? 'All'
			: `${picked.length} of ${locations.length}`
	);
	const saveText = $derived(
		!types.length
			? 'Pick at least one alert'
			: saveState === 'saving'
				? 'Saving…'
				: saveState === 'saved'
					? 'Saved'
					: saveState === 'failed'
						? 'Not saved'
						: ''
	);
</script>

<section class="card" aria-labelledby="alerts-title">
	<div class="cardhead">
		<h2 id="alerts-title">Alerts</h2>
		{#if ready}
			<button
				class="switch"
				role="switch"
				aria-checked={on}
				aria-label="Alerts on this device"
				disabled={busy || (!on && !types.length)}
				onclick={() => (on ? disable() : enable())}
			>
				<span></span>
			</button>
		{/if}
	</div>
	{#if support === 'ios-home-screen'}
		<p class="note">On iPhone, add Snow Watch to the Home Screen and open it from there.</p>
	{:else if support === 'unsupported'}
		<p class="note">This browser can’t receive alerts.</p>
	{:else if support === 'denied'}
		<p class="note">Notifications are blocked for this site in the browser’s settings.</p>
	{:else if key === undefined}
		<p class="note" aria-live="polite">Checking…</p>
	{:else if key === null}
		<p class="note">Alerts aren’t set up on this server.</p>
	{:else}
		<p class="note">
			One message a day{on ? ` at ${clock(sendAt, prefs.units)}` : ''}, only when there’s something
			new.
		</p>
		<SettingRow label="Daily at" id="alerts-time">
			<select aria-labelledby="alerts-time" bind:value={sendAt} onchange={queueSave} class="time">
				{#each HOURS as h (h)}
					<option value={h}>{clock(h, prefs.units)}</option>
				{/each}
			</select>
		</SettingRow>
		<SettingRow label="Powder from" sub={`Storm heads-ups from ${stormFrom}`}>
			<div class="seg" role="group" use:glide aria-label="Powder from">
				{#each steps as s, i (s.label)}
					<button
						aria-pressed={step === i}
						onclick={() => {
							minCm = i === 0 ? null : Math.round(s.cm * 10) / 10;
							queueSave();
						}}
					>
						{s.label}
					</button>
				{/each}
			</div>
		</SettingRow>
		<SettingRow label="Send me" id="alerts-types" stack>
			<div class="chips" role="group" aria-labelledby="alerts-types">
				{#each TYPES as [t, label] (t)}
					<button
						class="chip"
						aria-pressed={types.includes(t)}
						onclick={() => {
							types = toggle(types, t);
							queueSave();
						}}
					>
						{label}
					</button>
				{/each}
			</div>
		</SettingRow>
		<SettingRow label="Locations" stack>
			<details class="where">
				<summary>{where}</summary>
				<div class="list">
					<label class="check">
						<input
							type="checkbox"
							checked={picked.length === 0}
							onchange={() => {
								picked = [];
								queueSave();
							}}
						/> Every location
					</label>
					{#each locations as l (l.id)}
						<label class="check">
							<input
								type="checkbox"
								checked={picked.includes(l.id)}
								onchange={() => {
									picked = toggle(picked, l.id);
									queueSave();
								}}
							/>
							{l.name}
						</label>
					{/each}
				</div>
				{#if listError}
					<p class="note">Couldn’t load the locations; alerts cover all of them.</p>
				{/if}
			</details>
		</SettingRow>
		<div class="actions">
			{#if !on}
				<button class="btn primary" disabled={busy || !types.length} onclick={enable}>
					Turn on alerts
				</button>
				{#if !types.length}<span class="state">Pick at least one alert</span>{/if}
			{:else}
				<button class="btn" disabled={busy} onclick={() => run(sendTest, 'Test sent.')}>
					Send a test
				</button>
				<span class="state" aria-live="polite">{saveText}</span>
			{/if}
		</div>
	{/if}
	{#if message}<p class="note msg" role="status">{message}</p>{/if}
</section>

<style>
	.cardhead {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		margin: 0 0 4px;
	}
	.cardhead h2 {
		margin: 0;
	}
	.note {
		margin: 0 0 6px;
		font-size: var(--fs-sm);
		color: var(--text-2);
	}
	.msg {
		margin: 10px 0 0;
	}
	/* On/off: a track with a knob, the accent when on. */
	.switch {
		position: relative;
		flex: none;
		width: 46px;
		height: 28px;
		border: 0;
		border-radius: 999px;
		background: var(--surface-2);
		box-shadow: inset 0 0 0 1px var(--border);
		cursor: pointer;
		transition: background-color var(--ease);
	}
	.switch span {
		position: absolute;
		top: 3px;
		left: 3px;
		width: 22px;
		height: 22px;
		border-radius: 50%;
		background: var(--sel);
		box-shadow: var(--sel-shadow);
		transition: transform var(--ease);
	}
	.switch[aria-checked='true'] {
		background: var(--accent);
	}
	.switch[aria-checked='true'] span {
		transform: translateX(18px);
		background: #fff;
	}
	.switch:disabled {
		opacity: 0.5;
		cursor: not-allowed;
	}
	.time {
		font-size: var(--fs-sm);
		padding: 5px 10px;
		border-radius: 999px;
	}
	.chips {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	/* Selection is colour, never weight or a tick, so chips never move. */
	.chip {
		border: 1px solid var(--border);
		background: transparent;
		color: var(--text-2);
		border-radius: 999px;
		padding: 5px 12px;
		font-size: var(--fs-sm);
		cursor: pointer;
		transition:
			background-color var(--ease),
			border-color var(--ease),
			color var(--ease);
	}
	.chip:hover {
		background: var(--hover);
		color: var(--text);
	}
	.chip[aria-pressed='true'] {
		background: var(--accent-soft);
		border-color: var(--accent);
		color: var(--accent-ink);
	}
	.where summary {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		cursor: pointer;
		list-style: none;
		font-size: var(--fs-sm);
		color: var(--text-2);
	}
	.where summary::-webkit-details-marker {
		display: none;
	}
	.where summary::after {
		content: '';
		width: 6px;
		height: 6px;
		border-right: 1.5px solid currentColor;
		border-bottom: 1.5px solid currentColor;
		transform: rotate(45deg) translateY(-2px);
		transition: transform var(--ease);
	}
	.where[open] summary::after {
		transform: rotate(-135deg) translateY(-1px);
	}
	.list {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
		gap: 6px 12px;
		margin-top: 10px;
	}
	.check {
		display: flex;
		gap: 8px;
		align-items: center;
		font-size: var(--fs-sm);
		min-width: 0;
	}
	.actions {
		display: flex;
		align-items: center;
		flex-wrap: wrap;
		gap: 10px;
		padding-top: 12px;
		border-top: 1px solid var(--border);
	}
	.state {
		font-size: var(--fs-xs);
		color: var(--text-3);
	}
</style>
