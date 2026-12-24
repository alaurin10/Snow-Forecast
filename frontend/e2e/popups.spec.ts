// Every popup is the same window (components/Popup.svelte): a card in the middle of the
// screen, a little low, clear of every edge; a tap off it, its ✕, Escape or a swipe down
// puts it away; and it never moves while it's used.
import { expect, test, type CDPSession, type Locator, type Page } from '@playwright/test';
import { settle } from './settle';

test.use({ serviceWorkers: 'block' });

const phone = (page: Page) => page.viewportSize()!.width < 1100;

async function location(page: Page) {
	await page.route('**/api/locations/whistler', async (route) => {
		const json = await (await route.fetch()).json();
		const alert = {
			event: 'Winter Storm Warning',
			headline: 'Winter Storm Warning issued November 4 until November 7 by NWS Seattle WA',
			onset: null,
			ends: '2026-11-07T16:00:00-08:00',
			severity: 'Severe',
			url: 'https://example.com/alert'
		};
		await route.fulfill({ json: { ...json, alerts: [alert] } });
	});
	await page.goto('/location/whistler', { waitUntil: 'networkidle' });
	await expect(page.locator('.fc .plot')).toBeVisible({ timeout: 15_000 });
}
const storm = async (page: Page) => {
	await page.goto('/calendar', { waitUntil: 'networkidle' });
	await page.locator('main button.sbtn, main button.srow').first().click();
};
const map = (page: Page) => page.goto('/map', { waitUntil: 'networkidle' });
const mapTool = async (page: Page, name: string) => {
	if (phone(page)) {
		// The buttons fold into one while a control is open over them.
		const fold = page.getByRole('button', { name: 'Map buttons' });
		if (await fold.isVisible()) await fold.click();
		await page.getByRole('button', { name: 'More map tools' }).click();
	}
	await page.getByRole('button', { name, exact: true }).click();
};
const comparison = (page: Page) =>
	page.goto('/compare?loc=rainy,crystal', { waitUntil: 'networkidle' });

/** How each one is opened. */
const POPUPS: Record<string, (page: Page) => Promise<unknown>> = {
	Alert: async (page) => {
		await location(page);
		await page.getByRole('button', { name: /Winter Storm Warning/ }).click();
	},
	Share: async (page) => {
		await location(page);
		await page.locator('.fc').getByRole('button', { name: /share/i }).first().click();
		await expect(page.getByRole('img', { name: 'What will be shared' })).toBeVisible();
	},
	Period: async (page) => {
		await location(page);
		if (phone(page)) {
			await page.locator('.dl .row, button.row').nth(1).click();
			await page.locator('.hcard').first().click();
		} else {
			const plot = (await page.locator('.fc .plot').boundingBox())!;
			await page.mouse.click(plot.x + plot.width * 0.3, plot.y + 60);
		}
	},
	Storm: storm,
	'Location day': async (page) => {
		await storm(page);
		await page.getByRole('dialog').locator('button.heat').first().click();
		await expect(page.getByRole('dialog').locator('.fc .plot')).toBeVisible();
	},
	Locations: async (page) => {
		await comparison(page);
		await page.getByRole('button', { name: 'Add location' }).click();
	},
	Groups: async (page) => {
		await comparison(page);
		await page.locator('.gpill').click();
	},
	'Save as group': async (page) => {
		await comparison(page);
		await page.getByRole('button', { name: 'Save as group' }).click();
	},
	Palette: async (page) => {
		await page.goto('/calendar', { waitUntil: 'networkidle' });
		await page.keyboard.press('Control+k');
	},
	'About the map': async (page) => {
		await map(page);
		await mapTool(page, 'About this map');
	},
	'Offline maps': async (page) => {
		await map(page);
		await mapTool(page, 'Offline maps');
	},
	Avalanche: async (page) => {
		await page.addInitScript(() => localStorage.setItem('sw.mapOverlay', 'avalanche'));
		await map(page);
	},
	Remove: async (page) => {
		await page.goto('/admin', { waitUntil: 'networkidle' });
		await page.getByLabel('Password').fill('e2e-owner-password');
		await page.getByRole('button', { name: 'Sign in' }).click();
		await page.getByRole('button', { name: 'Remove', exact: true }).first().click();
	}
};
if (process.env.ONLY_POPUP)
	for (const k of Object.keys(POPUPS)) if (k !== process.env.ONLY_POPUP) delete POPUPS[k];

const card = (page: Page) => page.locator('.layer > .popcard');
const boxOf = async (l: Locator) => (await l.boundingBox())!;

