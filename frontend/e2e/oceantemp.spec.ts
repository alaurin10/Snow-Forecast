// The Ocean temperature layer: one day's sea round the world, as it is or against the
// usual, and nothing on land. The e2e server's sea is at 16 °C (yellow), 3 °C below the
// usual (blue), west of a made-up coast at 124° W (e2e/precip_fixture.py).
import { expect, test } from '@playwright/test';
import { openOn, warmth } from './mapcolor';

test('the ocean has a layer of its own, as it is or against the usual', async ({ page }) => {
	const errors: string[] = [];
	page.on('pageerror', (e) => errors.push(String(e)));
	await openOn(page, 'ocean', { lng: -124, lat: 46, zoom: 5 });
	const { width } = page.viewportSize()!;
	// Clear of the coast: by the sidebar it's right of the page's middle.
	const [west, east] = [width / 2 - 130, width / 2 + 190];
	const panel = page.getByRole('region', { name: 'Precipitation' });
	await expect(panel.getByText('Ocean temperature')).toBeVisible({ timeout: 30_000 });
	await expect(page.getByRole('slider', { name: 'Time' })).toHaveCount(0);
	await expect.poll(() => warmth(page, west, 250), { timeout: 30_000 }).toBeGreaterThan(40);
	const land = await warmth(page, east, 250);
	expect(Math.abs(land)).toBeLessThan(40);

	// Against the usual: the sea turns blue, the land and the panel stay as they were.
	const parts = [
		panel,
		panel.locator('.main'),
		panel.getByRole('group', { name: 'Ocean temperature' }),
		panel.getByRole('button', { name: 'vs average' }),
		panel.locator('.ticks-ramp'),
		page.getByRole('group', { name: 'Weather type' })
	];
	const boxes = () => Promise.all(parts.map((p) => p.boundingBox()));
	const before = await boxes();
	expect(before).not.toContain(null);
	await panel.getByRole('button', { name: 'vs average' }).click();
	await expect(panel.getByText('Ocean vs average')).toBeVisible();
	await expect.poll(() => warmth(page, west, 250), { timeout: 30_000 }).toBeLessThan(-40);
	expect(Math.abs((await warmth(page, east, 250)) - land)).toBeLessThan(4);
	expect(await boxes()).toEqual(before);
	expect(errors).toEqual([]);
});

test('the sea goes round the world, and a tap reads it', async ({ page }) => {
	// West of Hawaii, past the region's edge.
	await openOn(page, 'ocean', { lng: -170, lat: 30, zoom: 5 });
	const { width } = page.viewportSize()!;
	await expect.poll(() => warmth(page, width / 2, 250), { timeout: 30_000 }).toBeGreaterThan(40);
	await page.mouse.click(width / 2, 250);
	const row = (name: string) => page.locator('dt', { hasText: name }).locator('+ dd');
	await expect(row('Sea temperature')).toHaveText(/^61\s*°F? · /, { timeout: 20_000 });
	await expect(row('Sea vs average')).toHaveText(/^−5\.4°F · /);
});
