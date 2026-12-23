// The Observed tab: the board of the mountain's stations and those nearby, and the layers
// under it. Nothing on it moves when the hour read, the elevation or the units change, on a
// phone and on a desktop (the phone and desktop projects).
import { expect, test, type Page } from '@playwright/test';

/** Every row, column and card, relative to the board's top: a tap may scroll the page. */
async function boxes(page: Page): Promise<string[]> {
	return page.evaluate(() => {
		const tab = document.querySelector('section.board')!.parentElement!;
		const top = tab.getBoundingClientRect().top;
		const els = tab.querySelectorAll(
			'.card, .board > *, .who, .plot, .say, .say > span, .sums, .sums > span, .spans > span, .when, .pit, .hole'
		);
		return [...els].map((e) => {
			const r = e.getBoundingClientRect();
			// The "Now" at the right of the header is as wide as its words: its place is its end.
			const x = e.classList.contains('when') ? r.right : r.x;
			const w = e.classList.contains('when') ? 0 : r.width;
			return [e.className.toString().split(' ')[0], x, r.y - top, w, r.height]
				.map((v) => (typeof v === 'number' ? Math.round(v) : v))
				.join(',');
		});
	});
}

/** The layout once fonts are in and two looks a moment apart agree. */
async function settled(page: Page): Promise<string[]> {
	await page.evaluate(() => document.fonts.ready);
	let last = await boxes(page);
	for (let i = 0; i < 20; i++) {
		await page.waitForTimeout(150);
		const now = await boxes(page);
		if (now.join() === last.join()) return now;
		last = now;
	}
	return last;
}

async function open(page: Page, where = '/location/crystal') {
	await page.goto(where, { waitUntil: 'networkidle' });
	await page.getByRole('tab', { name: 'Observed' }).click();
	const board = page.locator('section.board');
	await expect(board.getByRole('heading', { name: 'Last 5 days' })).toBeVisible();
	return board;
}

test('the mountain’s stations, highest first, then those nearby', async ({ page }) => {
	const board = await open(page);
	await expect(board.locator('.who b')).toHaveText([
		'Summit',
		'Green Valley',
		'Campbell Basin',
		'Base',
		'Forecast',
		'Morse Lake'
	]);
	// Two storms, by station: more higher up. The base's sensor lost a day of it.
	const snow = (name: string) =>
		board.locator('.r', { has: page.getByText(name, { exact: true }) }).locator('.sums > span');
	await expect(snow('Green Valley')).toHaveText(['0', '13', '2', '2', '0']);
	await expect(snow('Campbell Basin')).toHaveText(['0', '10', '1', '1', '0']);
	await expect(snow('Forecast')).toHaveText(['–', '4', '12', '0.2', '–']);
	// Rain only where there's a gauge, by its own thermometer.
	await expect(snow('Morse Lake').locator('em')).toHaveText(['0.3', '0.1']);
	await expect(board.locator('em')).toHaveCount(2);
	// It thawed there each afternoon and froze each night: under the new snow, and on it.
	const base = page.locator('.pit', { has: page.getByText('Base', { exact: true }) });
	await expect(base.locator('.lb').first()).toHaveText(/^Crust/);
	await expect(base.getByText('Crust')).toHaveCount(2);
	await expect(page.getByRole('heading', { name: 'Snowpack' })).toBeVisible();
	// None of it an estimate.
	await expect(page.locator('section.chartcard')).toHaveCount(0);
});

test('nothing moves, whatever hour, elevation or units it shows', async ({ page }, info) => {
	test.slow();
	const board = await open(page);
	const phone = info.project.name === 'phone';
	const first = await settled(page);
	expect(first.length).toBeGreaterThan(80);
	const same = async (what: string) => expect(await boxes(page), what).toEqual(first);
	const when = board.locator('.when');
	await expect(when).toHaveText('Now');

	// Point along the days, in every row's plot and on the header.
	for (const plot of [board.locator('.dates'), board.locator('.r:not(.head) .plot').nth(2)]) {
		// Clear of the bars that float over the page's top and foot.
		await plot.evaluate((el) => el.scrollIntoView({ block: 'center' }));
		const b = (await plot.boundingBox())!;
		for (const f of [0.01, 0.2, 0.33, 0.5, 0.71, 0.86, 0.99]) {
			const at = [b.x + b.width * f, b.y + b.height / 2] as const;
			if (phone) await page.touchscreen.tap(...at);
			else await page.mouse.move(...at);
			await expect(when).not.toHaveText('Now');
			await same(`${f} along`);
		}
	}
	// A finger's hour stays to be read; a mouse that leaves reads now again.
	if (phone) await page.getByRole('heading', { name: 'Layers' }).tap();
	else await page.mouse.move(2, 2);
	await expect(when).toHaveText('Now');
	await same('back to now');

	// By keyboard.
	await board.getByRole('slider', { name: 'Hour' }).focus();
	for (const key of ['Home', 'ArrowRight', 'End', 'ArrowLeft']) {
		await page.keyboard.press(key);
		await same(key);
	}
	await page.keyboard.press('Escape');
	await expect(when).toHaveText('Now');

	// Another elevation lights another row, and that's all.
	const elev = page
		.getByRole('group', { name: /^Elevation/ })
		.first()
		.getByRole('button');
	const lit = [];
	for (let i = 0; i < 3; i++) {
		await elev.nth(i).click();
		await expect(elev.nth(i)).toHaveAttribute('aria-pressed', 'true');
		lit.push(await board.locator('.lit .who b').textContent());
		await same(`elevation ${i}`);
	}
	expect(new Set(lit)).toEqual(new Set(['Base', 'Campbell Basin', 'Green Valley']));

	// In metric the numbers change and their places don't.
	const depth = board.locator('.lit .say > span').nth(2);
	const inches = await depth.textContent();
	await page.evaluate(() => localStorage.setItem('sw.units', 'metric'));
	await open(page);
	await expect(depth).not.toHaveText(inches!);
	expect(await settled(page)).toEqual(first);
});

test('a mountain with no station of its own shows those nearby', async ({ page }) => {
	const board = await open(page, '/location/whistler');
	await expect(board.getByRole('heading', { name: 'Nearby' })).toBeVisible();
	await expect(board.locator('.who')).toHaveText([/^Callaghan Creek/]);
	await expect(board.locator('.who')).toContainText(/ · [\d.]+ mi/);
	await expect(page.locator('.pit')).toHaveCount(1);
});

test('the forecast chart’s timeline handles stay on its strip', async ({ page }) => {
	await page.goto('/location/crystal', { waitUntil: 'networkidle' });
	const card = page.locator('section.chartcard');
	const strip = card.locator('.tl:visible [role=slider]').first();
	await strip.scrollIntoViewIfNeeded();
	const vw = page.viewportSize()!.width;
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
	await check();
	await strip.focus();
	for (const key of ['Home', 'End']) {
		await page.keyboard.press(key);
		await page.waitForTimeout(500);
		await check();
	}
});
