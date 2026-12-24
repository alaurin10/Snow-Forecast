// The wind aloft: low, mid and high (850, 700 and 250 hPa) round the world, coarse, with
// the region's own sharper pictures laid over it for the first 3½ days; lines moving the
// way it blows (still streaks where motion is turned down); and the sea-level pressure's isobars at the same time over it, to read the two
// together. The e2e server draws the wind at 700 hPa under a westerly jet
// (e2e/precip_fixture.py): the region's for 12 hours, the world's for two days.
import { expect, test, type Page } from '@playwright/test';

function watch(page: Page): string[] {
	const problems: string[] = [];
	page.on('pageerror', (e) => problems.push(`error: ${e.message}`));
	return problems;
}

const file = (prefix: string, ext: string) =>
	new RegExp(`/api/precip/${prefix}\\d+-[0-9a-f]{12}\\.${ext}$`);

test('the map: the wind aloft over the world, with streaks and isobars', async ({ page }) => {
	const problems = watch(page);
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapWeather', 'wind');
		localStorage.setItem('sw.mapWind', 'ridge');
		localStorage.setItem('sw.units', 'metric');
	});
	const asked = (re: RegExp) => page.waitForResponse(re, { timeout: 30_000 });
	// The world's picture, the region's over it, both their vectors, and the isobars.
	const world = asked(file('gm', 'png'));
	const fine = asked(file('w', 'png'));
	const worldVectors = asked(file('um', 'json'));
	const fineVectors = asked(file('vm', 'json'));
	const isobars = asked(/\/api\/precip\/p\d+l-[0-9a-f]{12}\.json$/);
	await page.goto('/map?lat=47.5&lon=-121.5', { waitUntil: 'networkidle' });
	const slider = page.getByRole('slider', { name: 'Time' });
	await expect(slider).toBeVisible({ timeout: 30_000 });

	const heights = page.getByRole('group', { name: 'Wind' });
	await expect(heights.getByRole('button')).toHaveText(['Gusts', 'Low', 'Mid', 'High']);
	await expect(heights.getByRole('button', { name: 'Mid' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await expect(page.getByLabel('Key, km/h')).toBeVisible();
	await Promise.all([world, fine, isobars]);
	// The vectors for the lines: every 2° round the world, every 0.25° over the region.
	const w = await (await worldVectors).json();
	expect([w.lon0, w.dlon, w.cols]).toEqual([-180, 2, 180]);
	expect(w.u).toHaveLength(w.rows * w.cols);
	const f = await (await fineVectors).json();
	expect([f.dlon, f.dlat]).toEqual([0.25, -0.25]);
	// The jet: from the west, strongest along 45°N.
	const row = Math.round((w.lat0 - 45) / -w.dlat);
	const u45 = w.u[row * w.cols + 90];
	expect(u45).toBeGreaterThan(140);

	// Past the region's 12 hours, the world's pictures alone, on to two days.
	await slider.evaluate((el: HTMLInputElement) => {
		el.value = el.max;
		el.dispatchEvent(new Event('input', { bubbles: true }));
	});
	await expect(page.getByText(/^forecast · in 2 days$/)).toBeVisible();

	// Tapping the map: the wind aloft there.
	const canvas = page.locator('.maplibregl-canvas');
	const panel = page.getByRole('dialog', { name: 'This spot', exact: true });
	await expect(async () => {
		const box = (await canvas.boundingBox())!;
		await page.mouse.click(box.x + box.width / 2, box.y + box.height * 0.4);
		await expect(panel).toBeVisible({ timeout: 1500 });
	}).toPass({ timeout: 20_000 });
	const ridge = panel.locator('dt', { hasText: 'Ridge wind' }).locator('..');
	await expect(ridge).toContainText(/\d+ km\/h/, { timeout: 15_000 });
	await expect(ridge).toContainText('about 3,000 m');
	expect(problems).toEqual([]);
});

test('the wind lines keep moving with the timeline paused', async ({ page }) => {
	const problems = watch(page);
	await page.emulateMedia({ reducedMotion: 'no-preference' });
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapWeather', 'wind');
		localStorage.setItem('sw.mapWind', 'ridge');
	});
	const vectors = page.waitForResponse(file('um', 'json'), { timeout: 30_000 });
	await page.goto('/map?lat=47.5&lon=-121.5', { waitUntil: 'networkidle' });
	await expect(page.getByRole('slider', { name: 'Time' })).toBeVisible({ timeout: 30_000 });
	await vectors;
	// Over the map's canvas, under nothing you can tap.
	const flow = page.locator('canvas.wind-flow');
	await expect(flow).toHaveCount(1, { timeout: 15_000 });
	await expect(flow).toHaveCSS('pointer-events', 'none');
	// Drawn, and different a moment later: the lines move on their own.
	const pixels = () =>
		flow.evaluate((c: HTMLCanvasElement) => {
			const d = c.getContext('2d')!.getImageData(0, 0, c.width, c.height).data;
			let lit = 0;
			let sum = 0;
			for (let i = 3; i < d.length; i += 4) {
				if (d[i] > 0) lit++;
				sum = (sum * 31 + d[i] * (i % 9973)) % 1_000_000_007;
			}
			return { lit, sum };
		});
	await expect.poll(async () => (await pixels()).lit, { timeout: 10_000 }).toBeGreaterThan(500);
	const before = await pixels();
	await page.waitForTimeout(400);
	expect((await pixels()).sum).not.toBe(before.sum);
	expect(problems).toEqual([]);
});

