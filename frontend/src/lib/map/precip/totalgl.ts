// The snow total's shader: steps kept as numbers on the graphics chip (./steps.ts),
// coloured at the screen's own resolution, as the radar is (./gl.ts).
//
// For each pixel it reads the two steps either side of the time on the slider and mixes
// them (cm, so the total grows smoothly between steps). Zoomed out it shows the plain
// total (the models' own snow per cell); zoomed in, the snow at the pixel's own elevation
// from the step's bands, read from an elevation tile the terrain worker hands over (the
// tiles 3D and the hill shading use). Between the two zooms it fades from one to the other.
//
// One program draws everything, flat and draped on 3D terrain: a quad (the whole box, or
// one map tile) with a matrix to clip space and its place in the box.
//
// The Temperature layer is drawn by the same program with its own scale (StepScale): its
// codes are linear in °C, its two bands the temperature at sea level and high up (so the
// bands give a straight line with height), and its colours run smoothly between the key's.
// The Snow level layer too (LEVEL_SCALE): its codes are the height above the snow level,
// exact along the same straight line, coloured as rain, mix or snow.
//
// Beyond the box the temperature is a coarser model's round the world (`WideDraw`; backend
// layers.py, `wide_temperature`), the box's own fading into it towards its edge, so the quad
// then covers the world. Its steps have their own times, and one band, at sea level: a
// pixel's elevation is taken off it here. It ends at the shore, where the ocean's begins.
//
// The Ocean temperature layer has no steps: its scales (`sea`) draw one day's sea, over the
// box and, coarser, round the world (SeaTex; backend maps/seatemp.py), and nothing on land.
// The shore is the land's outline zoomed out and, zoomed in, where the ground stands at sea
// level.
import { TOTAL, type RampStep } from '../../radar';
import type { MapOcean } from '../../prefs.svelte';
import { rampColor } from '../longrange';
import { LAPSE_C_PER_M, OCEAN_RAMPS, snowlineKind, TEMP } from '../weather';
import {
	ANOM_MIN,
	ANOM_STEP,
	CM_CODES,
	CM_MAX,
	CM_MIN,
	cmCode,
	codeCm,
	LEVEL_MIN,
	LEVEL_STEP,
	SHORE_AT,
	TEMP_MIN,
	TEMP_STEP
} from './steps';
import type { StepPlanes } from './steps';
import { FLAT_PLACE, GlobeProgram, type GlobeFrame, type VertexSource } from './globe';

// The codes' scales as GLSL float literals.
const CM_MIN_GLSL = CM_MIN.toFixed(6);
const SPAN_GLSL = Math.log(CM_MAX / CM_MIN).toFixed(6);
const T_MIN_GLSL = TEMP_MIN.toFixed(6);
const T_STEP_GLSL = TEMP_STEP.toFixed(6);
const L_MIN_GLSL = LEVEL_MIN.toFixed(6);
const L_STEP_GLSL = LEVEL_STEP.toFixed(6);

/** How a layer's codes read as amounts, and how amounts are coloured. */
export interface StepScale {
	/** GLSL body of `float amount(float code)`. */
	amount: string;
	/** GLSL body of `float code(float a)`, its inverse (clamped to the codes). */
	code: string;
	/** Each code's colour, 256 RGBA. */
	lut: () => Uint8Array;
	/** The code from which colours show. */
	first: number;
	/** The world beyond the box has numbers of its own, in the same codes, and the sea is left
	 *  out (the temperature). */
	wide?: boolean;
	/** One day's sea, with no steps (the ocean's temperature). */
	sea?: boolean;
}

/** The sea's shader: its textures (red: the code, green: how near the sea) and
 *  what decides a pixel is water. */
