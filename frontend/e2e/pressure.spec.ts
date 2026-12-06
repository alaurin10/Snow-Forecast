// Air pressure: on a forecast page, a metric of the chart (at the elevation shown, with
// its 3-hour tendency and the sea-level pressure) and a card of each day's average to
// about 2 months (the forecast, then GEFS's ensemble average, then CFS's long range); on
// the map, a layer of the sea-level pressure over the world with its isobars and highs
// and lows, and the pressure at a tapped spot, in the unit chosen. The e2e server
// makes up the pressure: in the stand-in forecast server's blend
// (e2e/openmeteo_fixture.py), the GEFS file (e2e/outlook_fixture.py) and the map's
// pictures (e2e/precip_fixture.py).
import { expect, test, type Page } from '@playwright/test';

const SPOT = '/spot?lat=50.120&lon=-122.950';

function watch(page: Page): string[] {
	const problems: string[] = [];
	page.on('pageerror', (e) => problems.push(`error: ${e.message}`));
	return problems;
}

test("a forecast's air pressure: the chart, and each day's to about 2 months", async ({ page }) => {
	const problems = watch(page);
	await page.addInitScript(() => localStorage.setItem('sw.units', 'metric'));
	await page.goto(SPOT, { waitUntil: 'networkidle' });
	await expect(page.getByText('Forecast for this spot, made now.')).toBeVisible({
		timeout: 30_000
	});

	// The chart's metric: the pressure at this elevation, with the sea-level one beside it.
	const cards = page.getByRole('group', { name: 'Chart metric' });
	await cards.getByRole('button', { name: /pressure/i }).click();
	await expect(cards.getByRole('button', { name: /pressure/i })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await expect(page.locator('.key').first()).toContainText('Air pressure (hPa)');
	if (!test.info().project.name.includes('phone'))
		await expect(cards.getByRole('button', { name: /pressure/i })).toContainText('sea level');

	// The card: forecast days, then the ensemble average, then the long range, at any
	// elevation or sea level.
	const card = page.getByRole('region', { name: 'Air pressure' });
	await card.scrollIntoViewIfNeeded();
	await expect(card.getByText(/^Daily average, (8|9) weeks$/)).toBeVisible();
	await expect(card.getByText('Ensemble', { exact: true })).toBeVisible();
	await expect(card.getByText('Long range', { exact: true })).toBeVisible();
	await expect(card.getByText(/climate model \(CFS\)/)).toBeVisible();
	const levels = card.getByRole('group', { name: 'Pressure at' });
	await expect(levels.getByRole('button', { name: 'This spot' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	const readout = card.locator('.readout');
	const atSpot = await readout.textContent();
	await levels.getByRole('button', { name: 'Sea level' }).click();
	await expect(readout).not.toHaveText(atSpot ?? '');
	// At sea level the pressure is about 1000 hPa; at the spot, well under.
	expect(Number(/(\d{3,4}) hPa/.exec((await readout.textContent()) ?? '')?.[1])).toBeGreaterThan(
		990
	);
	expect(Number(/(\d{3,4}) hPa/.exec(atSpot ?? '')?.[1])).toBeLessThan(900);
	// Read a day past the forecast: its spread is given too.
	const svg = card.locator('svg');
	const b = (await svg.boundingBox())!;
	await page.mouse.move(b.x + b.width * 0.9, b.y + b.height / 2);
	await expect(readout).toHaveText(/\d+ hPa \(\d+–\d+\)/);
	expect(problems).toEqual([]);
});

test('the map: sea-level pressure with isobars, and the pressure at a tapped spot', async ({
	page
}) => {
	const problems = watch(page);
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapWeather', 'pressure');
		localStorage.setItem('sw.units', 'metric');
	});
	// Each frame's isobars and highs and lows come as a small file the map draws itself.
	const lines = page.waitForResponse(/\/api\/precip\/p\d+l-[0-9a-f]{12}\.json$/, {
		timeout: 30_000
	});
	await page.goto('/map?lat=47.5&lon=-121.5', { waitUntil: 'networkidle' });
	const slider = page.getByRole('slider', { name: 'Time' });
	await expect(slider).toBeVisible({ timeout: 30_000 });
	await expect(page.getByLabel('Key, hPa')).toContainText('1000');
	await expect(page.getByText(/Sea level ·|lines every/)).toHaveCount(0); // no room taken
	const doc = await (await lines).json();
	expect(doc.every).toBe(4);
	expect(doc.lines.length).toBeGreaterThan(3);
	// The made-up low in the Gulf of Alaska and high over the Great Basin.
	expect(doc.centres.map((c: [string, number]) => c[0]).sort()).toEqual(['H', 'L']);
	// The last frames are the ensemble average's, then the long range's, as the label says.
	const to = (back: number) =>
		slider.evaluate((el: HTMLInputElement, back) => {
			el.value = String(Number(el.max) - back);
			el.dispatchEvent(new Event('input', { bubbles: true }));
		}, back);
	await to(1);
	await expect(page.getByText(/^ensemble average · in /)).toBeVisible();
	await to(0);
	await expect(page.getByText(/^long range · in /)).toBeVisible();

	const canvas = page.locator('.maplibregl-canvas');
	const panel = page.getByRole('dialog', { name: 'This spot', exact: true });
	await expect(async () => {
		const box = (await canvas.boundingBox())!;
		await page.mouse.click(box.x + box.width / 2, box.y + box.height * 0.4);
		await expect(panel).toBeVisible({ timeout: 1500 });
	}).toPass({ timeout: 20_000 });
	const row = panel.locator('dt', { hasText: 'Pressure' }).locator('..');
	await expect(row).toContainText(/\d{3,4} hPa/, { timeout: 15_000 });
	await expect(row).toContainText('in 24 h');
	expect(problems).toEqual([]);
});

test('pressure in the unit chosen in Settings', async ({ page }) => {
	const problems = watch(page);
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapWeather', 'pressure');
		localStorage.setItem('sw.units', 'metric');
	});
	await page.goto('/settings');
	const pick = page.getByRole('combobox', { name: 'Pressure' });
	await expect(pick).toHaveValue('auto');
	await expect(pick.locator('option', { hasText: 'Auto (hPa)' })).toHaveCount(1);
	await pick.selectOption('mmHg');
	expect(await page.evaluate(() => localStorage.getItem('sw.pressureUnit'))).toBe('mmHg');
	// The map's key in mmHg: 1000 hPa is 750 mmHg.
	await page.goto('/map?lat=47.5&lon=-121.5', { waitUntil: 'networkidle' });
	await expect(page.getByLabel('Key, mmHg')).toContainText('750', { timeout: 30_000 });
	expect(problems).toEqual([]);
});

