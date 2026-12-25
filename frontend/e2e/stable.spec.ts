// Nothing jumps (CLAUDE.md): switching what a page shows changes the content in place.
// Measured with bounding boxes at a small phone (360 px), a large one (412 px) and the
// desktop: the forecast chart across its metrics, ranges and cloud views; the map's
// bottom panel across every layer; the long range's views; the location page's cards
// across its elevations; Overview and Calendar as they load and across the elevations; the
// map panel from its skeleton to its numbers; and the Avalanche layer's controls and panel
// across its days, problems, runouts and empty states.
import { expect, test, type Page } from '@playwright/test';
import {
	avalancheGround,
	LON,
	openAvalanche,
	ROWS,
	rowLat,
	tapGround,
	type ZoneKind
} from './avalanche';
import { loaded, settle } from './settle';

/** The widths a phone project measures at (the desktop's own is 1280). */
const PHONES = [360, 412];

async function widths(page: Page, phone: boolean, run: (w: number) => Promise<void>) {
	if (!phone) return run(page.viewportSize()!.width);
	for (const w of PHONES) {
		await page.setViewportSize({ width: w, height: 800 });
		await run(w);
	}
}

/** Each selector's box in page coordinates (rounded), or null when it isn't there. */
const boxes = (page: Page, sels: string[]) =>
	page.evaluate((sels) => {
		return sels.map((s) => {
			const el = document.querySelector(s);
			if (!el) return null;
			const b = el.getBoundingClientRect();
			return [b.x, b.y + scrollY, b.width, b.height].map(Math.round);
		});
	}, sels);

/** What's wrong with the legend over the forecast's plot: two entries that touch, one past
 *  its row's edge, or "Less certain" away from the right edge. */
const legendFits = (page: Page) =>
	page.evaluate(() => {
		const bad: string[] = [];
		for (const row of ['.fc .key', '.fc .legend']) {
			const r = document.querySelector(row)!.getBoundingClientRect();
			const items = [...document.querySelectorAll(`${row} :is(.name, .viewseg, .mark)`)]
				.map((el) => ({ t: el.textContent!.trim(), b: el.getBoundingClientRect() }))
				// A shade with no room is on a second line, out of sight.
				.filter(({ b }) => b.top < r.bottom - 1)
				.sort((a, b) => a.b.left - b.b.left);
			items.forEach(({ t, b }, i) => {
				if (b.left < r.left - 1 || b.right > r.right + 8.5) bad.push(`${t} past the edge`);
				if (i && b.left < items[i - 1].b.right + 3) bad.push(`${items[i - 1].t} touches ${t}`);
				if (t === 'Less certain' && i < items.length - 1) bad.push('Less certain not last');
			});
		}
		return bad;
	});

