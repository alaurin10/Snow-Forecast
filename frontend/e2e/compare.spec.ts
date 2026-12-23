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

/** The board's rows that hold a location (not the free places). */
const rows = (page: Page) => page.locator('.board tr.loc');
/** The button that picks a location out: its name on the board. */
const nameOf = (page: Page, name: string) => rows(page).locator('.who').filter({ hasText: name });
/** What the board's headings chart. */
const metrics = (page: Page) => page.locator('.board thead button');
const lines = (page: Page) => page.locator('.plot g.lines');
const when = (page: Page) => page.locator('.board .wtxt');
const view = (page: Page, name: 'Together' | 'Stacked') =>
	page.getByRole('group', { name: 'View' }).getByRole('button', { name, exact: true });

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
	const go = page.locator('.go').getByRole('button');
	await expect(go).toBeDisabled();
	await items.filter({ hasText: 'Crystal Mountain' }).click();
	await items.filter({ hasText: 'Whistler' }).click();
	await expect(go).toHaveText('Compare 2 locations');
	await go.click();
	await expect(page).toHaveURL(/loc=crystal,whistler/);
	await expect(rows(page)).toHaveCount(2);
	// Both are on the chart, in their colours.
	await expect(lines(page)).toHaveCount(2);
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
	await expect(rows(page)).toHaveCount(4);
	await expect(rows(page).filter({ hasText: 'Snoqualmie' })).toHaveCount(0);
	await expect(lines(page)).toHaveCount(4);
	// Full: no Add location on the board, and the list won't take a fifth.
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
	await expect(lines(page)).toHaveCount(4);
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
	await expect(page.getByRole('button', { name: 'Saved group' })).toBeVisible();

	// Changes are kept in the open group: add a location, then come back to the page.
	await page.getByRole('button', { name: 'Add location' }).click();
	await page.locator('.add .item').filter({ hasText: 'Snoqualmie Pass' }).click();
	await page.getByRole('button', { name: 'Done' }).click();
	await expect(rows(page)).toHaveCount(3);
	await page.goto('/compare', { waitUntil: 'networkidle' });
	await expect(page).toHaveURL(/name=Washington\+touring/);
	await expect(rows(page)).toHaveCount(3);
	await expect(
		page.getByRole('group', { name: 'Elevation' }).getByRole('button', { name: 'Summit' })
	).toHaveAttribute('aria-pressed', 'true');
	await expect(page.locator('.board').getByRole('button', { name: 'Snow level' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);

	// The group menu opens it again after starting a new comparison.
	await page.getByRole('button', { name: /Washington touring/ }).click();
	await page.getByRole('button', { name: 'New comparison' }).click();
	await expect(page.getByRole('heading', { name: 'Choose locations to compare' })).toBeVisible();
	await page.locator('.gpill').click();
	await page.getByRole('button', { name: /^Washington touring/ }).click();
	await expect(rows(page)).toHaveCount(3);

	// Its link, opened in a browser that has never seen it, offers to save it there.
	const link = page.url();
	const other = await browser.newContext();
	const p2 = await other.newPage();
	await p2.goto(link, { waitUntil: 'networkidle' });
	await expect(p2.locator('.gname')).toHaveText('Washington touring');
	await expect(p2.getByRole('button', { name: 'Save group' })).toBeVisible();
	await expect(rows(p2)).toHaveCount(3);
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
	await expect(page.locator('.gname')).toHaveText('Compare');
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
	await expect(rows(page)).toHaveCount(2);
	// A free place offers Add location.
	await expect(page.getByRole('button', { name: 'Add location' })).toBeVisible();
	await page.goBack();
	await expect(page).toHaveURL(/loc=crystal,whistler,rainy/);
	await expect(rows(page)).toHaveCount(3);
});

