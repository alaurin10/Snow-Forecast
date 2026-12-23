import { expect, test, type Locator, type Page } from '@playwright/test';

// The strip under the forecast chart picks the days the chart shows; the chart only reads
// them (docs/REDESIGN.md 5.1). The fixtures' forecast starts on Wed Nov 4.

async function chart(page: Page) {
	await page.goto('/location/crystal', { waitUntil: 'networkidle' });
	const fc = page.locator('.fc').first();
	await fc.scrollIntoViewIfNeeded();
	return fc;
}
const strip = (fc: Locator) => fc.getByRole('slider', { name: 'Days the chart shows' });
const caption = (fc: Locator) => fc.locator('.scap');
/** The middle of a day's column on the strip, by its date. */
async function dayAt(fc: Locator, date: number) {
	const box = (await fc.locator('.sday', { hasText: new RegExp(`^.${date}$`) }).boundingBox())!;
	return box.x + box.width / 2;
}
/** The window once it has stopped gliding. A glide moves it on every frame drawn, so count
 *  frames, not time: a busy machine can go 100 ms without drawing one. */
async function settled(fc: Locator) {
	const w = fc.locator('.swin');
	await w.evaluate(
		(el) =>
			new Promise<void>((done) => {
				let last = '';
				let still = 0;
				const look = () => {
					const r = el.getBoundingClientRect();
					const now = `${r.x.toFixed(2)} ${r.width.toFixed(2)}`;
					still = now === last ? still + 1 : 0;
					last = now;
					if (still >= 10) done();
					else requestAnimationFrame(look);
				};
				look();
			})
	);
	return (await w.boundingBox())!;
}
/** Drag from x to x2 at the strip's bar height, then hold still before letting go (no flick). */
async function drag(page: Page, fc: Locator, x: number, x2: number) {
	const track = (await strip(fc).boundingBox())!;
	await page.mouse.move(x, track.y + 20);
	await page.mouse.down();
	await page.mouse.move(x2, track.y + 20, { steps: 12 });
	await page.waitForTimeout(150);
	await page.mouse.up();
}

test('a one-day window drags, even pressed at its edge, and settles on a whole day', async ({
	page
}) => {
	const fc = await chart(page);
	await fc
		.getByRole('group', { name: 'Time range' })
		.getByRole('button', { name: '1 day' })
		.click();
	await expect(caption(fc)).toContainText('hourly bars');
	const win = await settled(fc);
	// Its very edge: the handles stand outside the window, so this moves it.
	await drag(page, fc, win.x + 2, await dayAt(fc, 12));
	await expect(caption(fc)).toHaveText(/^Thu Nov 12 · .* hourly bars$/);
	const after = await settled(fc);
	expect(Math.abs(after.width - win.width)).toBeLessThan(4);
});

test('changing the range never draws the window past the strip', async ({ page }) => {
	// Every frame's time 150 ms late, as on a busy phone: a glide's first frames come "before"
	// it began. The widest the window and the page get is kept as they are drawn.
	await page.addInitScript(() => {
		const raf = window.requestAnimationFrame.bind(window);
		const widest = { window: 0, page: 0 };
		Object.assign(window, { widest });
		window.requestAnimationFrame = (f) =>
			raf((t) => {
				f(t - 150);
				queueMicrotask(() => {
					const w = document.querySelector('.fc .swin')?.getBoundingClientRect().width ?? 0;
					widest.window = Math.max(widest.window, w);
					widest.page = Math.max(widest.page, document.documentElement.scrollWidth - innerWidth);
				});
			});
	});
	const fc = await chart(page);
	const ranges = fc.getByRole('group', { name: 'Time range' }).getByRole('button');
	const whole = (await strip(fc).boundingBox())!.width;
	for (const r of [4, 0, 4, 0, 2]) {
		await ranges.nth(r).click();
		await settled(fc);
	}
	const widest = await page.evaluate(
		() => (window as unknown as { widest: { window: number; page: number } }).widest
	);
	expect(widest.window).toBeGreaterThan(0);
	expect(widest.window).toBeLessThanOrEqual(whole + 1);
	expect(widest.page).toBeLessThanOrEqual(0);
});

test('a handle beside the window shows more days', async ({ page }) => {
	const fc = await chart(page);
	await fc
		.getByRole('group', { name: 'Time range' })
		.getByRole('button', { name: '1 day' })
		.click();
	await expect(caption(fc)).toContainText('hourly bars');
	const win = await settled(fc);
	await drag(page, fc, win.x + win.width / 2, await dayAt(fc, 10));
	await expect(caption(fc)).toHaveText(/^Tue Nov 10 · /);
	await settled(fc);
	const hd = (await fc.locator('.hd.r').boundingBox())!;
	const day = (await dayAt(fc, 11)) - (await dayAt(fc, 10));
	await drag(page, fc, hd.x + hd.width / 2, hd.x + hd.width / 2 + 2 * day);
	await expect(caption(fc)).toHaveText(/^Tue Nov 10 – Thu Nov 12 · .* 3-hour bars$/);
	await expect(
		fc.getByRole('group', { name: 'Time range' }).getByRole('button', { name: '3 days' })
	).toHaveAttribute('aria-pressed', 'true');
});

test('dragging across the chart reads it without moving the days', async ({ page }) => {
	const fc = await chart(page);
	const before = await caption(fc).textContent();
	const read = fc.locator('.mwhen:visible, .readout strong:visible').first();
	const was = await read.textContent();
	const plot = (await fc.locator('.plot').boundingBox())!;
	await page.mouse.move(plot.x + 8, plot.y + plot.height / 2);
	await page.mouse.down();
	await page.mouse.move(plot.x + plot.width - 8, plot.y + plot.height / 2, { steps: 16 });
	await page.mouse.up();
	await expect(caption(fc)).toHaveText(before!);
	await expect(read).not.toHaveText(was!);
});

test('the arrow keys move the window a day at a time; Home goes back to now', async ({ page }) => {
	const fc = await chart(page);
	await expect(caption(fc)).toHaveText(/^Wed Nov 4, /);
	await strip(fc).focus();
	await page.keyboard.press('ArrowRight');
	await expect(caption(fc)).toHaveText(/^Thu Nov 5 – /);
	await page.keyboard.press('ArrowRight');
	await expect(caption(fc)).toHaveText(/^Fri Nov 6 – /);
	await page.keyboard.press('Home');
	await expect(caption(fc)).toHaveText(/^Wed Nov 4, /);
	// Nothing on the page moves sideways.
	const sideways = await page.evaluate(
		() => document.documentElement.scrollWidth - document.documentElement.clientWidth
	);
	expect(sideways).toBeLessThanOrEqual(1);
});
