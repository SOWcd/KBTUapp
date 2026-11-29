<script lang="ts" module>
  import type { AiAccount, AiLimits, AiMeter } from '../../lib/api/types';
  let last: AiLimits | null = null; // what the sheet showed last: it reopens whole at once, then the fresh read lands
</script>

<script lang="ts">
  // The creator's AI accounts and how much of each limit is spent (server logic/ailimits.py: one blob his own machine
  // pushes). The whole fleet on one screen with no scroll: a tile per account, four in a row, with two small rings, the
  // 5-hour window and the week (an account with a week alone has one). Monochrome; a ring's tint is the only warning
  // (amber: the week won't be spent at this pace, red: too late). Off is dimmed, no data is a dash. A tap opens the
  // tile's facts under its block: the resets, the target, a model's own limit, the warning in words.
  import Gauge from '@lucide/svelte/icons/gauge';
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import { api } from '../../lib/api';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { ago, dayNo, nowTs, time, weekdayShort } from '../../lib/time';
  import { resetIn, spentWeek } from '../../lib/aiLimits';
  import Sheet from '../../ui/Sheet.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay);
  let got = $state(last), now = $state(nowTs()), open = $state<string | null>(null);
  // Read on opening, on coming back to the app and on a tap on the "updated" line; the line's own minutes tick. (It once
  // said 59 min beside data 5 min old: the sheet had been read a moment before the next push and never again.)
  const load = () => api.aiLimits().then((l) => { got = last = l; now = nowTs(); }).catch(() => (got ??= { at: null, accounts: [] }));
  load();
  $effect(() => { const id = setInterval(() => (now = nowTs()), 30_000); return () => clearInterval(id); });
  const ts = (iso: string) => Math.floor(Date.parse(iso) / 1000);
  /** "18:00" today, "Thu 18:00" on another day */
  const at = (iso: string) => { const s = ts(iso); return (dayNo(s) === dayNo(now) ? '' : weekdayShort(s) + ' ') + time(s); };
  // ponytail: the pushed blob has no group for the Edu seats yet, so an "Edu …" name among ours is one; drop the name
  // test once the collector sends group "edu"
  const block = (a: AiAccount) => (a.group === 'ours' && /^edu\b/i.test(a.name) ? 'edu' : a.group);
  const groups = $derived((['me', 'ours', 'edu', 'owned'] as const).map((g) => ({ g, list: (got?.accounts ?? []).filter((a) => block(a) === g) })).filter((x) => x.list.length));
  // under a ring: the time to its reset (owner, Nov 29: the left ring is the 5 h one, the right the week's; no labels).
  // The 5 h window in minutes; the week in hours, in minutes in its last hour. Nothing once the reset is past (lib/aiLimits)
  const left = (m: AiMeter | null | undefined, hours = false) => {
    const s = resetIn(m, now);
    if (s == null) return '';
    return hours && s >= 3600 ? sw('ail.hrs', { n: Math.floor(s / 3600) }) : sw('ail.min', { n: Math.ceil(s / 60) });
  };
  const pct = (m?: { pct: number } | null) => (m ? Math.round(m.pct) + '%' : '–');
  const said = (a: AiAccount) => a.name + ': ' + (a.status === 'off' ? sw('ail.off') + ', ' : '')
    + (a.five || a.week ? [a.five && sw('ail.five') + ' ' + pct(a.five), a.week && sw('ail.week') + ' ' + pct(a.week)].filter(Boolean).join(', ') : sw('ail.error'));
</script>

<svelte:document onvisibilitychange={() => document.hidden || load()} />

