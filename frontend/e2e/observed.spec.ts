// The Observed tab (docs/OBSERVED-REDESIGN-PLAN.md): the forecast chart's view of the last
// days, the table of every elevation and the station cards. Nothing on the page moves when
// the band, the metric, the hour read or the station view changes, on a phone and on a
// desktop (the phone and desktop projects).
import { expect, test, type Page } from '@playwright/test';

const PARTS = ['.top', '.readout', '.cards', '.key', '[role=slider]', '.xaxis'];

async function boxes(page: Page): Promise<string> {
	const card = page.locator('section.chartcard');
	// Relative to the chart's card: a tap may scroll the page, which isn't a jump.
	const top = (await card.boundingBox())!.y;
	const own = await Promise.all(
		PARTS.map(async (sel) => {
			const el = card.locator(sel).first();
			const b = (await el.isVisible()) ? await el.boundingBox() : null;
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

const when = (page: Page) =>
	page.locator('section.chartcard').locator('.readout strong:visible, .mwhen:visible').first();

test('the last days keep their place across bands, metrics and hours', async ({ page }) => {
	await page.goto('/location/crystal', { waitUntil: 'networkidle' });
	await page.getByRole('tab', { name: 'Observed' }).click();
	const card = page.locator('section.chartcard');
	await expect(card.getByRole('heading', { name: 'Past days', includeHidden: true })).toHaveCount(
		1
	);
	await expect(page.getByRole('heading', { name: 'Snowpack' })).toBeVisible();
	await expect(page.getByRole('heading', { name: 'Field reports nearby' })).toHaveCount(0);
	await card.scrollIntoViewIfNeeded();
	const first = await boxes(page);
	const picker = page.locator('[role=group][aria-label^="Elevation"]:visible').first();
	const elev = picker.locator('button');
	expect(await elev.count()).toBe(3);
	for (let i = 0; i < (await elev.count()); i++) {
		await elev.nth(i).click();
		expect(await boxes(page)).toBe(first);
	}
	// The forecast chart's own ranges, in place.
	const ranges = card.locator('[aria-label="Time range"] button:visible');
	expect(await ranges.count()).toBeGreaterThan(1);
	for (let i = (await ranges.count()) - 1; i >= 0; i--) {
		await ranges.nth(i).click();
		expect(await boxes(page)).toBe(first);
	}
	const metrics = card.locator('[aria-label="Chart metric"] button');
	for (let i = (await metrics.count()) - 1; i >= 0; i--) {
		await metrics.nth(i).click();
		expect(await boxes(page)).toBe(first);
	}
	const plot = card.locator('[role=slider]').first();
	await plot.focus();
	const opened = await when(page).textContent();
	for (const key of ['ArrowLeft', 'ArrowLeft', 'ArrowRight', 'ArrowLeft']) {
		await page.keyboard.press(key);
		expect(await boxes(page)).toBe(first);
	}
	await expect(when(page)).not.toHaveText(opened ?? '');
	// The table: Crystal's depth at each elevation, and a tap picks a band and reads a day.
	const table = page.locator('section.be');
	await expect(table.locator('.row')).toHaveCount(3);
	await expect(
		table.locator('.row').first().locator('.cell.sum').last().locator('.amt')
	).toHaveText(/\d/);
	await table.locator('.row').first().locator('button.cell').nth(1).click();
	await expect(elev.last()).toHaveAttribute('aria-pressed', 'true');
	await expect(when(page)).toHaveText(/Noon/);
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
	// In one frame, relative to the section: a click may scroll the page, which isn't a jump.
	const measure = () =>
		section.evaluate((sec) => {
			const top = sec.getBoundingClientRect().y;
			return [...sec.querySelectorAll('.sc, .tr, .plotrow, .key')]
				.map((e) => {
					const r = e.getBoundingClientRect();
					return [r.x, r.y - top, r.width, r.height].map(Math.round).join(',');
				})
				.join(' ');
		});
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
