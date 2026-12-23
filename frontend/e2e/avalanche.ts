// A made-up avalanche zone and made-up ground for the map's Avalanche layer, so its tests
// need neither a bulletin nor a terrain server.
import { deflateSync, crc32 } from 'node:zlib';
import { expect, type BrowserContext, type Page } from '@playwright/test';

const T = 512;
const Z = 12;
/** Rows of a tile, at that zoom (~13 m) near 47° N: flat, up a 37° face, down another, flat. */
const FLAT = 130;
const RIDGE = T / 2;
const LOW = 1200;
const STEP = 9.8;

/** Its height at a row, counted from the world's top at zoom 12; the shape repeats. */
function height(row: number): number {
	const r = ((row % T) + T) % T;
	return LOW + Math.max(0, RIDGE - FLAT - Math.abs(r - RIDGE)) * STEP;
}

/** A Terrarium PNG of a tile of that ground: ridges running west to east. */
function groundPng(z: number, y: number): Buffer {
	const raw = Buffer.alloc((T * 3 + 1) * T);
	for (let r = 0; r < T; r++) {
		const v = Math.round((height((y * T + r + 0.5) * 2 ** (Z - z)) + 32768) * 256);
		for (let c = 0; c < T; c++)
			raw.set([(v >> 16) & 255, (v >> 8) & 255, v & 255], r * (T * 3 + 1) + 1 + c * 3);
	}
	const chunk = (kind: string, data: Buffer) => {
		const body = Buffer.concat([Buffer.from(kind), data]);
		const out = Buffer.alloc(body.length + 8);
		out.writeUInt32BE(data.length, 0);
		body.copy(out, 4);
		out.writeUInt32BE(crc32(body), body.length + 4);
		return out;
	};
	const head = Buffer.alloc(13);
	head.writeUInt32BE(T, 0);
	head.writeUInt32BE(T, 4);
	head.set([8, 2, 0, 0, 0], 8);
	return Buffer.concat([
		Buffer.from([0x89, 0x50, 0x4e, 0x47, 13, 10, 26, 10]),
		chunk('IHDR', head),
		chunk('IDAT', deflateSync(raw)),
		chunk('IEND', Buffer.alloc(0))
	]);
}

/** A row of tiles near 47° N, at that zoom. */
const TILE_Y = 1436;
/** The latitude of a row of the ground (0 to 511), in one row of tiles near 47° N. */
export function rowLat(row: number): number {
	const y = (TILE_Y + row / T) / 2 ** Z;
	return (Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180) / Math.PI;
}
/** The other way: which row a latitude is on. */
const latRow = (lat: number) =>
	((1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) / 2) * 2 ** Z * T - TILE_Y * T;
export const LON = -121.4;
/** Rows worth a tap: the middle of a face, the flat close under it, and well clear of it. */
export const ROWS = { face: 205, foot: FLAT - 8, clear: 10 };

const TODAY = '2026-11-04';
const DAYS = [
	{ date: TODAY, alpine: 4, treeline: 3, below: 3 },
	{ date: '2026-11-05', alpine: 2, treeline: 2, below: 1 }
];
const PROBLEMS = [
	{ name: 'Storm Slab', aspects: [], elevations: [], likelihood: 'likely', size: '1–2.5' },
	{
		name: 'Deep Persistent Slab',
		aspects: ['S', 'SE'],
		elevations: ['alpine', 'treeline'],
		likelihood: 'possible',
		size: '2–3.5'
	},
	{ name: 'Wet Loose', aspects: ['S'], elevations: ['below'], likelihood: null, size: null }
];

export type ZoneKind = 'rated' | 'one problem' | 'one day' | 'expired' | 'none';