const SEA_HEAD = `
uniform sampler2D u_sea;       // over the box
uniform sampler2D u_sea_wide;  // round the world
uniform vec4 u_sea_place;      // box uv to the world's uv: x0, y0, width, height
uniform vec2 u_sea_on;         // each on hand (0 or 1)
const float SHORE = ${SHORE_AT.toFixed(6)};

float edge(float at, float v, float e) {
	return smoothstep(at - e, at + e, v);
}
// The sea's code, and how much of the pixel is sea.
vec2 seaAt(bool inside, float adjust, float elev) {
	vec2 wide = u_sea_place.xy + v_box * u_sea_place.zw;
	vec2 f = texture(u_sea, v_box).rg;
	vec2 w = texture(u_sea_wide, wide).rg;
	float ef = max(fwidth(f.g) * 0.75, 0.002);
	float ew = max(fwidth(w.g) * 0.75, 0.002);
	float eh = clamp(fwidth(elev) * 0.75, 0.05, 0.5);
	bool fine = inside && u_sea_on.x > 0.0;
	if (!fine && (u_sea_on.y == 0.0 || wide.y < 0.0 || wide.y > 1.0)) return vec2(0.0);
	vec2 s = fine ? f : w;
	// Ground at sea level is water only near the sea: the coarse grid's pixels are ~20 km.
	float near = step(fine ? 0.01 : 0.65, s.g);
	float shore = mix(edge(SHORE, s.g, fine ? ef : ew), near * (1.0 - edge(0.5, elev, eh)), adjust);
	return vec2(s.r * 255.0, shore);
}`;

/** How far in from its edge the box's own air fades into the world's (of its size). */
export const BOX_FADE = 0.05;

/** The air round the world: its steps' textures, and the box's place in it. */
const AIR_HEAD = `
uniform sampler2D u_air_a;     // at the ground
uniform sampler2D u_air_b;
uniform sampler3D u_air0_a;    // at sea level
uniform sampler3D u_air0_b;
uniform vec4 u_air_place;      // box uv to the world's uv: x0, y0, width, height
uniform vec2 u_air_span;       // the world's uv to the sea level textures'
uniform float u_air_mix;       // 0: step a, 1: step b
uniform float u_air_on;        // on hand (0 or 1)
const float LAPSE = ${LAPSE_C_PER_M.toFixed(6)};
const float FADE = ${BOX_FADE.toFixed(6)};
`;

const vert: VertexSource = (head, place) => `#version 300 es
${head}
in vec2 a_pos;          // 0..1 across the quad: x east, y south
uniform mat4 u_matrix;  // the quad to clip space (flat)
uniform vec4 u_quad;    // the quad in the box's uv: x0, y0, width, height
uniform vec3 u_elevq;   // the quad in its elevation tile's uv: x0, y0, size
out vec2 v_box;
out vec2 v_elev;
void main() {
	v_box = u_quad.xy + a_pos * u_quad.zw;
	v_elev = u_elevq.xy + a_pos * u_elevq.z;
	gl_Position = ${place};
}`;

/** One day's sea. */
const SEA_MAIN = `
void main() {
	bool inside = all(greaterThanEqual(v_box, vec2(0.0))) && all(lessThanEqual(v_box, vec2(1.0)));
	vec2 sea = seaAt(inside, u_adjust, u_adjust > 0.0 ? elevation(v_elev) : 0.0);
	float alpha = sea.y * u_opacity;
	if (alpha <= 0.0) discard;
	o_color = vec4(texture(u_lut, vec2((sea.x + 0.5) / 256.0, 0.5)).rgb * alpha, alpha);
}`;

