// The Alerts card: its states, and what it saves (the briefing's time, amount, time zone).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import { tick } from 'svelte';
import type { AlertChoices } from '../push';

const push = vi.hoisted(() => ({
	support: 'ok' as string,
	subscribed: true,
	saved: null as AlertChoices | null,
	saves: [] as AlertChoices[]
}));

vi.mock('../push', async (importOriginal) => {
	const real = await importOriginal<typeof import('../push')>();
	return {
		...real,
		pushSupport: () => push.support,
		serverKey: async () => 'server-key',
		currentSubscription: async () => (push.subscribed ? ({} as PushSubscription) : null),
		savedChoices: async () => push.saved,
		saveChoices: async (c: AlertChoices) => {
			push.saves.push(c);
			return { ok: true };
		},
		sendTest: async () => ({ ok: true }),
		turnOn: async () => ({ ok: true }),
		turnOff: async () => ({ ok: true })
	};
});

vi.mock('../api', () => ({
	getLocations: async () => [
		{ id: 'crystal', name: 'Crystal Mountain' },
		{ id: 'whistler', name: 'Whistler' }
	],
	getMeta: async () => ({ powder_cm: 15, storm_cm: 30 })
}));

const { default: AlertsSettings } = await import('./AlertsSettings.svelte');

async function settle(ms = 0) {
	for (let i = 0; i < 6; i++) {
		await Promise.resolve();
		await tick();
	}
	if (ms) await new Promise((r) => setTimeout(r, ms));
}

beforeEach(() => {
	push.support = 'ok';
	push.subscribed = true;
	push.saves = [];
	push.saved = {
		locations: [],
		types: ['powder_day', 'storm_incoming'],
		units: 'imperial',
		tz: null, // saved before briefings
		send_at: '18:00',
		min_cm: null
	};
});
afterEach(cleanup);

describe('AlertsSettings', () => {
	it('shows the saved choices, and saves this device’s time zone once', async () => {
		const { getByRole, getByText } = render(AlertsSettings);
		await settle(700);
		expect(
			getByRole('switch', { name: 'Alerts on this device' }).getAttribute('aria-checked')
		).toBe('true');
		getByText('One message a day at 6 pm, only when there’s something new.');
		expect(getByRole('button', { name: 'Powder days' }).getAttribute('aria-pressed')).toBe('true');
		expect(getByRole('button', { name: 'Lift holds' }).getAttribute('aria-pressed')).toBe('false');
		expect(getByRole('button', { name: '6 in' }).getAttribute('aria-pressed')).toBe('true');
		expect(push.saves).toHaveLength(1);
		expect(push.saves[0].tz).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone);
	});

	it('saves the time, the amount and the alerts picked', async () => {
		push.saved = { ...push.saved!, tz: Intl.DateTimeFormat().resolvedOptions().timeZone };
		const { getByRole, getByLabelText, getByText } = render(AlertsSettings);
		await settle();
		await fireEvent.change(getByLabelText('Daily at'), { target: { value: '07:00' } });
		await fireEvent.click(getByRole('button', { name: '10 in' }));
		await fireEvent.click(getByRole('button', { name: 'Lift holds' }));
		await settle(700);
		expect(push.saves).toHaveLength(1); // one save after the last tap
		expect(push.saves[0]).toMatchObject({
			send_at: '07:00',
			min_cm: 25.4,
			types: ['powder_day', 'storm_incoming', 'wind_hold'],
			locations: []
		});
		getByText('Saved');
	});

	it('offers to turn alerts on when they are off', async () => {
		push.subscribed = false;
		const { getByRole, queryByText } = render(AlertsSettings);
		await settle();
		expect(getByRole('switch').getAttribute('aria-checked')).toBe('false');
		getByRole('button', { name: 'Turn on alerts' });
		expect(queryByText('Send a test')).toBeNull();
	});

	it('says in one line when this device can’t have alerts', async () => {
		push.support = 'ios-home-screen';
		const { getByText, queryByRole } = render(AlertsSettings);
		await settle();
		getByText('On iPhone, add Snow Watch to the Home Screen and open it from there.');
		expect(queryByRole('switch')).toBeNull();
	});
});
