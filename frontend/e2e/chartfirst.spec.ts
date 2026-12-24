// The Forecast tab leads with its chart: the reading, the metrics, the plot, the days and
// the timeline are all on the screen without a scroll, and the plot takes what's left of
// the window. Then the chart's touch: pinch, tap a day, hold and drag.
import { expect, test, type CDPSession, type Page } from '@playwright/test';
import { settle } from './settle';

// Each forecast from the route below, never a copy the service worker kept.
test.use({ serviceWorkers: 'block' });

const ALERTS = [
	{
		event: 'Winter Storm Watch',
		headline: 'Winter Storm Watch issued November 4 until November 7 by NWS Seattle WA',
		onset: null,
		ends: '2026-11-07T16:00:00-08:00',
		severity: 'Severe',
		url: null
	},
	{
		event: 'Wind Advisory',
		headline: 'Wind Advisory in effect',
		onset: null,
		ends: null,
		severity: 'Minor',
		url: null
	}
];

async function open(page: Page, alerts: typeof ALERTS = []) {
	await page.route('**/api/locations/whistler', async (route) => {
		const json = await (await route.fetch()).json();
		await route.fulfill({ json: { ...json, alerts } });
	});
	await page.goto('/location/whistler', { waitUntil: 'networkidle' });
	await expect(page.locator('.fc .plot')).toBeVisible({ timeout: 15_000 });
	await settle(page);
}
const box = async (page: Page, sel: string) => (await page.locator(sel).first().boundingBox())!;
const caption = (page: Page) => page.locator('.fc .scap');
const read = (page: Page) => page.locator('.mread:visible, .readout strong:visible').first();

test('the whole chart and its timeline are on the screen, with no scroll', async ({
	page
}, info) => {
	const phone = info.project.name === 'phone';
	// Installed on a large and a standard iPhone (the window under the status bar), a Pixel.
	const sizes = phone
		? [
				{ w: 440, h: 894, plot: 310, alerts: ALERTS },
				{ w: 440, h: 894, plot: 350, alerts: [] },
				{ w: 412, h: 839, plot: 300, alerts: [] },
				{ w: 393, h: 793, plot: 260, alerts: [] },
				{ w: 360, h: 740, plot: 238, alerts: [] }
			]
		: [
				{ w: 1280, h: 860, plot: 300, alerts: [] },
				{ w: 1440, h: 1000, plot: 430, alerts: [] }
			];
	for (const { w, h, plot, alerts } of sizes) {
		await page.unrouteAll();
		await page.setViewportSize({ width: w, height: h });
		await open(page, alerts);
		const at = `${w}×${h}, ${alerts.length} alerts`;
		expect((await box(page, '.fc .plot')).height, at).toBeGreaterThanOrEqual(plot);
		const strip = await box(page, '.fc .strack');
		const foot = phone ? (await box(page, '.tabbar')).y : h;
		expect(strip.y + strip.height, at).toBeLessThanOrEqual(foot);
	}
});

test('phones: six metrics in a row, no word or number cut', async ({ page }, info) => {
	test.skip(info.project.name !== 'phone', 'the phone layout');
	await page.setViewportSize({ width: 360, height: 740 });
	await open(page);
	const cards = page.locator('.fc .mcard');
	const tops = await cards.evaluateAll((els) => els.map((e) => e.getBoundingClientRect().top));
	expect(tops).toHaveLength(6);
	expect(new Set(tops).size).toBe(1);
	const plot = await box(page, '.fc .plot');
	// At every step, so the widest numbers too.
	for (let x = 4; x < plot.width; x += plot.width / 20) {
		await page.mouse.move(plot.x + x, plot.y + 100);
		const cut = await page.locator('.fc .mlabel, .fc .mval').evaluateAll((els) =>
			els
				.filter((e) => {
					const range = document.createRange();
					range.selectNodeContents(e);
					const card = e.closest('.mcard')!.getBoundingClientRect();
					return range.getBoundingClientRect().right > card.right;
				})
				.map((e) => e.textContent)
		);
		expect(cut).toEqual([]);
	}
});

test('an alert is one line; a tap has its words', async ({ page }) => {
	await open(page, ALERTS);
	const row = page.getByRole('button', { name: /Winter Storm Watch/ });
	await expect(row).toContainText('until Sat 4 PM');
	await expect(row).toContainText('+1');
	expect((await row.boundingBox())!.height).toBe(36);
	await row.click();
	const sheet = page.getByRole('dialog', { name: 'Alerts' });
	await expect(sheet).toContainText('issued November 4');
	await expect(sheet).toContainText('Wind Advisory');
	await page.keyboard.press('Escape');
	await expect(sheet).toHaveCount(0);
	// One with no end; then none.
	await page.unrouteAll();
	await open(page, ALERTS.slice(1));
	await expect(page.locator('.alert')).toHaveText('Wind Advisory');
	await page.unrouteAll();
	await open(page);
	await expect(page.locator('.alert')).toHaveCount(0);
});