test('the forecast chart holds still across its metrics, ranges and cloud views', async ({
	page
}, info) => {
	// Every metric, range and view, and with a second metric: on a phone, at two widths.
	test.setTimeout(300_000);
	const phone = info.project.name === 'phone';
	await page.goto('/location/crystal', { waitUntil: 'networkidle' });
	await expect(page.locator('.fc .plotrow')).toBeVisible({ timeout: 15_000 });
	const SELS = [
		'.fc .cards',
		'.fc .key',
		'.fc .plotrow',
		'.fc .plot',
		'.fc .yaxis.right',
		'.fc .xaxis',
		'.fc .legend',
		'.fc .tl',
		'[role="table"][aria-label="Day by day"]'
	];
	await widths(page, phone, async (w) => {
		await page.waitForTimeout(300);
		const metrics = page.getByRole('group', { name: 'Chart metric' }).getByRole('button');
		const ranges = page
			.locator('.fc')
			.getByRole('group', { name: 'Time range' })
			.getByRole('button');
		/** The first metric and range, for the next width. */
		const back = async () => {
			await metrics.first().click();
			await ranges.first().click();
		};
		let first: (number[] | null)[] | null = null;
		const seen: string[] = [];
		const check = async (what: string) => {
			await settle(page);
			const b = await boxes(page, SELS);
			if (!first) first = b;
			else expect(b, `${w}px, ${what} (after ${seen.at(-1)})`).toEqual(first);
			seen.push(what);
			expect(await legendFits(page), `${w}px, ${what}`).toEqual([]);
		};
		for (let m = 0; m < (await metrics.count()); m++) {
			await metrics.nth(m).click();
			const name = (await metrics.nth(m).locator('.mtxt.long').textContent())?.trim();
			for (let r = 0; r < (await ranges.count()); r++) {
				await ranges.nth(r).click();
				await check(`${name} · ${await ranges.nth(r).getAttribute('aria-label')}`);
			}
			const views = page.getByRole('group', { name: 'Cloud view' }).getByRole('button');
			for (let v = 0; v < (await views.count()); v++) {
				await views.nth(v).click();
				await check(`${name} · ${await views.nth(v).textContent()}`);
			}
		}
		// A second metric on the right-hand scale (Shift+Enter on its card, as a drop onto
		// the plot does) moves nothing either: every metric with one or two, on the longest
		// range (the narrowest phone, where room is tightest, stands for the others).
		if (phone && w !== PHONES[0]) return back();
		const n = await metrics.count();
		for (let m = 0; m < n; m++) {
			await metrics.nth(m).click();
			const name = (await metrics.nth(m).locator('.mtxt.long').textContent())?.trim();
			for (const o of [0, 4].filter((o) => o !== m)) {
				await metrics.nth(o).press('Shift+Enter');
				const on = (await metrics.nth(o).locator('.mtxt.long').textContent())?.trim();
				// The top number (inside a phone's plot, the scale's zero is left out).
				await expect(page.locator('.fc .yaxis.right.ovaxis span').last()).toBeVisible();
				await ranges.last().click();
				await check(`${name} + ${on} · ${await ranges.last().getAttribute('aria-label')}`);
			}
			await page.locator('.fc .mcard.ov').click();
		}
		await back();
	});
});

const LAYERS = [
	'radar',
	'totals',
	'snowlevel',
	'temp',
	'wind',
	'depth',
	'snowfall',
	'clouds',
	'pressure',
	'longrange'
];

test("the map's panel and tabs keep their place and size on every layer", async ({
	page
}, info) => {
	// A dozen loads of the map, each measured at every width.
	test.setTimeout(180_000);
	const panel = page.getByRole('region', { name: 'Precipitation' });
	const tabs = page.getByRole('group', { name: 'Map controls' }).getByRole('button');
	/** By width: where the panel (top and height) and the tabs are on the first layer. */
	const panels: Record<number, number[]> = {};
	const rows: Record<number, number[][]> = {};
	for (const [layer, path] of [
		...LAYERS.map((l) => [l, '/map']),
		// Zoomed in on a location, the temperature's freezing height fills its slot.
		['temp zoomed in', '/map?loc=crystal'],
		['off', '/map']
	]) {
		await page.addInitScript((l) => localStorage.setItem('sw.mapWeather', l.split(' ')[0]), layer);
		await page.goto(path, { waitUntil: 'networkidle' });
		await expect(tabs.first()).toBeVisible({ timeout: 15_000 });
		await widths(page, info.project.name === 'phone', async (w) => {
			if (layer !== 'off') {
				await expect(panel).toBeVisible({ timeout: 15_000 });
				await settle(page);
				const b = (await panel.boundingBox())!;
				const at = [b.y, b.height].map(Math.round);
				expect(at, `${w}px: ${layer}'s panel against radar's`).toEqual((panels[w] ??= at));
				// The key is in the panel, not on a card over the map; only the long range's
				// pops up a full one.
				await expect(panel.locator('.foot .key').first(), layer).toBeVisible();
				await expect(page.getByRole('region', { name: /^Legend, / }), layer).toHaveCount(0);
				await expect(panel.locator('.keybtn'), layer).toHaveCount(layer === 'longrange' ? 1 : 0);
			}
			await settle(page);
			const row: number[][] = [];
			for (const tab of await tabs.all()) {
				const b = (await tab.boundingBox())!;
				row.push([b.x, b.y, b.width, b.height].map(Math.round));
			}
			expect(row, `${w}px: ${layer}'s tabs against radar's`).toEqual((rows[w] ??= row));
		});
	}
});

