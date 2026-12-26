<script lang="ts">
  // Clubs' stories, and before them one more circle, "More": the Feed, the Gallery and the News in one menu, their one
  // home (owner, Nov 27 and Dec 10; the map has its own button at the top right, KRI's long press has them all).
  // The semester recap's door is the row's first circle while the recap is open (the app's live sphere in it, in its own
  // chunk): one more thing in the row, never a card of its own above it.
  import { SvelteSet } from 'svelte/reactivity';
  import type { OrgRef } from '../../lib/api';
  import { data, loadNews } from '../../lib/state/data.svelte';
  import { overlays, ui } from '../../lib/state/ui.svelte';
  import { recapHeld, recapOpen } from '../../lib/recapOpen';
  import { sheets, openMapFrom } from '../../lib/state/sheets';
  import { areaOn, kriCorner } from '../../lib/state/session.svelte';
  import MapIcon from '@lucide/svelte/icons/map';
  import { nowTs } from '../../lib/time';
  import { storyGroups, seenEv } from '../../lib/posts';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Play from '@lucide/svelte/icons/play';
  import Images from '@lucide/svelte/icons/images';
  import Newspaper from '@lucide/svelte/icons/newspaper';
  import { menuAction } from '../../ui/menu';
  import { irisFrom } from '../../lib/state/sheets';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { nameOf } from '../../lib/short'; // a school by its abbreviation, a club in full ("EC" looked like a bug)

  // feed: there are events to show in a row; bar: the Afisha's top row has, with no circles, "More"
  // (List.svelte asks `solo` and calls `openMore`), so it is not drawn here; top: the row leads Today (owner, Dec 10:
  // the organisations' circles up there, big), so the circles are large with a black-and-white ring, with no More circle.
  let { feed = false, bar = false, top = false }: { feed?: boolean; bar?: boolean; top?: boolean } = $props();

  // fresh each time List comes into view, quietly (the last copy shows meanwhile); once the page has arrived, never in the switch's own frames
  // (the launch's own load is the app's, lib/state/keep.svelte.ts: this one is for a return)
  let launch = ui.tab === 'afisha';
  $effect(() => { if (ui.tab !== 'afisha') return; if (launch) { launch = false; return; } const id = setTimeout(() => void loadNews(true), 400); return () => clearTimeout(id); });
  // a club whose full name runs past its circle ("Club Fem...") goes by its short name; measured, once each
  const tight = new SvelteSet<number>();
  // (by the text's own width, so a row laid out on a hidden tab measures right too; 66 or 76: the circle's width, .s)
  let pen: CanvasRenderingContext2D | null = null;
  function fit(node: HTMLElement, o: OrgRef) {
    if (!o.abbr) return;
    pen ??= document.createElement('canvas').getContext('2d');
    if (!pen) return;
    pen.font = getComputedStyle(node).font;
    if (pen.measureText(nameOf(o)).width > (top ? 76 : 66)) tight.add(o.id);
  }
  // a new event earns a circle only from an official organization or one I'm in or follow, as the posts do (server _REACH)
  const reach = $derived(new Set(data.orgs.filter((o) => o.official || o.kind !== 'club' || o.top || o.myRole || o.subscribed).map((o) => o.id)));
  const groups = $derived(storyGroups(data.news?.casts ?? [], data.news?.posts ?? [], nowTs(), data.events.filter((e) => reach.has(e.org.id)), seenEv).filter((g) => g.org.kind === 'club'));
  // held: the last launch had the recap and the server hasn't answered yet; its circle stands empty, so nothing jumps
  const recap = $derived(recapOpen() || recapHeld());
  let seen = $state(true); // scrolled away, the sphere draws nothing
  const watch = (el: Element) => { const io = new IntersectionObserver(([e]) => (seen = e.isIntersecting)); io.observe(el); return () => io.disconnect(); };
  const n = $derived(groups.length + +recap);
  // one or two in the row: small pills in one line, not a 100 px row for a lone circle (the hero starts higher)
  const few = $derived(n < 3);
  // each opens out of this circle (the iris)
  const more = $derived([
    ...(top && kriCorner() && areaOn('map') ? [{ icon: MapIcon, label: t('map.open'), go: openMapFrom }] : []),
    ...(feed ? [{ icon: Play, label: t('list.inRow'), go: (e: MouseEvent) => { irisFrom(e); sheets.feed(); } }] : []),
    { icon: Images, label: t('gallery.title'), go: (e: MouseEvent) => { irisFrom(e); sheets.gallery(); } },
    { icon: Newspaper, label: t('page.news'), go: (e: MouseEvent) => { irisFrom(e); sheets.news(); } },
  ]);
  const action = $derived(menuAction(more.map((m) => ({
    label: m.label, icon: m.icon, instant: m.go === openMapFrom, onselect: (anchor) => m.go({ currentTarget: anchor } as unknown as MouseEvent),
  })), { align: 'end' }));
  function openMore(e: MouseEvent) { haptic.select(); action?.run(e); }
  export const soloAction = () => !n && action ? { ...action, run: openMore } : null;
