// The map holds still as the bottom panels open and close (only the rail folding moves
// it, sideways); desktop's compass and zoom are the phone's style; no key card takes the
// map's room, and the long range's full key pops up from the panel's key.
import { expect, test, type Page } from '@playwright/test';
import { settle } from './settle';

/** A location's pin on screen: where the map is. */
async function pinAt(page: Page) {
	await settle(page);
	await page.waitForTimeout(600); // past the padding's 60 ms debounce and 450 ms ease
	const b = (await page.locator('.maplibregl-marker').first().boundingBox())!;
	return [Math.round(b.x), Math.round(b.y)];
}

test('the map holds still as the panels at its foot open and close', async ({ page }, info) => {
	// Seven waits for the map to come to rest (each past the padding's ease): on CI, past 30 s.
	test.slow();
	await page.goto('/map', { waitUntil: 'networkidle' });
	await expect(page.locator('.maplibregl-marker').first()).toBeVisible({ timeout: 15_000 });
	const tabs = page.getByRole('group', { name: 'Map controls' });
	const start = await pinAt(page);
	for (const name of [/^Weather: /, /^Terrain: /, /^Base: /]) {
		const tab = tabs.getByRole('button', { name });
		await tab.click();
		expect(await pinAt(page), `${name} once`).toEqual(start);
		await tab.click();
		expect(await pinAt(page), `${name} twice`).toEqual(start);
	}
	if (info.project.name !== 'desktop') return;
	// The rail folding still moves it sideways (and only sideways).
	await page.getByRole('button', { name: 'Hide navigation' }).click();
	const folded = await pinAt(page);
	expect(folded[0]).toBeLessThan(start[0] - 50);
	expect(folded[1]).toBe(start[1]);
});

test("desktop's compass and zoom head the column of round buttons", async ({ page }, info) => {
	test.skip(info.project.name !== 'desktop', 'desktop only');
	await page.goto('/map', { waitUntil: 'networkidle' });
	const compass = page.getByRole('button', { name: /^Compass: / });
	await expect(compass).toBeVisible({ timeout: 15_000 });
	await expect(page.locator('.maplibregl-ctrl-group')).toHaveCount(0);
	const c = (await compass.boundingBox())!;
	const zin = (await page.getByRole('button', { name: 'Zoom in', exact: true }).boundingBox())!;
	const zout = (await page.getByRole('button', { name: 'Zoom out', exact: true }).boundingBox())!;
	const three = (await page.getByRole('button', { name: '3D terrain' }).boundingBox())!;
	expect(Math.abs(c.x - zin.x)).toBeLessThan(2);
	expect(zin.y).toBeGreaterThan(c.y + c.height);
	expect(zout.y).toBeGreaterThan(zin.y);
	expect(three.y).toBeGreaterThan(zout.y + zout.height);
	expect(Math.round(c.width)).toBe(44);
	// Turned, the compass says so; clicked, north is up again.
	// (The map takes the keys once its canvas has focus: again until it has turned.)
	await expect(async () => {
		await page.locator('.maplibregl-canvas').focus();
		await page.keyboard.press('Shift+ArrowLeft');
		await page.keyboard.press('Shift+ArrowLeft');
		await expect(compass).not.toHaveAccessibleName(/facing north\./i, { timeout: 1_000 });
	}).toPass({ timeout: 15_000 });
	await compass.click();
	await expect(compass).toHaveAccessibleName(/facing north\./i, { timeout: 5_000 });
	// Zoom in, then out, through the buttons.
	await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
	await page.getByRole('button', { name: 'Zoom out', exact: true }).click();
});

const LAYERS = ['radar', 'totals', 'temp', 'wind', 'pressure', 'clouds', 'snowlevel', 'longrange'];

/** The weather panel, opened if it isn't. */
async function weatherPanel(page: Page) {
	const panel = page.getByRole('region', { name: 'Precipitation' });
	if (!(await panel.isVisible({ timeout: 15_000 }).catch(() => false)))
		await page
			.getByRole('group', { name: 'Map controls' })
			.getByRole('button', { name: /^Weather: / })
			.click();
	await expect(panel).toBeVisible({ timeout: 15_000 });
	return panel;
}

test('the map keeps its room: no key card over it, only the panel’s key', async ({ page }) => {
	test.setTimeout(120_000);
	for (const layer of LAYERS) {
		await page.addInitScript((l) => localStorage.setItem('sw.mapWeather', l), layer);
		await page.goto('/map', { waitUntil: 'networkidle' });
		const panel = await weatherPanel(page);
		await settle(page);
		await expect(panel.locator('.foot .key').first(), layer).toBeVisible();
		await expect(page.getByRole('region', { name: /^Legend, / }), layer).toHaveCount(0);
		// Only the long range's key pops up a full key.
		await expect(panel.locator('.keybtn'), layer).toHaveCount(layer === 'longrange' ? 1 : 0);
	}
});

