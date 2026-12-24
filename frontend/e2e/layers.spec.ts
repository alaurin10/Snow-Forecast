// Milestone 4 (docs/APP-NOTES-PLAN.md): the Layers sheet fits a small phone without
// scrolling and its tiles never move when chosen; on desktop it can be pinned open; on
// phones one control at the foot of the map is open at a time; and the forecast chart
// opens full screen on phones.
import { expect, test } from '@playwright/test';
import { settle } from './settle';

test('Layers fits a small phone without scrolling, and its tiles keep their place', async ({
	browser
}) => {
	const ctx = await browser.newContext({ viewport: { width: 375, height: 667 }, hasTouch: true });
	const page = await ctx.newPage();
	await page.goto('/map', { waitUntil: 'networkidle' });
	await page.getByRole('button', { name: 'Layers' }).click();
	const sheet = page.getByRole('dialog', { name: 'Map layers' });
	await expect(sheet).toBeVisible();
	const body = sheet.locator('.body');
	const { sh, ch } = await body.evaluate((b) => ({ sh: b.scrollHeight, ch: b.clientHeight }));
	expect(sh).toBeLessThanOrEqual(ch + 1);
	// "None" comes first in Weather and Terrain.
	for (const group of ['Weather', 'Terrain overlay'])
		await expect(sheet.getByRole('group', { name: group }).getByRole('button').first()).toHaveText(
			'None'
		);

	// Choosing tiles moves nothing.
	const tiles = sheet.getByRole('group', { name: 'Weather' }).getByRole('button');
	await settle(page);
	const before = await tiles.evaluateAll((els) =>
		els.map((e) => e.getBoundingClientRect()).map((r) => [r.x, r.y, r.width, r.height].join())
	);
	await sheet.getByRole('button', { name: 'Snow total' }).click();
	await sheet.getByRole('button', { name: 'Observed snow' }).click();
	await sheet.getByRole('button', { name: 'Glaciers and cliffs' }).click();
	await settle(page);
	const after = await tiles.evaluateAll((els) =>
		els.map((e) => e.getBoundingClientRect()).map((r) => [r.x, r.y, r.width, r.height].join())
	);
	expect(after).toEqual(before);
	await expect(sheet.getByRole('button', { name: 'Observed snow' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);

	// A section's (i) says what the chosen option is.
	await sheet.getByRole('button', { name: 'About the weather layers' }).click();
	await expect(sheet).toContainText('Snow that fell, analysed from reports and radar');
	await ctx.close();
});

for (const width of [320, 375]) {
	test(`no Layers label is cut short at ${width} px`, async ({ browser }, info) => {
		test.skip(info.project.name !== 'phone', 'one run is enough');
		const ctx = await browser.newContext({ viewport: { width, height: 700 }, hasTouch: true });
		const page = await ctx.newPage();
		await page.addInitScript(() => localStorage.setItem('sw.mapFeatures', 'ates'));
		await page.goto('/map', { waitUntil: 'networkidle' });
		await page.getByRole('button', { name: 'Layers' }).click();
		const sheet = page.getByRole('dialog', { name: 'Map layers' });
		await expect(sheet).toBeVisible();
		const cut = await sheet.locator('.mp-tiles button > span').evaluateAll((spans) =>
			spans
				.filter((s) => {
					const b = s.parentElement!.getBoundingClientRect();
					const r = s.getBoundingClientRect();
					// Wider than its text box, or spilling out of its tile.
					return (
						s.scrollWidth > s.clientWidth + 1 ||
						r.left < b.left - 0.5 ||
						r.right > b.right + 0.5 ||
						r.top < b.top - 0.5 ||
						r.bottom > b.bottom + 0.5
					);
				})
				.map((s) => s.textContent)
		);
		expect(cut).toEqual([]);
		await ctx.close();
	});
}

test('the dock always has Terrain and Weather, and None turns either off from there', async ({
	page
}) => {
	// A map and many steps: slow on a busy machine.
	test.slow();
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapOverlay', 'none');
		localStorage.setItem('sw.mapWeather', 'radar');
	});
	await page.goto('/map', { waitUntil: 'networkidle' });
	const tabs = page.getByRole('group', { name: 'Map controls' });
	const terrain = tabs.getByRole('button', { name: /^Terrain: / });
	const weather = tabs.getByRole('button', { name: /^Weather: / });
	// A folded tab says what it shows; the open one names its control, and its choice is
	// raised in its row of types just above (so the tab doesn't say it twice).
	await expect(terrain).toContainText('Off');
	await expect(weather).toHaveText(/^\s*Weather\s*$/, { useInnerText: true });
	// Weather: its types, None first; None turns it off and the tab stays.
	const wtypes = page.getByRole('group', { name: 'Weather type' });
	await expect(wtypes.getByRole('button', { name: 'Radar & forecast' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await expect(wtypes.getByRole('button').first()).toHaveText('None');
	await wtypes.getByRole('button', { name: 'No weather layer' }).click();
	await expect(weather).toHaveAttribute('aria-label', 'Weather: off');
	await expect(page.getByRole('region', { name: 'Precipitation' })).toHaveCount(0);
	await expect(weather).toBeVisible();
	// Terrain: pick a type there; its tab says so.
	await terrain.click();
	const ttypes = page.getByRole('group', { name: 'Terrain type' });
	await ttypes.getByRole('button', { name: 'Elevation bands' }).click();
	await expect(terrain).toHaveAttribute('aria-label', /^Terrain: Elevation bands/);
	expect(await page.evaluate(() => localStorage.getItem('sw.mapOverlay'))).toBe('bands');
	// Back on: the weather's controls return under its types, and Terrain, folded, says
	// what it shows.
	await weather.click();
	await expect(terrain).toContainText('Elevation');
	await wtypes.getByRole('button', { name: 'Snow total' }).click();
	await expect(page.getByRole('region', { name: 'Precipitation' })).toBeVisible();
	// Folded: just the row of tabs.
	await weather.click();
	await expect(wtypes).toHaveCount(0);
	expect((await page.locator('.dock').boundingBox())!.height).toBeLessThan(50);
});

test('phones: one row of tabs at the foot of the map, at most one control open over it', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'phone', 'the dock folds on phones');
	// A map, a reload and many steps: slow on a busy machine.
	test.slow();
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapBase', 'recent');
		localStorage.setItem('sw.mapOverlay', 'sun');
		localStorage.setItem('sw.mapWeather', 'radar');
	});
	await page.goto('/map?loc=rainy', { waitUntil: 'networkidle' });
	const tabs = page.getByRole('group', { name: 'Map controls' });
	await expect(tabs.getByRole('button')).toHaveCount(3);
	// Weather (the last) is open; the others aren't drawn.
	await expect(tabs.getByRole('button', { name: /^Weather: / })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await expect(page.getByRole('region', { name: 'Precipitation' })).toBeVisible();
	await expect(page.getByRole('region', { name: 'Recent satellite' })).toHaveCount(0);
	// Another tab: that one instead.
	await tabs.getByRole('button', { name: /^Base: / }).click();
	const sat = page.getByRole('region', { name: 'Recent satellite' });
	await expect(sat).toBeVisible();
	await expect(page.getByRole('region', { name: 'Precipitation' })).toHaveCount(0);
	// The satellite controls are one row, with the long story behind (i).
	await expect(sat.getByRole('button', { name: 'About this view' })).toBeVisible();
	expect((await sat.boundingBox())!.height).toBeLessThan(60);
	// The open tab again: everything folded, just the row of tabs over the map.
	await expect(page.getByRole('group', { name: 'Base map type' })).toBeVisible();
	await tabs.getByRole('button', { name: /^Base: / }).click();
	await expect(sat).toHaveCount(0);
	await expect(tabs.getByRole('button', { pressed: true })).toHaveCount(0);
	const dock = (await page.locator('.dock').boundingBox())!;
	expect(dock.height).toBeLessThan(50);
});