test('the long range views are 24 px buttons, every one reachable', async ({ page }, info) => {
	await page.addInitScript(() => localStorage.setItem('sw.mapWeather', 'longrange'));
	await page.goto('/map', { waitUntil: 'networkidle' });
	const views = page.getByRole('group', { name: 'Long range view' });
	await expect(views).toBeVisible({ timeout: 15_000 });
	await widths(page, info.project.name === 'phone', async (w) => {
		const buttons = views.getByRole('button');
		await expect(buttons).toHaveCount(6);
		for (let i = 0; i < 6; i++) {
			const b = buttons.nth(i);
			await b.scrollIntoViewIfNeeded();
			const box = (await b.boundingBox())!;
			const group = (await views.boundingBox())!;
			expect(box.height, `${w}px: ${await b.textContent()}`).toBeGreaterThanOrEqual(24);
			// Scrolled to, it shows whole within the row.
			expect(box.x).toBeGreaterThanOrEqual(group.x - 0.5);
			expect(box.x + box.width).toBeLessThanOrEqual(group.x + group.width + 0.5);
		}
		// Each view's key takes the same slot: the panel and its key row hold still.
		const panel = page.getByRole('region', { name: 'Precipitation' });
		const seen: Record<string, number[]> = {};
		for (let i = 0; i < 6; i++) {
			const b = buttons.nth(i);
			await b.scrollIntoViewIfNeeded();
			await b.click();
			await expect(panel.getByLabel(/^Key, /)).toBeVisible();
			const p = (await panel.boundingBox())!;
			const foot = (await boxes(page, ['.controls .foot']))[0]!;
			seen[(await b.textContent())!.trim()] = [p.y, p.height, foot[1], foot[3]].map(Math.round);
		}
		const first = Object.values(seen)[0];
		for (const [view, got] of Object.entries(seen)) expect(got, `${w}px: ${view}`).toEqual(first);
	});
});

test("zoomed out on the globe the pins don't pile up", async ({ page }, info) => {
	test.skip(info.project.name !== 'desktop', 'the zoom buttons');
	test.slow();
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.goto('/map', { waitUntil: 'networkidle' });
	const pins = () =>
		page.evaluate(() =>
			[...document.querySelectorAll<HTMLElement>('.snowpin')].map((e) => {
				const b = e.getBoundingClientRect();
				return {
					x: b.x + b.width / 2,
					y: b.y + b.height / 2,
					shown: getComputedStyle(e).visibility !== 'hidden',
					more: e.dataset.more ?? ''
				};
			})
		);
	await expect(page.locator('.snowpin').first()).toBeVisible({ timeout: 15_000 });
	const count = (await pins()).length;
	const out = page.getByRole('button', { name: 'Zoom out', exact: true });
	for (let i = 0; i < 20 && (await out.isEnabled()); i++) {
		await out.click();
		await page.waitForTimeout(250);
	}
	await page.waitForTimeout(500);
	const far = await pins();
	const shown = far.filter((p) => p.shown);
	// No two shown pins overlap (a pin is 34 px across).
	for (let i = 0; i < shown.length; i++)
		for (let j = i + 1; j < shown.length; j++)
			expect(Math.hypot(shown[i].x - shown[j].x, shown[i].y - shown[j].y)).toBeGreaterThanOrEqual(
				34
			);
	// Every pin is shown or counted on the one over its pile.
	const counted = shown.reduce((n, p) => n + 1 + (p.more ? Number(p.more.slice(1)) : 0), 0);
	expect(counted).toBe(count);
	if (count > 1) expect(shown.length).toBeLessThan(count);
	// Back in on the flat map, every pin shows again.
	const zin = page.getByRole('button', { name: 'Zoom in', exact: true });
	for (let i = 0; i < 4; i++) {
		await zin.click();
		await page.waitForTimeout(250);
	}
	await page.waitForTimeout(500);
	expect((await pins()).every((p) => p.shown && !p.more)).toBe(true);
});

