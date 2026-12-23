// Map taps open one panel in one place (docs/APP-NOTES-PLAN.md, milestone 3): a snow
// station, a glacier and bare ground each open the map panel at the same spot on screen,
// on the most specific thing under the tap, with chips for the rest, ranked for the zoom;
// the map itself doesn't move. The fixtures (e2e/serve.sh) put a station 0.02° east of
// Rainy Pass and a glacier just south of it.
import { expect, test, type Page } from '@playwright/test';
import { settle } from './settle';

/** Pixels per degree of longitude at the zoom a location opens at (11.5, 512 px tiles). */
const PX_LON = (512 * 2 ** 11.5) / 360;
/** Pixels per degree of latitude there (Mercator, at 48.51° N). */
const PX_LAT = PX_LON / Math.cos((48.511 * Math.PI) / 180);
const RAINY_LAT = 48.518;

/** Rainy Pass's pin on screen, once the map has stopped moving. */
async function pin(page: Page) {
	const el = page.getByRole('button', { name: /^Heather–Maple \/ Rainy Pass:/ });
	let last: { x: number; y: number } | null = null;
	for (let i = 0; i < 60; i++) {
		const b = await el.boundingBox();
		const c = b && { x: b.x + b.width / 2, y: b.y + b.height / 2 };
		if (c && last && Math.abs(c.x - last.x) < 0.5 && Math.abs(c.y - last.y) < 0.5) return c;
		last = c;
		await page.waitForTimeout(120);
	}
	throw new Error('the map kept moving');
}

async function panelBox(page: Page) {
	const panel = page.locator('[data-map-panel]');
	// The phone sheet eases to its height; a panel grows into place.
	await page.waitForTimeout(400);
	await settle(page);
	const b = (await panel.boundingBox())!;
	return { x: Math.round(b.x), y: Math.round(b.y), width: Math.round(b.width), h: b.height };
}

/** Close the location's popup (a map opened on a location always shows it) with its own
 *  button: a tap on the map would race the tap's short wait on slow machines. */
async function closePopup(page: Page) {
	const close = page.getByRole('button', { name: 'Close popup' });
	await close.click({ timeout: 15_000 });
	await expect(close).toHaveCount(0);
}

