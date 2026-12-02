<!-- What falls from the sky, drawn on one canvas: rain streaks slanted by the wind, drizzle,
     snow that drifts further the harder it blows, blowing snow racing sideways, and the
     odd lightning flash in a thunderstorm. Only drawn while `active` (Motion: Full, no
     reduce-motion, Live Sky); the browser stops the frames while the tab is hidden. -->
<script lang="ts">
	import type { Weather } from '../sky';

	let {
		weather,
		wind,
		wdir,
		dark,
		active
	}: {
		weather: Weather;
		wind: number;
		wdir: number | null;
		dark: boolean;
		active: boolean;
	} = $props();

	let canvas = $state<HTMLCanvasElement>();

	type Kind = 'rain' | 'drizzle' | 'snow' | 'blow';
	interface P {
		x: number;
		y: number;
		vx: number;
		vy: number;
		/** Streak length (rain). */
		size: number;
		/** Snow's sideways wobble. */
		phase: number;
		wob: number;
	}
	/** Particles drawn together: one kind at one strength, so each group is a single path
	 *  and a single stroke or fill per frame, not one per particle. */
	interface Group {
		kind: Kind;
		alpha: number;
		/** Line width (streaks) or radius (snow). */
		size: number;
		ps: P[];
	}

	/** How many of each, for a 1440 × 900 window. */
	const MIX: Record<Weather, Partial<Record<Kind, number>>> = {
		clear: {},
		partly: {},
		overcast: {},
		fog: {},
		drizzle: { drizzle: 90 },
		rain: { rain: 160 },
		storm: { rain: 220 },
		mixed: { rain: 80, snow: 50 },
		snow: { snow: 70 },
		heavy: { snow: 170 },
		blowing: { blow: 150, snow: 40 }
	};
	/** Each kind comes in a few strengths, faint to bold, and sizes to match. */
	const TIERS = 4;
	const ALPHA: Record<Kind, [number, number]> = {
		rain: [0.3, 0.55],
		drizzle: [0.25, 0.45],
		snow: [0.55, 0.95],
		blow: [0.45, 0.85]
	};
	const SIZE: Record<Kind, [number, number]> = {
		rain: [1.1, 1.1],
		drizzle: [0.9, 0.9],
		snow: [1, 3.2],
		blow: [0.8, 1.8]
	};

	const rand = (a: number, b: number) => a + Math.random() * (b - a);
	const lerp = ([a, b]: [number, number], t: number) => a + (b - a) * t;

	$effect(() => {
		const el = canvas;
		if (!el) return;
		const ctx = el.getContext('2d');
		if (!ctx) return;
		const mix = MIX[weather];
		const storm = weather === 'storm';
		if (!active || (!Object.keys(mix).length && !storm)) {
			ctx.clearRect(0, 0, el.width, el.height);
			return;
		}
		// Which way the wind carries things across the screen: from the west, to the right.
		const dir = wdir === null ? 1 : -Math.sin((wdir * Math.PI) / 180) || 1;
		const w = Math.min(Math.max(wind, 0), 90);
		const ink = dark ? 'rgb(205, 218, 238)' : 'rgb(58, 78, 104)';

		let W = 0;
		let H = 0;
		const resize = () => {
			const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
			W = window.innerWidth;
			H = window.innerHeight;
			el.width = Math.round(W * dpr);
			el.height = Math.round(H * dpr);
			ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
		};
		resize();

		// (Re)start a particle: in place, so nothing new is made while it runs.
		const spawn = (kind: Kind, p: P, anywhere: boolean) => {
			if (kind === 'rain') {
				p.vy = rand(750, 1050);
				p.vx = dir * w * 6;
				p.size = rand(12, 22);
			} else if (kind === 'drizzle') {
				p.vy = rand(420, 560);
				p.vx = dir * w * 4;
				p.size = rand(5, 9);
			} else if (kind === 'snow') {
				p.vy = rand(35, 85);
				p.vx = dir * w * 3;
				p.phase = rand(0, Math.PI * 2);
				p.wob = rand(8, 26);
			} else {
				p.vy = rand(15, 60);
				p.vx = dir * Math.max(w, 30) * rand(7, 11);
				p.size = Math.hypot(p.vx, p.vy) * 0.025;
			}
			// Start anywhere at first; afterwards, come in from the top or the upwind side.
			const slant = (p.vx / p.vy) * H;
			p.x = rand(Math.min(0, -slant), W + Math.max(0, -slant));
			p.y = anywhere ? rand(-20, H) : -20;
			if (!anywhere && kind === 'blow') {
				p.x = dir > 0 ? -20 : W + 20;
				p.y = rand(-20, H);
			}
		};

		const scale = Math.min(1.3, Math.max(0.35, (W * H) / 1.3e6));
		const groups: Group[] = [];
		for (const [kind, n] of Object.entries(mix) as [Kind, number][])
			for (let tier = 0; tier < TIERS; tier++) {
				const t = (tier + 0.5) / TIERS;
				const g: Group = { kind, alpha: lerp(ALPHA[kind], t), size: lerp(SIZE[kind], t), ps: [] };
				for (let i = 0; i < Math.round((n * scale) / TIERS); i++) {
					const p: P = { x: 0, y: 0, vx: 0, vy: 0, size: 0, phase: 0, wob: 0 };
					spawn(kind, p, true);
					g.ps.push(p);
				}
				groups.push(g);
			}

		// Lightning: a bright flash and a weaker second one, every 4 to 14 s.
		let nextFlash = performance.now() + rand(2000, 8000);
		let flashAt = -1;

		let last = performance.now();
		let raf = 0;
		const frame = (now: number) => {
			raf = requestAnimationFrame(frame);
			// 60 frames a second is plenty for weather, even on a faster screen.
			if (now - last < 12) return;
			const dt = Math.min(0.05, (now - last) / 1000);
			last = now;
			ctx.clearRect(0, 0, W, H);
			if (storm) {
				if (now >= nextFlash) {
					flashAt = now;
					nextFlash = now + rand(4000, 14000);
				}
				const s = now - flashAt;
				const a =
					flashAt < 0
						? 0
						: s < 120
							? 0.5 * (1 - s / 120)
							: s > 200 && s < 380
								? 0.3 * (1 - (s - 200) / 180)
								: 0;
				if (a > 0) {
					ctx.globalAlpha = a;
					ctx.fillStyle = '#fff';
					ctx.fillRect(0, 0, W, H);
				}
			}
			ctx.lineCap = 'round';
			for (const g of groups) {
				const snow = g.kind === 'snow';
				ctx.globalAlpha = g.alpha;
				ctx.beginPath();
				for (const p of g.ps) {
					p.y += p.vy * dt;
					p.x += p.vx * dt;
					if (snow) p.phase += dt * 1.3;
					const x = snow ? p.x + Math.sin(p.phase) * p.wob : p.x;
					if (p.y > H + 24 || x < -60 || x > W + 60) {
						spawn(g.kind, p, false);
						continue;
					}
					if (snow) {
						ctx.moveTo(x + g.size, p.y);
						ctx.arc(x, p.y, g.size, 0, Math.PI * 2);
					} else {
						const sp = Math.hypot(p.vx, p.vy) || 1;
						ctx.moveTo(x, p.y);
						ctx.lineTo(x - (p.vx / sp) * p.size, p.y - (p.vy / sp) * p.size);
					}
				}
				if (snow) {
					ctx.fillStyle = '#fff';
					ctx.fill();
				} else {
					ctx.strokeStyle = g.kind === 'blow' ? '#fff' : ink;
					ctx.lineWidth = g.size;
					ctx.stroke();
				}
			}
			ctx.globalAlpha = 1;
		};
		raf = requestAnimationFrame(frame);
		window.addEventListener('resize', resize);
		return () => {
			cancelAnimationFrame(raf);
			window.removeEventListener('resize', resize);
			ctx.clearRect(0, 0, W, H);
		};
	});
</script>

<canvas class="particles" bind:this={canvas}></canvas>

<style>
	.particles {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
	}
</style>