test("the location's cards keep their size at every elevation", async ({ page }, info) => {
	await page.goto('/location/crystal', { waitUntil: 'networkidle' });
	const SELS = ['section.outlook', '[role="table"][aria-label="Day by day"]'];
	await widths(page, info.project.name === 'phone', async (w) => {
		const elev = page
			.getByRole('group', { name: /^Elevation/ })
			.first()
			.getByRole('button');
		await expect(elev.first()).toBeVisible({ timeout: 15_000 });
		const heights: Record<string, number[]> = {};
		for (let i = 0; i < (await elev.count()); i++) {
			await elev.nth(i).click();
			await settle(page);
			heights[(await elev.nth(i).textContent())!.trim()] = (await boxes(page, SELS)).map(
				(b) => b?.[3] ?? -1
			);
		}
		const all = Object.values(heights);
		for (const [band, h] of Object.entries(heights)) expect(h, `${w}px: ${band}`).toEqual(all[0]);
	});
	// The Confidence tab's reads, the same way.
	await page.getByRole('tab', { name: 'Confidence' }).click();
	const card = page.locator('section[aria-labelledby="conf-h"]');
	await expect(card).toBeVisible();
	const elev = page
		.getByRole('group', { name: /^Elevation/ })
		.first()
		.getByRole('button');
	const hs: number[] = [];
	for (let i = 0; i < (await elev.count()); i++) {
		await elev.nth(i).click();
		await settle(page);
		hs.push(Math.round((await card.boundingBox())!.height));
	}
	expect(new Set(hs).size, `Confidence card heights ${hs}`).toBe(1);
});

test('the map panel keeps its rows where the loading skeleton put them', async ({ page }, info) => {
	test.slow();
	// Hold the point's weather back, to measure the skeleton before it arrives.
	let release: () => void = () => {};
	const held = new Promise<void>((r) => (release = r));
	await page.route('**/api/map/point**', async (route) => {
		await held;
		await route.continue();
	});
	await page.addInitScript(() => localStorage.setItem('sw.mapWeather', 'longrange'));
	await page.goto('/map?loc=crystal', { waitUntil: 'networkidle' });
	// The popup's own button (the long range's key box can sit over it on a phone).
	const close = page.getByRole('button', { name: 'Close popup' });
	await close.dispatchEvent('click', undefined, { timeout: 15_000 });
	await expect(close).toHaveCount(0);
	const panel = page.getByRole('dialog', { name: 'This spot', exact: true });
	const canvas = page.locator('.maplibregl-canvas');
	await expect(async () => {
		const box = (await canvas.boundingBox())!;
		await page.mouse.click(box.x + box.width * 0.3, box.y + box.height * 0.6);
		await expect(panel).toBeVisible({ timeout: 1500 });
	}).toPass({ timeout: 20_000 });
	// With the long range on, its weeks come first, in their own section.
	const long = panel.getByRole('region', { name: 'Long range' });
	const section = panel.getByRole('region', { name: 'Snow and weather' });
	const rows = async () =>
		panel.evaluate((el) => {
			const top = el.getBoundingClientRect().top;
			const at = (s: string) => {
				const e = el.querySelector(s);
				return e ? Math.round(e.getBoundingClientRect().top - top) : null;
			};
			return {
				weeks: at('[aria-label="Long range"] .weeks'),
				terrain: at('[aria-label="Terrain"]'),
				stats: at('[aria-label="Snow and weather"] .mp-stats')
			};
		});
	await expect(section.locator('[aria-busy="true"]')).toBeVisible();
	await settle(page);
	const before = await rows();
	// The weeks ahead have their row while loading, at the top.
	expect(before.weeks, info.project.name).not.toBeNull();
	expect(before.weeks!, info.project.name).toBeLessThan(before.terrain!);
	release();
	await expect(section.locator('[aria-busy="true"]')).toHaveCount(0, { timeout: 15_000 });
	await expect(long.getByRole('list', { name: 'Weeks ahead' })).toBeVisible();
	await settle(page);
	// The weeks, the terrain and the snow figures stay where the skeleton had them.
	expect(await rows(), info.project.name).toEqual(before);
});