test('a station, a glacier and bare ground open the same panel in the same place', async ({
	page
}, info) => {
	// Many steps, each waiting for the map to settle: slow on a shared CI machine.
	test.slow();
	await page.addInitScript(() => localStorage.setItem('sw.mapFeatures', 'stations,glaciers'));
	await page.goto('/map?loc=rainy', { waitUntil: 'networkidle' });
	const desktop = info.project.name === 'desktop';

	// The location's popup is open: the first tap only closes it.
	let p = await pin(page);
	await page.mouse.click(p.x - 0.02 * PX_LON, p.y);

	// A station: its own panel, with nothing else here but the spot.
	p = await pin(page);
	await expect(async () => {
		await page.mouse.click(p.x + 0.02 * PX_LON, p.y);
		await expect(page.getByRole('dialog', { name: 'Rainy Pass test station' })).toBeVisible({
			timeout: 1000
		});
	}).toPass({ timeout: 15_000 });
	// The map stays where it was.
	expect(await pin(page)).toEqual(p);
	const station = page.getByRole('dialog', { name: 'Rainy Pass test station' });
	await expect(station).toContainText('Snow station');
	await expect(station).toContainText('Snow depth');
	const first = await panelBox(page);
	if (desktop) {
		// Docked to the right edge.
		const vp = page.viewportSize()!;
		expect(first.x + first.width).toBeGreaterThan(vp.width - 20);
		expect(first.y).toBeLessThan(20);
	}

	// With the panel open, a tap elsewhere on the map only puts it away.
	p = await pin(page);
	await page.mouse.click(p.x, p.y + 0.014 * PX_LAT);
	await expect(page.locator('[data-map-panel]')).toHaveCount(0);

	// A glacier: the spot first, named for the glacier, with the glacier's own card a chip
	// (or a tap on its line) away.
	await page.mouse.click(p.x, p.y + 0.014 * PX_LAT);
	const onIce = page.getByRole('dialog', { name: 'This spot · Test Glacier' });
	await expect(onIce).toBeVisible();
	await expect(onIce.getByRole('button', { name: 'This spot', pressed: true })).toBeVisible();
	await expect(
		onIce.getByRole('button', { name: 'Glacier', exact: true, pressed: false })
	).toBeVisible();
	expect(await panelBox(page)).toMatchObject(
		desktop ? { x: first.x, y: first.y, width: first.width } : first
	);
	// 0.02° × 0.008° at 48.5° N: about 1.5 km × 0.9 km.
	const line = onIce.getByRole('button', { name: /Test Glacier/ });
	await expect(line).toContainText(/1\.3 km²|1\.2 km²|3\d\d acres/);
	await line.click();
	const glacier = page.getByRole('dialog', { name: 'Test Glacier', exact: true });
	await expect(glacier).toBeVisible();
	await expect(
		glacier.getByRole('button', { name: 'Glacier', exact: true, pressed: true })
	).toBeVisible();
	await expect(glacier).toContainText(/1\.3 km²|1\.2 km²|3\d\d acres/);
	expect(await panelBox(page)).toMatchObject(
		desktop ? { x: first.x, y: first.y, width: first.width } : first
	);

	// Bare ground (after a tap to put the panel away): the spot, in the same place.
	p = await pin(page);
	await page.mouse.click(p.x - 0.02 * PX_LON, p.y);
	await expect(page.locator('[data-map-panel]')).toHaveCount(0);
	await page.mouse.click(p.x - 0.02 * PX_LON, p.y);
	const spot = page.getByRole('dialog', { name: 'This spot', exact: true });
	await expect(spot).toBeVisible();
	await expect(spot.getByRole('region', { name: 'Terrain' })).toBeVisible();
	await expect(spot.getByRole('region', { name: 'Snow and weather' })).toBeVisible();
	await expect(spot.getByText('About these numbers')).toBeVisible();
	expect(await panelBox(page)).toMatchObject(
		desktop ? { x: first.x, y: first.y, width: first.width } : first
	);

	await page.keyboard.press('Escape');
	await expect(page.locator('[data-map-panel]')).toHaveCount(0);

	// Zoomed out too: the spot first, the glacier a chip after it.
	// Phones have no zoom buttons (pinch, or double tap): the keyboard's minus key.
	// One level at a time, each finished before the next, so it lands two levels out.
	await page.locator('.maplibregl-canvas').focus();
	await page.keyboard.press('Minus');
	await pin(page);
	await page.keyboard.press('Minus');
	p = await pin(page);
	await page.mouse.click(p.x, p.y + (0.0165 * PX_LAT) / 4);
	await expect(page.getByRole('dialog', { name: 'This spot · Test Glacier' })).toBeVisible();
	await expect(
		page.getByRole('button', { name: 'Glacier', exact: true, pressed: false })
	).toBeVisible();
});

test('phones: the sheet grows and shrinks from its title bar or a swipe anywhere on it', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'phone', 'the sheet is for phones and tablets');
	test.slow();
	await page.goto('/map?loc=rainy', { waitUntil: 'networkidle' });
	let p = await pin(page);
	await page.mouse.click(p.x - 0.02 * PX_LON, p.y);
	p = await pin(page);
	await expect(async () => {
		await page.mouse.click(p.x - 0.02 * PX_LON, p.y);
		await expect(page.getByRole('dialog', { name: 'This spot' })).toBeVisible({ timeout: 1000 });
	}).toPass({ timeout: 15_000 });
	const sheet = page.locator('[data-map-panel]');
	const peek = (await panelBox(page)).h;
	// A tap on the title (not just the little handle).
	await sheet.getByText('This spot', { exact: true }).first().click();
	await expect.poll(async () => (await panelBox(page)).h).toBeGreaterThan(peek * 1.5);
	await expect(page.getByRole('button', { name: 'Make the panel smaller' })).toBeVisible();
	// Dragging the title down puts it back to the peek; the map underneath stays put.
	const before = await pin(page);
	const t = (await sheet.locator('.kind').boundingBox())!;
	await page.mouse.move(t.x + 40, t.y + 5);
	await page.mouse.down();
	for (let i = 1; i <= 10; i++) await page.mouse.move(t.x + 40, t.y + 5 + i * 25);
	await page.mouse.up();
	await expect.poll(async () => Math.round((await panelBox(page)).h)).toBe(Math.round(peek));
	expect(await pin(page)).toEqual(before);

	// A finger anywhere on it: swiping up the content at the peek grows the sheet (rather
	// than scrolling), and pulling down from the top of its content shrinks it again.
	const cdp = await page.context().newCDPSession(page);
	const swipe = async (x: number, from: number, to: number) => {
		await cdp.send('Input.dispatchTouchEvent', {
			type: 'touchStart',
			touchPoints: [{ x, y: from }]
		});
		for (let i = 1; i <= 8; i++)
			await cdp.send('Input.dispatchTouchEvent', {
				type: 'touchMove',
				touchPoints: [{ x, y: from + ((to - from) * i) / 8 }]
			});
		await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
	};
	const terrain = (await sheet.getByRole('region', { name: 'Terrain' }).boundingBox())!;
	await swipe(terrain.x + 60, terrain.y + 30, terrain.y - 120);
	await expect.poll(async () => (await panelBox(page)).h).toBeGreaterThan(peek * 1.5);
	expect(await pin(page)).toEqual(before);
	const grown = (await sheet.getByRole('region', { name: 'Terrain' }).boundingBox())!;
	await swipe(grown.x + 60, grown.y + 20, grown.y + 200);
	await expect.poll(async () => Math.round((await panelBox(page)).h)).toBe(Math.round(peek));
	expect(await pin(page)).toEqual(before);
});