test('a day under the plot shows that day; again, the days before', async ({ page }) => {
	await open(page);
	const before = await caption(page).textContent();
	const parts = ['.fc .plot', '.fc .xaxis', '.fc .tl', '.fc .legend'];
	const boxes = async () => Promise.all(parts.map((p) => box(page, p)));
	const at = await boxes();
	const day = page.getByRole('group', { name: 'Days', exact: true });
	await day.getByRole('button', { name: 'Fri Nov 6' }).click();
	await expect(caption(page)).toHaveText(/^Fri Nov 6 · .* hourly bars$/);
	await settle(page);
	expect(await boxes()).toEqual(at);
	await day.getByRole('button', { name: 'Fri Nov 6' }).click();
	await expect(caption(page)).toHaveText(before!);
	// A one-day range picked another way: back to five days.
	const ranges = page.locator('.fc').getByRole('group', { name: 'Time range' });
	await ranges.getByRole('button', { name: '1 day', exact: true }).click();
	await day.getByRole('button').first().click();
	await expect(ranges.getByRole('button', { name: '5 days', exact: true })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
});

test('mouse: a press and drag totals a stretch, and opens nothing', async ({ page }, info) => {
	test.skip(info.project.name !== 'desktop', 'fingers hold first');
	await open(page);
	const plot = await box(page, '.fc .plot');
	const y = plot.y + 60;
	await page.mouse.move(plot.x + plot.width * 0.225, y);
	await page.mouse.down();
	await page.mouse.move(plot.x + plot.width * 0.375, y, { steps: 6 });
	await page.mouse.up();
	await expect(read(page)).toContainText(/Thu 6 PM – .* in snow in 24 h/);
	await expect(page.locator('.fc .held')).toBeVisible();
	await expect(page.getByRole('dialog')).toHaveCount(0);
	expect(await box(page, '.fc .plot')).toEqual(plot);
	await page.keyboard.press('Escape');
	await expect(page.locator('.fc .held')).toHaveCount(0);
	// A plain click still opens the period.
	await page.mouse.click(plot.x + plot.width * 0.3, y);
	await expect(page.getByRole('dialog')).toBeVisible();
});

test.describe('fingers', () => {
	type P = { x: number; y: number; id?: number };
	const touch = (cdp: CDPSession, type: string, pts: P[]) =>
		cdp.send('Input.dispatchTouchEvent', {
			type: type as 'touchStart',
			touchPoints: pts.map((p, i) => ({ x: p.x, y: p.y, id: p.id ?? i }))
		});
	/** A slide through these points, its touches sent together so they come as quickly as a
	 *  finger's: one at a time, each waits for the page, and on a busy one the first move came
	 *  after a hold's time. */
	const slide = (cdp: CDPSession, pts: P[]) =>
		Promise.all([
			...pts.map((p, i) => touch(cdp, i ? 'touchMove' : 'touchStart', [p])),
			touch(cdp, 'touchEnd', [])
		]);
	test.beforeEach(({ isMobile }) => test.skip(!isMobile, 'touch'));

	test('holding, then dragging, totals the snow in the stretch', async ({ page }) => {
		await open(page);
		const cdp = await page.context().newCDPSession(page);
		const plot = await box(page, '.fc .plot');
		const at = (f: number, dy = 0) => ({ x: plot.x + plot.width * f, y: plot.y + 90 + dy });
		const scrolled = () => page.evaluate(() => scrollY);
		const y0 = await scrolled();
		await touch(cdp, 'touchStart', [at(0.225)]);
		await page.waitForTimeout(400);
		for (let i = 1; i <= 6; i++) await touch(cdp, 'touchMove', [at(0.225 + 0.025 * i, 6 * i)]);
		await touch(cdp, 'touchEnd', []);
		await expect(read(page)).toContainText('snow in 24 h');
		await expect(read(page)).toContainText('Thu 6 PM –');
		await expect(page.locator('.fc .held')).toBeVisible();
		expect(await scrolled()).toBe(y0);
		expect(await box(page, '.fc .plot')).toEqual(plot);
		// A tap reads as before.
		await touch(cdp, 'touchStart', [at(0.6)]);
		await touch(cdp, 'touchEnd', []);
		await expect(page.locator('.fc .held')).toHaveCount(0);
		await expect(read(page)).toContainText('chance');
	});

	/** A finger down on the plot, then sliding from `wait` ms on, while the page is frozen: it
	 *  only gets to the slide after the hold's timer has come due. Made in the page, so the
	 *  timing is exact. */
	const slideWhileBusy = (page: Page, wait: number) =>
		page.locator('.fc .plot').evaluate(async (el, wait) => {
			const r = el.getBoundingClientRect();
			const x0 = Math.round(r.left + r.width * 0.3);
			const clientY = Math.round(r.top + 90);
			const at = (kind: 'down' | 'move' | 'up', clientX: number) => {
				const init = { bubbles: true, cancelable: true };
				const t = [new Touch({ identifier: 1, target: el, clientX, clientY })];
				const on = kind === 'up' ? [] : t;
				return [
					new PointerEvent('pointer' + kind, {
						...init,
						pointerId: 9,
						pointerType: 'touch',
						isPrimary: true,
						button: kind === 'move' ? -1 : 0,
						clientX,
						clientY
					}),
					new TouchEvent({ down: 'touchstart', move: 'touchmove', up: 'touchend' }[kind], {
						...init,
						touches: on,
						targetTouches: on,
						changedTouches: t
					})
				];
			};
			const freeze = (ms: number) => {
				const end = performance.now() + ms;
				while (performance.now() < end);
			};
			for (const e of at('down', x0)) el.dispatchEvent(e);
			freeze(wait);
			// Stamped now, handled later.
			const queued: Event[] = [];
			for (let i = 1; i <= 8; i++) {
				queued.push(...at('move', x0 + i * 14));
				freeze(10);
			}
			queued.push(...at('up', x0 + 8 * 14));
			freeze(400);
			// Just behind the hold's timer (a wait of 0 would run ahead of it).
			await new Promise((q) => setTimeout(q, 30));
			for (const e of queued) el.dispatchEvent(e);
		}, wait);

	test('a slide on a busy page only reads', async ({ page }) => {
		await open(page);
		const was = await read(page).textContent();
		await slideWhileBusy(page, 60);
		await page.waitForTimeout(1200);
		await expect(page.locator('.fc .held')).toHaveCount(0);
		await expect(read(page)).not.toHaveText(was!);
	});

	test('a hold on a busy page still totals', async ({ page }) => {
		await open(page);
		await slideWhileBusy(page, 340);
		await expect(page.locator('.fc .held')).toBeVisible();
		await expect(read(page)).toContainText('snow in');
	});

	test('sliding at once reads; up and down scrolls the page', async ({ page }) => {
		await open(page);
		const cdp = await page.context().newCDPSession(page);
		const plot = await box(page, '.fc .plot');
		const x = plot.x + plot.width / 2;
		const y = plot.y + 200;
		const was = await read(page).textContent();
		await slide(
			cdp,
			Array.from({ length: 9 }, (_, i) => ({ x: x + i * 14, y }))
		);
		await expect(read(page)).not.toHaveText(was!);
		await expect(page.locator('.fc .held')).toHaveCount(0);
		expect(await page.evaluate(() => scrollY)).toBe(0);
		await slide(
			cdp,
			Array.from({ length: 11 }, (_, i) => ({ x, y: y - i * 15 }))
		);
		await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(50);
	});

	test('fingers apart shows fewer days, together more', async ({ page }) => {
		await open(page);
		const cdp = await page.context().newCDPSession(page);
		const plot = await box(page, '.fc .plot');
		const mid = plot.x + plot.width / 2;
		const y = plot.y + 120;
		const pair = (d: number) => [
			{ x: mid - d, y },
			{ x: mid + d, y }
		];
		const pinch = async (a: number, b: number) => {
			await touch(cdp, 'touchStart', pair(a));
			for (let i = 1; i <= 8; i++) await touch(cdp, 'touchMove', pair(a + ((b - a) * i) / 8));
			await touch(cdp, 'touchEnd', []);
		};
		const ranges = page.locator('.fc').getByRole('group', { name: 'Time range' });
		await pinch(60, 100);
		await expect(ranges.getByRole('button', { name: '3 days' })).toHaveAttribute(
			'aria-pressed',
			'true'
		);
		// The middle stays: whole days, around it.
		await expect(caption(page)).toHaveText(/^Fri Nov 6 – Sun Nov 8 · /);
		await settle(page);
		expect(await box(page, '.fc .plot')).toEqual(plot);
		await pinch(150, 30);
		await expect(ranges.getByRole('button', { name: '15 days' })).toHaveAttribute(
			'aria-pressed',
			'true'
		);
	});
});