{#snippet ring(label: string, m: { pct: number } | null | undefined, tint?: string | null)}
  <span class="rg">
    <span class={['ring', tint]}>
      <svg viewBox="0 0 36 36"><circle class="tr" cx="18" cy="18" r="15.5" />
        {#if m && m.pct > 0}<circle class="arc" cx="18" cy="18" r="15.5" pathLength="100" stroke-dasharray="{Math.min(100, m.pct)} 100" transform="rotate(-90 18 18)" />{/if}</svg>
      <b class="num">{m ? Math.round(m.pct) : '–'}</b>
    </span>
    <span class="rl">{label}</span>
  </span>
{/snippet}

{#snippet fact(label: string, m: { pct: number; reset?: string | null }, target?: number | null)}
  <span class="f"><span>{label}</span><span class="num"><b>{pct(m)}</b>{m.reset ? ' · ' + sw('ail.until', { when: at(m.reset) }) : ''}{target && target < 100 ? ' · ' + sw('ail.target', { n: target }) : ''}</span></span>
{/snippet}

<Sheet {overlay} icon={Gauge} heading={t('me.ai')}>
  {#if got}
    <button class="up" class:old={!!got.at && now - ts(got.at) > 1800} onclick={load}>{got.at ? sw('ail.updated', { when: ago(ts(got.at), now) }) : sw('ail.none')}</button>
    <div class="all">
      {#each groups as { g, list } (g)}
        {@const more = list.find((a) => a.name === open)}
        <section class="blk" style:--n={Math.min(4, list.length)}>
          <h3 class="cap">{sw(`ail.${g}`)}<span>{list.length}</span></h3>
          <div class="grid">
            {#each list as a (a.name)}
              {@const spent = spentWeek(a.week, now)}
              <button class="tile" class:off={a.status === 'off'} aria-expanded={open === a.name} aria-label={said(a)} onclick={() => (open = open === a.name ? null : a.name)}>
                <span class="nm"><b>{a.name}</b>{#if g === 'owned' && a.owner}<span>{a.owner}</span>{/if}</span>
                <span class="rings" class:spent aria-hidden="true">
                  {#if a.five || !a.week}{@render ring(left(a.five), a.five)}{/if}
                  {@render ring(left(a.week, true), a.week, a.level)}
                  <!-- the week is spent: the rings go grey and its reset time sits over them, big (owner, Nov 29) -->
                  {#if spent}<b class="wait num">{left(a.week, true)}</b>{/if}
                </span>
              </button>
            {/each}
          </div>
        </section>
        {#if more}
          <div class="more">
            <span class="mh"><b>{more.name}</b>{#if more.owner}<span>{more.owner}</span>{/if}
              {#if more.status === 'off'}<em>{sw('ail.off')}</em>{:else if !more.week && !more.five}<em>{sw('ail.error')}</em>{/if}</span>
            {#if more.five}{@render fact(sw('ail.five'), more.five)}{/if}
            {#if more.week}{@render fact(sw('ail.week'), more.week, more.target)}{/if}
            {#if more.extra}{@render fact(more.extra.label, more.extra)}{/if}
            {#if more.level}<p class={['say', more.level]}>{sw(`ail.${more.level}`, { pct: more.projected ?? 0, by: more.start_by ? at(more.start_by) : '' })}</p>{/if}
          </div>
        {/if}
      {/each}
    </div>
  {/if}
</Sheet>

<style>
  .up { display: block; margin: calc(var(--s-3) * -1) 2px var(--s-2); padding: var(--s-2) 0; font: var(--type-cap); color: var(--text-3); }
  .up.old { color: var(--warning-text); }
  /* one grid of four for every block: a block is as wide as its tiles (up to the row), so short ones share a row and
     the tiles line up across blocks; an opened tile's facts take a whole row under its block */
  .all { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); grid-auto-flow: row dense; gap: var(--s-4) 6px; }
  .blk { grid-column: span var(--n); min-width: 0; }
  .cap { margin: 0 2px 6px; font: var(--type-cap); color: var(--text-2); white-space: nowrap; }
  .cap span { margin-left: 0.4em; color: var(--text-3); }
  .grid { display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr)); gap: 6px; }
  .tile { display: flex; flex-direction: column; align-items: center; gap: var(--s-2); min-width: 0; padding: 10px var(--s-1) var(--s-2); border-radius: var(--r-m); background: var(--surface); box-shadow: var(--elev-1); text-align: center; }
  .tile:active, .tile[aria-expanded='true'] { background: var(--surface-2); }
  .tile.off > * { opacity: 0.4; }
  .nm { display: flex; flex-direction: column; max-width: 100%; }
  .nm > * { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .nm b { font: var(--type-cap); }
  .nm span { font: var(--type-micro); font-weight: 450; color: var(--text-3); }
  .rings { position: relative; display: flex; justify-content: center; gap: var(--s-1); width: 100%; }
  .rings.spent > .rg { opacity: 0.25; filter: grayscale(1); }
  .wait { position: absolute; inset: 0; display: grid; place-items: center; font: var(--type-heading); letter-spacing: var(--track-heading); color: var(--text); }
  .rg { display: flex; flex-direction: column; align-items: center; gap: 3px; flex: 0 1 34px; min-width: 0; }
  .ring { position: relative; width: 100%; aspect-ratio: 1; }
  .ring svg { width: 100%; height: 100%; fill: none; stroke-width: 3.5; stroke-linecap: round; }
  /* monochrome: ink on a quiet track; colour only as a warning's tint */
  .tr { stroke: var(--fill-2); }
  .arc { stroke: var(--text); }
  .pace .arc, .act .arc { stroke: var(--warning); }
  .late .arc { stroke: var(--danger); }
  .ring .num { position: absolute; inset: 0; display: grid; place-items: center; font: var(--type-micro); letter-spacing: -0.02em; }
  .rl { font: var(--type-micro); font-weight: 450; color: var(--text-3); white-space: nowrap; }
  .more { grid-column: 1 / -1; display: flex; flex-direction: column; gap: 6px; margin-top: calc(var(--s-2) * -1); padding: var(--s-3) var(--s-4); border-radius: var(--r-m); background: var(--fill); }
  .mh { display: flex; align-items: baseline; gap: var(--s-2); min-width: 0; }
  .mh b { font: var(--type-label); line-height: 1.3; overflow-wrap: anywhere; }
  .mh span, .mh em { font: var(--type-sub); font-style: normal; color: var(--text-3); }
  .mh em { margin-left: auto; flex: none; }
  .f { display: flex; justify-content: space-between; align-items: baseline; gap: var(--s-2); font: var(--type-sub); color: var(--text-3); }
  .f .num { text-align: right; }
  .f b { font-weight: 600; color: var(--text); }
  .say { margin: 0; font: var(--type-sub); color: var(--warning-text); }
  .say.late { color: var(--danger-text); }
</style>