test('touch: a tap opens the panel, a double tap (or double tap and drag) only zooms', async ({
	page
}, info) => {
	// Many steps, each waiting for the map to settle: slow on a shared CI machine.
	test.slow();
	test.skip(info.project.name !== 'phone', 'touch');
	await page.goto('/map?loc=rainy', { waitUntil: 'networkidle' });
	const cdp = await page.context().newCDPSession(page);
	const touch = (type: string, x?: number, y?: number) =>
		cdp.send('Input.dispatchTouchEvent', {
			type,
			touchPoints: x == null ? [] : [{ x, y: y! }]
		});
	// A gesture's touches, sent together so they arrive as quickly as a finger's (one at a
	// time, each waits for the page, which is busy drawing after a zoom). A tap too: sent
	// one at a time, its lift could come a second after its touch, a long press to the page.
	const gesture = (steps: [string, number?, number?][]) =>
		Promise.all(steps.map(([type, x, y]) => touch(type, x, y)));
	const tap = (x: number, y: number) => gesture([['touchStart', x, y], ['touchEnd']]);
	const panel = page.locator('[data-map-panel]');
	await closePopup(page);
	let p = await pin(page);
	const at = { x: Math.round(p.x - 0.02 * PX_LON), y: Math.round(p.y) };

	// A double tap zooms in, and opens nothing.
	await gesture([
		['touchStart', at.x, at.y],
		['touchEnd'],
		['touchStart', at.x, at.y],
		['touchEnd']
	]);
	await page.waitForTimeout(800);
	await expect(panel).toHaveCount(0);

	// A double tap held and dragged (one-finger zoom): nothing either.
	await pin(page);
	await gesture([
		['touchStart', at.x, at.y],
		['touchEnd'],
		['touchStart', at.x, at.y],
		...[1, 2, 3, 4, 5, 6].map((i): [string, number, number] => ['touchMove', at.x, at.y + i * 15]),
		['touchEnd']
	]);
	await page.waitForTimeout(800);
	await expect(panel).toHaveCount(0);

	// The first tap after that zoom opens the panel; the first tap after it closes it.
	p = await pin(page);
	await page.waitForTimeout(600);
	await tap(Math.round(p.x - 60), Math.round(p.y));
	await expect(panel).toBeVisible();
	await page.waitForTimeout(600);
	await tap(Math.round(p.x - 60), Math.round(p.y));
	await expect(panel).toHaveCount(0);
});