function zones(kind: ZoneKind) {
	const doc = {
		provider: 'nac',
		center: 'Northwest Avalanche Center',
		center_id: 'NWAC',
		zone: 'A zone with a rather long name',
		link: null,
		issued_at: null,
		expires_at: null,
		days: kind === 'one day' ? DAYS.slice(0, 1) : DAYS,
		problems: kind === 'one problem' ? PROBLEMS.slice(0, 1) : PROBLEMS
	};
	const status = kind === 'expired' ? 'expired' : 'current';
	const ring = [
		[-123, 46],
		[-120, 46],
		[-120, 48],
		[-123, 48],
		[-123, 46]
	];
	const zone = {
		id: 'nac:1',
		geometry: { type: 'MultiPolygon', coordinates: [[ring]] },
		properties: {
			id: 'nac:1',
			tz: 'America/Los_Angeles',
			today: TODAY,
			view: { location_id: 'nac:1', status, today_max: 4, doc }
		}
	};
	return {
		type: 'FeatureCollection',
		generated_at: '2026-11-04T18:00:00+00:00',
		features: kind === 'none' ? [] : [zone],
		treeline: [{ name: 'Default', band: [1500, 1900] }],
		treeline_spots: [],
		spot_km: 40,
		problem_slope_deg: 30
	};
}

/** Serve the made-up ground and zone, whichever `kind` it is when it's asked for. */
export async function avalancheGround(context: BrowserContext, kind: () => ZoneKind) {
	const made = new Map<string, Buffer>();
	await context.route('https://tiles.mapterhorn.com/**', (r) => {
		const [z, , y] = new URL(r.request().url()).pathname.match(/\d+/g)!.map(Number);
		const key = `${z}/${y}`;
		if (!made.has(key)) made.set(key, groundPng(z, y));
		return r.fulfill({
			body: made.get(key),
			contentType: 'image/png',
			headers: { 'access-control-allow-origin': '*' }
		});
	});
	await context.route('**/api/avalanche/zones.geojson', (r) => r.fulfill({ json: zones(kind()) }));
}

/** The map with the layer on and its warning accepted, `row` of the ground in the middle. */
export async function openAvalanche(page: Page, row: number, zoom = 12.5) {
	await page.addInitScript(
		(v) => {
			localStorage.setItem('sw.mapOverlay', 'avalanche');
			localStorage.setItem('sw.avalancheAck', '1');
			localStorage.setItem('sw.mapWeather', 'off');
			localStorage.setItem('sw.dockOpen', 'terrain');
			sessionStorage.setItem('sw.mapView', JSON.stringify(v));
		},
		{ lng: LON, lat: rowLat(row), zoom, bearing: 0, pitch: 0 }
	);
	await page.goto('/map');
	await expect(page.locator('section.avy')).toBeVisible({ timeout: 15_000 });
}

/**
 * Open the layer and tap the ground at `row`. The controls shift the map's middle, so a
 * first tap says where that is, and the next goes the right way from there.
 */
export async function tapGround(page: Page, row: number) {
	const zoom = 12.5;
	// A little south of it, so the row is clear of a phone's sheet.
	await openAvalanche(page, row + 60, zoom);
	await expect(page.locator('section.avy .zone')).toBeVisible({ timeout: 15_000 });
	// The controls come before the map has drawn, and it takes its place beside them then.
	await expect(page.locator('.map[aria-busy="false"]')).toBeVisible({ timeout: 30_000 });
	const spot = page.getByRole('dialog', { name: 'This spot', exact: true });
	const box = (await page.locator('.maplibregl-canvas').boundingBox())!;
	const x = box.x + box.width / 2;
	const y = box.y + box.height / 2;
	await expect(async () => {
		await page.mouse.click(x, y);
		await expect(spot).toBeVisible({ timeout: 1500 });
	}).toPass({ timeout: 20_000 });
	const at = async () => latRow(Number(/(\d+\.\d+)° N/.exec(await spot.innerText())![1]));
	const there = y + (row - (await at())) * 2 ** (zoom - Z);
	// A tap beside an open panel closes it; the next one asks again. Neither may come so soon
	// that it's a double click, which zooms.
	await page.waitForTimeout(600);
	await page.mouse.click(x, there);
	await expect(spot).toHaveCount(0);
	await page.waitForTimeout(600);
	await page.mouse.click(x, there);
	await expect(spot).toBeVisible();
	expect(Math.abs((await at()) - row)).toBeLessThan(3);
	return spot;
}
