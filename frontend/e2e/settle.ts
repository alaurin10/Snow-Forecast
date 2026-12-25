import { expect, type Page } from '@playwright/test';

/**
 * Wait for the page's moving parts to come to rest (a popup growing in, a sheet rising,
 * a card fading up), so a measurement sees where things end up rather than a frame on the
 * way. Endless animations (the sky, a loading pulse) are left alone. On a busy machine a
 * transition can start late, so this looks again until nothing finite is running.
 */
export async function settle(page: Page) {
	await page.evaluate(async () => {
		const frame = () => new Promise((r) => requestAnimationFrame(() => r(null)));
		for (let i = 0; i < 20; i++) {
			await frame();
			await frame();
			const moving = document
				.getAnimations()
				.filter(
					(a) => a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming().endTime)
				);
			if (!moving.length) return;
			await Promise.all(moving.map((a) => a.finished.catch(() => null)));
		}
	});
}

/** Wait for the page's own content: no "Loading…", and no row or card still standing in blank. */
export async function loaded(page: Page) {
	const main = page.locator('main');
	await expect(main).not.toContainText('Loading…', { timeout: 10_000 });
	await expect(main.locator(':is(.card, .mgrid, .locskel)[aria-busy="true"]')).toHaveCount(0, {
		timeout: 10_000
	});
}
