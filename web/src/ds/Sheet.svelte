<script lang="ts">
  import { untrack, type Snippet } from 'svelte';
  import { Spring } from 'svelte/motion';
  import { calm } from '../ui/fold';
  import Glass from './Glass.svelte';
  import IconButton from './IconButton.svelte';

  // A sheet (G3, DESIGN.md §10.11): three detents, follows the finger, a spring between them. Closes by a drag past 30%
  // or a flick down, the scrim, Esc (and the screen binds Telegram's BackButton to `open`).
  // `close` is the header's close button's label: only where AGENTS.md's One Back allows one (outside Telegram).
  type Detent = 'peek' | 'medium' | 'large';
  let { open = $bindable(false), detent = $bindable('medium'), title, close, label, children, footer }: {
    open?: boolean; detent?: Detent; title?: string; close?: string; label?: string; children: Snippet; footer?: Snippet;
  } = $props();

  let layer = $state<HTMLElement>();
  let panel = $state<HTMLElement>();
  let H = $state(0); // the layer's height
  let P = $state(0); // the panel's (the large detent)
  const y = new Spring(0, { stiffness: 0.14, damping: 0.82 });
  const shown = (d: Detent) => d === 'large' ? P : d === 'medium' ? 0.56 * H
    : parseFloat(getComputedStyle(panel!).getPropertyValue('--sheet-peek')); // medium: --sheet-medium's 56% of the screen
  const go = (to: number) => y.set(to, { instant: calm() });
  // opening: up from below the screen; a new detent or size: glide there
  let placed = false;
  $effect(() => {
    if (!open || !P || !H) { placed = false; return; }
    const to = P - shown(detent);
    untrack(() => {
      if (!placed) y.set(P, { instant: true });
      placed = true;
      go(to);
    });
  });

  // drag: the grabber and header
  let from: { y: number; at: number; t: number } | null = null;
  let last = { y: 0, t: 0 }, speed = 0;
  function down(e: PointerEvent) {
    if ((e.target as HTMLElement).closest('button')) return;
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    from = { y: e.clientY, at: y.current, t: e.timeStamp };
    last = { y: e.clientY, t: e.timeStamp };
  }
  function move(e: PointerEvent) {
    if (!from) return;
    speed = (e.clientY - last.y) / Math.max(1, e.timeStamp - last.t);
    last = { y: e.clientY, t: e.timeStamp };
    y.set(Math.max(0, from.at + e.clientY - from.y), { instant: true });
  }
  function up() {
    if (!from) return;
    from = null;
    const visible = P - y.current;
    if (speed > 1.2 || visible < shown('peek') * 0.7 || (detent === 'peek' && visible < shown('peek') * (1 - 0.3))) { open = false; return; }
    // the nearest detent, one step further on a flick
    const order: Detent[] = ['peek', 'medium', 'large'];
    let best = order.reduce((b, d) => (Math.abs(shown(d) - visible) < Math.abs(shown(b) - visible) ? d : b), detent);
    if (Math.abs(speed) > 0.5) best = order[Math.min(2, Math.max(0, order.indexOf(best) + (speed < 0 ? 1 : -1)))] ?? best;
    if (best === detent) go(P - shown(best)); else detent = best;
  }

  // focus: into the sheet when it opens, trapped inside, back to where it was when it closes
  $effect(() => {
    if (!open || !panel) return;
    const back = document.activeElement as HTMLElement | null;
    panel.focus({ preventScroll: true });
    return () => back?.focus?.({ preventScroll: true });
  });
  function keys(e: KeyboardEvent) {
    if (e.key === 'Escape') { e.preventDefault(); open = false; return; }
    if (e.key !== 'Tab' || !panel) return;
    const f = [...panel.querySelectorAll<HTMLElement>('a[href], button:not(:disabled), input:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])')];
    if (!f.length) return;
    const [a, z] = [f[0], f[f.length - 1]];
    if (e.shiftKey && (document.activeElement === a || document.activeElement === panel)) { e.preventDefault(); z.focus(); }
    else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
  }
</script>

{#if open}
  <div class="layer" bind:this={layer} bind:clientHeight={H}>
    {#if detent !== 'peek'}
      <!-- the scrim closes on a tap; Esc and Back do the same for keyboards and screen readers -->
      <div class="scrim" aria-hidden="true" onclick={() => (open = false)}></div>
    {/if}
    <div class="panel" role="dialog" aria-modal={detent !== 'peek'} aria-label={label ?? title} tabindex="-1"
      bind:this={panel} bind:clientHeight={P} onkeydown={keys} style:--y={P ? `${y.current}px` : '100%'}>
      <Glass thick />
      <!-- svelte-ignore a11y_no_static_element_interactions (a drag handle: keyboards close with Esc or the close button) -->
      <div class="drag" onpointerdown={down} onpointermove={move} onpointerup={up} onpointercancel={up}>
        <span class="grabber" aria-hidden="true"></span>
        {#if title || close}
          <div class="head">
            <span></span>
            <h2>{title}</h2>
            {#if close}<IconButton icon="x" size="s" variant="filled" label={close} onclick={() => (open = false)} />{:else}<span></span>{/if}
          </div>
        {/if}
      </div>
      <div class="body">{@render children()}</div>
      {#if footer}<div class="foot">{@render footer()}</div>{/if}
    </div>
  </div>
{/if}

<style>
  .layer { position: fixed; inset: 0; z-index: var(--z-sheet); pointer-events: none; }
  .scrim { position: absolute; inset: 0; background: var(--color-scrim-modal); pointer-events: auto; animation: fade var(--dur-fast) var(--ease-out); }
  @keyframes fade { from { opacity: 0; } }
  .panel {
    position: absolute; left: 0; right: 0; bottom: 0; isolation: isolate; display: flex; flex-direction: column; pointer-events: auto;
    height: calc(100% - var(--safe-top) - var(--sheet-top-gap)); border-radius: var(--radius-lg) var(--radius-lg) 0 0;
    transform: translateY(var(--y)); color: var(--color-text-1); touch-action: none;
  }
  .panel:focus { outline: none; }
  .panel:focus-visible { box-shadow: var(--focus-ring); }
  .panel > :global(.gl) { border-bottom: 0; }
  .drag { flex: none; padding-top: var(--space-2); touch-action: none; cursor: grab; }
  .grabber { display: block; width: var(--grabber-w); height: var(--grabber-h); margin: 0 auto; border-radius: var(--radius-full); background: var(--color-fill-3); }
  .head { display: grid; grid-template-columns: var(--control-s) 1fr var(--control-s); align-items: center; gap: var(--space-2); height: var(--sheet-header-h); padding: 0 var(--space-4); }
  h2 { margin: 0; text-align: center; font: var(--type-headline); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  /* the body and footer end at the visible edge: at medium the CTA stays on screen (a layout per drag frame, the sheet alone) */
  .body { margin-bottom: var(--y); }
  .body:has(+ .foot) { margin-bottom: 0; }
  .foot { margin-bottom: var(--y); }
  .body { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: var(--space-2) var(--gutter); touch-action: pan-y; }
  .foot { flex: none; padding: var(--space-4) var(--gutter) calc(var(--space-4) + var(--safe-bottom)); border-top: var(--hairline) solid var(--color-separator); }
</style>
