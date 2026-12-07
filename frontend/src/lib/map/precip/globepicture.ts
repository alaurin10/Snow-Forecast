// A weather picture that reaches round the world (pressure's, the wind aloft's coarse one),
// drawn on the globe (../../precipOverlay.ts keeps it in MapLibre canvas sources flat).
//
// MapLibre draws a canvas source as one picture over the box it covers, placed as if on
// the flat map. While the globe flattens (between GLOBE_UNTIL and FLAT_FROM) a box round
// the whole world then has its end at the date line dragged across the view, a smeared
// second globe over the first. So zoomed out the same canvases are drawn here instead,
// through MapLibre's projection like the other weather layers (./globe.ts), placed round
// the view (`placed`) and without their far side.
import type { CustomLayerInterface, CustomRenderMethodInput, Map as MlMap } from 'maplibre-gl';
import { GlobeProgram, globeFrame, type VertexSource } from './globe';

const vert: VertexSource = (head, place) => `#version 300 es
${head}
in vec2 a_pos;  // 0..1 across the box: x east, y south
uniform float u_uv_shift;  // how far round the picture is turned (a picture round the world)
out vec2 v_uv;
void main() {
	v_uv = vec2(a_pos.x + u_uv_shift, a_pos.y);
	gl_Position = ${place};
}`;

const FRAG = `#version 300 es
precision highp float;
in vec2 v_uv;
uniform sampler2D u_image;  // premultiplied
uniform float u_opacity;
out vec4 o_color;
void main() {
	o_color = texture(u_image, v_uv) * u_opacity;
}`;

const UNIFORMS = ['u_image', 'u_opacity', 'u_uv_shift'] as const;

/** A box's place in Mercator (0..1 across the world): x0, y0, width, height. */
export function mercBox(
	bounds: [[number, number], [number, number]]
): [number, number, number, number] {
	const [[south, west], [north, east]] = bounds;
	const x = (lon: number) => (lon + 180) / 360;
	const y = (lat: number) => {
		const l = Math.max(-85.05, Math.min(85.05, lat));
		return (1 - Math.log(Math.tan(Math.PI / 4 + (l * Math.PI) / 360)) / Math.PI) / 2;
	};
	return [x(west), y(north), x(east) - x(west), y(south) - y(north)];
}

const isWorld = (merc: readonly number[]) => merc[2] > 0.999;

/**
 * Where to draw a box (Mercator) on the globe with the view centred at `lng`, and how far
 * round to turn the picture in it. The globe eases into the flat map from Mercator
 * positions, which don't wrap: a box drawn from the date line round to the date line puts
 * its two ends, the same place on the globe, a world apart flat, and while the globe
 * flattens the end far from the view is dragged across it. So a picture round the world
 * is drawn from half a world west of the view to half a world east, turned to match (its
 * texture repeats); a smaller box is moved by whole worlds to lie nearest the view.
 */
export function placeRound(
	merc: [number, number, number, number],
	lng: number
): { merc: [number, number, number, number]; uvShift: number } {
	const [x0, y0, dx, dy] = merc;
	const cx = (lng + 180) / 360;
	if (isWorld(merc)) {
		const shift = cx - 0.5 - x0;
		return { merc: [x0 + shift, y0, dx, dy], uvShift: shift / dx };
	}
	return { merc: [x0 + Math.round(cx - (x0 + dx / 2)), y0, dx, dy], uvShift: 0 };
}

/**
 * The canvases, one over the other (each at the opacity `opacity` gives it, 0: skipped),
 * as one custom layer drawn only on the globe. `changed(i)` after drawing into canvas i:
 * it is uploaded again the next time it's drawn.
 */
export class GlobePicture {
	readonly layer: CustomLayerInterface;
	private prog: GlobeProgram<(typeof UNIFORMS)[number]> | null = null;
	private tex: (WebGLTexture | null)[];
	private dirty: boolean[];
	private onLost = () => this.forget();

	constructor(
		private map: MlMap,
		id: string,
		private canvases: HTMLCanvasElement[],
		private merc: [number, number, number, number],
		private opacity: (i: number) => number
	) {
		this.tex = canvases.map(() => null);
		this.dirty = canvases.map(() => true);
		this.layer = {
			id,
			type: 'custom',
			renderingMode: '2d',
			render: (gl, args) => this.render(gl as WebGL2RenderingContext, args),
			onRemove: () => this.dispose()
		};
		map.on('webglcontextlost', this.onLost);
	}

	changed(i: number) {
		this.dirty[i] = true;
	}

	private render(gl: WebGL2RenderingContext, args: CustomRenderMethodInput) {
		const { merc, uvShift } = placeRound(this.merc, this.map.getCenter().lng);
		const f = globeFrame(args, merc);
		if (!f || gl.isContextLost()) return;
		this.prog ??= new GlobeProgram(gl, vert, FRAG, UNIFORMS);
		for (let i = 0; i < this.canvases.length; i++) {
			const a = this.opacity(i);
			if (!(a > 0)) continue;
			const tex = this.texture(gl, i);
			if (!tex) continue;
			const u = this.prog.use(f);
			gl.activeTexture(gl.TEXTURE0);
			gl.bindTexture(gl.TEXTURE_2D, tex);
			gl.uniform1i(u.u_image, 0);
			gl.uniform1f(u.u_opacity, a);
			gl.uniform1f(u.u_uv_shift, uvShift);
			this.prog.draw();
		}
		gl.bindTexture(gl.TEXTURE_2D, null);
	}

	/** Canvas i as a texture, uploaded again if it changed (premultiplied, as MapLibre's). */
	private texture(gl: WebGL2RenderingContext, i: number): WebGLTexture | null {
		const c = this.canvases[i];
		if (!c.width || !c.height) return null;
		let t = this.tex[i];
		if (t && !this.dirty[i]) return t;
		if (!t) t = this.tex[i] = gl.createTexture();
		gl.activeTexture(gl.TEXTURE0);
		gl.bindTexture(gl.TEXTURE_2D, t);
		gl.bindBuffer(gl.PIXEL_UNPACK_BUFFER, null);
		gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
		gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
		gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, c);
		gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
		gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
		gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
		gl.texParameteri(
			gl.TEXTURE_2D,
			gl.TEXTURE_WRAP_S,
			isWorld(this.merc) ? gl.REPEAT : gl.CLAMP_TO_EDGE
		);
		gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
		this.dirty[i] = false;
		return t;
	}

	/** Drop what was held in the WebGL context (it was lost): built again when next drawn. */
	private forget() {
		this.prog = null;
		this.tex = this.canvases.map(() => null);
		this.dirty = this.canvases.map(() => true);
	}

	private dispose() {
		this.map.off('webglcontextlost', this.onLost);
		const gl = this.prog?.gl;
		if (gl && !gl.isContextLost()) {
			this.prog?.dispose();
			for (const t of this.tex) if (t) gl.deleteTexture(t);
		}
		this.forget();
	}
}
