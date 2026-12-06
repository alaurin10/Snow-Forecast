// The Long range layer (docs/LONG-RANGE-PLAN.md, milestone 1): ECMWF's weeks ahead against
// the usual, a picture a week in two views (Snow and Pattern), each with its key; it opens
// where the forecast ends, about week 3; a tap gives the area's weeks as numbers. The
// e2e server makes up an EC46 run and draws it as the server does (e2e/precip_fixture.py).
import { expect, test, type Page } from '@playwright/test';

function watch(page: Page): string[] {
	const problems: string[] = [];
	page.on('pageerror', (e) => problems.push(`error: ${e.message}`));
	return problems;
}

test("the long range: ECMWF's weeks ahead as Snow or Pattern, and a spot's weeks", async ({
	page
}) => {
	test.slow(); // a map, two views and a tap
	const problems = watch(page);
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.addInitScript(() => {
		localStorage.setItem('sw.units', 'metric');
		localStorage.setItem('sw.mapWeather', 'off');
	});
	await page.goto('/map?lat=47.5&lon=-121.5', { waitUntil: 'networkidle' });

	// Chosen from the Layers sheet, which says what it is.
	await page.getByRole('button', { name: 'Layers' }).click();
	const sheet = page.getByRole('dialog', { name: 'Map layers' });
	const snowPicture = page.waitForResponse(/\/api\/precip\/ls\d+-[0-9a-f]{12}\.webp$/, {
		timeout: 30_000
	});
	await sheet.getByRole('button', { name: 'Long range' }).click();
	await sheet.getByRole('button', { name: 'About the weather layers' }).click();
	await expect(sheet).toContainText('ECMWF');
	await sheet.getByRole('button', { name: 'Close' }).click();
	await expect(sheet).toHaveCount(0);

	// A week a frame, opening where the 16-day forecast ends: two or three weeks out.
	const slider = page.getByRole('slider', { name: 'Time' });
	await expect(slider).toBeVisible({ timeout: 30_000 });
	await expect(slider).toHaveAttribute('max', '5');
	await expect(page.getByText(/^ECMWF · in [23] weeks$/)).toBeVisible();
	await expect(
		page.getByText(/^[A-Z][a-z]{2} \d{1,2} ?– ?([A-Z][a-z]{2} )?\d{1,2}$/)
	).toBeVisible();
	expect((await snowPicture).ok()).toBe(true);
	const snowKey = page.getByRole('img', { name: '25 % to 400 % of the usual snowfall' });
	await expect(snowKey).toBeVisible();

	// The pattern: its own pictures and its own key.
	const views = page.getByRole('group', { name: 'Long range' });
	const patternPicture = page.waitForResponse(/\/api\/precip\/lp\d+-[0-9a-f]{12}\.webp$/, {
		timeout: 30_000
	});
	await views.getByRole('button', { name: 'Pattern' }).click();
	expect((await patternPicture).ok()).toBe(true);
	await expect(
		page.getByRole('img', { name: 'Colder to milder across, drier to wetter up' })
	).toBeVisible();
	await expect(snowKey).toHaveCount(0);
	expect(await page.evaluate(() => localStorage.getItem('sw.mapLongRange'))).toBe('pattern');

	// A tap: the area's weeks, snowfall against the usual, and the opening week in words.
	const canvas = page.locator('.maplibregl-canvas');
	const panel = page.getByRole('dialog', { name: 'This spot', exact: true });
	await expect(async () => {
		const box = (await canvas.boundingBox())!;
		await page.mouse.click(box.x + box.width / 2, box.y + box.height * 0.4);
		await expect(panel).toBeVisible({ timeout: 1500 });
	}).toPass({ timeout: 20_000 });
	await expect(panel.getByText('Weeks ahead · ECMWF')).toBeVisible({ timeout: 15_000 });
	const weeks = panel.getByRole('list', { name: 'Snowfall against the usual, week by week' });
	await expect(weeks.getByRole('listitem')).toHaveCount(6);
	await expect(weeks.getByRole('listitem').first()).toHaveText(/^\d+%$/);
	await expect(panel.getByText(/: Snowfall about \d+ % of usual · /)).toBeVisible();
	expect(problems).toEqual([]);
});