test('phones: the forecast chart opens truly full screen, with an "All" view, and Escape closes it', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'phone', 'full screen is for phones and tablets');
	// The owner's case: the timeline switched off in the page.
	await page.addInitScript(() => localStorage.setItem('sw.showTimeline', 'off'));
	await page.goto('/location/whistler', { waitUntil: 'networkidle' });
	await page.getByRole('button', { name: 'Full screen chart' }).click();
	const full = page.getByRole('dialog', { name: 'Forecast chart, full screen' });
	await expect(full).toBeVisible();
	// The whole window (not trapped in the page's card), and nothing to scroll.
	const vp = page.viewportSize()!;
	await settle(page);
	const box = (await page.locator('.fsx').boundingBox())!;
	expect(box).toMatchObject({ x: 0, y: 0, width: vp.width, height: vp.height });
	const { sh, ch } = await full.evaluate((e) => ({ sh: e.scrollHeight, ch: e.clientHeight }));
	expect(sh).toBeLessThanOrEqual(ch + 1);
	const plot = full.locator('.plot');
	expect(await plot.evaluate((e) => getComputedStyle(e).touchAction)).toBe('none');
	expect((await plot.boundingBox())!.height).toBeGreaterThan(250);
	await expect(full.getByRole('group', { name: 'Chart metric' })).toBeVisible();
	await expect(full.getByRole('slider', { name: 'Days the chart shows' })).toBeVisible();
	// Clear of the edges: room at the top, the controls at the foot above the corners.
	const bar = (await page.locator('.fsbar').boundingBox())!;
	expect(bar.y).toBeGreaterThanOrEqual(14);
	const range = page.locator('.fsfoot').getByRole('group', { name: 'Time range' });
	const rb = (await range.boundingBox())!;
	// On a tall phone they sit a little higher, nearer the thumb. No gap above them: the
	// controls are big (the metric cards with a line of detail) and the plot takes the rest.
	expect(vp.height - (rb.y + rb.height)).toBeGreaterThanOrEqual(vp.height >= 760 ? 30 : 20);
	const cards = (await full.getByRole('group', { name: 'Chart metric' }).boundingBox())!;
	const foot = (await page.locator('.fsfoot').boundingBox())!;
	expect(foot.y - (cards.y + cards.height)).toBeLessThan(30);
	expect(cards.height).toBeGreaterThanOrEqual(60);
	await expect(full.locator('.mcard').first().locator('.mone')).toBeVisible();
	expect(rb.height).toBeGreaterThanOrEqual(40);
	// The key row over the plot; no cloud and chance panel under it any more.
	await expect(full.locator('.key').first()).toContainText('Total in');
	await expect(full.locator('.lplot')).toHaveCount(0);

	// All: every measure, six lanes on one time axis; reading one reads them all.
	await page.getByRole('button', { name: 'All', exact: true }).click();
	const lanes = full.locator('.fc.lane:not(.tlonly)');
	await expect(lanes).toHaveCount(6);
	await expect(full.locator('.lanehead:visible')).toHaveCount(6);
	for (const name of ['Cloud', 'Snow ratio'])
		await expect(full.locator('.lanehead:visible', { hasText: name })).toHaveCount(1);
	const time = full.locator('.ltime:visible');
	const before = await time.textContent();
	const wind = (await lanes.nth(2).locator('.plot').boundingBox())!;
	await page.mouse.move(wind.x + wind.width * 0.85, wind.y + wind.height / 2);
	await expect(time).not.toHaveText(before ?? '');
	expect(await full.evaluate((e) => e.scrollHeight <= e.clientHeight + 1)).toBe(true);

	await page.keyboard.press('Escape');
	await expect(full).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Full screen chart' })).toBeFocused();
});

