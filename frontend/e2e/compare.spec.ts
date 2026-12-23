// Compare: picking up to four locations by hand, each one a line; groups kept in the
// browser and moved by link; and the page's layout on a phone (docs/COMPARE-PLAN.md).
import { expect, test, type Page } from '@playwright/test';
import { settle } from './settle';

/** Page errors, collected while a test runs. */
function watch(page: Page): string[] {
	const problems: string[] = [];
	page.on('pageerror', (e) => problems.push(e.message));
	return problems;
}

/** The location cards above the chart (not the free places). */
const cards = (page: Page) => page.locator('.reads .read:not(.spare)');

const sideways = (page: Page) =>
	page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

test('the tabs and the rail put Overview and Map first, then Compare', async ({ page }, info) => {
	await page.goto('/', { waitUntil: 'networkidle' });
	const nav =
		info.project.name === 'phone'
			? page.locator('nav.tabbar')
			: page.getByRole('navigation', { name: 'Main' });
	await expect(nav.getByRole('link')).toHaveText([
		'Overview',
		'Map',
		'Compare',
		'Calendar',
		'Settings'
	]);
	await nav.getByRole('link', { name: 'Compare' }).click();
	await expect(page).toHaveURL(/\/compare/);
	await expect(page.getByRole('heading', { name: 'Compare', level: 1 })).toBeVisible();
});

test('nothing is picked for you; tick some, then Compare', async ({ page }) => {
	const problems = watch(page);
	await page.goto('/compare', { waitUntil: 'networkidle' });
	await expect(page.getByRole('heading', { name: 'Choose locations to compare' })).toBeVisible();
	const items = page.locator('.add .item');
	await expect(items.first()).toBeVisible();
	await expect(page.locator('.add .item[aria-pressed="true"]')).toHaveCount(0);
	const go = page.getByRole('button', { name: /^Compare/ });
	await expect(go).toBeDisabled();
	await items.filter({ hasText: 'Crystal Mountain' }).click();
	await items.filter({ hasText: 'Whistler' }).click();
	await expect(go).toHaveText('Compare 2 locations');
	await go.click();
	await expect(page).toHaveURL(/loc=crystal,whistler/);
	await expect(cards(page)).toHaveCount(2);
	// Both are lines: two coloured paths on the chart.
	await expect(page.locator('.plot path.line')).toHaveCount(2);
	expect(await sideways(page)).toBeLessThanOrEqual(1);
	expect(problems).toEqual([]);
});

test('four locations at most, each one a line; an old link keeps the four it drew', async ({
	page
}) => {
	const problems = watch(page);
	// Comparisons used to hold eight, four of them drawn: those four are the ones kept.
	await page.goto(
		'/compare?loc=crystal,snoqualmie,rainy,whistler,revelstoke&on=crystal,revelstoke,rainy,whistler',
		{ waitUntil: 'networkidle' }
	);
	await expect(cards(page)).toHaveCount(4);
	await expect(cards(page).filter({ hasText: 'Snoqualmie' })).toHaveCount(0);
	await expect(page.locator('.plot path.line')).toHaveCount(4);
	// Full: no Add card, and the list won't take a fifth.
	await expect(page.getByRole('button', { name: 'Add location' })).toHaveCount(0);
	await page.getByRole('button', { name: 'Change locations' }).click();
	const sheet = page.getByRole('dialog', { name: 'Locations' });
	await expect(sheet.getByText('4 of 4 picked')).toBeVisible();
	const item = (name: string) => sheet.locator('.add .item').filter({ hasText: name });
	await expect(item('Snoqualmie Pass')).toBeDisabled();
	// Taking one out frees its colour; the next one in takes that colour.
	await item('Crystal Mountain').click();
	await expect(page).toHaveURL(/on=,revelstoke,rainy,whistler/);
	await item('Snoqualmie Pass').click();
	await expect(page).toHaveURL(/on=snoqualmie,revelstoke,rainy,whistler/);
	await sheet.getByRole('button', { name: 'Done' }).click();
	await expect(page.locator('.plot path.line')).toHaveCount(4);
	expect(problems).toEqual([]);
});

