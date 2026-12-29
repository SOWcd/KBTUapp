// The anthem's ring: thirty threads of light (24,000 grains) wound into a folded ribbon round the emblem, as the fine
// lines engraved on a medal or a banknote, drawn by hand in WebGL. It
// has a time of its own, which never jumps: it runs with the song while it plays, slower while it waits, and eases to a
// stop when left alone (AnthemSheet.svelte); the song gives it its folds (a chorus) and its beat (a word). It comes out
// of nothing by its own clock, from its first frame, whenever that is: so it never lands on the screen at once. At the
// end its grains fly out into the rays of a glory behind the award. The grains never leave the graphics chip: one fixed
// buffer, and the shader works out the rest from seven numbers a frame. White on the dark ground, ink on the light one
// (see-through canvas). Loaded only with the anthem's sheet.
import { ANTHEM, SUNG } from '../../lib/i18n/anthem';

const N = 24000, STRANDS = 30, ROUND = 720; // the last tenth is loose dust
const VERTEX = `
precision highp float;
attribute vec4 seed;
uniform vec4 song;
uniform vec3 look;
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
  float size = (.85 + .55 * r + .33 * glint) * (.4 + .6 * p);
  light = (.16 + .48 * shine + .43 * glint) * (.46 + .54 * s) * (.98 + z * .012 + h * .22 + beat * .17);
  if (dust > .5) {
    size = .55 + 1.65 * s * s;
    light = (.12 + .8 * s * s) * (.63 + .37 * sin(2. * t + seed.x * 21.));
  }
  // the end: the grains fly out into the rays of a glory, the nearest first; every other ray is short. The dust stays
  float m = smoothstep(0., .84, end - .15 * r) * (1. - dust);
  float k = floor(seed.x * 15.2789), odd = mod(k, 2.); // 96 rays
  float theta = (k + .5) / 15.2789 + .02 * t + .011 * (s - .5);
  pos = mix(pos, vec2(cos(theta), sin(theta)) * (75. + r * (40. - 14. * odd) + 9. * r * look.z), m);
  // the centre stays clear
  float l = length(pos), gap = max(0., 65. - l);
  pos *= 1. + .012 * gap * gap / max(1., l);
  float ray = (.1 + .62 * (1. - r) * (1. - r)) * (.55 + .45 * s) * (1. - .4 * odd) * (.8 + .2 * sin(1.3 * t + 2.4 * k));
  light = mix(light, ray, m) * (1. + .7 * look.z);
  size = mix(size, .9, m);
  // its coming: out of the emblem, each grain in its own time
  pos *= 1. - .1 * (1. - look.y) * (1. - look.y);
  light *= look.x * smoothstep(0., 1., 1.6 * look.y - .6 * s) * (1. - smoothstep(.84, 1., max(abs(pos.x) / 160., abs(pos.y) / 128.)));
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
  /** one frame at `now` (ms): the song at `t` of `dur`; speed: how fast its own time is to run (1 with the song, less
   *  waiting, 0: come to rest); light: ink on a light ground. false: it stands still, nothing more to draw */
  draw: (now: number, t: number, dur: number, speed: number, light: boolean) => boolean;
  /** a playing frame's timestamp: slow frames on this very phone halve the grains, down to a quarter */
  pace: (now: number) => void;
  /** the award is given: the rays leap once */
  flare: () => void;
};

/** Starts the program's build. `done`: it can be finished without a wait (asked for at once, the answer stalls the page
 *  until the chip's driver is done, right while the sheet opens): the chip says so itself, where it can, else 400 ms on;
 *  `make` finishes it. null: no WebGL here */
export function buildRing(canvas: HTMLCanvasElement): { done: () => boolean; make: () => Ring | null } | null {
  const g = canvas.getContext('webgl', { antialias: false, depth: false, stencil: false, powerPreference: 'low-power' });
  const program = g?.createProgram();
  if (!g || !program) return null;
  for (const [type, source] of [[g.VERTEX_SHADER, VERTEX], [g.FRAGMENT_SHADER, FRAGMENT]] as const) {
    const s = g.createShader(type);
    if (!s) return null;
    g.shaderSource(s, source); g.compileShader(s); g.attachShader(program, s); g.deleteShader(s);
  }
  g.linkProgram(program);
  const tells = g.getExtension('KHR_parallel_shader_compile'), from = performance.now();
  const done = () => (tells ? !!g.getProgramParameter(program, tells.COMPLETION_STATUS_KHR) : performance.now() - from > 400);
  const make = (): Ring | null => {
    if (!g.getProgramParameter(program, g.LINK_STATUS)) return null;
    g.useProgram(program);
    let seed = 491;
    const random = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
    const data = new Float32Array(N * 4);
    for (let i = 0; i < N; i++) {
      // the grains lie in the buffer out of order (a stride with no common divisor with N): any first part of it is the
      // whole ring, only thinner
      const at = 4 * ((i * 7919) % N);
      // lines, not a lattice and not sand: a grain lies right on its thread, a step from the one before it and never
      // quite even (an even grid of grains made moire, grains strewn across the threads a cloud of dust: both the look
      // of a generated picture)
      const thread = i < STRANDS * ROUND;
      data[at] = Math.PI * 2 * (thread ? ((i % ROUND) + random()) / ROUND : random());
      data[at + 1] = thread ? Math.floor(i / ROUND) / STRANDS : 1 + random();
      data[at + 2] = random(); data[at + 3] = random();
    }
    g.bindBuffer(g.ARRAY_BUFFER, g.createBuffer());
    g.bufferData(g.ARRAY_BUFFER, data, g.STATIC_DRAW);
    const loc = g.getAttribLocation(program, 'seed');
    g.enableVertexAttribArray(loc);
    g.vertexAttribPointer(loc, 4, g.FLOAT, false, 0, 0);
    g.enable(g.BLEND); g.blendFunc(g.ONE, g.ONE);
    const song = g.getUniformLocation(program, 'song'), look = g.getUniformLocation(program, 'look'), ink = g.getUniformLocation(program, 'ink');
    let n = N, last = 0, gaps: number[] = [], drawn = 0;
    let phase = 0, rate = 0, born = 0, fold = 0, end = 0, flare = 0; // its own time and how fast it runs; the rest ease, never step
    return {
      draw(now, t, dur, speed, light) {
        // a late frame counts as one frame: on a slow phone the ring comes slower, never in a step
        const dt = Math.min(0.034, (now - drawn) / 1000), { chorus, beat } = moodAt(t), to = clamp((t - SUNG_TO) / Math.max(1, dur - SUNG_TO));
        rate = drawn ? rate + (speed - rate) * Math.min(1, 3 * dt) : speed; // moving from its first frame
        drawn = now;
        if (!speed && rate < 0.02) rate = 0;
        phase += rate * dt;
        born = Math.min(1, born + dt);
        fold += (chorus - fold) * Math.min(1, 5 * dt);
        end += Math.max(-dt, Math.min(dt, to - end)); // a seek into the end or out of it: over a second
        flare = Math.max(0, flare - dt / 1.6);
        g.uniform4f(song, phase, fold, beat, end);
        g.uniform3f(look, Math.sqrt(N / n), born, flare * flare); g.uniform1f(ink, light ? 0 : 1);
        g.clear(g.COLOR_BUFFER_BIT);
        g.drawArrays(g.POINTS, 0, n);
        return rate > 0 || born < 1 || flare > 0 || Math.abs(end - to) > 1e-4 || Math.abs(fold - chorus) > 0.01;
      },
      pace(now) {
        gaps.push(now - last); last = now;
        if (gaps.length < 45) return;
        if (gaps.sort((a, b) => a - b)[22] > 20 && n > N / 4) n /= 2; // the median: one busy moment is no verdict
        gaps = [];
      },
      flare() { flare = 1; },
    };
  };
  return { done, make };
}
