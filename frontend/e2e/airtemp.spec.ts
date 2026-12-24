// The Temperature layer: the air's round the world, the region's over a coarser one's. The
// e2e server's air is at -10 °C (blue) over the region and 20 °C (red) beyond
// (e2e/precip_fixture.py).
import { expect, test, type Page } from '@playwright/test';
import { openOn, warmth } from './mapcolor';

async function open(page: Page, view: { lng: number; lat: number; zoom: number }) {
	await openOn(page, 'temp', view);
	await expect(page.getByRole('slider', { name: 'Time' })).toBeVisible({ timeout: 30_000 });
}

// Across the made-up coast at 124° W: over the region (cold), and south of it (hot).
for (const [where, lat, sign] of [
	['over the region', 46, -1],
	['beyond it', 18, 1]
] as const) {
	test(`the temperature is the land’s alone, ${where}`, async ({ page }) => {
		const errors: string[] = [];
		page.on('pageerror', (e) => errors.push(String(e)));
		await open(page, { lng: -124, lat, zoom: 5 });
		const { width } = page.viewportSize()!;
		const [west, east] = [width / 2 - 130, width / 2 + 190];
		const land = async () => sign * (await warmth(page, east, 250));
		await expect.poll(land, { timeout: 30_000 }).toBeGreaterThan(40);
		// The sea is the bare map, as with no weather on.
		const sea = await warmth(page, west, 250);
		await page
			.getByRole('group', { name: 'Weather type' })
			.getByRole('button', { name: 'No weather layer' })
			.click();
		await expect.poll(land).toBeLessThan(40);
		expect(Math.abs((await warmth(page, west, 250)) - sea)).toBeLessThan(4);
		expect(errors).toEqual([]);
	});
}

test('the land beyond the region has its temperature too, and a tap reads it', async ({ page }) => {
	const errors: string[] = [];
	page.on('pageerror', (e) => errors.push(String(e)));
	// Europe.
	await open(page, { lng: 10, lat: 47, zoom: 5 });
	const { width } = page.viewportSize()!;
	await expect.poll(() => warmth(page, width / 2, 250), { timeout: 30_000 }).toBeGreaterThan(40);
	await page.mouse.click(width / 2, 250);
	const air = page.locator('dt', { hasText: /^Temperature$/ }).locator('+ dd');
	await expect(air).toHaveText(/^\d+\s*°F?/, { timeout: 20_000 });
	expect(errors).toEqual([]);
});

test("the region's air fades into the world's at its edge", async ({ page }) => {
	// The region ends at 102° W: cold well inside, hot past it.
	await open(page, { lng: -103, lat: 44, zoom: 5 });
	const { width } = page.viewportSize()!;
	const phone = width < 640;
	await expect
		.poll(() => warmth(page, phone ? 20 : width / 2 - 130, 250), { timeout: 30_000 })
		.toBeLessThan(-40);
	await expect
		.poll(() => warmth(page, phone ? width - 32 : width - 120, 250), { timeout: 30_000 })
		.toBeGreaterThan(40);
});

test("the key's colours keep their width as the freezing height fills in", async ({ page }) => {
	const ramp = page.getByLabel('Key').locator('.ticks-ramp');
	const box = async () => (await ramp.boundingBox())!;
	await open(page, { lng: -121, lat: 47, zoom: 5 });
	const freezing = page.getByTitle("At the map's centre");
	await expect(freezing).toHaveText(/–$/);
	const before = await box();
	await page.addInitScript(() =>
		sessionStorage.setItem(
			'sw.mapView',
			JSON.stringify({ lng: 10, lat: 47, zoom: 10, bearing: 0, pitch: 0 })
		)
	);
	await page.reload({ waitUntil: 'networkidle' });
	await expect(freezing).toHaveText(/(ft|m)$/, { timeout: 30_000 });
	expect(await box()).toEqual(before);
});

test("the world's air is fetched once the view reaches past the region", async ({ page }) => {
	const world: string[] = [];
	page.on('request', (r) => {
		if (/\/precip\/tw\d/.test(r.url())) world.push(r.url());
	});
	// Montana, well inside the region.
	await open(page, { lng: -112, lat: 45, zoom: 7 });
	const { width } = page.viewportSize()!;
	await expect.poll(() => warmth(page, width / 2, 250), { timeout: 30_000 }).toBeLessThan(-40);
	expect(world).toEqual([]);
	// Out until the East is in view.
	await page.locator('canvas.maplibregl-canvas').focus();
	for (let i = 0; i < 4; i++) {
		await page.keyboard.press('-');
		await page.waitForTimeout(400);
	}
	await expect
		.poll(() => warmth(page, width - (width < 640 ? 32 : 120), 250), { timeout: 30_000 })
		.toBeGreaterThan(40);
	expect(world.length).toBeGreaterThan(0);
});