test('a group is saved in the browser, opens as it was left, and travels by link', async ({
	page,
	browser
}) => {
	const problems = watch(page);
	await page.goto('/compare?loc=rainy,crystal&band=summit&metric=fl&range=10', {
		waitUntil: 'networkidle'
	});
	await page.getByRole('button', { name: 'Save as group' }).click();
	await page.getByLabel('Name').fill('Washington touring');
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await expect(page.getByRole('status')).toContainText('Saved “Washington touring”');
	await expect(page.locator('.gname')).toHaveText('Washington touring');
	await expect(page.getByRole('button', { name: 'Save as group' })).toHaveCount(0);

	// Changes are kept in the open group: add a location, then come back to the page.
	await page.getByRole('button', { name: 'Add location' }).click();
	await page.locator('.add .item').filter({ hasText: 'Snoqualmie Pass' }).click();
	await page.getByRole('button', { name: 'Done' }).click();
	await expect(cards(page)).toHaveCount(3);
	await page.goto('/compare', { waitUntil: 'networkidle' });
	await expect(page).toHaveURL(/name=Washington\+touring/);
	await expect(cards(page)).toHaveCount(3);
	await expect(
		page.getByRole('group', { name: 'Elevation' }).getByRole('button', { name: 'Summit' })
	).toHaveAttribute('aria-pressed', 'true');
	await expect(
		page.getByRole('group', { name: 'Chart metric' }).getByRole('button', { name: /^Snow l/ })
	).toHaveAttribute('aria-pressed', 'true');

	// The group menu opens it again after starting a new comparison.
	await page.getByRole('button', { name: /Washington touring/ }).click();
	await page.getByRole('button', { name: 'New comparison' }).click();
	await expect(page.getByRole('heading', { name: 'Choose locations to compare' })).toBeVisible();
	await page.locator('.gpill').click();
	await page.getByRole('button', { name: /^Washington touring/ }).click();
	await expect(cards(page)).toHaveCount(3);

	// Its link, opened in a browser that has never seen it, offers to save it there.
	const link = page.url();
	const other = await browser.newContext();
	const p2 = await other.newPage();
	await p2.goto(link, { waitUntil: 'networkidle' });
	await expect(p2.locator('.gname')).toHaveText('Washington touring');
	await expect(p2.getByRole('button', { name: 'Save group' })).toBeVisible();
	await expect(cards(p2)).toHaveCount(3);
	await other.close();
	expect(problems).toEqual([]);
});

test('deleting a group can be undone', async ({ page }) => {
	await page.goto('/compare?loc=crystal', { waitUntil: 'networkidle' });
	await page.getByRole('button', { name: 'Save as group' }).click();
	await page.getByLabel('Name').fill('Resorts');
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await page.locator('.gpill').click();
	await page.getByRole('button', { name: 'Edit groups' }).click();
	await page.getByRole('button', { name: 'Delete Resorts' }).click();
	await page.getByRole('button', { name: 'Close' }).click();
	await expect(page.locator('.gname')).toHaveText('New comparison');
	await page.getByRole('button', { name: 'Undo' }).click();
	await expect(page.locator('.gname')).toHaveText('Resorts');
});

test('Change locations takes one out; Back puts it back', async ({ page }) => {
	await page.goto('/compare?loc=crystal,whistler,rainy', { waitUntil: 'networkidle' });
	await page.getByRole('button', { name: 'Change locations' }).click();
	const sheet = page.getByRole('dialog', { name: 'Locations' });
	await sheet.locator('.add .item').filter({ hasText: 'Whistler' }).click();
	await sheet.getByRole('button', { name: 'Done' }).click();
	await expect(page).toHaveURL(/loc=crystal,rainy&/);
	await expect(cards(page)).toHaveCount(2);
	// A free place offers Add location.
	await expect(page.getByRole('button', { name: 'Add location' })).toBeVisible();
	await page.goBack();
	await expect(page).toHaveURL(/loc=crystal,whistler,rainy/);
	await expect(cards(page)).toHaveCount(3);
});

test('every metric draws on a phone without sideways scrolling', async ({ page }, info) => {
	test.skip(info.project.name !== 'phone', 'the phone layout');
	const problems = watch(page);
	await page.goto('/compare?loc=crystal,snoqualmie,rainy,whistler', {
		waitUntil: 'networkidle'
	});
	const metrics = page.getByRole('group', { name: 'Chart metric' });
	for (const m of ['Snow', 'Temp', 'Gusts', 'Cloud', 'Snow lvl', 'Ratio']) {
		await metrics.getByRole('button', { name: m, exact: true }).click();
		await expect(metrics.getByRole('button', { name: m, exact: true })).toHaveAttribute(
			'aria-pressed',
			'true'
		);
		expect(await sideways(page)).toBeLessThanOrEqual(1);
	}
	// The cards keep their height with fewer locations: room for four, always.
	const before = (await page.locator('.reads').boundingBox())!.height;
	await page.goto('/compare?loc=crystal', { waitUntil: 'networkidle' });
	await expect(page.locator('.plot path.line')).toHaveCount(1);
	// (Not to the last digit: a box's height is worked out from where it sits.)
	expect((await page.locator('.reads').boundingBox())!.height).toBeCloseTo(before, 1);
	expect(problems).toEqual([]);
});