test('the gusts have moving lines and isobars, like the wind aloft', async ({ page }) => {
	const problems = watch(page);
	await page.emulateMedia({ reducedMotion: 'no-preference' });
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapWeather', 'wind');
		localStorage.setItem('sw.mapWind', 'gust');
		localStorage.setItem('sw.units', 'metric');
	});
	const asked = (re: RegExp) => page.waitForResponse(re, { timeout: 30_000 });
	const vectors = asked(file('vg', 'json'));
	const isobars = asked(/\/api\/precip\/p\d+l-[0-9a-f]{12}\.json$/);
	await page.goto('/map?lat=47.5&lon=-121.5', { waitUntil: 'networkidle' });
	await expect(page.getByRole('slider', { name: 'Time' })).toBeVisible({ timeout: 30_000 });
	// Every 0.25° over the region, blowing from the west.
	const v = await (await vectors).json();
	expect([v.dlon, v.dlat]).toEqual([0.25, -0.25]);
	expect(Math.max(...v.u.filter((x: number | null) => x !== null))).toBeGreaterThan(30);
	await isobars;
	const flow = page.locator('canvas.wind-flow');
	await expect(flow).toHaveCount(1, { timeout: 15_000 });
	const lit = () =>
		flow.evaluate((c: HTMLCanvasElement) => {
			const d = c.getContext('2d')!.getImageData(0, 0, c.width, c.height).data;
			let n = 0;
			for (let i = 3; i < d.length; i += 4) if (d[i] > 0) n++;
			return n;
		});
	await expect.poll(lit, { timeout: 10_000 }).toBeGreaterThan(500);

	await page.getByRole('button', { name: 'Layers' }).click();
	const toggle = page
		.getByRole('dialog', { name: 'Map layers' })
		.getByRole('group', { name: 'Isobars over the wind' });
	await expect(toggle.getByRole('button', { name: 'Isobars' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	expect(problems).toEqual([]);
});

test('the jet stream has its own key, and the isobars can be left off', async ({ page }) => {
	const problems = watch(page);
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapWeather', 'wind');
		localStorage.setItem('sw.mapWind', 'gust');
		localStorage.setItem('sw.units', 'metric');
	});
	await page.goto('/map?lat=47.5&lon=-121.5', { waitUntil: 'networkidle' });
	const heights = page.getByRole('group', { name: 'Wind' });
	await expect(heights).toBeVisible({ timeout: 30_000 });
	await heights.getByRole('button', { name: 'High' }).click();
	await expect(page.getByLabel('Key, km/h')).toContainText('300');
	expect(await page.evaluate(() => localStorage.getItem('sw.mapWind'))).toBe('high');

	await page.getByRole('button', { name: 'Layers' }).click();
	const isobars = page
		.getByRole('dialog', { name: 'Map layers' })
		.getByRole('group', { name: 'Isobars over the wind' });
	await expect(isobars.getByRole('button', { name: 'Isobars' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await isobars.getByRole('button', { name: 'Wind only' }).click();
	expect(await page.evaluate(() => localStorage.getItem('sw.mapWindIsobars'))).toBe('off');
	expect(problems).toEqual([]);
});

test('the map goes round the world under the wind aloft', async ({ page }, info) => {
	test.skip(info.project.name !== 'desktop', 'one run is enough');
	const problems = watch(page);
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapWeather', 'wind');
		localStorage.setItem('sw.mapWind', 'ridge');
		// Kept from last time: over the Pacific, just short of 180°, on the flat map (the
		// globe, which has no world's edge to be held at, is only further out).
		const view = { lng: 178, lat: 30, zoom: 4.5, bearing: 0, pitch: 0 };
		if (!sessionStorage.getItem('sw.mapView'))
			sessionStorage.setItem('sw.mapView', JSON.stringify(view));
	});
	// The world's vectors, for the lines on either side of 180°.
	const vectors = page.waitForResponse(file('um', 'json'), { timeout: 30_000 });
	await page.goto('/map', { waitUntil: 'networkidle' });
	await expect(page.getByRole('slider', { name: 'Time' })).toBeVisible({ timeout: 30_000 });
	await vectors;
	const canvas = page.locator('.maplibregl-canvas');
	const box = (await canvas.boundingBox())!;
	const y = box.y + box.height * 0.4;
	// Dragged west, the map carries on east past 180° rather than stopping at its edge.
	await page.mouse.move(box.x + box.width * 0.6, y);
	await page.mouse.down();
	await page.mouse.move(box.x + box.width * 0.6 - 200, y, { steps: 10 });
	await page.mouse.up();
	const lng = async () => {
		const v = await page.evaluate(() => JSON.parse(sessionStorage.getItem('sw.mapView')!));
		return ((((v.lng + 180) % 360) + 360) % 360) - 180; // as -180..180
	};
	// About 6° east, past 180°: held inside one world, the view would stop west of it.
	await expect.poll(lng, { timeout: 10_000 }).toBeLessThan(-170);
	expect(problems).toEqual([]);
});