test('touch: a double tap opens nothing when the page is busy between its taps', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'phone', 'touch');
	await page.goto('/map?loc=rainy', { waitUntil: 'networkidle' });
	await closePopup(page);
	const p = await pin(page);
	const panel = page.locator('[data-map-panel]');
	// Made in the page, so the timing is exact: a tap, then a freeze with the second touch
	// `gap` ms in, which the page only gets to after the first tap's timer has come due.
	const taps = (gap: number) =>
		page.evaluate(
			async ({ x, y, gap }) => {
				const el = document.querySelector('.maplibregl-canvas')!;
				const at = { clientX: x, clientY: y };
				const touch = (type: string, down: boolean) => {
					const t = [new Touch({ identifier: 1, target: el, ...at })];
					return new TouchEvent(type, {
						bubbles: true,
						cancelable: true,
						touches: down ? t : [],
						targetTouches: down ? t : [],
						changedTouches: t
					});
				};
				const tap = () => [
					touch('touchstart', true),
					touch('touchend', false),
					new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1, ...at })
				];
				const freeze = (ms: number) => {
					const end = performance.now() + ms;
					while (performance.now() < end);
				};
				for (const e of tap()) el.dispatchEvent(e);
				freeze(gap);
				const second = tap(); // Stamped now, handled later.
				freeze(400);
				// Just behind the first tap's timer (a wait of 0 would run ahead of it).
				await new Promise((r) => setTimeout(r, 30));
				for (const e of second) el.dispatchEvent(e);
			},
			{ x: Math.round(p.x - 0.02 * PX_LON), y: Math.round(p.y), gap }
		);
	await taps(150);
	await page.waitForTimeout(1200);
	await expect(panel).toHaveCount(0);
});

/**
 * Two taps at a point, the second `gap` ms after the first (as their stamps say, however slow
 * the machine), dragged down if `drag`: on whatever is under the finger once the first has
 * opened the panel, or added a point to a measured line. Returns how long that took.
 */
async function slowDoubleTap(page: Page, x: number, y: number, gap: number, drag = false) {
	const acted = await page.evaluate(
		async ({ x, y, gap, drag }) => {
			const t0 = performance.now();
			let el = document.elementFromPoint(x, y)!;
			const send = (type: string, t: number, dy = 0) => {
				const at = { clientX: x, clientY: y + dy };
				const init = { bubbles: true, cancelable: true };
				const touch = [new Touch({ identifier: 1, target: el, ...at })];
				const on = type === 'touchend' ? [] : touch;
				const e =
					type === 'click'
						? new MouseEvent(type, { ...init, detail: 1, ...at })
						: new TouchEvent(type, {
								...init,
								touches: on,
								targetTouches: on,
								changedTouches: touch
							});
				Object.defineProperty(e, 'timeStamp', { value: t0 + t });
				el.dispatchEvent(e);
			};
			const done = () =>
				document.querySelector('[data-map-panel]') ||
				[...document.querySelectorAll('button')].some(
					(b) => b.textContent?.trim() === 'Undo' && !b.disabled
				);
			for (const type of ['touchstart', 'touchend', 'click']) send(type, 0);
			while (!done() && performance.now() - t0 < 3000) await new Promise((r) => setTimeout(r, 5));
			const acted = performance.now() - t0;
			el = document.elementFromPoint(x, y)!;
			send('touchstart', gap);
			if (drag) for (let i = 1; i <= 6; i++) send('touchmove', gap + i * 10, i * 15);
			send('touchend', gap + 70, drag ? 90 : 0);
			if (!drag) send('click', gap + 70);
			return acted;
		},
		{ x: Math.round(x), y: Math.round(y), gap, drag }
	);
	await page.waitForTimeout(1000);
	return acted;
}

for (const [what, y, gap, drag] of [
	['', 0.42, 450, false],
	[', dragged,', 0.42, 300, true],
	[' where the panel comes up', 0.62, 300, false]
] as const)
	test(`touch: a slow double tap${what} only zooms`, async ({ page }, info) => {
		// Several loads of the map: slow on a shared CI machine.
		test.slow();
		test.skip(info.project.name !== 'phone', 'touch');
		const zoom = () =>
			page.evaluate(() => JSON.parse(sessionStorage.getItem('sw.mapView') ?? '{}').zoom ?? 11.5);
		let was = 0;
		// A page so busy that the panel only opens once a double tap is over: again.
		for (let i = 0, acted = Infinity; i < 5 && acted > 480; i++) {
			await page.goto('/map?loc=rainy', { waitUntil: 'networkidle' });
			await closePopup(page);
			const p = await pin(page);
			await page.waitForTimeout(500);
			was = await zoom();
			acted = await slowDoubleTap(page, p.x - 70, page.viewportSize()!.height * y, gap, drag);
		}
		await expect(page.locator('[data-map-panel]')).toHaveCount(0);
		await expect.poll(zoom).toBeGreaterThan(was + 0.4);
	});