test('the cards above the chart name every line; the plot has no labels of its own', async ({
	page
}, info) => {
	await page.goto('/compare?loc=rainy,crystal,snoqualmie,whistler&band=summit&metric=temp', {
		waitUntil: 'networkidle'
	});
	const cards = page.locator('.read:not(.spare)');
	await expect(cards).toHaveCount(4);
	for (const name of ['Heather–Maple', 'Crystal Mountain', 'Snoqualmie Pass', 'Whistler'])
		await expect(cards.filter({ hasText: name })).toHaveCount(1);
	await expect(page.locator('.ends, .end')).toHaveCount(0);
	// On phones the cards are two lines (name; value); wider screens add the elevation.
	const where = cards.first().locator('.where');
	if (info.project.name === 'phone') await expect(where).toHaveCount(0);
	else await expect(where).toHaveText(/Maple Pass · [\d,]+ ft/);
});

test('pointing at a location picks out its line', async ({ page }, info) => {
	test.skip(info.project.name !== 'desktop', 'a mouse pointer');
	await page.goto('/compare?loc=rainy,crystal,whistler&band=summit', { waitUntil: 'networkidle' });
	await cards(page).filter({ hasText: 'Crystal Mountain' }).hover();
	await expect(page.locator('.plot path.line.hl')).toHaveCount(1);
	await expect(page.locator('.plot path.line.faded')).toHaveCount(2);
	await page.locator('h1').hover();
	await expect(page.locator('.plot path.line.faded')).toHaveCount(0);
});

test('the timeline and the range sit right under the chart, and move it', async ({ page }) => {
	await page.goto('/compare?loc=crystal,whistler&band=summit&metric=temp&range=3', {
		waitUntil: 'networkidle'
	});
	// In the card: the plot, then the timeline, then the range.
	const order = await page
		.locator('.chartcard')
		.evaluate((card) =>
			['.plot', '.lens .strack', '[aria-label="Time range"]'].map((sel) =>
				Math.round(card.querySelector(sel)!.getBoundingClientRect().top)
			)
		);
	expect([...order].sort((a, b) => a - b)).toEqual(order);
	const strip = page.getByRole('slider', { name: 'Days the chart shows' });
	const when = page.locator('.readout .when');
	const caption = page.locator('.scap');
	const first = await caption.textContent();
	// A day on: the window, the caption and the time read all move.
	const read = await when.textContent();
	await strip.focus();
	await page.keyboard.press('ArrowRight');
	await expect(caption).not.toHaveText(first ?? '');
	await expect(when).not.toHaveText(read ?? '');
	// Two drawn lines: two bars a day, one in each line's colour.
	const day = page.locator('.lens .sbars rect.part');
	expect(await day.count()).toBeGreaterThan(2);
	expect(
		new Set(await day.evaluateAll((els) => els.map((e) => (e as SVGElement).style.fill))).size
	).toBe(2);
	// Any number of days: a key on the strip shows one more, and the link keeps it.
	await page.keyboard.press('+');
	await expect(page).toHaveURL(/range=4/);
	await expect(
		page.getByRole('group', { name: 'Time range' }).getByRole('button', { pressed: true })
	).toHaveCount(0);
	// Fifteen days show every day, from now to the forecast's last (the fixtures' Nov 19).
	await page
		.getByRole('group', { name: 'Time range' })
		.getByRole('button', { name: '15 days' })
		.click();
	await expect(caption).toHaveText(/^Wed Nov 4 – Thu Nov 19 · /);
});