test("the long range's key pops up its full key above the panel, and it closes", async ({
	page
}) => {
	await page.addInitScript(() => localStorage.setItem('sw.mapWeather', 'longrange'));
	await page.goto('/map', { waitUntil: 'networkidle' });
	const panel = await weatherPanel(page);
	const views = page.getByRole('group', { name: 'Long range view' });
	await views.getByRole('button', { name: 'Pattern' }).click();
	await settle(page);
	const vp = page.viewportSize()!;
	// The key shows whole beside the views, in the window.
	const keybtn = panel.locator('.keybtn');
	await expect(keybtn).toBeVisible();
	await expect(keybtn).toHaveAttribute('aria-expanded', 'false');
	const kb = (await keybtn.boundingBox())!;
	expect(kb.width).toBeGreaterThan(40);
	expect(kb.x + kb.width).toBeLessThanOrEqual(vp.width);
	const before = (await panel.boundingBox())!;
	const pin = await pinAt(page);
	// Pressed: the full key, above the panel, in the window; nothing else moves.
	await keybtn.click();
	const card = page.getByRole('region', { name: 'Legend, Storm pattern vs usual' });
	await expect(card).toBeVisible();
	await expect(card.getByRole('listitem')).toHaveCount(9);
	await expect(card).toContainText('Colder');
	await expect(card).toContainText('Wetter');
	const cb = (await card.boundingBox())!;
	expect(cb.y + cb.height).toBeLessThanOrEqual(before.y);
	expect(cb.x).toBeGreaterThanOrEqual(0);
	expect(cb.x + cb.width).toBeLessThanOrEqual(vp.width);
	expect(cb.x + cb.width).toBeGreaterThan(vp.width / 2);
	expect(await panel.boundingBox()).toEqual(before);
	expect((await keybtn.boundingBox())!).toEqual(kb);
	expect(await pinAt(page)).toEqual(pin);
	// Escape closes it; so does a tap on the map, and changing the view.
	await page.keyboard.press('Escape');
	await expect(card).toHaveCount(0);
	await keybtn.click();
	await expect(card).toBeVisible();
	await page.mouse.click(vp.width / 2, Math.max(80, before.y / 3));
	await expect(page.getByRole('region', { name: /^Legend, / })).toHaveCount(0);
	// (That tap also opens the spot's sheet, and on phones closes the panel.)
	const spot = page.getByRole('dialog', { name: 'This spot' });
	if (await spot.isVisible()) {
		await page.keyboard.press('Escape');
		await expect(spot).toHaveCount(0);
	}
	await weatherPanel(page);
	await keybtn.click();
	await expect(card).toBeVisible();
	await views.getByRole('button', { name: 'Snow' }).click();
	await expect(page.getByRole('region', { name: /^Legend, / })).toHaveCount(0);
	// Never left open: a reload starts closed.
	await keybtn.click();
	await page.reload({ waitUntil: 'networkidle' });
	await weatherPanel(page);
	await expect(page.locator('.keybtn')).toBeVisible();
	await expect(page.getByRole('region', { name: /^Legend, / })).toHaveCount(0);
});

test('pinching out reaches the whole globe, above the open panel', async ({ page }, info) => {
	test.skip(info.project.name !== 'phone', 'phones only');
	test.slow();
	await page.goto('/map', { waitUntil: 'networkidle' });
	await expect(page.locator('.maplibregl-marker').first()).toBeVisible({ timeout: 15_000 });
	const tabs = page.getByRole('group', { name: 'Map controls' });
	const panel = page.getByRole('region', { name: 'Precipitation' });
	if (!(await panel.isVisible())) await tabs.getByRole('button', { name: /^Weather: / }).click();
	await expect(panel).toBeVisible();
	await settle(page);
	const cdp = await page.context().newCDPSession(page);
	const vp = page.viewportSize()!;
	for (let i = 0; i < 16; i++) {
		await cdp.send('Input.synthesizePinchGesture', {
			x: vp.width / 2,
			y: vp.height / 3,
			scaleFactor: 0.5,
			gestureSourceType: 'touch'
		});
	}
	await settle(page);
	await page.waitForTimeout(800);
	// The globe sits whole in the map above the panels: blue sky at the map's top and just
	// above the panels, down the middle, and the grey globe between them.
	const panelTop = Math.min(
		...(await page
			.locator('.dock > *')
			.evaluateAll((els) => els.map((e) => e.getBoundingClientRect().top).filter((t) => t > 0)))
	);
	const shot = await page.screenshot();
	const px = await page.evaluate(
		async ({ png, ys, x }) => {
			const img = new Image();
			img.src = 'data:image/png;base64,' + png;
			await img.decode();
			const c = document.createElement('canvas');
			c.width = img.width;
			c.height = img.height;
			const g = c.getContext('2d')!;
			g.drawImage(img, 0, 0);
			const k = img.width / innerWidth;
			return ys.map((y) => [...g.getImageData(Math.round(x * k), Math.round(y * k), 1, 1).data]);
		},
		{ png: shot.toString('base64'), ys: [8, panelTop - 6], x: vp.width / 2 }
	);
	const blue = ([r, , b]: number[]) => b - r > 8;
	expect(blue(px[0]), `sky at the top ${px[0]}`).toBe(true);
	expect(blue(px[1]), `sky above the panels ${px[1]}`).toBe(true);
});
