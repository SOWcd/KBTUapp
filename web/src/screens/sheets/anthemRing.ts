// The anthem's ring: 24,000 grains of light in a folded ribbon round the emblem, drawn by hand in WebGL and moved by the
// song's own clock (AnthemSheet.svelte). The grains never leave the graphics chip: one fixed buffer, and the shader works
// out the ribbon, its folds and its light from five numbers a frame. White on the dark ground, ink on the light one
// (see-through canvas). Loaded only with the anthem's sheet.
import { ANTHEM, SUNG } from '../../lib/i18n/anthem';

const N = 24000, STRANDS = 72, ROUND = 300; // the last tenth is loose dust
const VERTEX = `
precision highp float;
attribute vec4 seed;
uniform vec4 song;
uniform float gain;
varying mediump float light;
void main() {
  float t = song.x, h = song.y, beat = song.z, end = song.w;
  float v = fract(seed.y), r = seed.z, s = seed.w, dust = step(1., seed.y);
  float u = 6.2831853 * v;
  float a = seed.x + .115 * t + .42 * sin(u);
  float wave = 3. * a - .48 * t;
  float b = u + 2. * a - .31 * t + .58 * sin(wave + u);
  // five folds come with the chorus
  float flute = sin(5. * a + .35 * t);
  float z = 24. * sin(b) + 15. * sin(2. * a + .2 * t) + h * 10. * flute;
  float w = 17. + 7. * cos(wave + u) + h * 4.;
  float R = 88. + w * cos(b) + 11. * sin(wave + .85 * sin(u)) + flute * (2. + 8. * h) + 4. * h + beat * 2.;
  R += dust * (r - .35) * 46.;
  float p = 400. / (420. - z);
  vec2 pos = vec2(cos(a) * R * 1.12, sin(a) * R * .84 + .38 * z) * p;
  pos.y += .1 * pos.x;
  pos *= 1. - .1 * h; // the folds' tips stay inside the canvas
  // the light belongs to the moving surface
  float shine = .5 + .5 * cos(b + .6 * sin(wave) + 1.1);
  float glint = pow(.5 + .5 * sin(5. * a + .7 * t + 2. * u), 8.);
  float size = .85 + .55 * r + .33 * glint;
  light = (.16 + .48 * shine + .43 * glint) * (.46 + .54 * s) * (.98 + z * .012 + h * .22 + beat * .17);
  if (dust > .5) {
    size = .55 + 1.65 * s * s;
    light = (.12 + .8 * s * s) * (.63 + .37 * sin(2. * t + seed.x * 21.));
  }
  // the end: each strand finds its place on a medal's milled rim
  float m = smoothstep(0., .84, end - .15 * r);
  float theta = a + m * (.115 * (211.487 - t) - .42 * sin(u) + .003 * (s - .5));
  pos = mix(pos, vec2(cos(theta), sin(theta)) * (70. + v * 15.), m);
  // the centre stays clear
  float l = length(pos), gap = max(0., 65. - l);
  pos *= 1. + .012 * gap * gap / max(1., l);
  float edge = abs(2. * v - 1.);
  float metal = (.15 + .7 * pow(.5 + .5 * cos(4. * theta + .5), 3.)) * (.28 + .6 * edge + .8 * step(.95, edge)) * (1. - dust);
  light = mix(light, metal, m);
  size = mix(size, .94, m);
  light *= gain * (1. - smoothstep(.84, 1., max(abs(pos.x) / 160., abs(pos.y) / 128.)));
  gl_Position = vec4(pos / vec2(160., 128.), 0., 1.);
  gl_PointSize = 2. * size;
}`;
const FRAGMENT = `
precision mediump float;
varying mediump float light;
uniform float ink;
void main() {
  vec2 q = gl_PointCoord * 2. - 1.;
  float a = light * max(0., 1. - dot(q, q));
  gl_FragColor = vec4(vec3(ink * a), a);
}`;

const clamp = (x: number) => Math.min(1, Math.max(0, x)), smooth = (x: number) => x * x * (3 - 2 * x);
const CHORUS = ANTHEM.filter((p) => p.kind === 'chorus').map((p) => [p.lines[0].t!, p.lines[p.lines.length - 1].end!]);
const WORDS = SUNG.flatMap((l) => l.o.map((x) => l.t! + x));
/** the last word's end: from here to the song's the ring gathers into the rim */
export const SUNG_TO = SUNG[SUNG.length - 1].end!;

