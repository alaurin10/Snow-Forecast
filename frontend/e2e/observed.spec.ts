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

/** The layout once fonts are in and two looks a moment apart agree: what a click must keep. */
async function settled(page: Page): Promise<string> {
	await page.evaluate(() => document.fonts.ready);
	let last = await boxes(page);
	for (let i = 0; i < 20; i++) {
		await page.waitForTimeout(150);
		const now = await boxes(page);
		if (now === last) return now;
		last = now;
	}
	return last;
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
	const first = await settled(page);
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
	await expect(section.getByRole('heading', { name: 'Snow stations' })).toBeVisible();
	await section.scrollIntoViewIfNeeded();
	const cards = section.locator('.sc');
	expect(await cards.count()).toBeGreaterThan(0);
	// In one frame, relative to the section: a click may scroll the page, which isn't a jump.
	const measure = () =>
		section.evaluate((sec) => {
			const top = sec.getBoundingClientRect().y;
			return [...sec.querySelectorAll('.sc, .top, .tr, .plotrow, .more')]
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

test('the mountain’s weather stations keep their place, days under the chart’s', async ({
	page
}) => {
	await page.goto('/location/crystal', { waitUntil: 'networkidle' });
	await page.getByRole('tab', { name: 'Observed' }).click();
	const section = page.locator('section.mw');
	await expect(section.getByRole('heading', { name: 'Mountain weather' })).toBeVisible();
	await section.scrollIntoViewIfNeeded();
	const measure = () =>
		section.evaluate((sec) => {
			const top = sec.getBoundingClientRect().y;
			return [
				sec,
				...sec.querySelectorAll('.top, .seg button, .bar, .plot, svg, .tr, .day, .val b')
			]
				.map((e) => {
					const r = e.getBoundingClientRect();
					// A number's own width is its digits'; where it ends is its place.
					const at = e.matches('.val b')
						? [r.right, r.y - top]
						: [r.x, r.y - top, r.width, r.height];
					return at.map(Math.round).join(',');
				})
				.join(' ');
		});
	await page.evaluate(() => document.fonts.ready);
	await page.waitForTimeout(500); // the tab has slid in
	const first = await measure();
	const rows = section.locator('.tr:not(.th)');
	await expect(rows.locator('.who b')).toHaveText(['Summit', 'Campbell Basin', 'Base']);
	const values = rows.locator('.val');
	await expect(values).toHaveText([/^18\s*°F$/, /^23\s*°F$/, /^30\s*°F$/]);
	// Each day's numbers under that day of the chart.
	const plot = (await section.locator('.plot').boundingBox())!;
	const cells = rows.first().locator('.day');
	await expect(cells).toHaveCount(5);
	for (let d = 0; d < 5; d++) {
		const b = (await cells.nth(d).boundingBox())!;
		expect(Math.abs(b.x + b.width / 2 - (plot.x + (plot.width * (d + 0.5)) / 5))).toBeLessThan(2);
	}
	// Reading hours, by key and by pointer.
	const hour = section.getByRole('slider', { name: 'Hour' });
	await hour.focus();
	for (const k of ['Home', 'ArrowRight', 'ArrowRight', 'End', 'ArrowLeft']) {
		await page.keyboard.press(k);
		expect(await measure(), k).toBe(first);
	}
	await expect(values.first()).not.toHaveText(/^18\s*°F$/);
	await page.keyboard.press('Escape');
	await expect(values.first()).toHaveText(/^18\s*°F$/);
	for (const view of ['Wind', 'Gusts', 'Humidity', 'Temp']) {
		await section.getByRole('button', { name: view, exact: true }).click();
		expect(await measure(), view).toBe(first);
	}
	await section.getByRole('button', { name: 'Wind', exact: true }).click();
	await expect(values).toHaveText([/^19\s*SW$/, /^–\s*$/, /^–\s*$/]);
	// A row picks out its line.
	await rows.nth(1).getByRole('button').click();
	await expect(section.locator('g.dim')).toHaveCount(2);
	expect(await measure()).toBe(first);
});

test('the timeline’s handles stay on its strip, clear of the screen’s edge', async ({ page }) => {
	await page.goto('/location/crystal', { waitUntil: 'networkidle' });
	await page.getByRole('tab', { name: 'Observed' }).click();
	const card = page.locator('section.chartcard');
	const strip = card.locator('.tl:visible [role=slider]').first();
	await strip.scrollIntoViewIfNeeded();
	const vw = page.viewportSize()!.width;
	// The tab slides in: measure once the strip is drawn at its own size.
	await expect
		.poll(() => strip.evaluate((el) => el.getBoundingClientRect().width === el.clientWidth))
		.toBe(true);
	const check = async () => {
		const s = (await strip.boundingBox())!;
		for (const h of await card.locator('.tl:visible .hd').all()) {
			const b = (await h.boundingBox())!;
			// On the strip, and far enough in that a drag isn't the phone's swipe back.
			expect(b.x).toBeGreaterThanOrEqual(s.x);
			expect(b.x + b.width).toBeLessThanOrEqual(s.x + s.width);
			expect(b.x).toBeGreaterThanOrEqual(24);
			expect(b.x + b.width).toBeLessThanOrEqual(vw - 24);
		}
	};
	// Opens on every day (the window fills the strip), then at either end of the days.
	await check();
	await strip.focus();
	await page.keyboard.press('-');
	await page.keyboard.press('Home');
	await page.waitForTimeout(500);
	await check();
	await page.keyboard.press('End');
	await page.waitForTimeout(500);
	await check();
});