/** The steps either side of the slider's time, mixed. */
const stepsMain = (scale: StepScale) => `
void main() {
	bool inside = all(greaterThanEqual(v_box, vec2(0.0))) && all(lessThanEqual(v_box, vec2(1.0)));
	${scale.wide ? '' : 'if (!inside) discard;'}
	float elev = 0.0;
	float areaA = cm(texture(u_area_a, v_box * u_aspan_a).r * 255.0) * u_scale_a;
	float areaB = cm(texture(u_area_b, v_box * u_aspan_b).r * 255.0);
	float snow = mix(areaA, areaB, u_mix);
	if (u_adjust > 0.0) {
		elev = elevation(v_elev);
		// A step without bands keeps its plain total.
		float a = u_bandk.x > 0.0 ? band(u_bands_a, v_box * u_bspan_a, u_bandk.x, elev) * u_scale_a : areaA;
		float b = u_bandk.y > 0.0 ? band(u_bands_b, v_box * u_bspan_b, u_bandk.y, elev) : areaB;
		snow = mix(snow, mix(a, b, u_mix), u_adjust);
	}
	float cover = inside ? 1.0 : 0.0;
	${
		scale.wide
			? `vec2 at = u_air_place.xy + v_box * u_air_place.zw;
	if (u_air_on > 0.0 && at.y >= 0.0 && at.y <= 1.0) {
		float air = cm(mix(texture(u_air_a, at).r, texture(u_air_b, at).r, u_air_mix) * 255.0);
		if (u_adjust > 0.0) {
			vec3 low = vec3(at * u_air_span, 0.5);
			float sl = cm(mix(texture(u_air0_a, low).r, texture(u_air0_b, low).r, u_air_mix) * 255.0);
			air = mix(air, sl - LAPSE * max(elev, 0.0), u_adjust);
		}
		vec2 in_ = min(v_box, 1.0 - v_box) / FADE;
		snow = mix(air, snow, smoothstep(0.0, 1.0, min(in_.x, in_.y)));
		cover = 1.0;
	}
	cover *= 1.0 - seaAt(inside, u_adjust, elev).y;`
			: ''
	}
	float c = code(snow);
	float e = max(fwidth(c) * 0.75, 0.05);
	float alpha = smoothstep(u_first - e, u_first + e, c) * u_opacity;
	vec4 lc = texture(u_lut, vec2((max(c, u_first) + 0.5) / 256.0, 0.5));
	alpha *= lc.a * cover;  // a colour may be lighter than the layer (the snow level's rain)
	if (alpha <= 0.0) discard;
	o_color = vec4(lc.rgb * alpha, alpha);  // premultiplied, as the map blends
}`;

const frag = (scale: StepScale) => `#version 300 es
precision highp float;
precision highp sampler3D;
in vec2 v_box;
in vec2 v_elev;
uniform sampler2D u_area_a;
uniform sampler2D u_area_b;
uniform sampler3D u_bands_a;
uniform sampler3D u_bands_b;
uniform sampler2D u_elev;
uniform sampler2D u_lut;
uniform vec2 u_aspan_a;   // box uv to area texture uv
uniform vec2 u_aspan_b;
uniform vec2 u_bspan_a;   // box uv to band texture uv
uniform vec2 u_bspan_b;
uniform vec2 u_bandk;     // bands in a and b (0: none)
uniform float u_band_m;   // metres between bands
uniform float u_mix;      // 0: step a, 1: step b
uniform float u_scale_a;  // step a's share of its own amount (0 for "nothing yet")
uniform float u_adjust;   // 0: the plain total, 1: the snow at each pixel's elevation
uniform float u_opacity;
uniform float u_first;    // the code where the colours start
out vec4 o_color;
${scale.wide ? AIR_HEAD : ''}${scale.wide || scale.sea ? SEA_HEAD : ''}

float cm(float code) {
	${scale.amount}
}
float code(float a) {
	${scale.code}
}
// Elevation (m) at uv, bilinear between the tile's pixels: each pixel's channels carry one
// Terrarium number, so they are read one by one and the numbers blended.
float elevAt(ivec2 p, ivec2 size) {
	vec3 e = texelFetch(u_elev, clamp(p, ivec2(0), size - 1), 0).rgb * 255.0;
	return e.r * 256.0 + e.g + e.b / 256.0 - 32768.0;
}
float elevation(vec2 uv) {
	ivec2 size = textureSize(u_elev, 0);
	vec2 st = uv * vec2(size) - 0.5;
	ivec2 i = ivec2(floor(st));
	vec2 f = st - floor(st);
	float top = mix(elevAt(i, size), elevAt(i + ivec2(1, 0), size), f.x);
	float bottom = mix(elevAt(i + ivec2(0, 1), size), elevAt(i + ivec2(1, 1), size), f.x);
	return mix(top, bottom, f.y);
}
float band(sampler3D tex, vec2 uv, float k, float elev) {
	float w = clamp(elev / u_band_m, 0.0, k - 1.0);
	return cm(texture(tex, vec3(uv, (w + 0.5) / k)).r * 255.0);
}

${scale.sea ? SEA_MAIN : stepsMain(scale)}`;