for (const [name, open] of Object.entries(POPUPS)) {
	test(`${name}: the one popup window`, async ({ page }, info) => {
		// A phone has no key for it.
		test.skip(name === 'Palette' && info.project.name === 'phone', 'desktop only');
		const errors: string[] = [];
		page.on('pageerror', (e) => errors.push(e.message));
		await open(page);
		await expect(card(page)).toHaveCount(1);
		await settle(page);
		if (process.env.SHOTS)
			await page.screenshot({
				path: `${process.env.SHOTS}/${info.project.name}-${name.replaceAll(' ', '-')}.png`
			});
		const { width, height } = page.viewportSize()!;
		const b = await boxOf(card(page));
		const edge = width <= 640 ? 8 : 24;
		// In the middle across; clear of every edge; low rather than high when there's room.
		expect(Math.abs(b.x + b.width / 2 - width / 2)).toBeLessThanOrEqual(1);
		expect(b.x).toBeGreaterThanOrEqual(edge);
		const above = b.y;
		const below = height - b.y - b.height;
		// A phone always leaves enough above it to tap.
		const top = width <= 640 ? 48 : 24;
		expect(above).toBeGreaterThanOrEqual(top - 0.5);
		expect(below).toBeGreaterThanOrEqual(edge - 0.5);
		if (above + below > top + edge + 10) expect(above).toBeGreaterThan(below);
		// One look: rounded all round, with the same header.
		await expect(card(page)).toHaveCSS('border-radius', '20px');
		await expect(card(page).locator('.poptitle')).toBeVisible();
		await expect(card(page).getByRole('button', { name: 'Close', exact: true })).toBeVisible();
		// Nothing in it is wider than it is.
		expect(
			await card(page)
				.locator('.popbody')
				.evaluate((el) => el.scrollWidth - el.clientWidth)
		).toBeLessThanOrEqual(0);
		// A tap off it puts it away.
		if (info.project.name === 'phone') await page.touchscreen.tap(width / 2, 20);
		else await page.mouse.click(4, height / 2);
		await expect(card(page)).toHaveCount(0);
		await expect(page.locator('body > [inert]')).toHaveCount(0);
		expect(errors).toEqual([]);
	});
}

test('nothing in a popup moves while it is used', async ({ page }) => {
	// A search that matches little: the card and the field stay where they were.
	await POPUPS.Locations(page);
	await settle(page);
	const header = card(page).locator('.pophead');
	let at = [await boxOf(card(page)), await boxOf(header)];
	const search = card(page).getByRole('searchbox');
	if (await search.count()) {
		await search.fill('zzz');
		await settle(page);
		expect([await boxOf(card(page)), await boxOf(header)]).toEqual(at);
	}
	await card(page).locator('.item:not([disabled])').nth(2).click();
	expect([await boxOf(card(page)), await boxOf(header)]).toEqual(at);

	// A share image's other shape.
	await POPUPS.Share(page);
	await settle(page);
	at = [await boxOf(card(page)), await boxOf(card(page).locator('.actions'))];
	for (const shape of ['Landscape 4:3', 'Portrait 3:4']) {
		await card(page).getByRole('button', { name: shape }).click();
		await settle(page);
		expect([await boxOf(card(page)), await boxOf(card(page).locator('.actions'))]).toEqual(at);
	}

	// A name that's taken or missing.
	await POPUPS['Save as group'](page);
	await settle(page);
	const one = await boxOf(card(page));
	await card(page).getByRole('textbox').fill('');
	await card(page).getByRole('button', { name: 'Save', exact: true }).click();
	await expect(card(page).getByRole('alert')).toBeVisible();
	expect(await boxOf(card(page))).toEqual(one);
});

test('a day that loads slowly opens at its full height', async ({ page }) => {
	await storm(page);
	let release = () => {};
	const held = new Promise<void>((r) => (release = r));
	await page.route('**/api/locations/*', async (route) => {
		await held;
		await route.continue();
	});
	// One the page hasn't loaded yet.
	await page.getByRole('dialog').locator('button.heat').last().click();
	await expect(card(page)).toHaveCount(1);
	await settle(page);
	const loading = await boxOf(card(page));
	release();
	await expect(card(page).locator('.fc .plot')).toBeVisible();
	await settle(page);
	const loaded = await boxOf(card(page));
	expect(Math.abs(loaded.y - loading.y)).toBeLessThanOrEqual(1);
	expect(Math.abs(loaded.height - loading.height)).toBeLessThanOrEqual(1);
});

test('phones: a swipe down drops a popup; a short one springs back', async ({ page }, info) => {
	test.skip(info.project.name !== 'phone', 'touch');
	await POPUPS.Alert(page);
	await settle(page);
	const cdp: CDPSession = await page.context().newCDPSession(page);
	const b = await boxOf(card(page));
	const x = b.x + b.width / 2;
	const swipe = async (dy: number, ms: number) => {
		const y = b.y + 24;
		const send = (type: string, pts: { x: number; y: number }[]) =>
			cdp.send('Input.dispatchTouchEvent', { type: type as 'touchStart', touchPoints: pts });
		await send('touchStart', [{ x, y }]);
		for (let i = 1; i <= 8; i++) {
			await send('touchMove', [{ x, y: y + (dy * i) / 8 }]);
			await page.waitForTimeout(ms / 8);
		}
		await send('touchEnd', []);
	};
	await swipe(20, 400);
	await page.waitForTimeout(300);
	expect(await boxOf(card(page))).toEqual(b);
	await swipe(160, 300);
	await expect(card(page)).toHaveCount(0);
});

test('Escape and ✕ put it away too, and the focus goes back', async ({ page }) => {
	await POPUPS.Alert(page);
	const row = page.getByRole('button', { name: /Winter Storm Warning/ });
	await page.keyboard.press('Escape');
	await expect(card(page)).toHaveCount(0);
	await expect(row).toBeFocused();
	await row.click();
	await card(page).getByRole('button', { name: 'Close', exact: true }).click();
	await expect(card(page)).toHaveCount(0);
});
