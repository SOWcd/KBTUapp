<script lang="ts">
  import { MediaQuery } from 'svelte/reactivity';
  import { untrack } from 'svelte';
  import { power } from '../../lib/state/power.svelte';
  import { theme } from '../../lib/state/theme.svelte';
  import { makeRibbon, nextPose } from './ribbon';

  let { size = 240, energy = 0, hold = false }: { size?: number; energy?: number; hold?: boolean } = $props();
  let canvas = $state<HTMLCanvasElement>();
  let visibility = $state<DocumentVisibilityState>();
  let inView = $state(false);
  const reduced = new MediaQuery('(prefers-reduced-motion: reduce)');
  let phase = 0;
  const pose = nextPose(); // one for the whole opening, its Back included
  let draw = $state<ReturnType<typeof makeRibbon>>();
  $effect(() => {
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx) return;
    const pixels = Math.round(size * Math.min(window.devicePixelRatio || 1, 1.5));
    canvas.width = canvas.height = pixels;
    ctx.setTransform(pixels / size, 0, 0, pixels / size, 0, 0);
    draw = makeRibbon(ctx, size, pose);
  });

  $effect(() => {
    if (!canvas) return;
    const observer = new IntersectionObserver(([entry]) => { inView = entry.isIntersecting; });
    observer.observe(canvas);
    return () => observer.disconnect();
  });

  $effect(() => {
    const paint = draw;
    if (!paint) return;
    const light = theme.current === 'light';
    paint(phase, light);
    if (hold || !inView || visibility === 'hidden' || power.lite || reduced.current) return;
    let raf = 0, last = performance.now(), next = last;
    let speed = untrack(() => energy);
    const interval = 1000 / 24;
    function frame(now: number) {
      if (now >= next) {
        const elapsed = now - last;
        last = now;
        next = now + interval - (now - next) % interval;
        speed += (energy - speed) * 0.08;
        phase += Math.min(elapsed, 80) * (0.00042 + 0.00056 * speed);
        paint!(phase, light);
      }
      raf = requestAnimationFrame(frame);
    }
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  });
</script>

<svelte:document bind:visibilityState={visibility} />
<canvas bind:this={canvas} aria-hidden="true"></canvas>

<style>
  canvas { display: block; width: 100%; height: 100%; }
</style>