test('every metric draws on a phone without sideways scrolling, no value cut', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'phone', 'the phone layout');
	const problems = watch(page);
	for (const width of [360, 412]) {
		await page.setViewportSize({ width, height: 839 });
		await page.goto('/compare?loc=crystal,snoqualmie,rainy,whistler&band=summit&range=10', {
			waitUntil: 'networkidle'
		});
		await expect(rows(page)).toHaveCount(4);
		for (const v of ['Together', 'Stacked'] as const) {
			await view(page, v).click();
			for (let i = 0; i < 6; i++) {
				await metrics(page).nth(i).click();
				await expect(metrics(page).nth(i)).toHaveAttribute('aria-pressed', 'true');
				expect(await sideways(page)).toBeLessThanOrEqual(1);
			}
		}
		const cut = () =>
			page
				.locator('.board td .v, .board td small, .board .nm, .board thead button')
				.evaluateAll((els) =>
					els
						.filter((e) => e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 2)
						.map((e) => e.textContent)
				);
		expect(await cut()).toEqual([]);
		// At a time too, where the snow's total by then stands under it.
		await page.locator('.plot').tap();
		await expect(page.locator('.board .clr.off')).toHaveCount(0);
		expect(await cut()).toEqual([]);
	}
	// The board keeps its height with fewer locations: room for four, always.
	const before = (await page.locator('.board').boundingBox())!.height;
	await page.goto('/compare?loc=crystal', { waitUntil: 'networkidle' });
	await expect(lines(page)).toHaveCount(1);
	// (Not to the last digit: a box's height is worked out from where it sits.)
	expect((await page.locator('.board').boundingBox())!.height).toBeCloseTo(before, 1);
	expect(problems).toEqual([]);
});

test('the board, the plot and the timeline fit one screen', async ({ page }, info) => {
	const phone = info.project.name === 'phone';
	const sizes = phone
		? [
				{ width: 412, height: 839, plot: 250 },
				{ width: 393, height: 793, plot: 219 },
				{ width: 360, height: 740, plot: 185 }
			]
		: [{ width: 1280, height: 860, plot: 300 }];
	for (const { width, height, plot } of sizes) {
		await page.setViewportSize({ width, height });
		await page.goto('/compare?loc=crystal,snoqualmie,rainy,whistler&band=summit', {
			waitUntil: 'networkidle'
		});
		await settle(page);
		const at = `${width}×${height}`;
		const strip = (await page.locator('.lens').boundingBox())!;
		const foot = phone ? (await page.locator('nav.tabbar').boundingBox())!.y : height;
		expect(strip.y + strip.height, at).toBeLessThanOrEqual(foot);
		expect((await page.locator('.plot').boundingBox())!.height, at).toBeGreaterThanOrEqual(plot);
	}
});

