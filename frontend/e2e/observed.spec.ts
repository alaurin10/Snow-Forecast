// The Observed tab's "Last 7 days" chart (docs/OBSERVED-REDESIGN-PLAN.md): nothing on the
// page moves when the band or the hour read changes, on a phone and on a desktop
// (the phone and desktop projects).
import { expect, test, type Page } from '@playwright/test';

const PARTS = ['.tiles', '.readout', '.plot', '.dates'];

async function boxes(page: Page): Promise<string> {
	const card = page.locator('section.pw');
	const own = await Promise.all(
		PARTS.map(async (sel) => {
			const b = await card.locator(sel).boundingBox();
			return b ? [b.x, b.y, b.width, b.height].map(Math.round).join(',') : 'none';
		})
	);
	const next = await card.evaluate((el) => {
		const r = el.nextElementSibling?.getBoundingClientRect();
		return r ? Math.round(r.y) : -1;
	});
	return [...own, next].join(' ');
}

test('last 7 days keeps its place across bands and hours', async ({ page }) => {
	await page.goto('/location/crystal', { waitUntil: 'networkidle' });
	await page.getByRole('tab', { name: 'Observed' }).click();
	const card = page.locator('section.pw');
	await expect(card.getByRole('heading', { name: 'Last 7 days' })).toBeVisible();
	await expect(card.locator('.dates span')).toHaveCount(7);
	await expect(card.locator('.rwhen')).toHaveText(/^Now · /);
	await card.scrollIntoViewIfNeeded();
	const first = await boxes(page);
	const elev = page.locator('.ltools .elev button');
	for (let i = 0; i < (await elev.count()); i++) {
		await elev.nth(i).click();
		expect(await boxes(page)).toBe(first);
	}
	const plot = card.getByRole('slider', { name: 'Hour read' });
	await plot.focus();
	for (const key of ['Shift+ArrowLeft', 'Shift+ArrowLeft', 'ArrowLeft', 'End']) {
		await page.keyboard.press(key);
		expect(await boxes(page)).toBe(first);
	}
	await expect(card.locator('.rwhen')).toHaveText(/^Now · /);
	// A tap on the plot reads that hour.
	const b = (await plot.boundingBox())!;
	await page.mouse.click(b.x + b.width * 0.1, b.y + b.height / 2);
	await expect(card.locator('.rwhen')).not.toHaveText(/^Now/);
	expect(await boxes(page)).toBe(first);
});