test('phones: Layers and the compass beside the tab bar, the other buttons on Layers fold while a control is open', async ({
	page
}, info) => {
	// Many steps, each waiting for the map (a turn, an ease back to north, menus): about
	// 15 s on its own, past 30 s on a shared CI machine.
	test.slow();
	test.skip(info.project.name !== 'phone', 'the buttons move on phones and tablets');
	await page.goto('/map', { waitUntil: 'networkidle' });
	const vp = page.viewportSize()!;
	const layersBtn = page.getByRole('button', { name: 'Layers', exact: true });
	const locateBtn = page.getByRole('button', { name: 'Your location' });
	const tabsRow = page.getByRole('group', { name: 'Map controls' });
	const weather = tabsRow.getByRole('button', { name: /^Weather: / });
	// Everything folded: Layers level with the tab bar and centred in the gap beside it,
	// the compass across from it; the column on Layers, beside the row of tabs.
	if ((await weather.getAttribute('aria-pressed')) === 'true') await weather.click();
	await expect(weather).toHaveAttribute('aria-pressed', 'false');
	await page.waitForTimeout(500);
	const layers = (await layersBtn.boundingBox())!;
	const bar = (await page.locator('nav.tabbar').boundingBox())!;
	expect(layers.width).toBeGreaterThanOrEqual(46);
	expect(Math.abs(layers.y + layers.height / 2 - (bar.y + bar.height / 2))).toBeLessThan(3);
	expect(layers.x).toBeGreaterThan(bar.x + bar.width);
	const gapL = layers.x - (bar.x + bar.width);
	const gapR = vp.width - (layers.x + layers.width);
	expect(Math.abs(gapL - gapR)).toBeLessThan(4);
	const locate = (await locateBtn.boundingBox())!;
	const tabs = (await tabsRow.boundingBox())!;
	expect(Math.abs(locate.x - layers.x)).toBeLessThan(2);
	expect(locate.y + locate.height).toBeLessThanOrEqual(layers.y);
	expect(layers.y - (locate.y + locate.height)).toBeLessThan(12);
	expect(locate.x).toBeGreaterThanOrEqual(tabs.x + tabs.width);
	expect(locate.y).toBeLessThan(tabs.y + tabs.height);
	expect(locate.y + locate.height).toBeGreaterThan(tabs.y);
	// The compass mirrors Layers; MapLibre's own (and its zoom buttons: pinch, double tap)
	// gives way to it. Turned, it says so; a tap puts north up again.
	const compass = page.getByRole('button', { name: /^Compass: / });
	const cb = (await compass.boundingBox())!;
	expect(Math.abs(cb.y + cb.height / 2 - (bar.y + bar.height / 2))).toBeLessThan(3);
	expect(cb.x + cb.width).toBeLessThan(bar.x);
	expect(Math.abs(cb.x - (vp.width - (layers.x + layers.width)))).toBeLessThan(2);
	await expect(page.getByRole('button', { name: 'Zoom in' })).toBeHidden();
	await expect(page.locator('.maplibregl-ctrl-compass')).toBeHidden();
	await expect(compass).toHaveAttribute('aria-label', /facing north\./);
	await page.locator('.maplibregl-canvas').focus();
	// Shift+Arrow turns it 15° a press (each eases, so one at a time).
	for (let i = 0; i < 6; i++) {
		await page.keyboard.press('Shift+ArrowLeft');
		await page.waitForTimeout(350);
	}
	// About west; a busy machine may cut an ease short, so just not north any more.
	await expect(compass).not.toHaveAttribute('aria-label', /facing north\./);
	await compass.click();
	await expect(compass).toHaveAttribute('aria-label', /facing north\./);
	// The rarer tools behind More; a tap on the map closes it.
	await expect(page.getByRole('button', { name: 'Offline maps' })).toHaveCount(0);
	await page.getByRole('button', { name: 'More map tools' }).click();
	const menu = page.getByRole('group', { name: 'More map tools' });
	for (const name of ['Measure', 'Offline maps', 'About this map'])
		await expect(menu.getByRole('button', { name })).toBeVisible();
	// It opens upwards, clear of the row of tabs.
	const mb = (await menu.boundingBox())!;
	expect(mb.y + mb.height).toBeLessThanOrEqual((await tabsRow.boundingBox())!.y);
	await page.mouse.click(60, 200);
	await expect(menu).toHaveCount(0);
	// The weather's controls opened: the column folds into one button where Locate stood;
	// it fans the column out over them until folded again. Layers stays where it was.
	await weather.click();
	const panel = page.getByRole('group', { name: 'Weather type' });
	await expect(panel).toBeVisible();
	const fold = page.getByRole('button', { name: 'Map buttons' });
	await expect(locateBtn).toBeHidden();
	await expect(fold).toHaveAttribute('aria-expanded', 'false');
	const fb = (await fold.boundingBox())!;
	expect(Math.abs(fb.x - locate.x)).toBeLessThan(2);
	expect(Math.abs(fb.y - locate.y)).toBeLessThan(2);
	await fold.click();
	await expect(fold).toHaveAttribute('aria-expanded', 'true');
	await expect(locateBtn).toBeVisible();
	// (It slides up into place.)
	await expect
		.poll(async () => {
			const b = (await locateBtn.boundingBox())!;
			return b.y + b.height <= fb.y;
		})
		.toBe(true);
	// Its buttons don't fold it: 3D just changes the map.
	await page.getByRole('button', { name: '3D terrain' }).click();
	await expect(locateBtn).toBeVisible();
	await page.getByRole('button', { name: '3D terrain' }).click();
	await fold.click();
	await expect(locateBtn).toBeHidden();
	expect((await layersBtn.boundingBox())!.y).toBeCloseTo(layers.y, 0);
	// Folding the control brings the column back.
	await weather.click();
	await expect(fold).toHaveCount(0);
	await expect(locateBtn).toBeVisible();
	await weather.click();
	await expect(panel).toBeVisible();

	// Layers open: its button stays in reach, under the sheet, and closes it again.
	await layersBtn.click();
	const sheet = page.getByRole('dialog', { name: 'Map layers' });
	await expect(sheet).toBeVisible();
	await settle(page);
	const sb = (await sheet.boundingBox())!;
	expect(sb.y + sb.height).toBeLessThanOrEqual(layers.y);
	await layersBtn.click();
	await expect(sheet).toHaveCount(0);
});

