// What colour the map is at a place, for the layers drawn by the map itself.
import type { Page } from '@playwright/test';

/** Red less blue at the middle of a small patch of the page: over 0 warm, under it cold. */
export async function warmth(page: Page, x: number, y: number): Promise<number> {
	const shot = await page.screenshot({ clip: { x, y, width: 12, height: 12 }, timeout: 60_000 });
	return page.evaluate(async (b64) => {
		const img = new Image();
		img.src = `data:image/png;base64,${b64}`;
		await img.decode();
		const c = document.createElement('canvas');
		c.width = img.width;
		c.height = img.height;
		const ctx = c.getContext('2d')!;
		ctx.drawImage(img, 0, 0);
		const d = ctx.getImageData(0, 0, c.width, c.height).data;
		const diffs = [];
		for (let i = 0; i < d.length; i += 4) diffs.push(d[i] - d[i + 2]);
		return diffs.sort((a, b) => a - b)[diffs.length >> 1];
	}, shot.toString('base64'));
}

/** The map on one weather layer at a view. */
export async function openOn(
	page: Page,
	weather: 'radar' | 'temp' | 'ocean',
	view: { lng: number; lat: number; zoom: number }
) {
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.addInitScript(
		([w, v]) => {
			localStorage.setItem('sw.mapWeather', w as string);
			sessionStorage.setItem(
				'sw.mapView',
				JSON.stringify({ ...(v as object), bearing: 0, pitch: 0 })
			);
		},
		[weather, view] as const
	);
	await page.goto('/map', { waitUntil: 'networkidle' });
}
