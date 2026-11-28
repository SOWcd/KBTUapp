<script lang="ts">
  import type { Component } from 'svelte';
  import { ui, type Tab } from './lib/state/ui.svelte';
  import ListPage from './screens/afisha/List.svelte';

  let { tabs, built, pages, leaving, drawing, gated, onleave }: {
    tabs: Tab[];
    built: Partial<Record<Tab, boolean>>;
    pages: Partial<Record<Tab, Component>>;
    leaving: Tab | null;
    drawing: Tab | null;
    gated: boolean;
    onleave: () => void;
  } = $props();
</script>

{#each tabs as tab (tab)}
  <section class="tab" class:on={ui.tab === tab} class:out={leaving === tab} class:drawing={drawing === tab && ui.tab !== tab} aria-hidden={ui.tab !== tab} inert={gated}
           onanimationend={(e) => { if (e.target === e.currentTarget && leaving === tab) onleave(); }}>
    {#if tab === 'afisha'}
      {#if built.afisha}<ListPage />{/if}
    {:else}
      {@const Page = pages[tab]}
      {#if built[tab] && Page}<Page />{/if}
    {/if}
  </section>
{/each}

<style>
  /* one palette on every tab: a hue swap per tab looked childish; the lights wander wide instead of
     breathing in place ("they look sealed, they should float") */
  /* a tab away sits under the one shown (same box), so it never takes a tap: `pointer-events` is inherited, and
     flipping it restyled every node of the tab on each switch (the Forum: 1100 nodes, ~100 ms at 4x CPU) */
  .tab { position: absolute; inset: 0; visibility: hidden; z-index: -1;
    /* scrolled content fades out under the clock and Telegram's buttons instead of running into them: a mask on the tab,
       never a strip of --bg over it (that was a band over any other ground, and iOS < 16.2 dropped its colour mix).
       To 12% up there, the strip's old depth. Eased, not linear: a linear fade ends in a kink the eye reads as a hard
       line under the head (owner, Nov 23) */
    --a: var(--edge-from); --d: calc(var(--edge-to) - var(--a));
    -webkit-mask-image: linear-gradient(rgba(0, 0, 0, 0.12) var(--a), rgba(0, 0, 0, 0.19) calc(var(--a) + var(--d) * 0.1), rgba(0, 0, 0, 0.34) calc(var(--a) + var(--d) * 0.25),
      rgba(0, 0, 0, 0.56) calc(var(--a) + var(--d) * 0.42), rgba(0, 0, 0, 0.76) calc(var(--a) + var(--d) * 0.6), rgba(0, 0, 0, 0.91) calc(var(--a) + var(--d) * 0.78),
      rgba(0, 0, 0, 0.98) calc(var(--a) + var(--d) * 0.92), #000 var(--edge-to));
    mask-image: linear-gradient(rgba(0, 0, 0, 0.12) var(--a), rgba(0, 0, 0, 0.19) calc(var(--a) + var(--d) * 0.1), rgba(0, 0, 0, 0.34) calc(var(--a) + var(--d) * 0.25),
      rgba(0, 0, 0, 0.56) calc(var(--a) + var(--d) * 0.42), rgba(0, 0, 0, 0.76) calc(var(--a) + var(--d) * 0.6), rgba(0, 0, 0, 0.91) calc(var(--a) + var(--d) * 0.78),
      rgba(0, 0, 0, 0.98) calc(var(--a) + var(--d) * 0.92), #000 var(--edge-to)); }
  /* where the engine has it, a tab away is skipped whole (no style, layout or paint while it waits; its scroll and
     layout kept): flipping `visibility` restyled every node of the tab on each switch (5k on a full Afisha: 65 ms) */
  @supports (content-visibility: hidden) { .tab { visibility: visible; content-visibility: hidden; } .tab.drawing { content-visibility: visible; opacity: 0; } }
  /* a crossfade on the nav lens's spring (tokens: --t-slow, --ease-spring), one motion with it: the new tab fades in on top, taking
     taps from its first frame; the one left (.out, App's `leaving`) stays drawn under it and fades out, then is
     skipped again. Opacity only, no forwards fill: a lingering transform fill would pin the pages (prototype bug),
     and .out rests at 0 by itself until its class goes */
  .tab.on { visibility: visible; content-visibility: visible; z-index: auto; animation: tabIn var(--t-slow) var(--ease-spring) backwards; }
  .tab.out { visibility: visible; content-visibility: visible; opacity: 0; animation: tabOut var(--t-slow) var(--ease-spring); }
  @keyframes tabIn { from { opacity: 0; } }
  @keyframes tabOut { from { opacity: 1; } }
</style>