test('phones: the buttons stay on Layers even beside a long row of tabs', async ({
	browser
}, info) => {
	test.skip(info.project.name !== 'phone', 'the buttons move on phones');
	// Three maps loaded in turn: slow on a busy machine.
	test.slow();
	// Satellite, Terrain Off, Weather Off: the longest folded row, which used to push the
	// buttons up above it, leaving a gap over Layers.
	for (const width of [360, 390, 430]) {
		const ctx = await browser.newContext({
			viewport: { width, height: 800 },
			isMobile: true,
			hasTouch: true
		});
		await ctx.addInitScript(() => {
			localStorage.setItem('sw.mapBase', 'satellite');
			localStorage.setItem('sw.mapOverlay', 'none');
			localStorage.setItem('sw.mapWeather', 'off');
			localStorage.setItem('sw.dockOpen', 'none');
		});
		const page = await ctx.newPage();
		await page.goto('/map', { waitUntil: 'networkidle' });
		const tabsRow = page.getByRole('group', { name: 'Map controls' });
		await expect(tabsRow.getByRole('button', { name: /^Base: Satellite/ })).toBeVisible();
		const layers = page.getByRole('button', { name: 'Layers', exact: true });
		const locate = page.getByRole('button', { name: 'Your location' });
		// The row may slide; wait for it to settle.
		await expect
			.poll(async () => {
				const t = (await tabsRow.boundingBox())!;
				const l = (await locate.boundingBox())!;
				return t.x + t.width <= l.x;
			})
			.toBe(true);
		const lb = (await layers.boundingBox())!;
		const cb = (await locate.boundingBox())!;
		// The column right on Layers, no gap.
		expect(Math.abs(cb.x - lb.x)).toBeLessThan(2);
		expect(lb.y - (cb.y + cb.height)).toBeLessThan(12);
		// Every tab in sight: none scrolled away, none off the screen.
		const row = await tabsRow.evaluate((el) => ({
			sw: el.scrollWidth,
			cw: el.clientWidth,
			left: el.getBoundingClientRect().left
		}));
		expect(row.sw).toBeLessThanOrEqual(row.cw + 1);
		expect(row.left).toBeGreaterThanOrEqual(0);
		await ctx.close();
	}
});

