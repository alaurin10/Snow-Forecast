// What closing something looks like on the way, frame by frame: a popup or a map panel only
// ever goes down, off the foot of the screen, in full; it never comes back into view; and
// the map's controls change over without the new one standing on the old.
import { expect, test, type Page } from '@playwright/test';
import { settle } from './settle';

test.use({ serviceWorkers: 'block' });

interface Frame {
	top: number;
	opacity: number;
	/** Where its way out ends (a slow page may skip the last frames). */
	end: number;
}

/** Where `sel` is and how solid, each frame, from now until it's gone. */
async function film(page: Page, sel: string) {
	await page.evaluate((sel) => {
		const el = document.querySelector(sel)!;
		const frames: { top: number; opacity: number; end: number }[] = [];
		const rest = el.getBoundingClientRect().top;
		const w = window as unknown as { film: Promise<typeof frames> };
		w.film = new Promise((done) => {
			const look = () => {
				if (!el.isConnected) return done(frames);
				const s = getComputedStyle(el);
				const last = el
					.getAnimations()
					.flatMap((a) => (a.effect as KeyframeEffect).getKeyframes().slice(-1))
					.map((k) => new DOMMatrixReadOnly(String(k.transform ?? 'none')).m42);
				frames.push({
					top: el.getBoundingClientRect().top,
					opacity: +s.opacity,
					end: rest + Math.max(0, ...last)
				});
				requestAnimationFrame(look);
			};
			look();
		});
	}, sel);
	return () => page.evaluate(() => (window as unknown as { film: Promise<Frame[]> }).film);
}

/** Down and off the foot of the screen, solid all the way, never back up. */
function dropped(frames: Frame[], height: number) {
	for (let i = 1; i < frames.length; i++)
		expect(frames[i].top, `frame ${i} of ${frames.length}`).toBeGreaterThanOrEqual(
			frames[i - 1].top - 0.5
		);
	expect(Math.min(...frames.map((f) => f.opacity))).toBe(1);
	expect(Math.max(...frames.map((f) => f.end))).toBeGreaterThanOrEqual(height);
}

const phoneOnly = (name: string) => test.skip(name !== 'phone', 'touch');

async function storm(page: Page) {
	await page.goto('/calendar', { waitUntil: 'networkidle' });
	await page.locator('main button.sbtn, main button.srow').first().click();
	await settle(page);
}

test('a popup drops away: tapped off, or by its ✕', async ({ page }, info) => {
	const { width, height } = page.viewportSize()!;
	await storm(page);
	let end = await film(page, '.layer > .popcard');
	if (info.project.name === 'phone') await page.touchscreen.tap(width / 2, 20);
	else await page.mouse.click(4, height / 2);
	dropped(await end(), height);
	await page.locator('main button.sbtn, main button.srow').first().click();
	await settle(page);
	end = await film(page, '.layer > .popcard');
	await page.locator('.layer > .popcard .popx').click();
	dropped(await end(), height);
});

for (const [what, sel] of [
	['a popup', '.layer > .popcard'],
	['Layers', '#map-layers']
])
	test(`${what} swiped down goes on from under the finger`, async ({ page }, info) => {
		phoneOnly(info.project.name);
		if (what === 'Layers') {
			await page.goto('/map', { waitUntil: 'networkidle' });
			await page.getByRole('button', { name: 'Layers' }).click();
			await settle(page);
		} else await storm(page);
		const b = (await page.locator(sel).boundingBox())!;
		const cdp = await page.context().newCDPSession(page);
		const send = (type: 'touchStart' | 'touchMove' | 'touchEnd', y?: number) =>
			cdp.send('Input.dispatchTouchEvent', {
				type,
				touchPoints: y == null ? [] : [{ x: b.x + b.width / 2, y }]
			});
		const end = await film(page, sel);
		await send('touchStart', b.y + 24);
		for (let i = 1; i <= 6; i++) await send('touchMove', b.y + 24 + i * 25);
		await send('touchEnd');
		dropped(await end(), page.viewportSize()!.height);
	});

test('Layers and the map panel drop away', async ({ page }) => {
	const { width, height } = page.viewportSize()!;
	await page.goto('/map', { waitUntil: 'networkidle' });
	await page.getByRole('button', { name: 'Layers' }).click();
	await settle(page);
	let end = await film(page, '#map-layers');
	await page.locator('#map-layers .popx').click();
	dropped(await end(), height);

	await page
		.locator('.map canvas')
		.first()
		.click({ position: { x: width / 2, y: height * 0.3 } });
	await expect(page.locator('.mappanel')).toBeVisible();
	await settle(page);
	end = await film(page, '.mappanel');
	await page.locator('.mappanel .popx').click();
	dropped(await end(), height);
});

test('the map’s controls change over in place', async ({ page }) => {
	await page.goto('/map', { waitUntil: 'networkidle' });
	const tab = (name: string) => page.locator(`.docktabs button[aria-label^="${name}:"]`);
	if (!(await page.locator('[data-dock=weather]').count())) await tab('Weather').click();
	await settle(page);
	const tabs = (await page.locator('.docktabs').boundingBox())!.y;
	for (const [name, id] of [
		['Terrain', 'terrain'],
		['Weather', 'weather'],
		['Base', 'base']
	]) {
		// Each frame: the foot of every control there, coming or going, and the row of tabs.
		await tab(name).evaluate((button: HTMLElement) => {
			const w = window as unknown as { film: Promise<{ feet: number[]; tabs: number }[]> };
			const frames: { feet: number[]; tabs: number }[] = [];
			const t0 = performance.now();
			w.film = new Promise((done) => {
				const look = () => {
					frames.push({
						feet: [...document.querySelectorAll('[data-dock]')].map(
							(el) => el.getBoundingClientRect().bottom
						),
						tabs: document.querySelector('.docktabs')!.getBoundingClientRect().top
					});
					if (performance.now() - t0 > 900) done(frames);
					else requestAnimationFrame(look);
				};
				look();
			});
			button.click();
		});
		const frames = await page.evaluate(
			() => (window as unknown as { film: Promise<{ feet: number[]; tabs: number }[]> }).film
		);
		expect(frames.some((f) => f.feet.length === 2)).toBe(true);
		await expect(page.locator(`[data-dock=${id}]`)).toBeVisible();
		for (const f of frames) {
			expect(f.tabs).toBeCloseTo(tabs, 0);
			// Each stands on the tabs, give or take its own small rise or fall.
			for (const foot of f.feet) {
				expect(tabs - 8 - foot, name).toBeLessThanOrEqual(2);
				expect(foot - (tabs - 8), name).toBeLessThanOrEqual(16);
			}
		}
		await settle(page);
		await expect(page.locator('.dock > .item')).toHaveCount(1);
	}
});

test('a control closed and opened again at once is there, whole', async ({ page }) => {
	await page.goto('/map', { waitUntil: 'networkidle' });
	const tab = page.locator('.docktabs button[aria-label^="Terrain:"]');
	await tab.click();
	await settle(page);
	await tab.click();
	await tab.click();
	await settle(page);
	const types = page.locator('[data-dock=terrain] .types');
	await expect(types).toBeVisible();
	expect(await types.evaluate((el) => getComputedStyle(el).opacity)).toBe('1');
});
