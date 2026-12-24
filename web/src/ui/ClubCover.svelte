<script lang="ts">
  // A club's cover, the frame of the recruiting badges on Clubs: its own badge (the lanyard's art and colours, the
  // medallion top right), or its logo's colours where it has no lanyard yet. The words lie on it, left; the lanyard's
  // metal strip at the foot holds `children`. The art holds still (a sheet rises with it: no moving scene under it).
  //   tag     the caps line under the name;  sub: the grey line under that
  //   onedit  the medallion is a button named `edit` (the club's own people change its logo there)
  import type { Snippet } from 'svelte';
  import Camera from '@lucide/svelte/icons/camera';
  import type { OrgRef } from '../lib/api';
  import { clubLook, lookVars, skinOf } from '../lib/awards';
  import { service } from '../lib/clubs';
  import { coverOf } from '../lib/covers';
  import LanyardBand from './LanyardBand.svelte';
  import OfficeMark from './OfficeMark.svelte';
  import OfficialMark from './OfficialMark.svelte';
  import OrgLogo from './OrgLogo.svelte';
  import OrgMedal from './OrgMedal.svelte';

  let { org, tag, sub, edit, onedit, children }: { org: OrgRef; tag?: string; sub?: string; edit?: string; onedit?: () => void; children?: Snippet } = $props();
  const look = $derived(skinOf(org));
  const club = $derived(!!look && !!clubLook(look));
</script>

<div class={['cover', { club }]} style={look && club ? lookVars(look) : undefined} style:background={look ? undefined : coverOf(org)}>
  {#if look}<LanyardBand {look} wide qr />{:else}<i class="lit"></i>{/if}
  <svelte:element this={onedit ? 'button' : 'span'} class="medal" role={onedit ? 'button' : undefined} onclick={onedit} aria-label={onedit ? edit : undefined}>
    {#if look}<OrgMedal {look} logo={org.logo ?? null} />{:else}<span class="rim"><OrgLogo {org} size={46} /></span>{/if}
    {#if onedit}<i class="cam"><Camera size={13} strokeWidth={2.2} /></i>{/if}
  </svelte:element>
  <div class="id">
    <h2 class="clamp-2">{org.name}{#if org.official && org.kind === 'club'}<span class="ok"><OfficialMark size={18} explain /></span>{/if}{#if service(org)}<span class="ok"><OfficeMark size={17} /></span>{/if}</h2>
    {#if tag}<i class="ellipsis">{tag}</i>{/if}
    {#if sub}<small class="ellipsis">{sub}</small>{/if}
  </div>
  {#if children}<div class="strip">{@render children()}</div>{/if}
</div>

<style>
  /* the words and the strip stand in the flow, so the cover grows with a large text size */
  .cover { position: relative; display: flex; flex-direction: column; justify-content: space-between; gap: var(--s-1); min-height: 172px; padding: 18px 14px 14px; overflow: hidden; border-radius: var(--r-l); color: var(--on-accent); box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.28); }
  .cover.club { background: linear-gradient(155deg, var(--c1), var(--c2) 55%, var(--c3)); color: var(--ink); }
  .cover :global(.band *) { animation-play-state: paused !important; }
  /* no lanyard yet: its logo's colours under a white gleam and a soft shade behind the words */
  .lit { position: absolute; inset: 0; background: radial-gradient(80% 110% at 100% 0%, rgba(255, 255, 255, 0.34), transparent 62%), linear-gradient(90deg, rgba(0, 0, 0, 0.22), transparent 60%); }
  .medal { position: absolute; top: 14px; right: 14px; width: 52px; height: 52px; color: inherit; }
  .rim { display: block; padding: 3px; border-radius: var(--r-m); background: rgba(255, 255, 255, 0.85); box-shadow: 0 6px 14px -6px rgba(0, 0, 0, 0.4); }
  .rim :global(.logo) { border-radius: var(--r-s) !important; }
  .cam { position: absolute; right: -5px; bottom: -5px; display: grid; place-items: center; width: 22px; height: 22px; border-radius: var(--r-full); background: var(--surface-solid); color: var(--text); box-shadow: var(--elev-2); }
  /* the words keep to the left: the medallion and the lanyard's figure own the right */
  .id { position: relative; margin: 0 70px 0 4px; display: flex; flex-direction: column; align-items: flex-start; }
  h2 { font: 700 var(--fs-sec)/1.12 var(--font-display); letter-spacing: -0.025em; text-wrap: balance; text-shadow: var(--tsh, 0 1px 10px rgba(0, 0, 0, 0.28)); }
  .ok { display: inline-flex; margin-left: 6px; vertical-align: -2px; }
  .id i { max-width: 100%; margin-top: 6px; font: 700 var(--fs-micro)/1.3 var(--font-text); font-style: normal; letter-spacing: 0.12em; text-transform: uppercase; color: var(--role, inherit); }
  .id small { max-width: 100%; margin-top: 3px; font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--ink2, rgba(255, 255, 255, 0.84)); }
  /* the strip: the lanyard's own metal (its --h colours), pearl for a club without one */
  .strip { position: relative; margin-top: auto; display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); min-height: var(--ctl-s); padding: 4px var(--s-3);
    border-radius: var(--r-s); background: linear-gradient(100deg, var(--h1, white), var(--h2, rgb(232, 236, 246)) 50%, var(--h1, white)); color: var(--h3, var(--ink));
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.5), inset 0 -1px 2px rgba(0, 0, 0, 0.18), 0 4px 12px -6px rgba(0, 0, 0, 0.45);
    font: 800 var(--fs-micro)/1 var(--font-text); letter-spacing: 0.08em; text-transform: uppercase; font-variant-numeric: tabular-nums; }
</style>
