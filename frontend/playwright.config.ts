// Browser smoke tests against the real API serving the built app, with fixture data.
//   npm run build && npm run e2e
import { defineConfig, devices } from '@playwright/test';

const desktop = { viewport: { width: 1280, height: 860 } };

export default defineConfig({
	testDir: 'e2e',
	// Tests don't lean on each other, so a file's can run side by side, and CI can split the
	// suite evenly over several runners (ci.yml).
	fullyParallel: true,
	// A CI runner has no graphics card and draws the map in software: many of the map's tests
	// take 20 to 30 s there, half that on a laptop.
	timeout: process.env.CI ? 90_000 : 30_000,
	retries: process.env.CI ? 1 : 0,
	reporter: process.env.CI ? [['github'], ['list']] : 'list',
	use: { baseURL: 'http://localhost:8019', trace: 'off' },
	projects: [
		{ name: 'phone', use: { ...devices['Pixel 7'] }, grepInvert: /@solo/ },
		{ name: 'desktop', use: desktop, grepInvert: /@solo/ },
		// Tests tagged @solo draw the map in 3D, which headless Chromium does in software
		// (SwiftShader) on every core it can get. Next to another test they starve its page
		// (on a slow CI runner a click or an evaluate there waited 30 s) and run slow
		// themselves, so they run last, one at a time, with the machine to themselves.
		{
			name: 'solo',
			use: desktop,
			grep: /@solo/,
			workers: 1,
			// CI gives them a runner of their own.
			dependencies: process.env.CI ? [] : ['phone', 'desktop']
		}
	],
	webServer: {
		command: 'bash e2e/serve.sh',
		url: 'http://localhost:8019/api/health',
		// It draws the map's made-up frames first: half a minute on four cores.
		timeout: 300_000,
		reuseExistingServer: !process.env.CI
	}
});
