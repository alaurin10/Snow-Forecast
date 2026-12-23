// The Temperature layer's sea: the water's temperature over the sea, the air's over the
// land. The e2e server's air is at -10 °C (blue) and its sea at 16 °C (orange) west of a
// made-up coast at 124° W, round the world (e2e/precip_fixture.py).
import { expect, test, type Page } from '@playwright/test';

/** Red less blue at the middle of a small patch of the page: over 0 warm, under it cold. */
async function warmth(page: Page, x: number, y: number): Promise<number> {
	const shot = await page.screenshot({ clip: { x, y, width: 12, height: 12 }, timeout: 60_000 });
	return page.evaluate(async (b64) => {
		const img = new Image();
		img.src = `data:image/png;base64,${b64}`;
		await img.decode();
		const c = document.createElement('canvas');
		c.width = img.width;
		c.height = img.height;
		const ctx = c.getContext('2d')!;
		ctx.drawImage(img, 0, 0);
		const d = ctx.getImageData(0, 0, c.width, c.height).data;
		const diffs = [];
		for (let i = 0; i < d.length; i += 4) diffs.push(d[i] - d[i + 2]);
		return diffs.sort((a, b) => a - b)[diffs.length >> 1];
	}, shot.toString('base64'));
}

async function open(page: Page, view: { lng: number; lat: number; zoom: number }) {
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.addInitScript((v) => {
		localStorage.setItem('sw.mapWeather', 'temp');
		sessionStorage.setItem('sw.mapView', JSON.stringify({ ...v, bearing: 0, pitch: 0 }));
	}, view);
	await page.goto('/map', { waitUntil: 'networkidle' });
	await expect(page.getByRole('slider', { name: 'Time' })).toBeVisible({ timeout: 30_000 });
}

test('the temperature is the water’s over the sea and the air’s over the land', async ({
	page
}) => {
	const errors: string[] = [];
	page.on('pageerror', (e) => errors.push(String(e)));
	await open(page, { lng: -124, lat: 46, zoom: 5 });
	const { width } = page.viewportSize()!;
	// Clear of the coast: by the sidebar it's right of the page's middle.
	const [west, east] = [width / 2 - 130, width / 2 + 190];
	await expect.poll(() => warmth(page, west, 250), { timeout: 30_000 }).toBeGreaterThan(40);
	await expect.poll(() => warmth(page, east, 250), { timeout: 30_000 }).toBeLessThan(-40);
	// The same water at another hour: the sea's is one picture under them all.
	const before = await warmth(page, west, 250);
	await page.getByRole('slider', { name: 'Time' }).evaluate((el: HTMLInputElement) => {
		el.value = el.max;
		el.dispatchEvent(new Event('input', { bubbles: true }));
	});
	await expect(page.getByText(/^forecast · in /)).toBeVisible();
	expect(Math.abs((await warmth(page, west, 250)) - before)).toBeLessThan(4);
	expect(errors).toEqual([]);
});

test('the sea goes round the world, and a tap reads it', async ({ page }) => {
	// West of Hawaii, past the edge of the air's box.
	await open(page, { lng: -170, lat: 30, zoom: 5 });
	const { width } = page.viewportSize()!;
	await expect.poll(() => warmth(page, width / 2, 250), { timeout: 30_000 }).toBeGreaterThan(40);
	await page.mouse.click(width / 2, 250);
	await expect(page.getByText('Sea temperature')).toBeVisible({ timeout: 20_000 });
	await expect(page.locator('dt', { hasText: 'Sea temperature' }).locator('+ dd')).toHaveText(
		/^61\s*°F? · /
	);
});