test('pointing at a location picks out its line', async ({ page }, info) => {
	test.skip(info.project.name !== 'desktop', 'a mouse pointer');
	await page.goto('/compare?loc=rainy,crystal,whistler&band=summit', { waitUntil: 'networkidle' });
	await nameOf(page, 'Crystal Mountain').hover();
	await expect(page.locator('.plot g.lines.hl')).toHaveCount(1);
	await expect(page.locator('.plot g.lines.faded')).toHaveCount(2);
	await page.locator('h1').hover();
	await expect(page.locator('.plot g.lines.faded')).toHaveCount(0);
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
	const caption = page.locator('.scap');
	const first = await caption.textContent();
	// A day on: the window, its caption and the days on the board all move.
	const read = await when(page).textContent();
	await strip.focus();
	await page.keyboard.press('ArrowRight');
	await expect(caption).not.toHaveText(first ?? '');
	await expect(when(page)).not.toHaveText(read ?? '');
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

test('nothing jumps: every metric, view, range, elevation, time and pick keeps its place', async ({
	page
}, info) => {
	const phone = info.project.name === 'phone';
	await page.goto(
		'/compare?loc=crystal,whistler,rainy,snoqualmie&band=summit&metric=snow&range=5',
		{ waitUntil: 'networkidle' }
	);
	const parts = [
		'h1',
		'.acts',
		'.bands',
		'.board .rl',
		'.board .when',
		'.board thead',
		'.board thead th:nth-child(2)',
		'.board thead th:last-child',
		'.board tbody tr:first-child',
		'.board tbody tr:last-child',
		'.key',
		'.key .viewseg',
		'.plot',
		'.xaxis',
		'.lens',
		'.scap',
		'.controls',
		'.legend'
	];
	const boxes = async (skip: string[] = []) => {
		await settle(page);
		return page.evaluate(
			(sels) =>
				sels.map((sel) => {
					const r = document.querySelector(sel)!.getBoundingClientRect();
					return `${sel} ${Math.round(r.x)} ${Math.round(r.y + window.scrollY)} ${Math.round(r.width)}x${Math.round(r.height)}`;
				}),
			parts.filter((p) => !skip.includes(p))
		);
	};
	const first = await boxes();
	for (const v of ['Stacked', 'Together'] as const) {
		await view(page, v).click();
		await expect(view(page, v)).toHaveAttribute('aria-pressed', 'true');
		for (let i = 0; i < 6; i++) {
			await metrics(page).nth(i).click();
			await expect(metrics(page).nth(i)).toHaveAttribute('aria-pressed', 'true');
			expect(await boxes()).toEqual(first);
		}
	}
	for (const group of ['Time range', 'Elevation']) {
		const buttons = page.getByRole('group', { name: group }).getByRole('button');
		for (let i = 0; i < (await buttons.count()); i++) {
			await buttons.nth(i).click();
			await expect(buttons.nth(i)).toHaveAttribute('aria-pressed', 'true');
			expect(await boxes()).toEqual(first);
		}
	}
	// Reading along the plot, then back to the days.
	const plot = (await page.locator('.plot').boundingBox())!;
	const days = await when(page).textContent();
	for (const f of [0.05, 0.5, 0.95]) {
		const [x, y] = [plot.x + plot.width * f, plot.y + plot.height / 2];
		if (phone) await page.touchscreen.tap(x, y);
		else await page.mouse.move(x, y);
		await expect(when(page)).not.toHaveText(days ?? '');
		expect(await boxes()).toEqual(first);
	}
	if (phone) await page.getByRole('button', { name: 'Back to the days in view' }).tap();
	else await page.locator('h1').hover();
	await expect(when(page)).toHaveText(days ?? '');
	// Picked: its link takes the end of the line above the board, and nothing else moves.
	await nameOf(page, 'Whistler').click();
	await expect(page.locator('.board .open')).toBeVisible();
	expect(await boxes(['.board .when'])).toEqual(first.filter((b) => !b.startsWith('.board .when')));
});

test('the board reads the days, then a time, then the days again', async ({ page }, info) => {
	const phone = info.project.name === 'phone';
	await page.goto('/compare?loc=whistler,crystal&band=summit&metric=temp&range=3', {
		waitUntil: 'networkidle'
	});
	const temp = rows(page).first().locator('td[data-m="temp"] .v');
	const days = await when(page).textContent();
	expect(days).toContain('–');
	await expect(temp).toHaveText(/^-?\d+°?\/-?\d+°?$/);
	await expect(page.locator('.plot .cursor')).toHaveCount(0);
	const plot = page.locator('.plot');
	if (phone) await plot.tap();
	else await plot.hover();
	await expect(temp).toHaveText(/^-?\d+°$/);
	await expect(page.locator('.plot .cursor')).toHaveCount(1);
	await expect(page.locator('.plot .dot')).toHaveCount(2);
	// A finger lifted keeps its place until ✕; a mouse leaving the plot is enough.
	if (phone) await page.getByRole('button', { name: 'Back to the days in view' }).tap();
	else await page.locator('h1').hover();
	await expect(when(page)).toHaveText(days ?? '');
	await expect(page.locator('.plot .cursor')).toHaveCount(0);
});

test('dragging across the plot totals the stretch for every location', async ({ page }, info) => {
	test.skip(info.project.name !== 'desktop', 'a mouse; the gesture is the forecast chart’s own');
	await page.goto('/compare?loc=whistler,crystal&band=summit&range=5', {
		waitUntil: 'networkidle'
	});
	const snow = rows(page).first().locator('td[data-m="snow"] .v');
	const all = parseFloat((await snow.textContent())!);
	const plot = (await page.locator('.plot').boundingBox())!;
	const at = (f: number) => [plot.x + plot.width * f, plot.y + 60] as const;
	await page.mouse.move(...at(0.25));
	await page.mouse.down();
	await page.mouse.move(...at(0.4), { steps: 4 });
	await page.mouse.move(...at(0.5), { steps: 4 });
	await page.mouse.up();
	await expect(page.locator('.plot .held')).toHaveCount(1);
	const some = parseFloat((await snow.textContent())!);
	expect(some).toBeGreaterThan(0);
	expect(some).toBeLessThan(all);
	// It stays when the mouse goes; ✕ clears it.
	await page.locator('h1').hover();
	await expect(page.locator('.plot .held')).toHaveCount(1);
	await page.getByRole('button', { name: 'Back to the days in view' }).click();
	await expect(page.locator('.plot .held')).toHaveCount(0);
	expect(parseFloat((await snow.textContent())!)).toBe(all);
});

test('tapping a day shows it alone; again, the days before', async ({ page }) => {
	await page.goto('/compare?loc=whistler,crystal&band=summit&range=5', {
		waitUntil: 'networkidle'
	});
	const days = await when(page).textContent();
	const day = page.getByRole('group', { name: 'Days' }).getByRole('button', { name: 'Fri Nov 6' });
	await day.click();
	await expect(when(page)).toHaveText('Fri Nov 6');
	await expect(page).toHaveURL(/range=1/);
	await expect(day).toHaveAttribute('aria-pressed', 'true');
	await day.click();
	await expect(when(page)).toHaveText(days ?? '');
	await expect(page).toHaveURL(/range=5/);
});

test('a trackpad pinch shows fewer days', async ({ page }, info) => {
	test.skip(info.project.name !== 'desktop', 'a trackpad');
	await page.goto('/compare?loc=whistler,crystal&band=summit&range=5', {
		waitUntil: 'networkidle'
	});
	await page.locator('.plot').hover();
	await page.keyboard.down('Control');
	for (let i = 0; i < 4; i++) await page.mouse.wheel(0, -20);
	await page.keyboard.up('Control');
	await expect(page).toHaveURL(/range=[1-4](&|$)/);
});

test('Stacked gives each location a plot of its own, and the link keeps it', async ({ page }) => {
	await page.goto('/compare?loc=whistler,crystal,rainy&band=summit', { waitUntil: 'networkidle' });
	await expect(page.locator('.plot .tag')).toHaveCount(0);
	const h = (await page.locator('.plot').boundingBox())!.height;
	await view(page, 'Stacked').click();
	await expect(page).toHaveURL(/view=stacked/);
	await expect(page.locator('.plot .tag')).toHaveText(['Whistler', 'Crystal', 'Heather–Maple']);
	expect((await page.locator('.plot').boundingBox())!.height).toBeCloseTo(h, 1);
	// The forecast's own marks: its total line, not the locations' colours.
	await expect(page.locator('.plot path.m-precip')).toHaveCount(3);
	await page.reload({ waitUntil: 'networkidle' });
	await expect(view(page, 'Stacked')).toHaveAttribute('aria-pressed', 'true');
	// Cloud by height, three layers each.
	await page.locator('.board').getByRole('button', { name: 'Cloud cover' }).click();
	await expect(page.locator('.plot path.cloudband')).toHaveCount(9);
	await view(page, 'Together').click();
	await expect(page).not.toHaveURL(/view=/);
});

test('picking a location draws its forecast in full; again clears it; another switches', async ({
	page
}) => {
	await page.goto('/compare?loc=rainy,crystal,whistler&band=summit&metric=wind', {
		waitUntil: 'networkidle'
	});
	const faded = page.locator('.plot g.lines.faded');
	const picked = page.locator('.plot g.lines.hl');
	const crystal = nameOf(page, 'Crystal');
	const whistler = nameOf(page, 'Whistler');
	const scale = () => page.locator('.plotrow .yaxis.left').textContent();
	const before = await scale();
	await expect(page.locator('.plot path.line2')).toHaveCount(0);
	await crystal.click();
	await expect(crystal).toHaveAttribute('aria-pressed', 'true');
	await expect(picked).toHaveCount(1);
	await expect(faded).toHaveCount(2);
	// Its sustained wind joins its gusts, on the scale there was.
	await expect(page.locator('.plot path.line2')).toHaveCount(1);
	expect(await scale()).toBe(before);
	// Only one at a time: another name switches to it.
	await whistler.click();
	await expect(whistler).toHaveAttribute('aria-pressed', 'true');
	await expect(crystal).toHaveAttribute('aria-pressed', 'false');
	await expect(picked).toHaveCount(1);
	// The same name again clears it.
	await whistler.click();
	await expect(whistler).toHaveAttribute('aria-pressed', 'false');
	await page.locator('h1').hover();
	await expect(faded).toHaveCount(0);
	await expect(page.locator('.plot path.line2')).toHaveCount(0);
});

test('the picked location opens at the same elevation, and Back returns', async ({ page }) => {
	await page.goto('/compare?loc=whistler,crystal&band=base&metric=temp&range=3&view=stacked', {
		waitUntil: 'networkidle'
	});
	await nameOf(page, 'Crystal').click();
	await page
		.locator('.board')
		.getByRole('link', { name: /Crystal/ })
		.click();
	await expect(page).toHaveURL(/\/location\/crystal/);
	await expect(page.getByRole('heading', { name: 'Crystal Mountain', level: 1 })).toBeVisible();
	await expect(
		page
			.getByRole('group', { name: /^Elevation/ })
			.first()
			.getByRole('button')
			.first()
	).toHaveAttribute('aria-pressed', 'true');
	await page.goBack();
	await expect(page).toHaveURL(/view=stacked/);
	await expect(rows(page)).toHaveCount(2);
	await expect(view(page, 'Stacked')).toHaveAttribute('aria-pressed', 'true');
});

test('on a desktop, pointing wins while it lasts, then the selection shows again', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'desktop', 'a mouse pointer');
	await page.goto('/compare?loc=rainy,crystal,whistler&band=summit&metric=temp', {
		waitUntil: 'networkidle'
	});
	const lineOf = async () =>
		page.locator('.plot g.lines.hl').evaluate((el) => el.getAttribute('class'));
	await nameOf(page, 'Crystal Mountain').click();
	const crystal = await lineOf();
	await nameOf(page, 'Whistler').hover();
	expect(await lineOf()).not.toBe(crystal);
	await page.locator('h1').hover();
	expect(await lineOf()).toBe(crystal);
	// Taking the selected location out clears the selection.
	await page.getByRole('button', { name: 'Change locations' }).click();
	const sheet = page.getByRole('dialog', { name: 'Locations' });
	await sheet.locator('.add .item').filter({ hasText: 'Crystal Mountain' }).click();
	await sheet.getByRole('button', { name: 'Done' }).click();
	await page.locator('h1').hover();
	await expect(page.locator('.plot g.lines.faded')).toHaveCount(0);
});