test('touch: a slow double tap adds no point to a measured line', async ({ page }, info) => {
	test.skip(info.project.name !== 'phone', 'touch');
	await page.goto('/map?loc=rainy', { waitUntil: 'networkidle' });
	await closePopup(page);
	await page.getByRole('button', { name: 'Map buttons' }).click();
	await page.getByRole('button', { name: 'More map tools' }).click();
	await page.getByRole('button', { name: 'Measure' }).click();
	const undo = page
		.getByRole('region', { name: 'Measure' })
		.getByRole('button', { name: 'Undo', exact: true });
	await expect(undo).toBeDisabled();
	const p = await pin(page);
	await slowDoubleTap(page, p.x - 70, p.y - 60, 300);
	await expect(undo).toBeDisabled();
	// Further apart, they're two points.
	await slowDoubleTap(page, p.x - 70, p.y - 60, 700);
	await undo.click();
	await expect(undo).toBeEnabled();
	await undo.click();
	await expect(undo).toBeDisabled();
});

test('touch: the first tap after a pan or a pinch opens the panel', async ({ page }, info) => {
	// Many steps, each waiting for the map to settle: slow on a shared CI machine.
	test.slow();
	test.skip(info.project.name !== 'phone', 'touch');
	await page.goto('/map?loc=rainy', { waitUntil: 'networkidle' });
	const cdp = await page.context().newCDPSession(page);
	const touch = (type: string, points: { x: number; y: number }[] = []) =>
		cdp.send('Input.dispatchTouchEvent', { type, touchPoints: points });
	// A gesture's touches, sent together so they arrive as quickly as a finger's. One at a
	// time, each waits for the page, which is busy drawing: a pan's first move, or a tap's
	// lift, then came a second or more after the touch began, a long press as far as the
	// page could tell, which opened the spot's forecast (and left the map) instead.
	const gesture = (steps: [string, { x: number; y: number }[]?][]) =>
		Promise.all(steps.map(([type, points]) => touch(type, points)));
	const tap = (x: number, y: number) => gesture([['touchStart', [{ x, y }]], ['touchEnd']]);
	const panel = page.locator('[data-map-panel]');
	// Open ground left of Rainy Pass (clear of its popup).
	const p = await pin(page);
	const [cx, cy] = [Math.round(p.x - 0.02 * PX_LON), Math.round(p.y + 40)];
	await closePopup(page);

	// A pan, then one tap: the panel. One more tap puts it away.
	await gesture([
		['touchStart', [{ x: cx, y: cy }]],
		...[1, 2, 3, 4, 5, 6].map((i): [string, { x: number; y: number }[]] => [
			'touchMove',
			[{ x: cx + i * 12, y: cy + i * 8 }]
		]),
		['touchEnd']
	]);
	await page.waitForTimeout(700);
	await tap(cx, cy);
	await expect(panel).toBeVisible();
	await page.waitForTimeout(700);
	await tap(cx, cy);
	await expect(panel).toHaveCount(0);

	// A pinch, then one tap: the panel.
	await gesture([
		[
			'touchStart',
			[
				{ x: cx - 40, y: cy },
				{ x: cx + 40, y: cy }
			]
		],
		...[1, 2, 3, 4, 5, 6].map((i): [string, { x: number; y: number }[]] => [
			'touchMove',
			[
				{ x: cx - 40 - i * 10, y: cy },
				{ x: cx + 40 + i * 10, y: cy }
			]
		]),
		['touchEnd']
	]);
	await page.waitForTimeout(900);
	await tap(cx, cy);
	await expect(panel).toBeVisible();
});

test('phones: the tab bar is icons only on the map, at the same height', async ({ page }, info) => {
	test.skip(info.project.name !== 'phone', 'the tab bar is for phones and tablets');
	const bar = page.getByRole('navigation', { name: 'Main' });
	await page.goto('/', { waitUntil: 'networkidle' });
	const wide = (await bar.boundingBox())!;
	await expect(bar.getByText('Overview')).toBeVisible();
	await page.goto('/map', { waitUntil: 'networkidle' });
	await expect(bar).toHaveClass(/compact/);
	await expect(bar.getByText('Overview')).toBeHidden();
	await expect.poll(async () => (await bar.boundingBox())!.width).toBeLessThan(wide.width - 100);
	expect(Math.round((await bar.boundingBox())!.height)).toBe(Math.round(wide.height));
});