test('nothing jumps: every metric, range, total and time read keeps the chart and table in place', async ({
	page
}) => {
	await page.goto(
		'/compare?loc=crystal,whistler,rainy,snoqualmie&band=summit&metric=snow&range=5',
		{
			waitUntil: 'networkidle'
		}
	);
	const parts = [
		'.metrics',
		'.readout',
		'.reads',
		'.key',
		'.plot',
		'.xaxis',
		'.lens',
		'.scap',
		'.controls',
		'.sumcard',
		'.cs thead',
		'.cs tbody tr:first-child',
		'.cs tbody tr:last-child'
	];
	const boxes = async () => {
		await settle(page);
		return page.evaluate(
			(sels) =>
				sels.map((sel) => {
					const r = document.querySelector(sel)!.getBoundingClientRect();
					return `${sel} ${Math.round(r.x)} ${Math.round(r.y + window.scrollY)} ${Math.round(r.width)}x${Math.round(r.height)}`;
				}),
			parts
		);
	};
	const first = await boxes();
	const metrics = page.getByRole('group', { name: 'Chart metric' }).getByRole('button');
	for (let i = 0; i < 6; i++) {
		await metrics.nth(i).click();
		await expect(metrics.nth(i)).toHaveAttribute('aria-pressed', 'true');
		expect(await boxes()).toEqual(first);
	}
	await metrics.first().click();
	const ranges = page.getByRole('group', { name: 'Time range' }).getByRole('button');
	for (let i = 0; i < (await ranges.count()); i++) {
		await ranges.nth(i).click();
		await expect(ranges.nth(i)).toHaveAttribute('aria-pressed', 'true');
		expect(await boxes()).toEqual(first);
	}
	await page
		.getByRole('group', { name: 'Snow total' })
		.getByRole('button', { name: 'In view' })
		.click();
	expect(await boxes()).toEqual(first);
	// Reading along the plot.
	const plot = (await page.locator('.plot').boundingBox())!;
	for (const f of [0.05, 0.5, 0.95]) {
		await page.mouse.move(plot.x + plot.width * f, plot.y + plot.height / 2);
		expect(await boxes()).toEqual(first);
	}
});

test('no list under the chart: the cards above it name every location', async ({ page }) => {
	await page.goto('/compare?loc=crystal,whistler&band=summit', { waitUntil: 'networkidle' });
	await expect(cards(page)).toHaveCount(2);
	await expect(page.locator('.cr, .cellbox, .heat')).toHaveCount(0);
});

test('tapping a location’s card picks out its line; again clears it; another switches', async ({
	page
}) => {
	await page.goto('/compare?loc=rainy,crystal,whistler&band=summit&metric=temp', {
		waitUntil: 'networkidle'
	});
	const card = (name: string) => page.locator('.read:not(.spare)', { hasText: name });
	const faded = page.locator('.plot path.line.faded');
	const picked = page.locator('.plot path.line.hl');
	await card('Crystal Mountain').click();
	await expect(card('Crystal Mountain')).toHaveAttribute('aria-pressed', 'true');
	await expect(picked).toHaveCount(1);
	await expect(faded).toHaveCount(2);
	// Only one at a time: another card switches to it.
	await card('Whistler').click();
	await expect(card('Whistler')).toHaveAttribute('aria-pressed', 'true');
	await expect(card('Crystal Mountain')).toHaveAttribute('aria-pressed', 'false');
	await expect(picked).toHaveCount(1);
	// The same card again clears it.
	await card('Whistler').click();
	await expect(card('Whistler')).toHaveAttribute('aria-pressed', 'false');
	await page.locator('h1').hover();
	await expect(faded).toHaveCount(0);
});

test('on a desktop, pointing wins while it lasts, then the selection shows again', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'desktop', 'a mouse pointer');
	await page.goto('/compare?loc=rainy,crystal,whistler&band=summit&metric=temp', {
		waitUntil: 'networkidle'
	});
	const card = (name: string) => page.locator('.read:not(.spare)', { hasText: name });
	const lineOf = async () =>
		page.locator('.plot path.line.hl').evaluate((el) => el.getAttribute('class'));
	await card('Crystal Mountain').click();
	const crystal = await lineOf();
	await card('Whistler').hover();
	expect(await lineOf()).not.toBe(crystal);
	await page.locator('h1').hover();
	expect(await lineOf()).toBe(crystal);
	// Taking the selected location out clears the selection.
	await page.getByRole('button', { name: 'Change locations' }).click();
	const sheet = page.getByRole('dialog', { name: 'Locations' });
	await sheet.locator('.add .item').filter({ hasText: 'Crystal Mountain' }).click();
	await sheet.getByRole('button', { name: 'Done' }).click();
	await page.locator('h1').hover();
	await expect(page.locator('.plot path.line.faded')).toHaveCount(0);
});

test('Share makes an image of the comparison as it is shown', async ({ page }) => {
	await page.goto('/compare?loc=crystal,whistler&band=summit&metric=fl&range=3', {
		waitUntil: 'networkidle'
	});
	await page.getByRole('button', { name: 'Share this comparison' }).click();
	const dialog = page.getByRole('dialog');
	await expect(dialog).toBeVisible();
	const img = dialog.getByRole('img', { name: 'What will be shared' });
	await expect(img).toBeVisible();
	expect(await img.evaluate((el) => (el as HTMLImageElement).naturalWidth)).toBeGreaterThan(1000);
	await page.keyboard.press('Escape');
	await expect(dialog).toHaveCount(0);
});