/** Each code's colour on the snow total's steps (from TOTAL; nothing below the first). */
export function totalLut(): Uint8Array {
	const out = new Uint8Array(256 * 4);
	const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
	for (let c = 0; c < 256; c++) {
		const v = codeCm(c);
		let step = -1;
		for (let i = 0; i < TOTAL.length; i++) if (v >= TOTAL[i].from - 1e-6) step = i;
		const [r, g, b] = step < 0 ? [0, 0, 0] : hex(TOTAL[step].color);
		out.set([r, g, b, step < 0 ? 0 : 255], c * 4);
	}
	return out;
}

/** The code at which the first colour starts (1 inch). */
export const FIRST_CODE = cmCode(TOTAL[0].from);

/** The snow total: log-spaced cm, coloured in its key's steps. */
export const CM_SCALE: StepScale = {
	amount: `return code >= 1.0 ? ${CM_MIN_GLSL} * exp((code - 1.0) / ${CM_CODES}.0 * ${SPAN_GLSL}) : 0.0;`,
	code: `return a >= ${CM_MIN_GLSL}
		? min(${CM_CODES + 1}.0, 1.0 + ${CM_CODES}.0 * log(a / ${CM_MIN_GLSL}) / ${SPAN_GLSL})
		: 0.0;`,
	lut: totalLut,
	first: FIRST_CODE
};

const hexRgb = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));

/**
 * A temperature's colour (°C), running smoothly between the key's colours (each at its
 * band's middle) but breaking sharply at 0 °C, so the freezing line stays crisp.
 */
export function tempColor(c: number, steps: RampStep[] = TEMP): [number, number, number] {
	const side = steps.filter((s) => (c < 0 ? s.from < 0 : s.from >= 0));
	const mids = side.map((s, i) => {
		const next = side[i + 1]?.from ?? steps[steps.indexOf(s) + 1]?.from ?? s.from + 2;
		return { at: (s.from + next) / 2, rgb: hexRgb(s.color) };
	});
	if (c <= mids[0].at) return mids[0].rgb as [number, number, number];
	for (let i = 1; i < mids.length; i++) {
		if (c <= mids[i].at) {
			const f = (c - mids[i - 1].at) / (mids[i].at - mids[i - 1].at);
			return mids[i - 1].rgb.map((v, k) => Math.round(v + (mids[i].rgb[k] - v) * f)) as [
				number,
				number,
				number
			];
		}
	}
	return mids[mids.length - 1].rgb as [number, number, number];
}

/** Each temperature code's colour (code 0: no data, clear). */
export function tempLut(): Uint8Array {
	const out = new Uint8Array(256 * 4);
	for (let c = 1; c < 256; c++) out.set([...tempColor(TEMP_MIN + (c - 1) * TEMP_STEP), 255], c * 4);
	return out;
}

/** The temperature: codes linear in °C, coloured smoothly. */
export const TEMP_SCALE: StepScale = {
	amount: `return ${T_MIN_GLSL} + (code - 1.0) * ${T_STEP_GLSL};`,
	code: `return clamp(1.0 + (a - ${T_MIN_GLSL}) / ${T_STEP_GLSL}, 1.0, 255.0);`,
	lut: tempLut,
	first: 0.5,
	wide: true
};

/** Each code's colour on a sea scale: `color` at the °C it stands for. */
function seaLut(min: number, step: number, ramp: [number, string][]): Uint8Array {
	const out = new Uint8Array(256 * 4);
	for (let c = 1; c < 256; c++)
		out.set([...hexRgb(rampColor(ramp, min + (c - 1) * step)), 255], c * 4);
	return out;
}
const seaScale = (lut: () => Uint8Array): StepScale => ({
	amount: 'return code;',
	code: 'return a;',
	lut,
	first: 0.5,
	sea: true
});