/** Each part's top and height, or null when it isn't there. */
const places = (page: Page, sels: string[]) =>
	page.evaluate(
		(sels) =>
			sels.map((s) => {
				const e = document.querySelector(s);
				if (!e) return null;
				const b = e.getBoundingClientRect();
				return { part: s, top: b.top + scrollY, height: b.height };
			}),
		sels
	);
type Places = Awaited<ReturnType<typeof places>>;

/** The parts of a page (`real`, in order) are where its loading shape had them, to the pixel. */
function expectStill(shape: Places, real: Places, what: string) {
	const px = (at: Places) => at.map((p) => p && [p.top, p.height]);
	const moved = real.map((r, i) => {
		const s = shape[i];
		if (!r || !s) return `${r ? 'no shape for' : 'missing:'} ${r?.part ?? s?.part ?? i}`;
		const [top, height] = [r.top - s.top, r.height - s.height];
		return Math.abs(top) < 1 && Math.abs(height) < 1 ? null : `${r.part} by ${top}, ${height}`;
	});
	expect(moved.filter(Boolean), `${what}: ${JSON.stringify([px(shape), px(real)])}`).toEqual([]);
}

/** A forecast page's parts, in order: header, tools, chart and (wide) outlook. */
const formOf = (phone: boolean) =>
	phone
		? {
				shape: ['.ls-head', '.ls-row', '.ls-tabs', '.ls-chart'],
				real: ['.mhead', '.mrow', '[role="tablist"]', '.chartcard']
			}
		: {
				shape: ['.ls-lhead', '.ls-tools', '.ls-chart', '.ls-outlook'],
				real: ['.lhead', '.ltools', '.chartcard', '.card.outlook']
			};

test("a spot's page lands where its loading shape put it", async ({ page }, info) => {
	test.slow();
	// Hold the forecast back, to measure the shape before it arrives.
	let release: () => void = () => {};
	const held = new Promise<void>((r) => (release = r));
	await page.route('**/api/spot?**', async (route) => {
		await held;
		await route.continue();
	});
	const { shape, real } = formOf(info.project.name === 'phone');
	await page.goto('/spot?lat=47.0&lon=-121.0');
	await expect(page.locator('main .locskel')).toBeVisible({ timeout: 15_000 });
	// app.html's first paint has gone once the app is up.
	await expect(page.locator('#boot')).toHaveCount(0);
	// No settling: the shape is still from its first frame (its cards don't rise in).
	const before = await places(page, shape);
	release();
	await expect(page.getByRole('tab', { name: 'Forecast' })).toBeVisible({ timeout: 60_000 });
	await settle(page);
	expectStill(before, await places(page, real), info.project.name);
});

