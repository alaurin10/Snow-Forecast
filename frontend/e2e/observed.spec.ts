// The Observed tab: the table of the mountain's stations and those nearby, one large chart of
// them, the wind and the layers. Nothing on it moves when the view, the station, the hour,
// the elevation or the units change, on a phone and on a desktop (the phone and desktop
// projects).
import { expect, test, type Page } from '@playwright/test';

/** Every card, row, column and chart, relative to the tab's top: a tap may scroll the page. */
async function boxes(page: Page): Promise<string[]> {
	return page.evaluate(() => {
		const tab = document.querySelector('section.board')!.parentElement!;
		const top = tab.getBoundingClientRect().top;
		const els = tab.querySelectorAll(
			'.card, .card h2, thead th, tbody tr, tbody td, tbody button, .seg, .seg button, .bar, .reads, .chart, .wind dl > div, .where, .pit, .hole'
		);
		return [...els].map((e) => {
			const r = e.getBoundingClientRect();
			return [e.className.toString().split(' ')[0] || e.tagName, r.x, r.y - top, r.width, r.height]
				.map((v) => (typeof v === 'number' ? Math.round(v) : v))
				.join(',');
		});
	});
}

/** The layout once fonts are in, the cards have slid into place and two looks a moment
 *  apart agree. */
