<script lang="ts">
  // KRI itself: a live sphere of particles in the text's own colour (white on the night, ink on the day). Two shells
  // of points, the inner one turning the other way, seen in perspective: the near ones bigger and brighter, a slow
  // wave running through the surface, each point twinkling on its own beat. Small it is the sign that thinks; large
  // (the welcome's centre) it is also a ball of glass: one light from the upper left stays where it is while the grains
  // pass under it, the rim catches a little of it. Canvas 2D, at most 1400 dots a frame (large: 1200, the far
  // small ones as squares, never more than every other frame).
  //   size    the box, CSS px (fit: the picture's size, the box is its parent's)
  //   energy  0 at rest, 1 thinking: it turns faster and the wave deepens
  //   hold    nothing to draw for now (covered by another sheet, the screen closing): it stands as it was
  //   pose    how it stands at first (pose.ts)
  // Power saving and less motion: one still frame.
  import { untrack } from 'svelte';
  import { power } from '../../lib/state/power.svelte';
  import type { Pose } from './pose';

  let { size = 72, energy = 0, hold = false, fit = false, pose = [0.38, 0, 0.9] }: { size?: number; energy?: number; hold?: boolean; fit?: boolean; pose?: Pose } = $props();
  let cv = $state<HTMLCanvasElement>();
  // where it is in its turn and its own time: kept through a hold, so it goes on from where it stood
  let turn = untrack(() => pose[2]), at = 8, e = untrack(() => energy);
  let paint: ((fresh?: boolean) => void) | undefined, made = $state(0);

  $effect(() => {
    const c = cv, g = c?.getContext('2d');
    if (!c || !g) return;
    const px = Math.round(size * Math.min(devicePixelRatio || 1, 2)), k = px / size; // the DPR capped at 2
    c.width = c.height = px;
    const big = size >= 128, n = big ? 1200 : Math.round(Math.min(1400, Math.max(120, size * 6)));
    // a Fibonacci sphere: every fourth point on the inner shell
    const Y = new Float32Array(n), RAD = new Float32Array(n), TH = new Float32Array(n), PH = new Float32Array(n);
    for (let i = 0; i < n; i++) { Y[i] = 1 - (2 * (i + 0.5)) / n; RAD[i] = Math.sqrt(1 - Y[i] * Y[i]); TH[i] = i * 2.39996; PH[i] = ((i * 0.618034) % 1) * 6.2832; }
    const X = new Float32Array(n), Z = new Float32Array(n), R = new Float32Array(n), B = new Uint8Array(n);
    const ct = Math.cos(pose[0]), st = Math.sin(pose[0]), cr = Math.cos(pose[1]), sr = Math.sin(pose[1]);
    const dot = (0.45 + size / 400) * k, LEVELS = big ? 8 : 6, half = px / 2, rim = 0.8 * half; // the outline, as the eye's distance draws it
    const fine = big ? 0.7 * k : 0; // under this a dot is a square: no one sees its corners, and it costs a fraction
    let ink = '', inkAt = -9, glass: CanvasGradient;

    function draw(fresh = false) {
      // the colour is the theme's: read now and then, not every frame
      if (fresh || at - inkAt > 1) {
        inkAt = at;
        const now = getComputedStyle(c!).color;
        if (big && now !== ink) {
          glass = g!.createRadialGradient(half, half, rim * 0.5, half, half, rim * 1.04);
          glass.addColorStop(0, 'transparent'); glass.addColorStop(0.86, now); glass.addColorStop(1, 'transparent');
        }
        ink = now;
      }
      const wave = 0.035 + 0.09 * e, beat = 1.2 + 2 * e;
      for (let i = 0; i < n; i++) {
        const inner = i % 4 === 0, a = TH[i] + (inner ? -1.6 : 1) * turn;
        const r = (inner ? 0.52 : 1) * (1 + wave * Math.sin(Y[i] * 4 + at * beat + PH[i]));
        const x0 = Math.cos(a) * RAD[i], z0 = Math.sin(a) * RAD[i];
        const y1 = Y[i] * ct - z0 * st, zu = Y[i] * st + z0 * ct, xu = x0 * cr - y1 * sr, yu = x0 * sr + y1 * cr; // on the unit ball, as I see it
        const z = zu * r, p = 1 / (1.28 - 0.28 * z), d = Math.min(1, Math.max(0, (z + 1) / 2));
        X[i] = half + xu * r * p * half; Z[i] = half - yu * r * p * half;
        // the light: from the upper left, a little towards me; it stays where it is while the grains pass under it
        const lit = big ? Math.max(0, -0.5 * xu + 0.6 * yu + 0.62 * zu) ** 4 : 0;
        R[i] = dot * (inner ? 0.7 : 1) * (0.4 + 0.9 * d * d) * (1 + 0.3 * lit);
        const v = big ? 0.05 + 0.72 * d * d * d + 0.6 * lit : 0.05 + 0.95 * d * d * d;
        B[i] = Math.min(LEVELS - 1, Math.floor(v * (0.75 + 0.25 * Math.sin(at * 2.3 + PH[i] * 7)) * LEVELS));
      }
      g!.clearRect(0, 0, px, px);
      if (big) { g!.globalAlpha = 0.07; g!.fillStyle = glass; g!.fillRect(0, 0, px, px); } // the glass the grains are in: its rim, barely there
      g!.fillStyle = ink;
      for (let b = 0; b < LEVELS; b++) { // one path per brightness
        g!.globalAlpha = (b + 0.6) / LEVELS;
        g!.beginPath();
        for (let i = 0; i < n; i++) if (B[i] === b) {
          if (R[i] < fine) g!.rect(X[i] - R[i], Z[i] - R[i], 2 * R[i], 2 * R[i]);
          else { g!.moveTo(X[i] + R[i], Z[i]); g!.arc(X[i], Z[i], R[i], 0, 6.2832); }
        }
        g!.fill();
      }
    }

    draw();
    paint = draw; made = untrack(() => made) + 1;
  });

  // its motion apart from its making: a hold stops the frames and nothing else, the picture stays on the canvas
  $effect(() => {
    if (!made || !paint || hold) return;
    const big = size >= 128, draw = paint;
    draw(true); // back from under a sheet: the theme may be another
    if (power.lite || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    let last = 0, raf = 0, odd = false;
    const frame = (ms: number) => {
      raf = requestAnimationFrame(frame);
      const dt = Math.min(0.05, (ms - (last || ms)) / 1000);
      last = ms;
      e += (energy - e) * 0.06;
      turn += dt * (0.18 + 0.9 * e);
      at += dt;
      // short of thinking, and large, every other frame is enough
      if ((odd = !odd) && (big || e < 0.35)) return;
      draw();
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  });
</script>

<canvas bind:this={cv} class:fit style:width={fit ? undefined : `${size}px`} style:height={fit ? undefined : `${size}px`} aria-hidden="true"></canvas>

<style>
  canvas { flex: none; display: block; color: var(--text); }
  .fit { width: 100%; height: 100%; }
</style>