/** The ocean's temperature, and how far it is from the usual. */
export const OCEAN_SCALES: Record<MapOcean, StepScale> = {
	actual: seaScale(() => seaLut(TEMP_MIN, TEMP_STEP, OCEAN_RAMPS.actual)),
	anomaly: seaScale(() => seaLut(ANOM_MIN, ANOM_STEP, OCEAN_RAMPS.anomaly))
};

/** Each snow level code's colour: rain, mix or snow by the height above the snow level
 *  at the code's middle (code 0: no data, clear). */
export function levelLut(): Uint8Array {
	const out = new Uint8Array(256 * 4);
	for (let c = 1; c < 256; c++) {
		const k = snowlineKind(LEVEL_MIN + (c - 1) * LEVEL_STEP);
		out.set([...hexRgb(k.color), Math.round(k.alpha * 255)], c * 4);
	}
	return out;
}

/** The snow level: codes linear in metres above it, coloured rain, mix or snow. */
export const LEVEL_SCALE: StepScale = {
	amount: `return ${L_MIN_GLSL} + (code - 1.0) * ${L_STEP_GLSL};`,
	code: `return clamp(1.0 + (a - ${L_MIN_GLSL}) / ${L_STEP_GLSL}, 1.0, 255.0);`,
	lut: levelLut,
	first: 0.5
};

/** A step's textures. */
export interface StepTex {
	area: WebGLTexture;
	bands: WebGLTexture;
	areaWidth: number;
	areaHeight: number;
	bandWidth: number;
	bandHeight: number;
	bandCount: number;
	bandM: number;
	bytes: number;
}

/** The sea's temperature as a texture: over the box, or the world. */
export interface SeaTex {
	tex: WebGLTexture;
}

/** The sea to draw: what is on hand, and the world's grid in the box's uv. */
export interface SeaDraw {
	fine: SeaTex | null;
	wide: SeaTex | null;
	/** Box uv to the world's uv: x0, y0, width, height. */
	place: [number, number, number, number];
}

/** The air round the world under the box's: its own two steps and how far between, and
 *  where the box lies in it. */
export interface WideDraw {
	a: StepTex;
	b: StepTex;
	mix: number;
	/** Box uv to the world's uv: x0, y0, width, height. */
	place: [number, number, number, number];
}

/** How a step is drawn this time. */
export interface Draw {
	/** The quad to clip space (column-major). */
	matrix: Float32Array | number[];
	/** The quad in the box's uv: x0, y0, width, height. */
	quad: [number, number, number, number];
	/** The quad in its elevation tile's uv (x0, y0, size), and the tile's texture; none:
	 *  the plain total only. */
	elev?: { tex: WebGLTexture; at: [number, number, number] };
	/** 0: the plain total, 1: the snow at each pixel's elevation. */
	adjust: number;
	opacity: number;
	/** The sea, for a scale that draws it or leaves it out. */
	sea?: SeaDraw;
	/** The numbers beyond the box, for a scale that has them. */
	wide?: WideDraw;
	/** Drawn on the globe (the matrix is then unused): ./globe.ts. */
	globe?: GlobeFrame;
}

const UNIFORMS = [
	'u_matrix',
	'u_quad',
	'u_elevq',
	'u_area_a',
	'u_area_b',
	'u_bands_a',
	'u_bands_b',
	'u_elev',
	'u_lut',
	'u_aspan_a',
	'u_aspan_b',
	'u_bspan_a',
	'u_bspan_b',
	'u_bandk',
	'u_band_m',
	'u_mix',
	'u_scale_a',
	'u_adjust',
	'u_opacity',
	'u_first',
	'u_sea',
	'u_sea_wide',
	'u_sea_place',
	'u_sea_on',
	'u_air_a',
	'u_air_b',
	'u_air0_a',
	'u_air0_b',
	'u_air_place',
	'u_air_span',
	'u_air_mix',
	'u_air_on'
] as const;

function compile(gl: WebGL2RenderingContext, type: number, source: string): WebGLShader {
	const s = gl.createShader(type)!;
	gl.shaderSource(s, source);
	gl.compileShader(s);
	if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) {
		const log = gl.getShaderInfoLog(s);
		gl.deleteShader(s);
		throw new Error(`snow total shader: ${log}`);
	}
	return s;
}