async function settled(page: Page): Promise<string[]> {
	await page.evaluate(async () => {
		await document.fonts.ready;
		const tab = document.querySelector('section.board')!.parentElement!;
		await Promise.allSettled(tab.getAnimations({ subtree: true }).map((a) => a.finished));
	});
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

test('the mountain’s stations, highest first, then those nearby, each number with its unit', async ({
	page
}) => {
	const board = await open(page);
	await expect(board.locator('tbody b')).toHaveText([
		'Green Valley',
		'Campbell Basin',
		'Base',
		'Morse Lake'
	]);
	const row = (name: string) => board.locator('tbody tr', { hasText: name }).locator('td');
	await expect(row('Green Valley')).toHaveText(['0″', '16″', '61″', /^\d+°$/]);
	await expect(row('Morse Lake').nth(1)).toHaveText(/″\s*0\.4″ rain/);
	// Two storms, a bar a station each day, beside what was forecast.
	await expect(board.locator('.chart .under')).toHaveText(['Fcst 4″', 'Fcst 12″', 'Fcst 0.2″']);
	await expect(board.locator('.chart .cap').nth(1)).toHaveText('13');
	// It thawed at the base each afternoon and froze each night: under the new snow, and on it.
	const base = page.locator('.pit', { has: page.getByText('Base', { exact: true }) });
	await expect(base.locator('.lb').first()).toHaveText(/^Crust/);
	await expect(base.getByText('Crust')).toHaveCount(2);
	await expect(page.getByRole('heading', { name: 'Snowpack' })).toBeVisible();
	// None of it an estimate.
	await expect(page.locator('section.chartcard')).toHaveCount(0);
});

test('nothing is cut off or runs into its neighbour on the charts', async ({ page }) => {
	const board = await open(page);
	/** Pairs of a chart's words that overlap, and those past its edges. */
	const clashes = (sel: string) =>
		page.locator(sel).evaluate((svg) => {
			const edge = svg.getBoundingClientRect();
			const at = [...svg.querySelectorAll('text')]
				.map((t) => ({ t: t.textContent!.trim(), r: t.getBoundingClientRect() }))
				.filter((x) => x.t);
			const out = at
				.filter(({ r }) => r.left < edge.left - 4 || r.right > edge.right + 4)
				.map((x) => `${x.t} outside`);
			at.forEach((a, i) =>
				at.slice(i + 1).forEach((b) => {
					const wide = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
					const tall = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
					// A line of text has air above and below its letters.
					if (wide > 1 && tall > 6) out.push(`${a.t} on ${b.t}`);
				})
			);
			return out;
		});
	await settled(page);
	for (const units of ['imperial', 'metric']) {
		if (units === 'metric') {
			await page.evaluate(() => localStorage.setItem('sw.units', 'metric'));
			await open(page);
			await settled(page);
		}
		for (const view of ['New snow', 'Depth', 'Temp']) {
			await board.getByRole('button', { name: view, exact: true }).click();
			expect(await clashes('.board .chart svg'), `${view}, ${units}`).toEqual([]);
		}
		expect(await clashes('.wind .chart svg'), `wind, ${units}`).toEqual([]);
		// The names over the chart are whole.
		const cut = await board
			.locator('.reads span')
			.evaluateAll((els) => els.filter((e) => e.scrollWidth > e.clientWidth + 1).length);
		expect(cut).toBe(0);
	}
});

test('nothing moves, whatever view, station, hour, elevation or units it shows', async ({
	page
}, info) => {
	test.slow();
	const board = await open(page);
	const phone = info.project.name === 'phone';
	const first = await settled(page);
	expect(first.length).toBeGreaterThan(50);
	const same = async (what: string) => expect(await boxes(page), what).toEqual(first);
	const when = board.locator('.when');
	const wind = page.locator('.wind .when');
	await expect(when).toHaveText('5 days');

	for (const view of ['Depth', 'Temp', 'New snow']) {
		await board.getByRole('button', { name: view, exact: true }).click();
		await same(view);
		for (const name of ['Campbell Basin', 'Morse Lake']) {
			const row = board.locator('tbody').getByRole('button', { name });
			await row.click();
			await expect(row).toHaveAttribute('aria-pressed', 'true');
			await same(`${view}, ${name} alone`);
			await row.click();
		}
		// Point along the days, on the chart and on the wind: each reads the other's hour.
		for (const plot of [board.locator('.chart'), page.locator('.wind .chart')]) {
			// Clear of the bars that float over the page's top and foot.
			await plot.evaluate((el) => el.scrollIntoView({ block: 'center' }));
			const b = (await plot.boundingBox())!;
			for (const f of [0.12, 0.33, 0.5, 0.71, 0.88]) {
				const at = [b.x + b.width * f, b.y + b.height / 2] as const;
				if (phone) await page.touchscreen.tap(...at);
				else await page.mouse.move(...at);
				await expect(wind).not.toHaveText('Now');
				await expect(when).toHaveText(/^(Sat|Sun|Mon|Tue|Wed)/);
				await same(`${view}, ${f} along`);
			}
		}
		// A finger's hour stays to be read; a mouse that leaves reads now again.
		if (phone) await page.getByRole('heading', { name: 'Layers' }).tap();
		else await page.mouse.move(2, 2);
		await expect(wind).toHaveText('Now');
	}

	// By keyboard.
	await board.getByRole('slider', { name: 'Hour' }).focus();
	for (const key of ['Home', 'ArrowRight', 'End', 'ArrowLeft']) {
		await page.keyboard.press(key);
		await same(key);
	}
	await page.keyboard.press('Escape');
	await expect(when).toHaveText('5 days');

	// Another elevation shows the station nearest it, in the same places.
	const elev = page
		.getByRole('group', { name: /^Elevation/ })
		.first()
		.getByRole('button');
	for (const [i, name] of [
		[0, 'Base'],
		[2, 'Green Valley'],
		[1, 'Campbell Basin']
	] as const) {
		await elev.nth(i).click();
		await expect(board.locator('.picked b')).toHaveText(name);
		await same(`elevation ${i}`);
	}

	// In metric the numbers change and their places don't.
	const depth = board.locator('tbody tr').first().locator('td').nth(2);
	const inches = await depth.textContent();
	await page.evaluate(() => localStorage.setItem('sw.units', 'metric'));
	await open(page);
	await expect(depth).not.toHaveText(inches!);
	expect(await settled(page)).toEqual(first);
});

test('a mountain with no station of its own shows those nearby', async ({ page }) => {
	const board = await open(page, '/location/whistler');
	await expect(board.locator('.group')).toHaveText('Nearby');
	await expect(board.locator('tbody button')).toHaveText([/Callaghan Creek.* · [\d.]+ mi/]);
	// Alone, it's shown by the hour, each day summed over its bars.
	await expect(board.locator('.chart .sum')).toHaveCount(5);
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