test('a weather station opens the panel, and nothing moves whatever it shows', async ({ page }) => {
	test.slow();
	await page.addInitScript(() => localStorage.setItem('sw.mapFeatures', 'stations'));
	await page.goto('/map?loc=rainy', { waitUntil: 'networkidle' });
	await closePopup(page);
	const panel = page.locator('[data-map-panel]');
	/** The station `dLat` north of Rainy Pass and `dLon` east of it. */
	const open = async (name: string, dLat: number, dLon = -0.015) => {
		const p = await pin(page);
		await expect(async () => {
			await page.mouse.click(p.x + dLon * PX_LON, p.y - dLat * PX_LAT);
			await expect(page.getByRole('dialog', { name })).toBeVisible({ timeout: 1000 });
		}).toPass({ timeout: 15_000 });
		await expect(panel).toContainText(/(Weather|Snow) station/);
		await panelBox(page); // settled
	};
	/** Where everything on the card is, from the card's own top. */
	const places = () =>
		panel.locator('.content').evaluate((el) => {
			const top = el.getBoundingClientRect();
			return [
				...el.querySelectorAll(
					'.where, .mp-stat, .mp-stat .v, .head, .seg button, .plot, .plot svg'
				)
			].map((e) => {
				const b = e.getBoundingClientRect();
				return [b.left - top.left, b.top - top.top, b.width, b.height].map(Math.round).join();
			});
		});

	await open('Test ridge', 48.53 - RAINY_LAT);
	const values = panel.locator('.mp-stat .v');
	const tile = (name: string) => panel.getByRole('button', { name: new RegExp(`^${name}`) });
	await expect(values).toHaveText([/^\d+°F$/, /^\d+mph$/, /^\d+%$/, '–', '–', '–']);
	await expect(panel.getByRole('link')).toBeVisible(); // its hours are in
	const now = await places();
	const hours = page.getByRole('slider', { name: 'Hour' });
	// Every tile it has, two days and five, and any hour of them.
	for (const span of ['5 days', '2 days']) {
		await panel.getByRole('button', { name: span }).click();
		expect(await places()).toEqual(now);
		for (const name of ['Wind', 'Humidity', 'Temp']) {
			await tile(name).click();
			await expect(tile(name)).toHaveAttribute('aria-pressed', 'true');
			expect(await places()).toEqual(now);
			await hours.focus();
			for (const key of ['Home', 'ArrowRight', 'ArrowRight', 'ArrowRight', 'End']) {
				await page.keyboard.press(key);
				expect(await places()).toEqual(now);
			}
			// Escape puts the reading back to now; the panel stays.
			await page.keyboard.press('Escape');
		}
	}
	await expect(tile('Snow depth')).toBeDisabled();
	// What the card shows, the map's stations show.
	await tile('Wind').click();
	expect(await page.evaluate(() => localStorage.getItem('sw.mapStation'))).toBe('wind');
	await tile('Temp').click();
	await hours.focus();
	await page.keyboard.press('Escape');
	await expect(panel).toHaveCount(0);

	// One with no anemometer: the same card, with dashes.
	await open('Test base', 48.542 - RAINY_LAT);
	await expect(values).toHaveText([/^\d+°F$/, '–', /^\d+%$/, '–', '–', '–']);
	await expect(panel.getByRole('link')).toBeVisible();
	expect(await places()).toEqual(now);
	await hours.focus();
	await page.keyboard.press('Escape');
	await expect(panel).toHaveCount(0);

	// And a snow station: its depth, precipitation and snow water in the other tiles.
	await open('Rainy Pass test station', 0, 0.02);
	await expect(values).toHaveText([/^\d+°F$/, '–', '–', /^39in$/, /in$/, /in$/]);
	await expect(panel.getByRole('link')).toBeVisible();
	expect(await places()).toEqual(now);
	for (const name of ['Snow depth', 'Precip', 'Snow water']) {
		await tile(name).click();
		for (const span of ['5 days', '2 days']) {
			await panel.getByRole('button', { name: span }).click();
			expect(await places()).toEqual(now);
		}
	}
});