test('phones: the buttons stay open beside a control that leaves them clear', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'phone', 'the buttons move on phones');
	// Several widths, every control opened at each.
	test.slow();
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapBase', 'satellite');
		localStorage.setItem('sw.mapOverlay', 'none');
		localStorage.setItem('sw.mapWeather', 'off');
		localStorage.setItem('sw.dockOpen', 'none');
	});
	await page.setViewportSize({ width: 390, height: 800 });
	await page.goto('/map', { waitUntil: 'networkidle' });
	const tabsRow = page.getByRole('group', { name: 'Map controls' });
	const tab = (name: string) => tabsRow.getByRole('button', { name: new RegExp(`^${name}: `) });
	const locate = page.getByRole('button', { name: 'Your location' });
	const three = page.getByRole('button', { name: '3D terrain' });
	const more = page.getByRole('button', { name: 'More map tools' });
	const fold = page.getByRole('button', { name: 'Map buttons' });
	const places = async () => [
		await locate.boundingBox(),
		await three.boundingBox(),
		await more.boundingBox()
	];
	for (const width of [320, 360, 390, 430]) {
		await page.setViewportSize({ width, height: 800 });
		await settle(page);
		const before = await places();
		// Base's few types: the column stays just where it was, clear of them.
		await tab('Base').click();
		const types = page.getByRole('group', { name: 'Base map type' });
		await expect(types).toBeVisible();
		await settle(page);
		await expect(fold).toHaveCount(0);
		expect(await places(), `${width}px`).toEqual(before);
		const tb = (await types.boundingBox())!;
		expect(tb.x + tb.width).toBeLessThanOrEqual(before[0]!.x);
		// And they take taps, the control's row not in the way.
		await more.click();
		await expect(page.getByRole('group', { name: 'More map tools' })).toBeVisible();
		await more.click();
		await three.click({ trial: true });
		await locate.click({ trial: true });
		// The long rows would cover it: it folds, and comes back with Base.
		for (const name of ['Terrain', 'Weather']) {
			await tab(name).click();
			await expect(fold).toBeVisible();
			await expect(locate).toBeHidden();
			await tab('Base').click();
			await expect(fold).toHaveCount(0);
			await expect(locate).toBeVisible();
		}
		await tab('Base').click();
		await expect(types).toHaveCount(0);
	}
	// Recent's dates make Base a card as wide as the dock: folded.
	await tab('Base').click();
	await page
		.getByRole('group', { name: 'Base map type' })
		.getByRole('button', { name: /recent/i })
		.click();
	await expect(fold).toBeVisible();
	await expect(locate).toBeHidden();
});

