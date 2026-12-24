// The radar round the world (docs/RADAR-PLAN.md M8). The e2e server's (world_radar in
// e2e/precip_fixture.py) sees snow over Europe, blue; GFS has rain there too, and over the
// South Atlantic, where no radar sees: hatched under the radar, plain once it's over.
import { expect, test, type Page } from '@playwright/test';
import { openOn, warmth } from './mapcolor';

const EUROPE = { lng: 15, lat: 50, zoom: 4.5 };
const OCEAN = { lng: -20, lat: -15, zoom: 4.5 };

async function open(page: Page, view: { lng: number; lat: number; zoom: number }) {
	await page.route('**/api/tiles/**', (r) => r.abort());
	await openOn(page, 'radar', view);
	const slider = page.getByRole('slider', { name: 'Time' });
	await expect(slider).toBeVisible({ timeout: 30_000 });
	const pause = page.getByRole('button', { name: 'Pause' });
	if (await pause.count()) await pause.click();
	return slider;
}

const slide = (page: Page, v: number) =>
	page.getByRole('slider', { name: 'Time' }).evaluate((el: HTMLInputElement, v) => {
		el.value = String(v);
		el.dispatchEvent(new Event('input', { bubbles: true }));
	}, v);

/** The colour in the middle of the map's open part, clear of the panels. */
const middle = (page: Page) => warmth(page, page.viewportSize()!.width / 2, 250);

test('radar shows far from the box, then the forecast, and nothing moves', async ({ page }) => {
	test.setTimeout(90_000);
	const errors: string[] = [];
	page.on('pageerror', (e) => errors.push(String(e)));
	const slider = await open(page, EUROPE);
	const parts = [
		page.getByRole('region', { name: 'Precipitation' }),
		slider,
		page.getByRole('group', { name: 'Weather type' })
	];
	const boxes = () => Promise.all(parts.map((p) => p.boundingBox()));
	// The newest scan (the e2e box's loop has ten): snow, blue.
	await slide(page, 9);
	await expect.poll(() => middle(page), { timeout: 30_000 }).toBeLessThan(-60);
	const before = await boxes();
	expect(before).not.toContain(null);
	// Hours on, and at the end of the 16 days: GFS's rain.
	const end = Number(await slider.getAttribute('max'));
	for (const v of [20, end]) {
		await slide(page, v);
		await expect.poll(() => middle(page), { timeout: 30_000 }).toBeGreaterThan(-20);
		expect(await boxes()).toEqual(before);
	}
	await slide(page, 9);
	await expect.poll(() => middle(page), { timeout: 30_000 }).toBeLessThan(-60);
	expect(errors).toEqual([]);
});

test('GFS fills in where no radar sees, unless only radar is asked for', async ({ page }) => {
	test.setTimeout(90_000);
	await open(page, OCEAN);
	await slide(page, 9);
	// The rain's yellow, hatched.
	await expect.poll(() => middle(page), { timeout: 30_000 }).toBeGreaterThan(40);
	await page.getByRole('button', { name: 'Layers', exact: true }).click();
	await page.getByRole('button', { name: 'Radar only' }).click();
	await page.getByRole('button', { name: 'Layers', exact: true }).click();
	// Nothing there: the page's own blue.
	await expect.poll(() => middle(page), { timeout: 30_000 }).toBeLessThan(10);
	// The forecast isn't a gap being filled: it shows all the same.
	await slide(page, 20);
	await expect.poll(() => middle(page), { timeout: 30_000 }).toBeGreaterThan(40);
});