test('full screen: the chart with its board, then every metric on one time axis', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'phone', 'phones and tablets');
	const problems = watch(page);
	await page.goto('/compare?loc=whistler,crystal&band=summit&range=5', {
		waitUntil: 'networkidle'
	});
	await page.getByRole('button', { name: 'Full screen chart' }).click();
	const full = page.getByRole('dialog', { name: 'Compare chart, full screen' });
	await expect(full).toBeVisible();
	await expect(full.locator('.board tr.loc')).toHaveCount(2);
	await full.locator('.plot').tap();
	await expect(full.locator('.cursor')).toHaveCount(1);
	await page.locator('.fsfoot').getByRole('button', { name: '3d' }).click();
	await expect(page).toHaveURL(/range=3/);
	await page.locator('.fsfoot').getByRole('button', { name: 'All', exact: true }).click();
	await expect(full.locator('.plot:visible')).toHaveCount(6);
	await expect(full.locator('.lens')).toHaveCount(1);
	// Nothing to scroll.
	const over = await full.evaluate((e) => e.scrollHeight - e.clientHeight);
	expect(over).toBeLessThanOrEqual(1);
	await page.getByRole('button', { name: 'Close the full screen chart' }).click();
	await expect(full).toHaveCount(0);
	expect(problems).toEqual([]);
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
	// Its link is here too.
	await expect(
		dialog.getByRole('button', { name: 'Copy a link to this comparison' })
	).toBeVisible();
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
	await expect(rows(page)).toHaveCount(2);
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
