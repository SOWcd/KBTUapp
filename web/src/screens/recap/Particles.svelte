<script lang="ts">
  // The recap's live thing: one cloud of particles in the text's own colour that is a slow sphere while there is nothing to
  // say and gathers into each fact's number, seen in perspective (the near points bigger and brighter, the word swaying
  // a little, every point on its own beat). A new word: the cloud bursts and settles into it on a spring.
  // Canvas 2D, at most 900 dots a frame (the assistant's sphere draws 1400), every other frame once it has settled.
  //   text  the word to stand as; null: the sphere
  // Power saving (a phone Telegram marks LOW, a screen at ~30 frames, a low battery), less motion: one still frame a
  // word, no flight. A phone that passed for fast and still drops under 25 frames a second while a word gathers moves
  // half the dots from the next word on: the word stands on the same points, a little lighter.
  import { untrack } from 'svelte';
  import { power } from '../../lib/state/power.svelte';
  import { glyphPoints, noise } from './dots';

  let { text }: { text: string | null } = $props();
  let cv = $state<HTMLCanvasElement>();
  let aim: ((word: string | null) => void) | null = null;

  $effect(() => {
    const c = cv, g = c?.getContext('2d');
    if (!c || !g) return;
    const still = power.lite || matchMedia('(prefers-reduced-motion: reduce)').matches;
    const n = 900, LEVELS = 5, BOX_W = 600, BOX_H = 240;
    const P = new Float32Array(n * 3), V = new Float32Array(n * 3), T = new Float32Array(n * 3);
    const SX = new Float32Array(n), SY = new Float32Array(n), R = new Float32Array(n), B = new Uint8Array(n);
    const PULL = new Float32Array(n), FAT = new Float32Array(n), BEAT = new Float32Array(n); // each point's own pace, size and beat
    for (let i = 0; i < n; i++) { PULL[i] = 0.035 + 0.05 * noise(i, 7); FAT[i] = 0.75 + 0.5 * noise(i, 9); BEAT[i] = noise(i, 8) * 40; }
    let away = false, live = n, slow = 0, w = 0, h = 0, k = 1, ball = true, turn = 0, since = 0, last = 0, raf = 0, odd = false, ink = '', inkAt = -9, word: string | null = null;

    function size() {
      k = Math.min(devicePixelRatio || 1, 2); // the DPR capped at 2
      w = Math.round(c!.clientWidth * k); h = Math.round(c!.clientHeight * k);
      c!.width = w; c!.height = h;
    }
    // x runs -1..1 across the canvas; the sphere fits its height
    function target(to: string | null) {
      word = to;
      const pts = to ? glyphPoints(to, n, BOX_W, BOX_H) : new Float32Array(0), m = pts.length / 2;
      ball = !m;
      const rad = Math.min(0.56, (0.82 * h) / Math.max(1, w));
      for (let i = 0; i < n; i++) {
        if (m) {
          const j = i % m, thin = i >= m ? 0.05 : 0.012; // more dots than ink: the rest thicken the strokes
          T[i * 3] = (pts[j * 2] - BOX_W / 2) / (BOX_W / 2) + (noise(i, 1) - 0.5) * thin;
          T[i * 3 + 1] = (pts[j * 2 + 1] - BOX_H / 2) / (BOX_W / 2) + (noise(i, 2) - 0.5) * thin;
          T[i * 3 + 2] = (noise(i, 3) - 0.5) * 0.2;
        } else { // a Fibonacci sphere
          const y = 1 - (2 * (i + 0.5)) / n, r = Math.sqrt(1 - y * y), a = i * 2.39996;
          T[i * 3] = Math.cos(a) * r * rad; T[i * 3 + 1] = y * rad; T[i * 3 + 2] = Math.sin(a) * r * rad;
        }
        if (still) { P[i * 3] = T[i * 3]; P[i * 3 + 1] = T[i * 3 + 1]; P[i * 3 + 2] = T[i * 3 + 2]; }
        else for (let d = 0; d < 3; d++) V[i * 3 + d] += (noise(i, 4 + d) - 0.5) * 0.09; // the burst
      }
      since = 0;
      if (still) draw(0.6); // nearly face on: every digit reads
    }

    function draw(t: number) {
      if (t - inkAt > 1) { ink = getComputedStyle(c!).color; inkAt = t; } // the theme's colour, read now and then
      const ry = ball ? turn : 0.22 * Math.sin(t * 0.55), rx = ball ? 0.38 : 0.1 * Math.sin(t * 0.41);
      const cy = Math.cos(ry), sy = Math.sin(ry), cx = Math.cos(rx), sx = Math.sin(rx), dot = (0.62 + w / k / 900) * k;
      const half = ball ? (w / 2) * 0.94 : Math.min((w / 2) * 0.8, (h / 2) * 0.9 * (BOX_W / BOX_H)); // a word keeps clear of the edges as it sways, and of a low box's top
      for (let i = 0; i < live; i++) {
        const x0 = P[i * 3], y0 = P[i * 3 + 1], z0 = P[i * 3 + 2];
        const x = x0 * cy + z0 * sy, z1 = z0 * cy - x0 * sy, y = y0 * cx - z1 * sx, z = y0 * sx + z1 * cx;
        const p = 1 / (1 - z * 0.45), d = Math.min(1, Math.max(0, ball ? z / 1.1 + 0.5 : z * 1.3 + 0.5));
        SX[i] = w / 2 + x * p * half; SY[i] = h / 2 + y * p * half;
        R[i] = dot * (ball ? 0.55 + 0.75 * d : 0.75 + 0.75 * d) * FAT[i]; // a word's dots fatter: the number is the page
        B[i] = Math.min(LEVELS - 1, Math.floor((ball ? 0.3 + 0.7 * d : 0.62 + 0.38 * d) * (0.72 + 0.28 * Math.sin(t * 2.1 + BEAT[i])) * LEVELS));
      }
      g!.clearRect(0, 0, w, h);
      g!.fillStyle = ink;
      for (let b = 0; b < LEVELS; b++) { // one path per brightness
        g!.globalAlpha = (b + 1) / LEVELS;
        g!.beginPath();
        for (let i = 0; i < live; i++) if (B[i] === b) { g!.moveTo(SX[i] + R[i], SY[i]); g!.arc(SX[i], SY[i], R[i], 0, 6.2832); }
        g!.fill();
      }
    }

    const frame = (ms: number) => {
      raf = requestAnimationFrame(frame);
      if (away) { last = 0; return; }
      const dt = Math.min(0.05, (ms - (last || ms)) / 1000), f = dt * 60; // f: this frame in 60 Hz frames
      last = ms;
      since += dt;
      if (ball) turn += dt * 0.3;
      const moving = since < 2.6;
      if (moving) {
        const damp = 0.84 ** f;
        if (dt > 0.04) slow++;
        for (let i = 0; i < live * 3; i++) {
          V[i] = (V[i] + (T[i] - P[i]) * PULL[(i / 3) | 0] * f) * damp; // each at its own pace: the word fills in, not snaps
          P[i] += V[i] * f;
        }
      } else {
        if (slow > 24) live = n >> 1; // most of that flight ran under 25 frames a second: half the dots from here on
        slow = 0;
        if ((odd = !odd)) return; // settled: every other frame is enough
      }
      draw(ms / 1000);
    };

    size();
    turn = 0.9;
    target(untrack(() => text));
    aim = (to) => { if (to !== word) target(to); };
    const fit = new ResizeObserver(() => { if (Math.round(c.clientWidth * k) !== w || Math.round(c.clientHeight * k) !== h) { size(); target(word); } });
    fit.observe(c);
    const see = new IntersectionObserver(([e]) => (away = !e.isIntersecting)); // scrolled out of sight (a card in a sheet): nothing is drawn
    see.observe(c);
    if (!still) raf = requestAnimationFrame(frame);
    return () => { aim = null; fit.disconnect(); see.disconnect(); cancelAnimationFrame(raf); };
  });
  $effect(() => { const to = text; aim?.(to); });
</script>

<canvas bind:this={cv} aria-hidden="true"></canvas>

<style>
  canvas { display: block; width: 100%; height: 100%; color: var(--text); }
</style>