test('phones: the row of tabs never moves or passes over the buttons as a choice changes', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'phone', 'the buttons move on phones');
	await page.setViewportSize({ width: 360, height: 800 });
	await page.addInitScript(() => {
		localStorage.setItem('sw.mapBase', 'satellite');
		localStorage.setItem('sw.mapOverlay', 'none');
		localStorage.setItem('sw.mapWeather', 'radar');
		localStorage.setItem('sw.dockOpen', 'none');
	});
	await page.goto('/map', { waitUntil: 'networkidle' });
	// What's painted, frame by frame: a rAF sample runs before the page's ResizeObserver
	// (which places the row), so in a frame where the row resizes, a sample from an observer
	// made after the page's (it runs after the page's and its microtasks) replaces it.
	await page.evaluate(() => {
		const frames = new Map<number, number>();
		(window as unknown as { __frames: Map<number, number> }).__frames = frames;
		let id = 0;
		const sample = () => {
			const row = document.querySelector('.docktabs')!.getBoundingClientRect();
			let worst = -Infinity;
			for (const e of document.querySelectorAll('.tools .tool, .o-fold')) {
				const c = e.getBoundingClientRect();
				if (!c.width || getComputedStyle(e).visibility === 'hidden') continue;
				if (c.bottom > row.top && c.top < row.bottom) worst = Math.max(worst, row.right - c.left);
			}
			frames.set(id, worst);
		};
		const t0 = performance.now();
		const tick = () => {
			id++;
			sample();
			if (performance.now() - t0 < 4000) requestAnimationFrame(tick);
		};
		requestAnimationFrame(tick);
		new ResizeObserver(sample).observe(document.querySelector('.docktabs')!);
	});
	// Radar to Off: each tab is sized for its longest value, so the row stays put.
	const row = async () => {
		const b = (await page.getByRole('group', { name: 'Map controls' }).boundingBox())!;
		return [b.x, b.y, b.width, b.height].map(Math.round);
	};
	const before = await row();
	const layers = page.getByRole('button', { name: 'Layers', exact: true });
	await layers.click();
	await page
		.getByRole('dialog', { name: 'Map layers' })
		.getByRole('group', { name: 'Weather' })
		.getByRole('button')
		.first()
		.click();
	await layers.click();
	await expect(
		page.getByRole('group', { name: 'Map controls' }).getByRole('button', { name: /^Weather: off/ })
	).toBeVisible();
	await page.waitForTimeout(1000);
	const worst = await page.evaluate(() =>
		Math.max(...(window as unknown as { __frames: Map<number, number> }).__frames.values())
	);
	// The row's right edge stays at least the slot's 6 px short of the buttons.
	expect(worst).toBeLessThanOrEqual(-5);
	expect(await row()).toEqual(before);
});

