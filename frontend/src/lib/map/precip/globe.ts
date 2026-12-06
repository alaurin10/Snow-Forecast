// The weather layers on the globe. Zoomed out the full map is a globe (../style.ts,
// PROJECTION); a custom layer is then given MapLibre's own projection code to put its
// picture on the sphere, and a box drawn as one flat quad would cut straight through it.
// So on the globe each layer draws its box as a fine grid through `projectTile`, which
// also hides the far side and eases into the flat map as the globe flattens.
//
// Flat (every zoom from FLAT_FROM in, and the 3D view) nothing here runs: the layers draw
// their quad with the map's matrix exactly as before.
import type { CustomRenderMethodInput } from 'maplibre-gl';

/** What a draw on the globe needs from MapLibre's `render` call, and where the quad is. */
export interface GlobeFrame {
	shader: CustomRenderMethodInput['shaderData'];
	data: CustomRenderMethodInput['defaultProjectionData'];
	/** The quad in Mercator (0..1 across the world): x0, y0, width, height. */
	merc: [number, number, number, number];
}

/** The frame, if MapLibre is drawing this one on the globe (else the flat path). */
export function globeFrame(
	args: CustomRenderMethodInput,
	merc: [number, number, number, number]
): GlobeFrame | undefined {
	const shader = args.shaderData;
	if (!shader || shader.variantName === 'mercator') return undefined;
	return { shader, data: args.defaultProjectionData, merc };
}

/** Cells along each side of the grid: about 1.5° each across the radar's whole box. */
export const GRID = 48;

/** A grid's corners (0..1 across the quad) and its triangles. */
export function grid(n = GRID): { pos: Float32Array; index: Uint16Array } {
	const pos = new Float32Array((n + 1) * (n + 1) * 2);
	for (let y = 0, i = 0; y <= n; y++)
		for (let x = 0; x <= n; x++) {
			pos[i++] = x / n;
			pos[i++] = y / n;
		}
	const index = new Uint16Array(n * n * 6);
	for (let y = 0, i = 0; y < n; y++)
		for (let x = 0; x < n; x++) {
			const a = y * (n + 1) + x;
			const b = a + n + 1;
			index.set([a, b, a + 1, a + 1, b, b + 1], i);
			i += 6;
		}
	return { pos, index };
}

/** A layer's vertex shader, given what goes before its body (MapLibre's projection code
 *  on the globe, nothing flat) and how it places `a_pos` in clip space. */
export type VertexSource = (head: string, place: string) => string;

/** Flat: the quad through the layer's own matrix. */
export const FLAT_PLACE = 'u_matrix * vec4(a_pos, 0.0, 1.0)';
/** On the globe: the quad through MapLibre's projection, from its place in Mercator. */
export const GLOBE_PLACE = 'projectTile(u_merc.xy + a_pos * u_merc.zw)';

const PROJECTION = [
	'u_projection_matrix',
	'u_projection_fallback_matrix',
	'u_projection_tile_mercator_coords',
	'u_projection_clipping_plane',
	'u_projection_transition',
	'u_merc'
] as const;

type Loc = WebGLUniformLocation | null;

function compile(gl: WebGL2RenderingContext, type: number, source: string): WebGLShader {
	const s = gl.createShader(type)!;
	gl.shaderSource(s, source);
	gl.compileShader(s);
	if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) {
		const log = gl.getShaderInfoLog(s);
		gl.deleteShader(s);
		throw new Error(`globe shader: ${log}`);
	}
	return s;
}

/**
 * A layer's program for the globe (one per projection variant MapLibre names, built the
 * first time it's needed) and the grid it draws. Like the layers' own objects it can be
 * thrown away and built again after a lost context.
 */
export class GlobeProgram<U extends string> {
	private programs = new Map<string, { program: WebGLProgram; loc: Record<string, Loc> }>();
	private vao: WebGLVertexArrayObject | null = null;
	private buffers: WebGLBuffer[] = [];
	private count = 0;

	constructor(
		readonly gl: WebGL2RenderingContext,
		private vert: VertexSource,
		private frag: string,
		private uniforms: readonly U[]
	) {}

	/** Ready the program and grid for this frame: projection set, the layer's own uniforms'
	 *  places returned for it to fill in before `draw`. */
	use(f: GlobeFrame): Record<U, Loc> {
		const gl = this.gl;
		const p = this.program(f.shader);
		gl.useProgram(p.program);
		this.mesh();
		const l = p.loc;
		const d = f.data;
		gl.uniformMatrix4fv(l.u_projection_matrix, false, d.mainMatrix as Float32List);
		gl.uniformMatrix4fv(l.u_projection_fallback_matrix, false, d.fallbackMatrix as Float32List);
		gl.uniform4f(l.u_projection_tile_mercator_coords, ...d.tileMercatorCoords);
		gl.uniform4f(l.u_projection_clipping_plane, ...d.clippingPlane);
		gl.uniform1f(l.u_projection_transition, d.projectionTransition);
		gl.uniform4f(l.u_merc, ...f.merc);
		return l as Record<U, Loc>;
	}

	/** Draw the grid (after `use` and the layer's uniforms). */
	draw() {
		const gl = this.gl;
		gl.drawElements(gl.TRIANGLES, this.count, gl.UNSIGNED_SHORT, 0);
		gl.bindVertexArray(null);
	}

	private program(shader: GlobeFrame['shader']) {
		const have = this.programs.get(shader.variantName);
		if (have) return have;
		const gl = this.gl;
		const head = `${shader.vertexShaderPrelude}\n${shader.define}\nuniform vec4 u_merc;`;
		const vs = compile(gl, gl.VERTEX_SHADER, this.vert(head, GLOBE_PLACE));
		const fs = compile(gl, gl.FRAGMENT_SHADER, this.frag);
		const program = gl.createProgram()!;
		gl.attachShader(program, vs);
		gl.attachShader(program, fs);
		gl.bindAttribLocation(program, 0, 'a_pos');
		gl.linkProgram(program);
		gl.deleteShader(vs);
		gl.deleteShader(fs);
		if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost())
			throw new Error(`globe program: ${gl.getProgramInfoLog(program)}`);
		const loc: Record<string, Loc> = {};
		for (const name of [...PROJECTION, ...this.uniforms])
			loc[name] = gl.getUniformLocation(program, name);
		const out = { program, loc };
		this.programs.set(shader.variantName, out);
		return out;
	}

	private mesh() {
		const gl = this.gl;
		if (this.vao) {
			gl.bindVertexArray(this.vao);
			return;
		}
		const { pos, index } = grid();
		this.vao = gl.createVertexArray()!;
		gl.bindVertexArray(this.vao);
		const vb = gl.createBuffer()!;
		gl.bindBuffer(gl.ARRAY_BUFFER, vb);
		gl.bufferData(gl.ARRAY_BUFFER, pos, gl.STATIC_DRAW);
		gl.enableVertexAttribArray(0);
		gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
		const ib = gl.createBuffer()!;
		gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib);
		gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, index, gl.STATIC_DRAW);
		this.buffers = [vb, ib];
		this.count = index.length;
		gl.bindBuffer(gl.ARRAY_BUFFER, null);
	}

	dispose() {
		const gl = this.gl;
		for (const p of this.programs.values()) gl.deleteProgram(p.program);
		this.programs.clear();
		if (this.vao) gl.deleteVertexArray(this.vao);
		for (const b of this.buffers) gl.deleteBuffer(b);
		this.vao = null;
		this.buffers = [];
	}
}
