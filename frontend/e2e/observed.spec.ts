// The Observed tab's "Last 7 days" chart and "By elevation" table (docs/OBSERVED-REDESIGN-PLAN.md): nothing on the
// page moves when the band or the hour read changes, on a phone and on a desktop
// (the phone and desktop projects).
import { expect, test, type Page } from '@playwright/test';

const PARTS = ['.tiles', '.readout', '.plot', '.dates'];

async function boxes(page: Page): Promise<string> {
	const card = page.locator('section.pw');
	// Relative to the chart's card: a tap may scroll the page, which isn't a jump.
	const top = (await card.boundingBox())!.y;
	const own = await Promise.all(
		PARTS.map(async (sel) => {
			const b = await card.locator(sel).boundingBox();
			return b ? [b.x, b.y - top, b.width, b.height].map(Math.round).join(',') : 'none';
		})
	);
	const table = page.locator('section.be');
	const rows = await table.locator('.row, .hrow').evaluateAll(
		(els, top) =>
			els.map((e) => {
				const r = e.getBoundingClientRect();
				return [r.x, r.y - top, r.width, r.height].map(Math.round).join(',');
			}),
		top
	);
	const next = await table.evaluate((el, top) => {
		const r = el.nextElementSibling?.getBoundingClientRect();
		return r ? Math.round(r.y - top) : -1;
	}, top);
	return [...own, ...rows, next].join(' ');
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
	const picker = page.locator('[role=group][aria-label^="Elevation"]:visible').first();
	const elev = picker.locator('button');
	expect(await elev.count()).toBe(3);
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
	// The table: Crystal's ground at each elevation, and a tap picks a band and a day.
	const table = page.locator('section.be');
	await expect(table.locator('.row')).toHaveCount(3);
	await expect(table.locator('.row').first().locator('.ground .amt')).toHaveText(/\d/);
	await table.locator('.row').first().locator('.cell').nth(2).click();
	await expect(elev.last()).toHaveAttribute('aria-pressed', 'true');
	await expect(card.locator('.rwhen')).toHaveText(/ · Noon$/);
	expect(await boxes(page)).toBe(first);
});

test('the station cards keep their size whatever they show', async ({ page }) => {
	await page.goto('/location/crystal', { waitUntil: 'networkidle' });
	await page.getByRole('tab', { name: 'Observed' }).click();
	const section = page.locator('section.st');
	await expect(section.getByRole('heading', { name: 'Stations' })).toBeVisible();
	await section.scrollIntoViewIfNeeded();
	const cards = section.locator('.sc');
	expect(await cards.count()).toBeGreaterThan(0);
	const measure = async () => {
		const top = (await section.boundingBox())!.y;
		const own = await cards.evaluateAll(
			(els, top) =>
				els.map((e) => {
					const r = e.getBoundingClientRect();
					return [r.x, r.y - top, r.width, r.height].map(Math.round).join(',');
				}),
			top
		);
		const key = (await section.locator('.key').boundingBox())!;
		return [...own, Math.round(key.y - top)].join(' ');
	};
	const first = await measure();
	for (const view of ['Temp', 'Water', 'Snow']) {
		await section.getByRole('button', { name: view }).click();
		await expect(section.getByRole('button', { name: view })).toHaveAttribute(
			'aria-pressed',
			'true'
		);
		expect(await measure()).toBe(first);
	}
});