/** The program, its quad, colour table and empty textures in one WebGL context; thrown
 *  away and built again after the context is lost (as PrecipGl). */
export class TotalGl {
	private program: WebGLProgram;
	private loc = {} as Record<(typeof UNIFORMS)[number], WebGLUniformLocation | null>;
	private vao: WebGLVertexArrayObject;
	private quad: WebGLBuffer;
	private globe: GlobeProgram<(typeof UNIFORMS)[number]>;
	private lut: WebGLTexture;
	/** Stand-ins for a missing band set or elevation tile. */
	private none3d: WebGLTexture;
	private none2d: WebGLTexture;

	constructor(
		readonly gl: WebGL2RenderingContext,
		/** The steps' box in the region's own pixels. */
		private boxWidth: number,
		private boxHeight: number,
		private scale: StepScale = CM_SCALE
	) {
		const vs = compile(gl, gl.VERTEX_SHADER, vert('', FLAT_PLACE));
		const fs = compile(gl, gl.FRAGMENT_SHADER, frag(scale));
		const program = gl.createProgram()!;
		gl.attachShader(program, vs);
		gl.attachShader(program, fs);
		gl.bindAttribLocation(program, 0, 'a_pos');
		gl.linkProgram(program);
		gl.deleteShader(vs);
		gl.deleteShader(fs);
		if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost())
			throw new Error(`snow total program: ${gl.getProgramInfoLog(program)}`);
		this.program = program;
		for (const name of UNIFORMS) this.loc[name] = gl.getUniformLocation(program, name);
		this.globe = new GlobeProgram(gl, vert, frag(scale), UNIFORMS);

		this.vao = gl.createVertexArray()!;
		this.quad = gl.createBuffer()!;
		gl.bindVertexArray(this.vao);
		gl.bindBuffer(gl.ARRAY_BUFFER, this.quad);
		gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
		gl.enableVertexAttribArray(0);
		gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
		gl.bindVertexArray(null);
		gl.bindBuffer(gl.ARRAY_BUFFER, null);

