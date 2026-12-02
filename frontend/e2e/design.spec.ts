// The look holds together in the built app: the glass blurs what's behind it (a build
// step once dropped that), nothing floats over the page's numbers, sticky table columns
// don't show as a slab, and names aren't cut short.
import { expect, test } from '@playwright/test';

test('glass and panels blur what is behind them', async ({ page }) => {
	await page.goto('/location/whistler', { waitUntil: 'networkidle' });
	const filters = await page.evaluate(() =>
		[...document.querySelectorAll('.card, .glass')].map((e) => getComputedStyle(e).backdropFilter)
	);
	expect(filters.length).toBeGreaterThan(3);
	// The outlook, the chart card and the tabs at least; a few nested pills opt out.
	expect(filters.filter((f) => f.includes('blur')).length).toBeGreaterThan(filters.length / 2);
	const card = await page
		.locator('section.card')
		.first()
		.evaluate((e) => getComputedStyle(e).backdropFilter);
	expect(card).toContain('blur');
});

test('a sticky first column is clear until its table scrolls', async ({ page }, info) => {
	test.skip(info.project.name !== 'desktop', 'the table fits on desktop');
	await page.goto('/location/whistler', { waitUntil: 'networkidle' });
	const first = page.locator('table.data tbody tr td:first-child, table.data tbody th').first();
	await first.scrollIntoViewIfNeeded();
	expect(await first.evaluate((e) => getComputedStyle(e).backgroundColor)).toBe('rgba(0, 0, 0, 0)');
});

test('desktop: the stuck strip carries the name, and the page scrolls under it', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'desktop', 'desktop layout');
	await page.goto('/location/whistler', { waitUntil: 'networkidle' });
	const strip = page.locator('.bandwrap .band');
	await expect(strip).toBeHidden();
	await page.mouse.wheel(0, 1200);
	await expect(strip).toBeVisible();
	await expect(strip).toContainText('Whistler');
	const box = (await strip.boundingBox())!;
	const main = (await page.locator('main').boundingBox())!;
	// Across the page's column, not a button floating over part of it.
	expect(box.width).toBeGreaterThan(main.width * 0.9);
	expect(await strip.evaluate((e) => getComputedStyle(e).backdropFilter)).toContain('blur');
});

test('phones: location names on the overview are never cut short', async ({ page }, info) => {
	test.skip(info.project.name !== 'phone', 'the phone layout');
	await page.goto('/', { waitUntil: 'networkidle' });
	const names = page.locator('.lname strong');
	await expect(names.first()).toBeVisible();
	const clipped = await names.evaluateAll((els) =>
		els
			.filter((e) => e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1)
			.map((e) => e.textContent)
	);
	expect(clipped).toEqual([]);
});

test('phones: the Compare timeline’s day labels fit their columns', async ({ page }, info) => {
	test.skip(info.project.name !== 'phone', 'the phone layout');
	await page.goto('/compare?loc=crystal,whistler,rainy&band=summit&range=3', {
		waitUntil: 'networkidle'
	});
	const labels = page.locator('.ct .day small, .ct .day b');
	await expect(labels.first()).toBeVisible();
	const cut = await labels.evaluateAll((els) =>
		els.filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent)
	);
	expect(cut).toEqual([]);
});