/** what the song does at `t` (s): in a chorus (0..1), a word just begun (0..1, gone in half a second) */
export function moodAt(t: number) {
  const chorus = CHORUS.reduce((h, [from, to]) => h + smooth(clamp((t - from + 1.1) / 1.8)) * (1 - smooth(clamp((t - to) / 1.7))), 0);
  const age = t - WORDS.reduce((last, x) => (x <= t ? x : last), -9);
  return { chorus, beat: Math.sin(Math.PI / 2 * Math.min(1, age / 0.12)) * (1 - smooth(clamp((age - 0.12) / 0.43))) };
}

export type Ring = {
  /** one frame: the song at `t` of `dur`; light: ink on a light ground; live: playing, not a scrub */
  draw: (t: number, dur: number, light: boolean, live: boolean) => void;
  /** a playing frame's timestamp: slow frames on this very phone halve the grains, down to a quarter */
  pace: (now: number) => void;
};

/** Starts the program's build and gives what finishes it: asked for at once the answer stalls the page until the chip's
 *  driver is done, right while the sheet opens. null: no WebGL here */
export function buildRing(canvas: HTMLCanvasElement): (() => Ring | null) | null {
  const g = canvas.getContext('webgl', { antialias: false, depth: false, stencil: false, powerPreference: 'low-power' });
  const program = g?.createProgram();
  if (!g || !program) return null;
  for (const [type, source] of [[g.VERTEX_SHADER, VERTEX], [g.FRAGMENT_SHADER, FRAGMENT]] as const) {
    const s = g.createShader(type);
    if (!s) return null;
    g.shaderSource(s, source); g.compileShader(s); g.attachShader(program, s); g.deleteShader(s);
  }
  g.linkProgram(program);
  return () => {
    if (!g.getProgramParameter(program, g.LINK_STATUS)) return null;
    g.useProgram(program);
    let seed = 491;
    const random = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
    const data = new Float32Array(N * 4);
    for (let i = 0; i < N; i++) {
      // the grains lie in the buffer out of order (a stride with no common divisor with N): any first part of it is the
      // whole ring, only thinner
      const at = 4 * ((i * 7919) % N);
      data[at] = (Math.PI * 2 * ((i % ROUND) + 0.45 * random())) / ROUND;
      data[at + 1] = i < STRANDS * ROUND ? (Math.floor(i / ROUND) + 0.06 * random()) / STRANDS : 1 + random();
      data[at + 2] = random(); data[at + 3] = random();
    }
    g.bindBuffer(g.ARRAY_BUFFER, g.createBuffer());
    g.bufferData(g.ARRAY_BUFFER, data, g.STATIC_DRAW);
    const loc = g.getAttribLocation(program, 'seed');
    g.enableVertexAttribArray(loc);
    g.vertexAttribPointer(loc, 4, g.FLOAT, false, 0, 0);
    g.enable(g.BLEND); g.blendFunc(g.ONE, g.ONE);
    const song = g.getUniformLocation(program, 'song'), gain = g.getUniformLocation(program, 'gain'), ink = g.getUniformLocation(program, 'ink');
    let n = N, last = 0, gaps: number[] = [], end = 0, drawn = 0;
    return {
      draw(t, dur, light, live) {
        const { chorus, beat } = moodAt(t), to = clamp((t - SUNG_TO) / Math.max(1, dur - SUNG_TO)), now = performance.now();
        // back from the end while it plays (repeat, a line tapped): the rim opens into the ribbon again over a second, never in one frame
        end = live ? Math.max(to, end - Math.min(0.1, (now - drawn) / 1000)) : to;
        drawn = now;
        g.uniform4f(song, t, chorus, beat, end);
        g.uniform1f(gain, Math.sqrt(N / n)); g.uniform1f(ink, light ? 0 : 1);
        g.clear(g.COLOR_BUFFER_BIT);
        g.drawArrays(g.POINTS, 0, n);
      },
      pace(now) {
        gaps.push(now - last); last = now;
        if (gaps.length < 45) return;
        if (gaps.sort((a, b) => a - b)[22] > 20 && n > N / 4) n /= 2; // the median: one busy moment is no verdict
        gaps = [];
      },
    };
  };
}