test.describe('on the next visit', () => {
	// The answers are held back on their way, which a service worker would hide.
	test.use({ serviceWorkers: 'block' });

	test('Overview, Calendar and a location load without moving', async ({ page }, info) => {
		const phone = info.project.name === 'phone';
		const list = [
			'.head',
			'.storms',
			'.listcard',
			'.list > li:first-child',
			'.list > li:last-child'
		];
		const days = phone
			? ['.mstorms', '.mgrid', '.mrows > li:first-child', '.mrows > li:last-child']
			: ['.storms', '.gridcard', '.cal tbody tr:first-child', '.cal tbody tr:last-child'];
		const place = formOf(phone);
		const PAGES: [string, string, string[], string[]][] = [
			['/', '**/api/overview', list, list],
			['/calendar', '**/api/overview', days, days],
			// Backcountry: its avalanche line stands above the chart on a wide screen.
			['/location/rainy', '**/api/locations/rainy', place.shape, place.real]
		];
		// Any page keeps the locations' names for the next visit.
		await page.goto('/settings');
		await expect
			.poll(() => page.evaluate(() => localStorage.getItem('sw.places')))
			.toContain('rainy');
		for (const [path, api, shape, real] of PAGES) {
			let release: () => void = () => {};
			const held = new Promise<void>((r) => (release = r));
			await page.route(api, async (route) => {
				await held;
				await route.continue();
			});
			await page.goto(path);
			await expect(page.locator('main [aria-busy="true"]')).toBeVisible();
			await settle(page);
			const before = await places(page, shape);
			release();
			await loaded(page);
			await settle(page);
			const after = await places(page, real);
			expectStill(before, after, path);
			await page.unroute(api);

			// Nor at another elevation: here the bases have one storm ahead, the summits five.
			const elevation = page.getByRole('button', { name: /^Elevation:/ });
			if (!(await elevation.count())) continue;
			const storms: number[] = [];
			for (const at of ['Summit', 'Base', 'Mid']) {
				await elevation.click();
				await expect(elevation).toHaveAccessibleName(`Elevation: ${at}. Change.`);
				await settle(page);
				expectStill(after, await places(page, real), `${path}, ${at}`);
				storms.push(await page.locator('main :is(.storms, .mstorms) button').count());
			}
			expect(storms[1], `storms on ${path}: ${storms}`).toBeLessThan(storms[0]);
		}
	});
});