test('phones: a swipe down puts the Layers sheet away; a short one does not', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'phone', 'the sheet is for phones and tablets');
	await page.goto('/map', { waitUntil: 'networkidle' });
	await page.getByRole('button', { name: 'Layers' }).click();
	const sheet = page.getByRole('dialog', { name: 'Map layers' });
	await expect(sheet).toBeVisible();
	const swipe = async (from: string, dy: number, steps: number) =>
		sheet.evaluate(
			async (el, [sel, dy, steps]) => {
				const target = el.querySelector(sel as string)!;
				const r = target.getBoundingClientRect();
				const x = r.left + r.width / 2;
				const y0 = r.top + r.height / 2;
				const touch = (y: number) => new Touch({ identifier: 1, target, clientX: x, clientY: y });
				const fire = (type: string, y: number) =>
					target.dispatchEvent(
						new TouchEvent(type, {
							bubbles: true,
							cancelable: true,
							touches: type === 'touchend' ? [] : [touch(y)],
							changedTouches: [touch(y)]
						})
					);
				fire('touchstart', y0);
				for (let i = 1; i <= (steps as number); i++) {
					await new Promise((r) => setTimeout(r, 30));
					fire('touchmove', y0 + ((dy as number) * i) / (steps as number));
				}
				fire('touchend', y0 + (dy as number));
			},
			[from, dy, steps] as const
		);
	// A short, slow pull springs back.
	await swipe('.body', 30, 6);
	await page.waitForTimeout(400);
	await expect(sheet).toBeVisible();
	// A long pull, from the tiles, puts it away.
	await swipe('.body', 160, 6);
	await expect(sheet).toHaveCount(0);
});

test('the forecast chart and its date axis share one time axis; the funnel meets the plot', async ({
	page
}) => {
	await page.goto('/location/whistler', { waitUntil: 'networkidle' });
	const fc = page.locator('.fc').first();
	await fc.scrollIntoViewIfNeeded();
	const plot = (await fc.locator('.plot').boundingBox())!;
	const dates = (await fc.locator('.xticks').boundingBox())!;
	expect(Math.abs(dates.x - plot.x)).toBeLessThan(1);
	expect(Math.abs(dates.width - plot.width)).toBeLessThan(1);
	// The funnel's top runs from one edge of the plot to the other.
	const lens = (await fc.locator('.lens').boundingBox())!;
	const d = (await fc.locator('.funnel path').first().getAttribute('d'))!;
	const [l, r] = d
		.match(/^M([\d.]+) 0H([\d.]+)/)!
		.slice(1)
		.map(Number);
	expect(Math.abs(lens.x + l - plot.x)).toBeLessThan(1.5);
	expect(Math.abs(lens.x + r - (plot.x + plot.width))).toBeLessThan(1.5);
});

