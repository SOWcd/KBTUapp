<script lang="ts">
  // The semester recap (startapp=recap, the Afisha's door; only while recapOpen()): one fact at a time, then the picture
  // to share; a guest gets the campus's facts and the sign-in. Two looks until the owner picks one (?recap=a|b in the
  // address, startapp=recap_a|recap_b in Telegram; A without either):
  //   A  a story: each number gathers out of one live cloud of particles, a tap goes on (RecapA)
  //   B  a deck of black-glass cards swiped sideways, the last one the picture (RecapB)
  // This file is what they share: the facts, the picture made ahead of the tap, the ways out, the counters.
  import { onMount } from 'svelte';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import { t } from '../../lib/i18n/index.svelte';
  import { rw } from '../../lib/i18n/recap';
  import { loadRecap, type Page } from '../../lib/recap';
  import { picture, share, ways, type Way } from '../../lib/recapShare';
  import { asStudent, session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { count } from '../../lib/stats';
  import { tg } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import Pane from '../../ui/Pane.svelte';
  import { paintA, paintB } from './paint';
  import RecapA from './RecapA.svelte';
  import RecapB from './RecapB.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  const look = (new URLSearchParams(location.search).get('recap') ?? /^recap_(\w)$/.exec(tg.startParam)?.[1]) === 'b' ? 'b' : 'a';
  const Look = look === 'b' ? RecapB : RecapA;
  let pages = $state.raw<Page[]>([]), ready = $state(false), i = $state(0), pic = $state.raw<Blob | null>(null), busy = $state<Way | null>(null);
  const student = !!session.me?.student;
  const outs = $derived(pic ? ways(pic) : []);
  const failed = () => say(t('common.error'), 'pleading_face_3d');

  let src = $state('');
  onMount(() => {
    loadRecap().then((p) => {
      pages = p; ready = true;
      // made as the story opens, long before the share tap: the phone's share sheet opens only within the tap (recapShare.ts)
      if (student && p.length) picture((look === 'b' ? paintB : paintA)(p)).then((b) => { pic = b; src = URL.createObjectURL(b); }, failed);
    }, () => { failed(); close(overlay.id); });
    return () => { if (src) URL.revokeObjectURL(src); };
  });
  let ended = false;
  $effect(() => { if (ready && i >= pages.length && !ended) { ended = true; count('do.recapend'); } });

  async function go(way: Way) {
    if (busy || !pic) return;
    busy = way;
    try { await share(way, pic); } catch { failed(); } finally { busy = null; }
  }
</script>

<!-- the last step of either look: my picture and this phone's ways out with it, or a guest's way in -->
{#snippet finale()}
  <div class="fin">
    {#if !student}
      <p class="say">{rw('guest')}</p>
      <Button size="l" full kind="primary" onclick={() => { close(overlay.id); asStudent(() => sheets.recap(), 'recap'); }}>{rw('signIn')}</Button>
    {:else}
      <div class="poster">{#if src}<img {src} alt={rw('mine')} />{/if}</div>
      <div class="acts">
        {#each outs as way, k (way)}<Button full kind={k ? 'gray' : 'primary'} loading={busy === way} onclick={() => go(way)}>{rw(way)}</Button>{/each}
      </div>
    {/if}
  </div>
{/snippet}

<Pane {overlay} title={rw('title')} icon={Sparkles} bare>
  <div class="recap"><Look {pages} {ready} bind:i {finale} /></div>
</Pane>

<style>
  /* the whole page in one screen: the pane's own tail (the home line's strip and 40 px) is the rest */
  .recap { height: calc(100% - var(--safe-bottom) - 40px); min-height: 380px; }
  .fin { flex: 1; min-height: 0; display: flex; flex-direction: column; justify-content: center; gap: var(--s-4); }
  .say { margin: auto 0; font: var(--type-section); letter-spacing: var(--track-section); text-align: center; text-wrap: balance; }
  /* the picture whole, as tall as the room left: placed in a box of its own, so no height has to be known */
  .poster { position: relative; flex: 1; min-height: 160px; }
  .poster img { position: absolute; inset: 0; margin: auto; max-width: 100%; max-height: 100%; border-radius: var(--r-l);
    box-shadow: 0 0 0 1px var(--line-2), var(--elev-3); animation: pop var(--t-spring) var(--ease-bounce) backwards; }
  @keyframes pop { from { opacity: 0; transform: scale(0.94); } }
  .acts { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-2); min-height: var(--ctl-m); }
  .acts > :global(:first-child), .acts > :global(:last-child:nth-child(2)) { grid-column: 1 / -1; }
  @media (prefers-reduced-motion: reduce) { .poster img { animation: none; } }
</style>
