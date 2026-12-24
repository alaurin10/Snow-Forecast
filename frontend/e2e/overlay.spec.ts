// A second metric on the forecast chart: a card dragged onto the plot is drawn there too,
// on the right-hand scale (in the snow total's place). With a mouse it drags at once; a
// finger holds the card first, so a swipe across the cards still scrolls the page.
import { expect, test, type Locator, type Page } from '@playwright/test';
import { settle } from './settle';

const center = async (l: Locator) => {
	const b = (await l.boundingBox())!;
	return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
};

async function open(page: Page) {
	await page.goto('/location/whistler', { waitUntil: 'networkidle' });
	await expect(page.locator('.fc .plotrow')).toBeVisible({ timeout: 15_000 });
	// The chart in view, so a drag's path stays on screen.
	await page.evaluate(() =>
		window.scrollBy(0, document.querySelector('.fc')!.getBoundingClientRect().top - 8)
	);
	await settle(page);
	return page.getByRole('group', { name: 'Chart metric' }).getByRole('button');
}

/** A finger on the page (CDP touch events, which the browser turns into pointer events). */
async function finger(page: Page) {
	const cdp = await page.context().newCDPSession(page);
	return (type: 'touchStart' | 'touchMove' | 'touchEnd', p?: { x: number; y: number }) =>
		cdp.send('Input.dispatchTouchEvent', { type, touchPoints: p ? [p] : [] });
}

const onRight = (page: Page) => page.locator('.fc .yaxis.right.ovaxis span');

test('a card dragged onto the plot with the mouse goes on the right-hand scale', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'desktop', 'mouse');
	const cards = await open(page);
	const from = await center(cards.nth(1)); // Temperature
	const to = await center(page.locator('.fc .plot'));
	await page.mouse.move(from.x, from.y);
	await page.mouse.down();
	await page.mouse.move(to.x, to.y, { steps: 10 });
	// Held over the plot: outlined, with the card's chip under the pointer.
	await expect(page.locator('.fc .plot.dropping')).toBeVisible();
	await expect(page.locator('.dragchip')).toHaveText('Temp');
	await page.mouse.up();
	await expect(page.locator('.dragchip')).toHaveCount(0);
	// Drawn, on its own scale; the snow keeps the chart (the drop isn't a click on the card).
	await expect(page.locator('.fc .ovline')).toHaveAttribute('d', /^M/);
	expect(await onRight(page).count()).toBeGreaterThanOrEqual(4);
	await expect(page.locator('.fc .mcard.on')).toContainText('Snow and rain');
	await expect(page.locator('.fc .mcard.ov')).toContainText('Temperature');
	await expect(page.locator('.fc .key')).not.toContainText('Total');
	// Dropped outside the plot: nothing changes.
	const wind = await center(cards.nth(2));
	await page.mouse.move(wind.x, wind.y);
	await page.mouse.down();
	await page.mouse.move(wind.x, wind.y - 60, { steps: 5 });
	await page.mouse.up();
	await expect(page.locator('.fc .mcard.ov')).toContainText('Temperature');
	// Named over its scale; a click on that swaps the two, and another back.
	await page.getByRole('button', { name: 'Swap Snow and Temp' }).click();
	await expect(page.locator('.fc .mcard.on')).toContainText('Temperature');
	await expect(page.locator('.fc .mcard.ov')).toContainText('Snow and rain');
	await page.getByRole('button', { name: 'Swap Temp and Snow' }).click();
	// Its own card takes it off; the total comes back.
	await cards.nth(1).click();
	await expect(page.locator('.fc .mcard.on')).toContainText('Snow and rain');
	await expect(onRight(page)).toHaveCount(0);
	await expect(page.locator('.fc .key')).toContainText('Total');
});

test('a held card follows a finger onto the plot; a swipe still scrolls', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'phone', 'touch');
	const cards = await open(page);
	const touch = await finger(page);
	const from = await center(cards.nth(1)); // Temp
	const to = await center(page.locator('.fc .plot'));
	// A quick swipe: no drag, then or once a hold would have counted. Its touches are sent
	// together, as quickly as a finger's: one at a time, each waits for the page, and on a
	// busy one the first move came after a hold's time.
	await Promise.all([
		touch('touchStart', from),
		...[1, 2, 3, 4].map((i) => touch('touchMove', { x: from.x, y: from.y - 12 * i }))
	]);
	await page.waitForTimeout(450);
	await expect(page.locator('.dragchip')).toHaveCount(0);
	await touch('touchEnd');
	await page.evaluate(() =>
		window.scrollBy(0, document.querySelector('.fc')!.getBoundingClientRect().top - 8)
	);
	await settle(page);
	const at = await center(cards.nth(1));
	const top = await page.evaluate(() => scrollY);
	// Held, then dragged: the page holds still under it.
	await touch('touchStart', at);
	await page.waitForTimeout(450);
	for (let i = 1; i <= 10; i++)
		await touch('touchMove', {
			x: at.x + ((to.x - at.x) * i) / 10,
			y: at.y + ((to.y - at.y) * i) / 10
		});
	await expect(page.locator('.fc .plot.dropping')).toBeVisible();
	expect(await page.evaluate(() => scrollY)).toBe(top);
	await touch('touchEnd');
	await expect(page.locator('.fc .mcard.ov')).toContainText('Temp');
	await expect(page.locator('.fc .mcard.on')).toContainText('Snow');
	expect(await onRight(page).count()).toBeGreaterThanOrEqual(4);
	// A tap on its name swaps the two: the temperature leads, the snow goes right.
	await page.getByRole('button', { name: 'Swap Snow and Temp' }).tap();
	await expect(page.locator('.fc .mcard.on')).toContainText('Temp');
	await expect(page.locator('.fc .mcard.ov')).toContainText('Snow');
	await expect(page.locator('.fc .key')).toContainText('Snow in');
	// And a tap on its own card takes it off.
	await cards.nth(0).tap();
	await expect(onRight(page)).toHaveCount(0);
});
