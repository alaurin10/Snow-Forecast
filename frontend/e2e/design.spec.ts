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

test('the stuck elevation pill covers little, and blurs what it covers', async ({ page }) => {
	await page.goto('/location/whistler', { waitUntil: 'networkidle' });
	const pill = page.locator('.bandwrap').getByRole('group');
	await page.evaluate(() => window.scrollTo(0, 1200));
	await expect(pill).toBeVisible();
	const box = (await pill.boundingBox())!;
	const vp = page.viewportSize()!;
	// Small: a picker, not a bar across the page.
	expect(box.width).toBeLessThan(Math.min(260, vp.width * 0.7));
	expect(box.height).toBeLessThan(44);
	// Its numbers read over anything: a dense fill and a blur, not clear glass.
	const look = await pill.evaluate((e) => {
		const s = getComputedStyle(e);
		return { blur: s.backdropFilter, bg: s.backgroundColor };
	});
	expect(look.blur).toContain('blur');
	// rgba(r, g, b, a) or color(srgb r g b / a); no alpha at all means opaque.
	const alpha = Number(/(?:,|\/)\s*([\d.]+)\)$/.exec(look.bg)?.[1] ?? 1);
	expect(alpha).toBeGreaterThan(0.8);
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