test.describe('the Avalanche layer', () => {
	// Its zones change from load to load here, so nothing may answer from an earlier one.
	test.use({ serviceWorkers: 'block' });

	test('the Avalanche controls hold still, whatever they show', async ({ page, context }, info) => {
		test.setTimeout(180_000);
		let kind: ZoneKind = 'rated';
		await avalancheGround(context, () => kind);
		const ROOT = 'section[aria-label="Avalanche"].avy';
		const SELS = [
			ROOT,
			`${ROOT} .top`,
			`${ROOT} .bands`,
			`${ROOT} .lvl`,
			`${ROOT} .picks`,
			`${ROOT} .key`,
			`${ROOT} .status`,
			`${ROOT} .days`,
			`${ROOT} .runs`,
			'.dock'
		];
		// The parts only a rated day has.
		const RATED = [`${ROOT} .zone`, `${ROOT} .probs`];
		const controls = page.locator(ROOT);
		await widths(page, info.project.name === 'phone', async (w) => {
			let first: (number[] | null)[] | null = null;
			let rated: (number[] | null)[] | null = null;
			const check = async (what: string, full: boolean) => {
				await settle(page);
				const b = await boxes(page, SELS);
				first ??= b;
				expect(b, `${w}px: ${what}`).toEqual(first);
				if (!full) return;
				const r = await boxes(page, RATED);
				rated ??= r;
				expect(r, `${w}px: ${what}, zone, ratings and problems`).toEqual(rated);
			};
			const states = [
				['rated', 12.5],
				['none', 12.5],
				['rated', 9],
				['one problem', 12.5],
				['one day', 12.5],
				['expired', 12.5]
			] as const;
			// Every state at the narrowest phone; the fullest and the emptiest at the larger.
			for (const [k, zoom] of w === PHONES[1] ? states.slice(0, 2) : states) {
				kind = k;
				await openAvalanche(page, ROWS.face, zoom);
				await expect(controls).toBeVisible({ timeout: 15_000 });
				// Before the zones are in, too.
				await check('loading', false);
				await expect(controls.locator(k === 'none' ? '.why' : '.zone')).toBeVisible();
				await check(`${k} at ${zoom}`, k === 'rated' || k === 'one day');
				// Its own button in the row below isn't cut off.
				const row = page.getByRole('group', { name: 'Terrain type' });
				const [box, chosen] = await Promise.all([
					row.boundingBox(),
					row.locator('[aria-pressed="true"]').boundingBox()
				]);
				expect(chosen!.x, `${w}px: the chosen type`).toBeGreaterThanOrEqual(box!.x);
				expect(chosen!.x + chosen!.width).toBeLessThanOrEqual(box!.x + box!.width);
				if (k !== 'rated') continue;
				for (const day of ['Tomorrow', 'Today']) {
					await controls.getByRole('button', { name: day }).click();
					const probs = controls.getByRole('group', { name: 'Problem' }).getByRole('button');
					for (let i = (await probs.count()) - 1; i >= 0; i--) {
						await probs.nth(i).click();
						await check(`${zoom}, ${day}, ${await probs.nth(i).textContent()}`, true);
					}
				}
				for (const on of ['off', 'on']) {
					await controls.getByRole('switch', { name: 'Runouts' }).click();
					await check(`${zoom}, runouts ${on}`, true);
				}
			}
		});
	});

	test("the spot panel's avalanche rows keep their places from spot to spot", async ({
		page,
		context
	}, info) => {
		test.setTimeout(180_000);
		await avalancheGround(context, () => 'rated');
		const section = page
			.getByRole('dialog', { name: 'This spot', exact: true })
			.getByRole('region', { name: 'Avalanche' });
		await widths(page, info.project.name === 'phone', async (w) => {
			let first: number[] | null = null;
			for (const [where, row] of Object.entries(ROWS)) {
				await tapGround(page, row);
				await section.locator('summary').dispatchEvent('click');
				const read = () =>
					section.evaluate((el) => {
						const top = el.getBoundingClientRect().top;
						return [...el.querySelectorAll('dl > div, details, details p')].flatMap((e) => {
							const b = e.getBoundingClientRect();
							return [b.top - top, b.height];
						});
					});
				await expect(section.locator('dl')).not.toContainText('…', { timeout: 15_000 });
				await settle(page);
				const got = await read();
				first ??= got;
				const off = got.map((v, k) => Math.abs(v - first![k]));
				expect(got.length, `${w}px: ${where}`).toBe(first.length);
				// Within a pixel: rows fall on fractions of one.
				expect(Math.max(...off), `${w}px: ${where} ${got} against ${first}`).toBeLessThan(1);
			}
		});
	});

	test('Measure keeps its size while the avalanche terrain comes in', async ({
		page,
		context
	}, info) => {
		test.slow();
		await avalancheGround(context, () => 'rated');
		const gpx = `<gpx><trk><trkseg>${[ROWS.clear, ROWS.foot, ROWS.face]
			.map((r) => `<trkpt lat="${rowLat(r)}" lon="${LON}"/>`)
			.join('')}</trkseg></trk></gpx>`;
		await widths(page, info.project.name === 'phone', async (w) => {
			// Hold the zones back: the line is measured, its avalanche terrain not yet known.
			let release: () => void = () => {};
			const held = new Promise<void>((r) => (release = r));
			await page.route('**/api/avalanche/zones.geojson', async (route) => {
				await held;
				await route.fallback();
			});
			await openAvalanche(page, ROWS.face);
			const fold = page.getByRole('button', { name: 'Map buttons' });
			if (await fold.isVisible()) await fold.click();
			const more = page.getByRole('button', { name: 'More map tools' });
			if (await more.isVisible()) await more.click();
			await page.getByRole('button', { name: 'Measure' }).click();
			const panel = page.getByRole('region', { name: 'Measure' });
			await panel.locator('input[type="file"]').setInputFiles({
				name: 'line.gpx',
				mimeType: 'application/gpx+xml',
				buffer: Buffer.from(gpx)
			});
			const cell = panel.locator('.stats > div', { hasText: 'Start zones' }).locator('dd');
			await expect(cell).toHaveText(/–\s+·\s+–/, { timeout: 15_000 });
			await settle(page);
			const SELS = ['.measure', '.measure .stats', '.measure .stats > div:last-child', '.profile'];
			const before = await boxes(page, SELS);
			release();
			await expect(cell).toHaveText(/\d (ft|mi) ·\s+[\d.,]+ (ft|mi)/, { timeout: 15_000 });
			await settle(page);
			expect(await boxes(page, SELS), `${w}px`).toEqual(before);
		});
	});
});
