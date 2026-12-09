<script lang="ts">
  // KRI's mark: a live sphere of particles in the text's own colour (white on the night, ink on the day). Two shells
  // of points, the inner one turning the other way, seen in perspective: the near ones bigger and brighter, a slow
  // wave running through the surface, each point twinkling on its own beat. Canvas 2D, at most 1400 dots a frame.
  //   size    the box, CSS px
  //   energy  0 at rest, 0.5 listening (a draft in the field), 1 thinking: it turns faster and the wave deepens
  //   hold    nothing to draw for now (covered by another sheet): frames stop
  // Power saving and less motion: one still frame.
  import { untrack } from 'svelte';
  import { power } from '../../lib/state/power.svelte';

  let { size = 72, energy = 0, hold = false }: { size?: number; energy?: number; hold?: boolean } = $props();
  let cv = $state<HTMLCanvasElement>();

  $effect(() => {
    const c = cv, g = c?.getContext('2d');
    if (!c || !g) return;
    const px = Math.round(size * Math.min(devicePixelRatio || 1, 2)), k = px / size; // the DPR capped at 2
    c.width = c.height = px;
    const n = Math.round(Math.min(1400, Math.max(120, size * 6)));
    // a Fibonacci sphere: every fourth point on the inner shell
    const Y = new Float32Array(n), RAD = new Float32Array(n), TH = new Float32Array(n), PH = new Float32Array(n);
    for (let i = 0; i < n; i++) { Y[i] = 1 - (2 * (i + 0.5)) / n; RAD[i] = Math.sqrt(1 - Y[i] * Y[i]); TH[i] = i * 2.39996; PH[i] = ((i * 0.618034) % 1) * 6.2832; }
    const X = new Float32Array(n), Z = new Float32Array(n), R = new Float32Array(n), B = new Uint8Array(n);
    const TILT = 0.38, ct = Math.cos(TILT), st = Math.sin(TILT), dot = (0.45 + size / 400) * k, LEVELS = 6;
    let turn = 0, e = untrack(() => energy), last = 0, raf = 0, odd = false, ink = '', inkAt = 0;

    function draw(t: number) {
      // the colour is the theme's: read now and then, not every frame
      if (!ink || t - inkAt > 1) { ink = getComputedStyle(c!).color; inkAt = t; }
      const wave = 0.035 + 0.09 * e, beat = 1.2 + 2 * e;
      for (let i = 0; i < n; i++) {
        const inner = i % 4 === 0, a = TH[i] + (inner ? -1.6 : 1) * turn;
        const r = (inner ? 0.52 : 1) * (1 + wave * Math.sin(Y[i] * 4 + t * beat + PH[i]));
        const x = Math.cos(a) * RAD[i] * r, z0 = Math.sin(a) * RAD[i] * r, y0 = Y[i] * r;
        const y = y0 * ct - z0 * st, z = y0 * st + z0 * ct, p = 1 / (1.28 - 0.28 * z), d = Math.min(1, Math.max(0, (z + 1) / 2));
        X[i] = px / 2 + x * p * px / 2; Z[i] = px / 2 - y * p * px / 2;
        R[i] = dot * (inner ? 0.7 : 1) * (0.4 + 0.9 * d * d);
        B[i] = Math.min(LEVELS - 1, Math.floor((0.05 + 0.95 * d * d * d) * (0.75 + 0.25 * Math.sin(t * 2.3 + PH[i] * 7)) * LEVELS));
      }
      g!.clearRect(0, 0, px, px);
      g!.fillStyle = ink;
      for (let b = 0; b < LEVELS; b++) { // one path per brightness
        g!.globalAlpha = (b + 0.6) / LEVELS;
        g!.beginPath();
        for (let i = 0; i < n; i++) if (B[i] === b) { g!.moveTo(X[i] + R[i], Z[i]); g!.arc(X[i], Z[i], R[i], 0, 6.2832); }
        g!.fill();
      }
    }

    if (hold || power.lite || matchMedia('(prefers-reduced-motion: reduce)').matches) { turn = 0.9; draw(8); return; }
    const frame = (ms: number) => {
      raf = requestAnimationFrame(frame);
      const dt = Math.min(0.05, (ms - (last || ms)) / 1000);
      last = ms;
      e += (energy - e) * 0.06;
      turn += dt * (0.18 + 0.9 * e);
      // at rest every other frame is enough
      if ((odd = !odd) && e < 0.05) return;
      draw(ms / 1000);
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  });
</script>

<canvas bind:this={cv} style:width="{size}px" style:height="{size}px" aria-hidden="true"></canvas>

<style>
  canvas { flex: none; display: block; color: var(--text); }
</style>