</script>

{#if !n}{#if !bar && !top}
  <!-- no circles: "More" is no chip alone in a row, it is one quiet round button at the right -->
  {#if action}<div class="solo"><button class="dot" data-more aria-haspopup={action.haspopup} aria-label={action.label} onclick={openMore}>{#if action.icon}<action.icon size={18} />{/if}</button></div>{/if}
{/if}{:else}
<div class={['row hscroll', { few, top }]}>
  <!-- first, before the clubs: at the row's end it was off the screen once three clubs had stories -->
  {#if !top && action}<button class="s more" data-more aria-haspopup={action.haspopup} onclick={openMore}>
    <span class="ring"><span class="in">{#if (few || !action.haspopup) && action.icon}<action.icon size={18} />{:else}<span class="four" class:three={more.length === 3}>{#each more as m (m.label)}<m.icon size={15} strokeWidth={2} />{/each}</span>{/if}</span></span>
    <b class="ellipsis">{action.label}</b>
  </button>{/if}
  {#if recap}
    <button class="s new rdoor" {@attach watch} onclick={() => { if (recapOpen()) { haptic.tap(); void sheets.recap(); } }}>
      <span class="ring"><span class="in">{#if recapOpen()}{#await import('../assistant/Sphere.svelte') then m}<m.default size={few ? 28 : top ? 66 : 54} energy={0.3} hold={!seen || overlays.length > 0 || ui.tab !== 'afisha'} />{/await}{/if}</span></span>
      <b class="ellipsis">{t(few ? 'recap.door' : 'recap.short')}</b>
    </button>
  {/if}
  {#each groups as g, i (g.org.id)}
    <button class="s" class:new={g.unread} onclick={() => sheets.stories(groups, i)}>
      <span class="ring"><span class="in"><OrgLogo org={g.org} size={few ? 28 : top ? 66 : 54} /></span></span>
      <b class="ellipsis" use:fit={g.org}>{!few && tight.has(g.org.id) ? g.org.abbr : nameOf(g.org)}</b>
    </button>
  {/each}
</div>
{/if}

<style>
  .row { display: flex; gap: 12px; margin: 0 calc(-1 * var(--gutter)) 16px; padding: 2px var(--gutter); overflow-x: auto; scrollbar-width: none; }
  .s { flex: none; width: 66px; display: flex; flex-direction: column; align-items: center; gap: 6px; }
  .s:active .ring { transform: scale(0.94); }
  .ring { display: block; box-sizing: border-box; width: 64px; height: 64px; padding: 2px; border-radius: 50%; background: var(--line-2); transition: transform var(--t-fast) var(--ease); }
  .new .ring { padding: 2.5px; background: conic-gradient(from 200deg, var(--accent), var(--accent-2), var(--accent)); }
  .in { box-sizing: border-box; display: grid; place-items: center; width: 100%; height: 100%; border-radius: 50%; border: 2.5px solid var(--bg); overflow: hidden; }
  b { max-width: 100%; font: 600 var(--fs-micro)/1.2 var(--font-text); color: var(--text-2); }
  .new b { color: var(--text); }
  .rdoor .in { background: var(--bg); } /* no logo to cover the ring's fill: the sphere stands on the page's ground */
  .few { margin-bottom: var(--s-3); }
  .few .s { flex-direction: row; width: auto; max-width: 70%; gap: var(--s-2); padding-right: var(--s-3); border-radius: var(--r-full); background: var(--fill); }
  .few .ring { width: var(--ctl-s); height: var(--ctl-s); padding: 2px; }
  .few .in { border-width: 2px; }
  .few b { font-size: var(--fs-sub); }
  /* leading Today: large, the first thing under the title; unread is a solid ring in the text's colour, seen a hairline */
  .top:not(.few) { gap: 14px; margin-bottom: var(--s-5); scroll-padding-left: var(--gutter); }
  .top:not(.few) .s { width: 76px; gap: var(--s-2); scroll-snap-align: start; }
  .top:not(.few) .ring { width: 76px; height: 76px; }
  .top .new .ring { background: var(--text); }
  .top:not(.few) .in { border-width: 3px; }
  .solo { display: flex; justify-content: flex-end; margin-bottom: var(--s-3); }
  .dot { display: grid; place-items: center; width: var(--ctl-s); height: var(--ctl-s); border-radius: 50%; background: var(--fill); color: var(--text); }
  .dot:active { transform: scale(0.94); }
  /* "More": the same circle, a quiet fill in place of a logo, what is inside it drawn small */
  .more .in { background: var(--fill); color: var(--text-2); }
  .four { display: grid; grid-template-columns: repeat(2, auto); gap: 5px; }
  .three > :global(:last-child) { grid-column: span 2; justify-self: center; }
</style>
