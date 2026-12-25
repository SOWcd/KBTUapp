<script lang="ts">
  // A club or school as one compact row (the Clubs tab's lists and "All clubs"): its mark, its name with
  // the ✓ and the Student Government mark, one line under it, and › (or what the list puts there instead). The club's
  // page grows out of the row and goes back into it (ui/rise.ts).
  import type { Snippet } from 'svelte';
  import OfficialMark from './OfficialMark.svelte';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import type { Org } from '../lib/api';
  import { riseFrom, sheets } from '../lib/state/sheets';
  import { prefetchClub } from '../lib/state/data.svelte';
  import { touchAhead } from '../lib/touch';
  import OrgLogo from './OrgLogo.svelte';
  import FriendsLine from './FriendsLine.svelte';
  import GovMark from './GovMark.svelte';
  import OfficeMark from './OfficeMark.svelte';
  import { service } from '../lib/clubs';

  // social: my friends in it take the line, when there are any
  let { org: o, name, sub = '', hot = false, social = false, end }: { org: Org; name?: string; sub?: string; hot?: boolean; social?: boolean; end?: Snippet } = $props();
</script>

<div class="row kb-row"> <!-- kb-row: a plain Row under it draws its line -->
  <button class="open" onpointerdown={(ev) => touchAhead(ev, () => prefetchClub(o.id))} onclick={(ev) => { riseFrom(ev.currentTarget.parentElement); void sheets.club(o.id); }} aria-label={o.name}></button>
  <OrgLogo org={o} size={40} />
  <span class="txt">
    <span class="nm"><b class="ellipsis">{name ?? o.name}</b>{#if o.official && o.kind === 'club'}<OfficialMark size={15} />{/if}{#if o.gov}<GovMark size={14} />{/if}{#if service(o)}<OfficeMark size={14} />{/if}</span>
    {#if social && o.friends.length}<small><FriendsLine org={o} /></small>
    {:else if sub}<small class="ellipsis" class:hot>{#if hot}<i></i>{/if}{sub}</small>{/if}
  </span>
  <span class="end">
    {#if end}{@render end()}{:else}<span class="chev"><ChevronRight size={18} /></span>{/if}
  </span>
</div>

<style>
  .row { position: relative; display: flex; align-items: center; gap: 12px; min-height: 60px; padding: 8px 12px 8px 10px; }
  .row:active:not(:has(.end :active)) { background: var(--surface-2); }
  .row:not(:first-child) { box-shadow: inset 0 1px 0 var(--line); }
  .open { position: absolute; inset: 0; z-index: 1; border-radius: inherit; }
  .txt { flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: flex-start; gap: 3px; pointer-events: none; }
  .nm { display: flex; align-items: center; gap: 4px; min-width: 0; max-width: 100%; }
  .nm b { font: 600 var(--fs-body)/1.2 var(--font-text); color: var(--text); }
  /* a narrow phone with a button at the end: the name takes two lines rather than "Open ..." (320 px) */
  @media (max-width: 360px) { .nm b { white-space: normal; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; } }
  small { display: block; max-width: 100%; font: 500 var(--fs-sub)/1.25 var(--font-text); color: var(--text-3); }
  small.hot { font-weight: 600; color: var(--accent-text); }
  small.hot i { display: inline-block; width: 6px; height: 6px; margin: 0 6px 1px 0; border-radius: 50%; background: #46D6FF; vertical-align: middle; }
  .end { position: relative; z-index: 2; flex: none; }
  .chev { display: flex; margin-right: 2px; color: var(--text-3); opacity: 0.6; pointer-events: none; } /* the tap is the row's */
</style>
