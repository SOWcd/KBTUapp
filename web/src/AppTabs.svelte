<script lang="ts" module>
  import { ui, type Tab } from './lib/state/ui.svelte';
  import { session } from './lib/state/session.svelte';
  import { channelUnread } from './lib/state/channel.svelte';
  import { t } from './lib/i18n/index.svelte';

  // a role changes a tab's content, never its name
  export const TAB_LABEL: Record<Tab, () => string> = { afisha: () => t('tab.afisha'), forum: () => t('tab.forum'), club: () => t('page.clubs'), profile: () => t('tab.profile') };
  export const TAB_DOT: Record<Tab, () => boolean> = {
    afisha: () => (session.me?.counters.unreadBroadcasts ?? 0) > 0, forum: () => ui.tab !== 'forum' && channelUnread(), club: () => false,
    profile: () => { const me = session.me; return !!(me && (me.counters.friendRequests || me.counters.inbox)); },
  };
</script>

<script lang="ts">
  import type { tabShell } from './lib/state/tabs.svelte';
  import { unfeed } from './ui/chrome';
  import ListPage from './screens/afisha/List.svelte';

  let { tabs, shell, gated }: { tabs: Tab[]; shell: ReturnType<typeof tabShell>; gated: boolean } = $props();
</script>

{#each tabs as tab (tab)}
  <section class="tab" class:home={tab === 'afisha'} class:on={ui.tab === tab} class:in={shell.moved} class:drawing={(shell.drawing === tab || ui.aim === tab) && ui.tab !== tab} aria-hidden={ui.tab !== tab} inert={gated}>
    {#if tab === 'afisha'}
      {#if shell.built.afisha}<ListPage />{/if}
    {:else}
      {@const Page = shell.pages[tab]}
      {#if shell.built[tab] && Page}<Page />{/if}
    {/if}
  </section>
{/each}

<!-- the feed's posters go full height (the top's fade is the tab's own mask, .tab below) -->
<div class="botfade" aria-hidden="true" use:unfeed></div>
<div class="tgfade" aria-hidden="true"></div>

<style>
  /* and under the bottom bar, softer: the glass still has something to bend (mockup v23) */
  /* Telegram fullscreen only: Telegram draws its own dark scrim behind the clock. Ours is solid under it, then eases out
     over 56 px across Telegram's row, so its edge melts into the page; light enough by the capsules' middle (~20%) that
     their glass takes the content's colour, as the tab bar's does (tokens.css --top-fade-mask). 0 high outside fullscreen
     (--tg-head: 0) */
  .tgfade { position: absolute; top: 0; left: 0; right: 0; height: min(calc(var(--tg-head) * 99), calc(var(--safe-top) + 56px));
    z-index: calc(var(--z-capsule) - 1); pointer-events: none; background: var(--bg);
    -webkit-mask-image: var(--top-fade-mask); mask-image: var(--top-fade-mask); }
  :global(html[data-web]) .tgfade { display: none; }
  :global(html[data-web]) .tab { -webkit-mask-position: 0 0; mask-position: 0 0; } /* the home-screen app's --tg-head is its bar's room */
  .botfade { position: absolute; inset: 0; z-index: calc(var(--z-nav) - 1); pointer-events: none; background: var(--bg);
    -webkit-mask-image: linear-gradient(0deg, var(--app-bottom-fade-ink), transparent calc(var(--bottom) + 40px));
    mask-image: linear-gradient(0deg, var(--app-bottom-fade-ink), transparent calc(var(--bottom) + 40px)); }
  /* a computer: the page a readable column in the middle, clear of the side rail (ui/Nav) on both sides so it stays
     centred; the Afisha's home wider for its row of cards. The wheel over the empty sides scrolls it (voidWheel) */
  @media (min-width: 800px) {
    :global(html:not([data-ntabs])) .botfade { display: none; }
    :global(html:not([data-ntabs])) .tab { width: min(100% - 224px, 600px); margin-inline: auto; }
    :global(html:not([data-ntabs])) .tab.home { width: min(100% - 224px, 960px); }
  }
  /* Reserve the dock's height, offset and safe area on every scrolling tab, including short pages.
     Legacy tail spacers yield to this padding so the clearance is counted exactly once. */
  .tab > :global(.page.scroll) { padding-bottom: var(--bottom); }
  /* the bar's search field is outside the page it filters: the page's last rows still clear the keyboard */
  :global(html[data-search]) .tab > :global(.page.scroll) { padding-bottom: max(var(--bottom), calc(var(--keyboard-h, 0px) + var(--gutter))); }
  .tab > :global(.page.scroll > .tail) { display: none; }
  /* one palette on every tab: a hue swap per tab looked childish; the lights wander wide instead of
     breathing in place ("they look sealed, they should float") */
  /* a tab away sits under the one shown (same box), so it never takes a tap: `pointer-events` is inherited, and
     flipping it restyled every node of the tab on each switch (the Forum: 1100 nodes, ~100 ms at 4x CPU) */
  .tab { position: absolute; inset: 0; visibility: hidden; z-index: -1; opacity: 0;
    /* the scroll edge: scrolled content fades out under the clock and Telegram's buttons (tokens.css --edge-mask) */
    -webkit-mask-image: var(--edge-mask); mask-image: var(--edge-mask);
    /* Telegram fullscreen: the edge lifted above the capsules (.tgfade does the fade there), so their glass bends the
       content and not a 12% ghost of it; the lift is 0 elsewhere (--tg-head: 0), the taller mask keeps the bottom covered */
    -webkit-mask-repeat: no-repeat; mask-repeat: no-repeat; -webkit-mask-size: 100% calc(100% + 80px); mask-size: 100% calc(100% + 80px);
    -webkit-mask-position: 0 calc(-1 * min(calc(var(--tg-head) * 99), calc(var(--tg-head) / 2 + 29px)));
    mask-position: 0 calc(-1 * min(calc(var(--tg-head) * 99), calc(var(--tg-head) / 2 + 29px))); }
  /* where the engine has it, a tab away is skipped whole (no style, layout or paint while it waits; its scroll and
     layout kept): flipping `visibility` restyled every node of the tab on each switch (5k on a full Afisha: 65 ms) */
  @supports (content-visibility: hidden) { .tab { visibility: visible; content-visibility: hidden; } .tab.drawing { content-visibility: visible; } }
  /* drawn ahead (built in an idle moment, or a finger rests on its tab): a thousandth of its ink, under the page shown,
     is nothing to the eye and enough for the engine to paint it and keep the picture; at none it laid the page out and
     painted it only when shown */
  .tab.drawing { opacity: 0.001; }
  /* one page on the screen at a time (owner: two pages showed at once mid-switch), and never none: the tab left is
     gone in the tap's frame and the new one is there in it, arriving on one short move (.in: a tab switched to, never
     the launch's own; lib/state/tabs.svelte.ts): it clears and settles into place while the nav's lens glides. The old
     page used to fade out first and the new one waited for it: 120 ms of an empty screen in every switch, and on a slow
     phone the frame that drew the new page ate the fade whole. Keyframes on `opacity` and `transform` alone start with
     the frame that shows the page, however long it took to draw. The new tab takes taps from the first frame */
  .tab.on { visibility: visible; content-visibility: visible; z-index: auto; opacity: 1; }
  .tab.on.in { animation: tab-in var(--t-base) var(--ease); }
  @keyframes tab-in { from { opacity: 0.4; transform: scale(0.985); } }
  @keyframes tab-calm { from { opacity: 0.4; } }
  /* under a pushed page the tab drifts and dims on that page's clock (base.css .pane-host, .pane-under: outranked by .tab.on) */
  .tab.on:global(.pane-host) { transition: transform 440ms var(--ease-spring), opacity 440ms ease; }
  .tab.on:global(.pane-under) { opacity: 0.5; }
  /* reduced motion: the page is there whole, at once; power saving: a short fade, nothing moves */
  @media (prefers-reduced-motion: reduce) { .tab.on.in { animation: none; } }
  :global(html.lowfx) .tab.on.in { animation: tab-calm var(--t-fast) linear; }
  /* a page at rest over it: not painted (.pane-buried, outranked too), or it read through that page as the next one dimmed it */
  .tab.on:global(.pane-buried) { content-visibility: hidden; }
  @media (prefers-reduced-motion: reduce) { .tab, .tab.on { transition: none; } } /* no wait for a page that never fades */
</style>
