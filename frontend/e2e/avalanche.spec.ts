// The map's Avalanche layer, the app's own start zones and runouts: open to every visitor
// (there are no visitor accounts), but never drawn before this browser has accepted its
// warning, and the answer is remembered here.
import { expect, test, type Page } from '@playwright/test';
import { avalancheGround, openAvalanche, ROWS, tapGround } from './avalanche';

const CAPTION = 'Experimental estimate from the bulletin and terrain shape. Not a forecast.';
const NAME = 'Avalanche (experimental)';

async function openLayers(page: Page) {
	await page.getByRole('button', { name: 'Layers' }).click();
	return page
		.getByRole('dialog', { name: 'Map layers' })
		.getByRole('group', { name: 'Terrain overlay' });
}

test('the Avalanche layer asks first, and remembers the answer', async ({ page }, info) => {
	test.skip(info.project.name !== 'phone', 'one run is enough');
	// Two visits and many steps on the map: slow on a busy machine.
	test.slow();
	// A visitor, not signed in.
	expect((await page.request.get('/api/map/concern')).status()).toBe(200);
	await page.goto('/map', { waitUntil: 'networkidle' });
	const overlays = await openLayers(page);
	const none = overlays.getByRole('button', { name: 'None' });
	const layer = overlays.getByRole('button', { name: NAME });
	await expect(layer).toBeVisible();

	// Chosen: the warning, with the fixed caption, and the layer not on yet.
	await layer.click();
	const ack = page.getByRole('alertdialog', { name: NAME });
	await expect(ack).toBeVisible();
	await expect(ack).toContainText(CAPTION);
	await expect(ack).toContainText("Ground it leaves clear isn't safe ground.");
	await expect(page.getByRole('region', { name: 'Avalanche', exact: true })).toHaveCount(0);
	// It has the focus, and Tab stays inside it.
	await expect(ack).toBeFocused();
	for (let i = 0; i < 5; i++) await page.keyboard.press('Tab');
	expect(await page.evaluate(() => !!document.activeElement?.closest('[role=alertdialog]'))).toBe(
		true
	);

	// Escape is Cancel: no layer, and nothing remembered.
	await page.keyboard.press('Escape');
	await expect(ack).toHaveCount(0);
	await expect(none).toHaveAttribute('aria-pressed', 'true');
	expect(await page.evaluate(() => localStorage.getItem('sw.avalancheAck'))).toBeNull();

	// So is the Cancel button.
	await layer.click();
	await ack.getByRole('button', { name: 'Cancel' }).click();
	await expect(ack).toHaveCount(0);
	await expect(none).toHaveAttribute('aria-pressed', 'true');

	// Accepted: the layer's controls, and the answer kept.
	await layer.click();
	await ack.getByRole('button', { name: 'I understand' }).click();
	await expect(ack).toHaveCount(0);
	await expect(layer).toHaveAttribute('aria-pressed', 'true');
	await page
		.getByRole('dialog', { name: 'Map layers' })
		.getByRole('button', { name: 'Close' })
		.click();
	const controls = page.getByRole('region', { name: 'Avalanche', exact: true });
	await expect(controls).toBeVisible();
	// The caption is the warning's alone.
	await expect(controls).not.toContainText('Experimental');
	await expect(controls).toContainText('No zone');
	expect(await page.evaluate(() => localStorage.getItem('sw.avalancheAck'))).toBe('1');

	// Next visit in this browser: straight to the layer, no second warning.
	await page.reload({ waitUntil: 'networkidle' });
	await expect(page.getByRole('region', { name: 'Avalanche', exact: true })).toBeVisible();
	await expect(ack).toHaveCount(0);
	// Switched off and on again: still no second warning.
	const again = await openLayers(page);
	await again.getByRole('button', { name: 'None' }).click();
	await again.getByRole('button', { name: NAME }).click();
	await expect(ack).toHaveCount(0);
});

test('another browser is asked again', async ({ browser }) => {
	const context = await browser.newContext();
	const page = await context.newPage();
	// A browser that had the concern index on, and had accepted its older warning.
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapOverlay', 'concern');
		localStorage.setItem('sw.concernAck', '1');
	});
	await page.goto('/map', { waitUntil: 'networkidle' });
	// The layer was chosen here, but this browser never accepted this warning.
	await expect(page.getByRole('alertdialog', { name: NAME })).toBeVisible();
	await expect(page.getByRole('region', { name: 'Avalanche', exact: true })).toHaveCount(0);
	await context.close();
});

test('start zones, runouts and what is above a spot', async ({ page, context }, info) => {
	test.slow();
	const errors: string[] = [];
	page.on('pageerror', (e) => errors.push(e.message));
	await avalancheGround(context, () => 'rated');
	// On the flat close under the north-facing face: no start zone, but one above.
	const spot = await tapGround(page, ROWS.foot);
	const row = (name: RegExp) =>
		spot
			.getByRole('region', { name: 'Avalanche' })
			.locator('dl > div', { has: page.locator('dt', { hasText: name }) })
			.locator('dd');
	await expect(row(/^Start zone/)).toHaveText('No');
	await expect(row(/^Above/)).toHaveText(/^Storm Slab 2\.5 · [\d,]+ ft up$/);
	if (info.project.name === 'desktop') {
		// Another day: the panel follows. Nothing is likely enough to set off tomorrow.
		await page.getByRole('button', { name: 'Tomorrow' }).click();
		await expect(row(/tomorrow$/)).toContainText('1 · Low');
		await page.getByRole('button', { name: 'Today' }).click();
		// The deep slab is on the other side of the ridge.
		await page.getByRole('button', { name: /^Deep Persistent Slab/ }).click();
		await expect(row(/^Above/)).toHaveText('None');
		await page.getByRole('button', { name: 'All', exact: true }).click();
		await expect(row(/^Above/)).toContainText('Storm Slab');
	}
	expect(errors).toEqual([]);
});

test('zoomed out and back, the layer settles', async ({ page, context }) => {
	test.slow();
	const errors: string[] = [];
	page.on('pageerror', (e) => errors.push(e.message));
	page.on('console', (m) => {
		if (m.type() === 'error' && /effect_update/.test(m.text())) errors.push(m.text());
	});
	await avalancheGround(context, () => 'rated');
	await openAvalanche(page, ROWS.face, 9);
	const controls = page.getByRole('region', { name: 'Avalanche', exact: true });
	await expect(controls.getByRole('status')).toHaveText('Zoom in');
	expect(errors).toEqual([]);
});