test('the snow total slides smoothly from 12 hours to 10 days', async ({ page }) => {
	// The e2e server has the snow total as numbers every 6 to 24 hours to 10 days
	// (e2e/precip_fixture.py), more snow over a wider area the longer the window.
	await page.route('**/api/tiles/**', (r) => r.abort());
	await page.addInitScript(() => localStorage.setItem('sw.mapWeather', 'totals'));
	await page.goto('/map', { waitUntil: 'networkidle' });
	const slider = page.getByRole('slider', { name: 'Snow total window' });
	await expect(slider).toBeVisible({ timeout: 30_000 });
	await expect(page.getByRole('group', { name: 'Window' })).toHaveCount(0);
	expect(Number(await slider.getAttribute('step'))).toBeLessThan(1);
	const controls = page.getByRole('region', { name: 'Precipitation' });
	const canvas = page.locator('canvas.maplibregl-canvas');
	const shot = async () => {
		await page.waitForTimeout(800);
		return canvas.screenshot();
	};
	await slider.fill('0');
	await expect(controls).toContainText('Next 12 hours');
	const short = await shot();
	// The arrow keys go from window to window.
	await slider.focus();
	await page.keyboard.press('ArrowRight');
	await expect(controls).toContainText('Next 24 hours');
	// Between windows it slides: half way from 7 to 10 days.
	await slider.fill('5.5');
	await expect(controls).toContainText('Next 8½ days');
	const between = await shot();
	await slider.fill('6');
	await expect(controls).toContainText('Next 10 days');
	await expect(slider).toHaveAttribute('aria-valuetext', /^Next 10 days, to /);
	const long = await shot();
	expect(between.equals(short)).toBe(false);
	expect(between.equals(long)).toBe(false);
});

test('zoomed out the map is a globe, or flat when that is chosen, and it is remembered', async ({
	page
}, info) => {
	test.skip(info.project.name !== 'desktop', 'the zoom buttons');
	// Two loads and up to 40 zoom steps, each a moment apart: ~16 s alone, past 30 s on CI.
	test.slow();
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.goto('/map', { waitUntil: 'networkidle' });
	const zoom = () =>
		page.evaluate(() => JSON.parse(sessionStorage.getItem('sw.mapView') ?? '{"zoom":99}').zoom);
	/** Zoomed out as far as it goes (the button turns off there): the view's zoom. */
	const farthest = async () => {
		const out = page.getByRole('button', { name: 'Zoom out' });
		for (let i = 0; i < 20 && (await out.isEnabled()); i++) {
			await out.click();
			await page.waitForTimeout(300);
		}
		await expect(out).toBeDisabled();
		await page.waitForTimeout(600); // saved a moment after it comes to rest
		return zoom();
	};
	// The globe goes out only until the whole globe shows.
	const globe = await farthest();
	await page.getByRole('button', { name: 'Layers' }).click();
	const sheet = page.getByRole('dialog', { name: 'Map layers' });
	const choice = sheet.getByRole('group', { name: 'Zoomed out' });
	await expect(choice.getByRole('button', { name: 'Globe' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await choice.getByRole('button', { name: 'Flat map' }).click();
	await expect(choice.getByRole('button', { name: 'Flat map' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await sheet.getByRole('button', { name: 'Close' }).click();
	// The flat map goes out to the world's whole width across the map; the globe went out
	// to a whole globe (fitting the free space: mapframe.spec.ts), round there.
	const width = await page
		.locator('.maplibregl-map')
		.first()
		.evaluate((e) => e.clientWidth);
	const flat = await farthest();
	expect(flat).toBeCloseTo(Math.log2(width / 512), 1);
	expect(globe).toBeLessThanOrEqual(2.5);
	await page.reload({ waitUntil: 'networkidle' });
	await page.getByRole('button', { name: 'Layers' }).click();
	await expect(
		page
			.getByRole('dialog', { name: 'Map layers' })
			.getByRole('group', { name: 'Zoomed out' })
			.getByRole('button', { name: 'Flat map' })
	).toHaveAttribute('aria-pressed', 'true');
});
