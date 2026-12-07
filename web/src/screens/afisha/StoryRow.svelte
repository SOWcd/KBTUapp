<script lang="ts">
  // Clubs' stories, and before them one more circle, "More": the campus map, the Feed, the Gallery and the News in
  // one menu (owner, Nov 27: four round buttons had no place of their own; a menu at a circle works in Telegram and on the web alike).
  import { untrack } from 'svelte';
  import { SvelteSet } from 'svelte/reactivity';
  import type { OrgRef } from '../../lib/api';
  import { data, loadNews } from '../../lib/state/data.svelte';
  import { ui } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { nowTs } from '../../lib/time';
  import { storyGroups, seenEv } from '../../lib/posts';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import MapIcon from '@lucide/svelte/icons/map';
  import Play from '@lucide/svelte/icons/play';
  import Images from '@lucide/svelte/icons/images';
  import Newspaper from '@lucide/svelte/icons/newspaper';
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import { menu } from '../../ui/menu';
  import { areaOn, kriCorner } from '../../lib/state/session.svelte';
  import { openMapFrom, irisFrom } from '../../lib/state/sheets';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { nameOf } from '../../lib/short'; // a school by its abbreviation, a club in full ("EC" looked like a bug)

  // feed: there are events to show in a row; bar: the Afisha's top row has the map and, with no circles, "More"
  // (List.svelte asks `solo` and calls `openMore`), so neither is drawn here
  let { feed = false, bar = false }: { feed?: boolean; bar?: boolean } = $props();

  // fresh each time List comes into view, quietly (the last copy shows meanwhile)
  $effect(() => { if (ui.tab === 'afisha') void untrack(() => loadNews(true)); });
  // a club whose full name runs past its circle ("Club Fem...") goes by its short name; measured, once each
  const tight = new SvelteSet<number>();
  // (by the text's own width, so a row laid out on a hidden tab measures right too; 66: the circle's width, .s)
  let pen: CanvasRenderingContext2D | null = null;
  function fit(node: HTMLElement, o: OrgRef) {
    if (!o.abbr) return;
    pen ??= document.createElement('canvas').getContext('2d');
    if (!pen) return;
    pen.font = getComputedStyle(node).font;
    if (pen.measureText(nameOf(o)).width > 66) tight.add(o.id);
  }
  // a new event earns a circle only from an official organization or one I'm in or follow, as the posts do (server _REACH)
  const reach = $derived(new Set(data.orgs.filter((o) => o.official || o.kind !== 'club' || o.top || o.myRole || o.subscribed).map((o) => o.id)));
  const groups = $derived(storyGroups(data.news?.casts ?? [], data.news?.posts ?? [], nowTs(), data.events.filter((e) => reach.has(e.org.id)), seenEv).filter((g) => g.org.kind === 'club'));
  // one or two stories: small pills in one line, not a 100 px row for a lone circle (the hero starts higher)
  const few = $derived(groups.length < 3);
  // the map only once KRI took the bar's corner (a guest's corner is the map itself). Each opens out of this circle (the iris)
  const more = $derived([
    ...(!bar && kriCorner() && areaOn('map') ? [{ icon: MapIcon, label: t('map.open'), go: (e: MouseEvent) => openMapFrom(e) }] : []),
    ...(feed ? [{ icon: Play, label: t('list.inRow'), go: (e: MouseEvent) => { irisFrom(e); sheets.feed(); } }] : []),
    { icon: Images, label: t('gallery.title'), go: (e: MouseEvent) => { irisFrom(e); sheets.gallery(); } },
    { icon: Newspaper, label: t('page.news'), go: (e: MouseEvent) => { irisFrom(e); sheets.news(); } },
  ]);
  export const solo = (): boolean => !groups.length;
  export function openMore(ev: MouseEvent) {
    haptic.select();
    const from = { currentTarget: ev.currentTarget } as MouseEvent; // the menu's pick has no event of its own: the circle is where it opens from
    menu(ev.currentTarget as Element, more.map((m) => ({ label: m.label, icon: m.icon, onselect: () => m.go(from) })), 'end');
  }
</script>

{#if !groups.length}{#if !bar}
  <!-- no circles: "More" is no chip alone in a row, it is one quiet round button at the right -->
  <div class="solo"><button class="dot" data-more aria-haspopup="menu" aria-label={t('common.more')} onclick={openMore}><Ellipsis size={18} /></button></div>
{/if}{:else}
<div class={['row hscroll', { few }]}>
  <!-- first, before the clubs: at the row's end it was off the screen once three clubs had stories -->
  <button class="s more" data-more aria-haspopup="menu" onclick={openMore}>
    <span class="ring"><span class="in">{#if few}<Ellipsis size={18} />{:else}<span class="four" class:three={more.length === 3}>{#each more as m (m.label)}<m.icon size={15} strokeWidth={2} />{/each}</span>{/if}</span></span>
    <b class="ellipsis">{t('common.more')}</b>
  </button>
  {#each groups as g, i (g.org.id)}
    <button class="s" class:new={g.unread} onclick={() => sheets.stories(groups, i)}>
      <span class="ring"><span class="in"><OrgLogo org={g.org} size={few ? 28 : 54} /></span></span>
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
  .few { margin-bottom: var(--s-3); }
  .few .s { flex-direction: row; width: auto; max-width: 70%; gap: var(--s-2); padding-right: var(--s-3); border-radius: var(--r-full); background: var(--fill); }
  .few .ring { width: var(--ctl-s); height: var(--ctl-s); padding: 2px; }
  .few .in { border-width: 2px; }
  .few b { font-size: var(--fs-sub); }
  .solo { display: flex; justify-content: flex-end; margin-bottom: var(--s-3); }
  .dot { display: grid; place-items: center; width: var(--ctl-s); height: var(--ctl-s); border-radius: 50%; background: var(--fill); color: var(--text); }
  .dot:active { transform: scale(0.94); }
  /* "More": the same circle, a quiet fill in place of a logo, what is inside it drawn small */
  .more .in { background: var(--fill); color: var(--text-2); }
  .four { display: grid; grid-template-columns: repeat(2, auto); gap: 5px; }
  .three > :global(:last-child) { grid-column: span 2; justify-self: center; }
</style>