		this.store();
		this.lut = this.tex2d(gl.RGBA8, 256, 1, gl.RGBA, scale.lut(), gl.NEAREST);
		this.none2d = this.tex2d(gl.RGBA8, 1, 1, gl.RGBA, new Uint8Array([128, 0, 0, 255]), gl.NEAREST);
		this.none3d = gl.createTexture()!;
		gl.bindTexture(gl.TEXTURE_3D, this.none3d);
		gl.texImage3D(gl.TEXTURE_3D, 0, gl.R8, 1, 1, 1, 0, gl.RED, gl.UNSIGNED_BYTE, new Uint8Array(1));
		this.filter(gl.TEXTURE_3D, gl.NEAREST);
		gl.bindTexture(gl.TEXTURE_3D, null);
	}

	/** Bytes as they are: no flip, no premultiplying, rows of any length. */
	private store() {
		const gl = this.gl;
		gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
		gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
		gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
		gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
		gl.bindBuffer(gl.PIXEL_UNPACK_BUFFER, null);
	}

	private filter(target: number, mode: number) {
		const gl = this.gl;
		gl.texParameteri(target, gl.TEXTURE_MIN_FILTER, mode);
		gl.texParameteri(target, gl.TEXTURE_MAG_FILTER, mode);
		gl.texParameteri(target, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
		gl.texParameteri(target, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
		if (target === gl.TEXTURE_3D) gl.texParameteri(target, gl.TEXTURE_WRAP_R, gl.CLAMP_TO_EDGE);
	}

	private tex2d(
		internal: number,
		w: number,
		h: number,
		format: number,
		data: Uint8Array,
		mode: number
	): WebGLTexture {
		const gl = this.gl;
		const t = gl.createTexture()!;
		gl.bindTexture(gl.TEXTURE_2D, t);
		gl.texImage2D(gl.TEXTURE_2D, 0, internal, w, h, 0, format, gl.UNSIGNED_BYTE, data);
		this.filter(gl.TEXTURE_2D, mode);
		gl.bindTexture(gl.TEXTURE_2D, null);
		return t;
	}

	/** A step's planes as textures. */
	upload(p: StepPlanes): StepTex {
		const gl = this.gl;
		this.store();
		gl.activeTexture(gl.TEXTURE0);
		const area = this.tex2d(gl.R8, p.areaWidth, p.areaHeight, gl.RED, p.area, gl.LINEAR);
		let bands = this.none3d;
		if (p.bandCount) {
			bands = gl.createTexture()!;
			gl.bindTexture(gl.TEXTURE_3D, bands);
			gl.texImage3D(
				gl.TEXTURE_3D,
				0,
				gl.R8,
				p.bandWidth,
				p.bandHeight,
				p.bandCount,
				0,
				gl.RED,
				gl.UNSIGNED_BYTE,
				p.bands
			);
			// Bilinear across the ground, linear between bands: the snow at any elevation.
			this.filter(gl.TEXTURE_3D, gl.LINEAR);
			gl.bindTexture(gl.TEXTURE_3D, null);
		}
		return {
			area,
			bands,
			areaWidth: p.areaWidth,
			areaHeight: p.areaHeight,
			bandWidth: p.bandWidth,
			bandHeight: p.bandHeight,
			bandCount: p.bandCount,
			bandM: p.bandM,
			bytes: p.area.length + p.bands.length
		};
	}

	/** An elevation tile (Terrarium RGBA, `size` px) as a texture: read pixel by pixel
	 *  (the channels carry one number, so they mustn't be blended). */
	elevation(rgba: Uint8Array, size: number): WebGLTexture {
		this.store();
		this.gl.activeTexture(this.gl.TEXTURE0);
		return this.tex2d(this.gl.RGBA8, size, size, this.gl.RGBA, rgba, this.gl.NEAREST);
	}

	/** A step with nothing in it, to draw a sea scale with. */
	blank(): StepTex {
		return {
			area: this.none2d,
			bands: this.none3d,
			areaWidth: 1,
			areaHeight: 1,
			bandWidth: 1,
			bandHeight: 1,
			bandCount: 0,
			bandM: 0,
			bytes: 0
		};
	}

	/** The sea's planes as one texture, or null if they aren't the sea's. */
	uploadSea(p: StepPlanes): SeaTex | null {
		const n = p.area.length;
		if (p.bandCount !== 1 || p.bands.length !== n || p.bandWidth !== p.areaWidth) return null;
		const rg = new Uint8Array(n * 2);
		for (let i = 0; i < n; i++) {
			rg[2 * i] = p.area[i];
			rg[2 * i + 1] = p.bands[i];
		}
		const gl = this.gl;
		this.store();
		gl.activeTexture(gl.TEXTURE0);
		return { tex: this.tex2d(gl.RG8, p.areaWidth, p.areaHeight, gl.RG, rg, gl.LINEAR) };
	}

	free(t: StepTex) {
		this.gl.deleteTexture(t.area);
		if (t.bands !== this.none3d) this.gl.deleteTexture(t.bands);
	}

	freeTexture(t: WebGLTexture) {
		this.gl.deleteTexture(t);
	}

	alive(): boolean {
		return !this.gl.isContextLost() && this.gl.isTexture(this.lut);
	}

	/**
	 * Draw steps `a` and `b` mixed (`mix` 0: all `a`). `a` may be null: nothing yet (the
	 * slider before the first step). Blending is left as the caller set it.
	 */
	draw(a: StepTex | null, b: StepTex, mix: number, d: Draw) {
		const gl = this.gl;
		const u = d.globe ? this.globe.use(d.globe) : this.loc;
		if (!d.globe) {
			gl.useProgram(this.program);
			gl.bindVertexArray(this.vao);
			gl.uniformMatrix4fv(u.u_matrix, false, d.matrix);
		}
		gl.uniform4f(u.u_quad, ...d.quad);
		gl.uniform3f(u.u_elevq, ...(d.elev?.at ?? [0, 0, 1]));
		const A = a ?? b;
		const bind = (
			unit: number,
			target: number,
			tex: WebGLTexture,
			loc: WebGLUniformLocation | null
		) => {
			gl.activeTexture(gl.TEXTURE0 + unit);
			gl.bindTexture(target, tex);
			gl.uniform1i(loc, unit);
		};
		bind(0, gl.TEXTURE_2D, A.area, u.u_area_a);
		bind(1, gl.TEXTURE_2D, b.area, u.u_area_b);
		bind(2, gl.TEXTURE_3D, A.bands, u.u_bands_a);
		bind(3, gl.TEXTURE_3D, b.bands, u.u_bands_b);
		bind(4, gl.TEXTURE_2D, d.elev?.tex ?? this.none2d, u.u_elev);
		bind(5, gl.TEXTURE_2D, this.lut, u.u_lut);
		if (this.scale.sea || this.scale.wide) {
			const { fine = null, wide = null, place = [0, 0, 1, 1] as const } = d.sea ?? {};
			bind(6, gl.TEXTURE_2D, fine?.tex ?? this.none2d, u.u_sea);
			bind(7, gl.TEXTURE_2D, wide?.tex ?? this.none2d, u.u_sea_wide);
			gl.uniform4f(u.u_sea_place, ...place);
			gl.uniform2f(u.u_sea_on, fine ? 1 : 0, wide ? 1 : 0);
		}
		if (this.scale.wide) {
			const air = d.wide;
			bind(8, gl.TEXTURE_2D, air?.a.area ?? this.none2d, u.u_air_a);
			bind(9, gl.TEXTURE_2D, air?.b.area ?? this.none2d, u.u_air_b);
			bind(10, gl.TEXTURE_3D, air?.a.bands ?? this.none3d, u.u_air0_a);
			bind(11, gl.TEXTURE_3D, air?.b.bands ?? this.none3d, u.u_air0_b);
			gl.uniform4f(u.u_air_place, ...(air?.place ?? ([0, 0, 1, 1] as const)));
			// Half the pixels each way, rounded up.
			gl.uniform2f(
				u.u_air_span,
				air ? air.b.areaWidth / (air.b.bandWidth * 2) : 1,
				air ? air.b.areaHeight / (air.b.bandHeight * 2) : 1
			);
			gl.uniform1f(u.u_air_mix, air?.mix ?? 0);
			gl.uniform1f(u.u_air_on, air ? 1 : 0);
		}
		const { boxWidth: W, boxHeight: H } = this;
		gl.uniform2f(u.u_aspan_a, W / (A.areaWidth * 2), H / (A.areaHeight * 2));
		gl.uniform2f(u.u_aspan_b, W / (b.areaWidth * 2), H / (b.areaHeight * 2));
		gl.uniform2f(u.u_bspan_a, W / Math.max(1, A.bandWidth * 4), H / Math.max(1, A.bandHeight * 4));
		gl.uniform2f(u.u_bspan_b, W / Math.max(1, b.bandWidth * 4), H / Math.max(1, b.bandHeight * 4));
		gl.uniform2f(u.u_bandk, A.bandCount, b.bandCount);
		gl.uniform1f(u.u_band_m, b.bandM || A.bandM || 500);
		gl.uniform1f(u.u_mix, mix);
		gl.uniform1f(u.u_scale_a, a ? 1 : 0);
		gl.uniform1f(u.u_adjust, d.elev ? d.adjust : 0);
		gl.uniform1f(u.u_opacity, d.opacity);
		gl.uniform1f(u.u_first, this.scale.first);
		if (d.globe) this.globe.draw();
		else gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
		gl.bindVertexArray(null);
		gl.activeTexture(gl.TEXTURE0);
	}

	dispose() {
		const gl = this.gl;
		gl.deleteProgram(this.program);
		gl.deleteVertexArray(this.vao);
		gl.deleteBuffer(this.quad);
		this.globe.dispose();
		for (const t of [this.lut, this.none2d, this.none3d]) gl.deleteTexture(t);
	}
}
