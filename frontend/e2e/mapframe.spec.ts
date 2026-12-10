// The map holds still as the bottom panels open and close (only the rail folding moves
// it, sideways); desktop's compass and zoom are the phone's style; every weather layer
// has its full key on a card that never moves.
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

const LAYERS: [string, string][] = [
	['radar', 'Precip rate'],
	['totals', 'Snow total'],
	['temp', 'Temperature'],
	['wind', 'Gusts'],
	['pressure', 'Pressure'],
	['clouds', 'Cloud cover'],
	['snowlevel', 'At the ground'],
	['longrange', 'Snowfall vs usual']
];

test('every weather layer has its full key, on a card that holds still', async ({ page }, info) => {
	test.skip(info.project.name !== 'desktop', 'desktop only');
	test.setTimeout(120_000);
	let first: number[] | null = null;
	for (const [layer, title] of LAYERS) {
		await page.addInitScript((l) => localStorage.setItem('sw.mapWeather', l), layer);
		await page.goto('/map', { waitUntil: 'networkidle' });
		const card = page.getByRole('region', { name: `Legend, ${title}` });
		await expect(card, layer).toBeVisible({ timeout: 15_000 });
		await settle(page);
		const b = (await card.boundingBox())!;
		// Its top right corner and width stay put, whatever its height.
		const at = [b.x + b.width, b.y, b.width].map(Math.round);
		if (!first) first = at;
		else expect(at, layer).toEqual(first);
	}
	// The long range's views, the pattern as its grid.
	const views = page.getByRole('group', { name: 'Long range view' });
	await views.getByRole('button', { name: 'Pattern' }).click();
	const pattern = page.getByRole('region', { name: 'Legend, Storm pattern vs usual' });
	await expect(pattern.getByRole('listitem')).toHaveCount(9);
	await expect(pattern).toContainText('Colder');
	// Folded to its title, and remembered.
	await pattern.getByRole('button', { expanded: true }).click();
	await expect(pattern.getByRole('listitem')).toHaveCount(0);
	await page.reload({ waitUntil: 'networkidle' });
	await expect(
		page.getByRole('region', { name: /^Legend, / }).getByRole('button', { expanded: false })
	).toBeVisible({ timeout: 15_000 });
	// The panel's key still shows, and isn't a button: folding the card leaves it alone.
	const key = page.locator('.foot .key').first();
	await expect(key).toBeVisible();
	await expect(page.locator('.keybtn')).toHaveCount(0);
	// The card's own chevron opens it again.
	await page
		.getByRole('region', { name: /^Legend, / })
		.getByRole('button')
		.click();
	await expect(page.getByRole('region', { name: /^Legend, / }).getByRole('listitem')).toHaveCount(
		9
	);
	// Every long range view shows both: the card and the panel's key, whole.
	for (const v of await views.getByRole('button').all()) {
		await v.click();
		const name = await v.textContent();
		await expect(page.getByRole('region', { name: /^Legend, / }), name!).toBeVisible();
		const kb = (await key.boundingBox())!;
		expect(kb.width, name!).toBeGreaterThan(40);
	}
});

test("a phone's key: in the panel's foot, and a folded card at the top right", async ({
	page
}, info) => {
	test.skip(info.project.name !== 'phone', 'phones only');
	await page.addInitScript(() => localStorage.setItem('sw.mapWeather', 'longrange'));
	await page.goto('/map', { waitUntil: 'networkidle' });
	const tabs = page.getByRole('group', { name: 'Map controls' });
	const views = page.getByRole('group', { name: 'Long range view' });
	if (!(await views.isVisible())) await tabs.getByRole('button', { name: /^Weather: / }).click();
	await expect(views).toBeVisible({ timeout: 15_000 });
	await views.getByRole('button', { name: 'Pattern' }).click();
	await settle(page);
	// The panel's key shows whole, inside the panel, beside the views.
	const keybtn = page.locator('.keybtn');
	await expect(keybtn).toBeVisible();
	const kb = (await keybtn.boundingBox())!;
	expect(kb.width).toBeGreaterThan(40);
	expect(kb.x + kb.width).toBeLessThanOrEqual(page.viewportSize()!.width);
	const panelBox = (await page.locator('.foot').boundingBox())!;
	// The card starts folded to its title, at the upper right, well above the panel.
	const card = page.getByRole('region', { name: /^Legend, / });
	await expect(card).toBeVisible();
	await expect(card.getByRole('listitem')).toHaveCount(0);
	const folded = (await card.boundingBox())!;
	expect(folded.x).toBeGreaterThan(page.viewportSize()!.width / 2);
	expect(folded.y).toBeLessThan(page.viewportSize()!.height / 3);
	// Tapping its title opens it, small, still above the panel.
	await card.getByRole('button', { expanded: false }).click();
	await expect(card.getByRole('listitem')).toHaveCount(9);
	const open = (await card.boundingBox())!;
	expect(open.width).toBeLessThanOrEqual(190);
	expect(open.y + open.height).toBeLessThan(panelBox.y);
	// The panel's key folds it again; the panel never moved.
	await keybtn.click();
	await expect(card.getByRole('listitem')).toHaveCount(0);
	expect(await page.locator('.foot').boundingBox()).toEqual(panelBox);
	// Remembered.
	await keybtn.click();
	await page.reload({ waitUntil: 'networkidle' });
	await expect(page.getByRole('region', { name: /^Legend, / }).getByRole('listitem')).toHaveCount(
		9,
		{ timeout: 15_000 }
	);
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