test('the Timeline button hides the timeline, leaving the chart its height', async ({ page }) => {
	await page.goto('/compare?loc=crystal,whistler&band=summit&range=3', {
		waitUntil: 'networkidle'
	});
	const plot = page.locator('.plot');
	await settle(page);
	const h = (await plot.boundingBox())!.height;
	const toggle = page.getByRole('button', { name: 'Hide the timeline' });
	await toggle.click();
	await expect(page.locator('.lens')).toHaveCount(0);
	await settle(page);
	expect((await plot.boundingBox())!.height).toBeCloseTo(h, 1);
	// The forecast chart shares the setting.
	expect(await page.evaluate(() => localStorage.getItem('sw.showTimeline'))).toBe('off');
	await page.getByRole('button', { name: 'Show the timeline' }).click();
	await expect(page.locator('.lens')).toHaveCount(1);
});

test('the snow total switch in the key row: from now, or the window in view', async ({ page }) => {
	await page.goto('/compare?loc=whistler&band=summit&metric=snow&range=3', {
		waitUntil: 'networkidle'
	});
	// Move the window three days on, then read Whistler's card at the window's end.
	const strip = page.getByRole('slider', { name: 'Days the chart shows' });
	const caption = page.locator('.scap');
	await strip.focus();
	for (let i = 0; i < 3; i++) {
		const before = await caption.textContent();
		await page.keyboard.press('ArrowRight');
		await expect(caption).not.toHaveText(before ?? '');
	}
	const value = page.locator('.read:not(.spare) .rval').first();
	await expect(value).not.toHaveText('');
	const fromNow = parseFloat((await value.textContent()) ?? '0');
	const total = page.getByRole('group', { name: 'Snow total' });
	// It sits in the key row above the plot, as the forecast chart's switches do.
	await expect(page.locator('.key').getByRole('group', { name: 'Snow total' })).toBeVisible();
	await expect(total.getByRole('button', { name: 'From now' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	const key = (await page.locator('.key').boundingBox())!;
	const plot = (await page.locator('.plot').boundingBox())!;
	await total.getByRole('button', { name: 'In view' }).click();
	await expect
		.poll(async () => parseFloat((await value.textContent()) ?? '0'))
		.toBeLessThan(fromNow);
	// Switching moves nothing.
	expect(await page.locator('.key').boundingBox()).toEqual(key);
	expect(await page.locator('.plot').boundingBox()).toEqual(plot);
	// It's the Settings switch too, so the forecast chart follows.
	expect(await page.evaluate(() => localStorage.getItem('sw.snowTotal'))).toBe('window');
	// Only snow adds up: other metrics don't show it.
	await page.getByRole('group', { name: 'Chart metric' }).getByRole('button').nth(1).click();
	await expect(total).toHaveCount(0);
	expect(await page.locator('.key').boundingBox()).toEqual(key);
});

test('a location page’s Compare button starts a comparison with it, the Add list open', async ({
	page
}) => {
	await page.goto('/location/crystal', { waitUntil: 'networkidle' });
	await page
		.getByRole('link', { name: 'Compare Crystal Mountain with other locations' })
		.first()
		.click();
	await expect(page).toHaveURL(/\/compare\?loc=crystal&/);
	await expect(page).not.toHaveURL(/add=1/);
	const sheet = page.getByRole('dialog', { name: 'Locations' });
	await expect(sheet).toBeVisible();
	await sheet.locator('.add .item').filter({ hasText: 'Whistler' }).click();
	await sheet.getByRole('button', { name: 'Done' }).click();
	await expect(cards(page)).toHaveCount(2);
});

test('the Add list shows and ranks the metric being compared', async ({ page }) => {
	await page.goto('/compare?loc=crystal&band=summit&metric=snow&range=5', {
		waitUntil: 'networkidle'
	});
	await page.getByRole('button', { name: 'Add location' }).click();
	const sheet = page.getByRole('dialog', { name: 'Locations' });
	await expect(sheet.locator('.what')).toContainText('Snow, the days the chart shows, summit');
	await sheet.getByRole('button', { name: /^Order: my order/ }).click();
	await expect(sheet.getByRole('button', { name: /^Order: most snow first/ })).toBeVisible();
	const amounts = await sheet
		.locator('.item:not([disabled]) .amt')
		.evaluateAll((els) => els.map((e) => parseFloat(e.textContent ?? '0')));
	expect(amounts.length).toBeGreaterThan(2);
	expect([...amounts].sort((a, b) => b - a)).toEqual(amounts);
});
