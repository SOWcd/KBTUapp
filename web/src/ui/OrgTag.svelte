<script lang="ts">
  // Who puts an event on, on a photo (the Feed, the event sheet's header): the club's own mark and name; StudEx as its
  // wordmark, the one on its lanyard (a microphone emoji isn't StudEx). Co-hosted: both marks, "Crystal × JCC"; with
  // `onpick` each name opens its own club. `plain`: off the photo, on the sheet itself: no pill, the theme's ink.
  import type { Id, OrgRef } from '../lib/api';
  import { skinOf } from '../lib/awards';
  import OrgLogo from './OrgLogo.svelte';
  import { nameOf } from '../lib/short';
  import { service } from '../lib/clubs';
  import OfficeMark from './OfficeMark.svelte';
  let { org, co = null, onpick, plain = false }: { org: OrgRef; co?: OrgRef | null; onpick?: (id: Id) => void; plain?: boolean } = $props();
</script>

{#if co}
  <span class="tag" class:plain>
    <span class="pair"><OrgLogo {org} size={plain ? 24 : 20} /><OrgLogo org={co} size={plain ? 24 : 20} /></span>
    {#if onpick}
      <button class="nm ellipsis" onclick={() => onpick(org.id)}>{nameOf(org)}</button><span class="x" aria-hidden="true">×</span><button class="nm ellipsis" onclick={() => onpick(co.id)}>{nameOf(co)}</button>
    {:else}<span class="ellipsis">{nameOf(org)} × {nameOf(co)}</span>{/if}
  </span>
{:else if skinOf(org) === 'studex'}<span class="tag sx" aria-label={org.name}><b><i>STUD</i>EX</b></span>
{:else}<span class="tag" class:plain><OrgLogo {org} size={plain ? 24 : 20} /><span class="ellipsis">{nameOf(org)}</span>{#if service(org)}<OfficeMark size={14} />{/if}</span>{/if}

<style>
  .tag { display: inline-flex; align-items: center; gap: 7px; max-width: 100%; height: fit-content; min-height: 30px; padding: 3px 12px 3px 5px; border-radius: var(--r-full);
    background: rgba(12, 14, 24, 0.42); color: #fff; font: var(--type-label); }
  .tag :global(.logo) { border-radius: 50% !important; }
  .tag :global(.svc) { color: inherit; margin-left: -2px; } /* KBTU's own service, white on the photo like its name */
  /* two marks, the second over the first's edge */
  .pair { display: flex; flex: none; }
  .pair :global(.logo + .logo) { margin-left: -6px; box-shadow: 0 0 0 1.5px rgba(12, 14, 24, 0.42); }
  .nm { min-width: 0; color: inherit; font: inherit; }
  .nm:active { opacity: 0.7; transform: none; }
  .x { flex: none; opacity: 0.7; margin: 0 -2px; }
  .plain { padding: 0; background: none; color: var(--text); font: 600 var(--fs-body)/1.3 var(--font-text); }
  .plain .pair :global(.logo + .logo) { box-shadow: 0 0 0 1.5px var(--sheet); }
  .plain .nm { padding-block: 8px; }
  .sx { padding: 3px 13px; background: #fff; box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25); }
  .sx b { font: 900 15px/1 var(--font-display); letter-spacing: -0.02em; color: #173064; }
  .sx i { font-style: normal; color: #CF3428; }
</style>