test('the map goes round the world under the pressure layer', async ({ page }) => {
	const problems = watch(page);
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapWeather', 'pressure');
		// Kept from last time: over the Pacific, near 180°.
		const view = { lng: 170, lat: 30, zoom: 2, bearing: 0, pitch: 0 };
		if (!sessionStorage.getItem('sw.mapView'))
			sessionStorage.setItem('sw.mapView', JSON.stringify(view));
	});
	await page.goto('/map', { waitUntil: 'networkidle' });
	await expect(page.getByRole('slider', { name: 'Time' })).toBeVisible({ timeout: 30_000 });
	const canvas = page.locator('.maplibregl-canvas');
	const box = (await canvas.boundingBox())!;
	const y = box.y + box.height * 0.4;
	// Dragged west, the map carries on east past 180° rather than stopping at its edge.
	await page.mouse.move(box.x + box.width * 0.6, y);
	await page.mouse.down();
	await page.mouse.move(box.x + box.width * 0.6 - 200, y, { steps: 10 });
	await page.mouse.up();
	const lng = async () => {
		const v = await page.evaluate(() => JSON.parse(sessionStorage.getItem('sw.mapView')!));
		return ((((v.lng + 180) % 360) + 360) % 360) - 180; // as -180..180
	};
	// Held inside one world, a view this wide would stop well west of 180°.
	await expect.poll(lng, { timeout: 10_000 }).toBeLessThan(-120);
	expect(problems).toEqual([]);
});
