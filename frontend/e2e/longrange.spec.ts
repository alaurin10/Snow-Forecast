// The Long range layer (docs/LONG-RANGE-PLAN.md, milestones 1 and 2): ECMWF's weeks ahead
// against the usual, then SEAS5's months, a picture each in five views (Snow, Pattern,
// Temp, Precip, Pressure), each with its key; it opens where the forecast ends, about week
// 3; a tap gives the area's weeks and months as numbers. The temperature and pattern
// months are SEAS5 and NOAA's NMME models together (milestone 6), over the North Pacific
// too, and the Sea temp view is NOAA's models alone. The e2e server makes up an EC46
// and a SEAS5 run and draws them as the server does (e2e/precip_fixture.py).
import { expect, test, type Page } from '@playwright/test';

function watch(page: Page): string[] {
	const problems: string[] = [];
	page.on('pageerror', (e) => problems.push(`error: ${e.message}`));
	return problems;
}

test("the long range: ECMWF's weeks and months ahead in five views, and a spot's", async ({
	page
}) => {
	test.slow(); // a map, three views, the months and a tap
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

	// A week a frame, then a month a frame, opening where the 16-day forecast ends: two or
	// three weeks out.
	const slider = page.getByRole('slider', { name: 'Time' });
	await expect(slider).toBeVisible({ timeout: 30_000 });
	// The fixture's run is yesterday and its weeks are the Mondays in its 40 days: 5 or 6,
	// by the weekday, then 5 months, so 10 or 11 frames.
	await expect(slider).toHaveAttribute('max', /^(9|10)$/);
	await expect(page.getByText(/^ECMWF · in [23] weeks$/)).toBeVisible();
	await expect(
		page.getByText(/^[A-Z][a-z]{2} \d{1,2} ?– ?([A-Z][a-z]{2} )?\d{1,2}$/)
	).toBeVisible();
	expect((await snowPicture).ok()).toBe(true);
	// Its key: a box at the map's top right, every colour in words.
	const key = page.getByRole('note', { name: 'Long range key' });
	await expect(key).toBeVisible();
	await expect(key).toContainText('Snowfall vs usual');
	await expect(key).toContainText('much snowier');

	// The pattern: its own pictures and its own key.
	const views = page.getByRole('group', { name: 'Long range view' });
	const patternPicture = page.waitForResponse(/\/api\/precip\/lp\d+-[0-9a-f]{12}\.webp$/, {
		timeout: 30_000
	});
	await views.getByRole('button', { name: 'Pattern' }).click();
	expect((await patternPicture).ok()).toBe(true);
	await expect(key).toContainText('Storm pattern vs usual');
	await expect(key).toContainText('Cold and wet: snowy');
	await expect(key).not.toContainText('Snowfall vs usual');
	expect(await page.evaluate(() => localStorage.getItem('sw.mapLongRange'))).toBe('pattern');

	// The pressure: its colours, its lines against the usual and the wind's arrows.
	const pressurePicture = page.waitForResponse(/\/api\/precip\/lm\d+-[0-9a-f]{12}\.webp$/, {
		timeout: 30_000
	});
	const lines = page.waitForResponse(/\/api\/precip\/lm\d+l-[0-9a-f]{12}\.json$/, {
		timeout: 30_000
	});
	const arrows = page.waitForResponse(/\/api\/precip\/lv\d+-[0-9a-f]{12}\.json$/, {
		timeout: 30_000
	});
	await views.getByRole('button', { name: 'Pressure' }).click();
	expect((await pressurePicture).ok()).toBe(true);
	expect((await lines).ok()).toBe(true);
	expect((await arrows).ok()).toBe(true);
	await expect(key).toContainText('Pressure vs usual');
	await expect(key).toContainText('+12 hPa');

	// The months after the weeks: the last frame is SEAS5's, labelled as a month.
	await views.getByRole('button', { name: 'Temp', exact: true }).click();
	await expect(key).toContainText('Temperature vs usual');
	await expect(key).not.toContainText('Tap the map'); // just the colours
	await slider.focus();
	await page.keyboard.press('End');
	// It folds away to its title.
	await key.getByRole('button', { name: /Temperature vs usual/ }).click();
	await expect(key).not.toContainText('+4 °C');
	await key.getByRole('button', { name: /Temperature vs usual/ }).click();
	// SEAS5 and NOAA's five NMME models together.
	await expect(page.getByText(/^6 models · in \d+ months$/)).toBeVisible();
	await expect(
		page.locator('strong', {
			hasText:
				/^(January|February|March|April|May|June|July|August|September|October|November|December)( \d{4})?$/
		})
	).toBeVisible();

	// The sea's temperature: NOAA's five models a month at a time, over the North Pacific.
	const seaPicture = page.waitForResponse(/\/api\/precip\/lo\d+-[0-9a-f]{12}\.webp$/, {
		timeout: 30_000
	});
	await views.getByRole('button', { name: 'Sea temp' }).click();
	expect((await seaPicture).ok()).toBe(true);
	await expect(key).toContainText('Sea temperature vs usual');
	await expect(key).toContainText('Land and sea ice');
	await expect(page.getByText(/^5 models · (in \d+ months|next month)$/)).toBeVisible();
	await views.getByRole('button', { name: 'Temp', exact: true }).click();
	await expect(key).toContainText('Temperature vs usual');

	// A tap: the area's weeks as the view shows them, and the opening week in words.
	const canvas = page.locator('.maplibregl-canvas');
	const panel = page.getByRole('dialog', { name: 'This spot', exact: true });
	const tap = () =>
		expect(async () => {
			const box = (await canvas.boundingBox())!;
			await page.mouse.click(box.x + box.width / 2, box.y + box.height * 0.4);
			await expect(panel).toBeVisible({ timeout: 1500 });
		}).toPass({ timeout: 20_000 });
	await tap();
	await expect(panel.getByText('Weeks ahead · ECMWF')).toBeVisible({ timeout: 15_000 });
	const weeks = panel.getByRole('list', { name: 'Weeks ahead', exact: true });
	// 5 or 6 weeks, by the weekday (as the slider above).
	await expect(weeks.getByRole('listitem').nth(4)).toBeVisible();
	expect([5, 6]).toContain(await weeks.getByRole('listitem').count());
	// The weeks' and months' captions both name the view.
	await expect(panel.getByText('Temp vs usual')).toHaveCount(2);
	await expect(weeks.getByRole('listitem').first()).toHaveText(/^([+−]\d+|0)°$/);
	// Snowfall's view, from the slider's buttons (under the panel on a phone).
	await panel.getByRole('button', { name: 'Close' }).click();
	await views.getByRole('button', { name: 'Snow', exact: true }).click();
	await tap();
	await expect(weeks.getByRole('listitem').first()).toHaveText(/^\d+%$/, { timeout: 15_000 });
	await expect(panel.getByText(/: Snowfall about \d+ % of usual · /)).toBeVisible();
	const months = panel.getByRole('list', { name: 'Months ahead', exact: true });
	await expect(months.getByRole('listitem')).toHaveCount(5);
	await expect(panel.getByText(/: 6 models: [+−]\d\.\d °C on average, /)).toBeVisible();
	expect(problems).toEqual([]);
});
