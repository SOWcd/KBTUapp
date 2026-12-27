<script lang="ts">
  // The semester recap (startapp=recap, the Afisha's door; only while recapOpen()), a story: the screen is the app's
  // ground and one live cloud of particles (Particles.svelte). It waits as a slow sphere, then stands as each fact's
  // number while the fact's line comes up under it. A tap anywhere goes on (the pill at the foot says so), a tap on the
  // left edge goes back; the hairlines on top are the story's length. The last step is my picture and this phone's ways
  // out with it; a guest gets the campus's facts and the sign-in.
  import { onMount } from 'svelte';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import { t } from '../../lib/i18n/index.svelte';
  import { rw } from '../../lib/i18n/recap';
  import { loadRecap, type Page } from '../../lib/recap';
  import { picture, share, ways, type Way } from '../../lib/recapShare';
  import { asStudent, loadMe, session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { count } from '../../lib/stats';
  import { haptic } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import Pane from '../../ui/Pane.svelte';
  import { big, paint } from './paint';
  import Particles from './Particles.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  let pages = $state.raw<Page[]>([]), ready = $state(false), i = $state(0), pic = $state.raw<Blob | null>(null), busy = $state<Way | null>(null);
  const student = !!session.me?.student;
  const p = $derived(pages[i]), fin = $derived(ready && i >= pages.length);
  const outs = $derived(pic ? ways(pic) : []);
  const failed = () => say(t('common.error'), 'pleading_face_3d');
  const step = (by: number) => { haptic.tap(); i = Math.max(0, Math.min(pages.length, i + by)); };

  let src = $state('');
  onMount(() => {
    loadRecap().then((got) => {
      pages = got; ready = true;
      // made as the story opens, long before the share tap: the phone's share sheet opens only within the tap (recapShare.ts)
      if (student && got.length) picture(paint(got)).then((b) => { pic = b; src = URL.createObjectURL(b); }, failed);
    }, () => { failed(); close(overlay.id); void loadMe(true); }); // switched off meanwhile: the door goes too
    return () => { if (src) URL.revokeObjectURL(src); };
  });
  let ended = false;
  $effect(() => { if (fin && !ended) { ended = true; count('do.recapend'); } });

  async function go(way: Way) {
    if (busy || !pic) return;
    busy = way;
    try { await share(way, pic); } catch { failed(); } finally { busy = null; }
  }
</script>

<Pane {overlay} title={rw('title')} icon={Sparkles} bare>
  <div class="recap">
    <div class="bar" aria-hidden="true">{#each { length: pages.length + 1 }, k}<i class:on={ready && k <= i}></i>{/each}</div>
    <!-- one screen; it scrolls only where a large text size makes a page taller than the phone -->
    <div class="page">
      {#if fin}
        <div class="fin">
          {#if !student}
            <p class="say">{rw('guest')}</p>
            <Button size="l" full kind="primary" onclick={() => { close(overlay.id); asStudent(() => sheets.recap(), 'recap'); }}>{rw('signIn')}</Button>
          {:else if !pages.length}
            <p class="say">{rw('empty')}</p>
          {:else}
            <div class="poster">{#if src}<img {src} alt={rw('mine')} />{/if}</div>
            <div class="acts">
              {#each outs as way, k (way)}<Button full kind={k ? 'gray' : 'primary'} loading={busy === way} onclick={() => go(way)}>{rw(way)}</Button>{/each}
            </div>
          {/if}
          {#if pages.length}<div class="again"><Button kind="gray" size="s" onclick={() => (i = 0)}>{rw('again')}</Button></div>{/if}
        </div>
      {:else}
        <div class="fact">
          {#if p}
            <button type="button" class="next" onclick={() => step(1)}><span class="pill glass glass-pill">{rw('next')}</span></button>
            <button type="button" class="prev" aria-label={rw('prev')} disabled={!i} onclick={() => step(-1)}></button>
          {/if}
          <div class="body" aria-live="polite">
            <p class="who">{p ? rw(p.own ? 'mine' : 'campus') : ''}</p>
            <div class="cloud"><Particles text={p ? big(p) : null} /></div>
            {#key i}<p class="line">{p?.line}</p>{/key}
          </div>
        </div>
      {/if}
    </div>
  </div>
</Pane>

<style>
  /* the whole story in one screen: the pane's own tail (the home line's strip and 40 px) is the rest */
  .recap { display: flex; flex-direction: column; height: calc(100% - var(--safe-bottom) - 40px); min-height: 380px; }
  .bar { flex: none; display: flex; gap: var(--s-1); margin-bottom: var(--s-4); }
  .bar i { flex: 1; height: 3px; border-radius: var(--r-full); background: var(--fill-2); transition: background-color var(--t-base) var(--ease); }
  .bar i.on { background: var(--text); }
  /* out to the screen's edges, so the cloud has the whole width and nothing is cut at the gutter */
  .page { flex: 1; min-height: 0; display: flex; flex-direction: column; margin: 0 calc(-1 * var(--gutter)) -32px; padding: 0 var(--gutter) 32px; /* 32 px into the pane's tail: the pill's shadow whole */
    overflow: hidden auto; overscroll-behavior: contain; scrollbar-width: none; }
  .page::-webkit-scrollbar { display: none; }
  .fact, .fin { position: relative; flex: 1 0 auto; display: flex; flex-direction: column; }

  /* the words lie over the tap: what is under them takes it */
  .body { position: relative; z-index: 1; flex: 1 0 auto; display: flex; flex-direction: column; justify-content: center;
    padding-bottom: calc(var(--ctl-m) + var(--s-6)); text-align: center; pointer-events: none; }
  .who { flex: none; min-height: 1.35em; margin: 0; font: var(--type-sub); color: var(--text-2); }
  .cloud { flex: 1 1 0; min-height: 96px; max-height: 220px; margin: 0 calc(-1 * var(--gutter)); }
  /* four lines' room, so the number stands at one height on every page */
  .line { flex: none; min-height: 4.8em; margin: var(--s-2) 0 0; font: var(--type-section); letter-spacing: var(--track-section); text-wrap: balance; overflow-wrap: break-word;
    animation: up var(--t-slow) var(--ease) 180ms backwards; }
  @keyframes up { from { opacity: 0; transform: translateY(12px); } }
  .next, .prev { position: absolute; inset: 0; margin: 0; border: 0; padding: 0; background: none; color: inherit; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  .next { display: flex; align-items: flex-end; justify-content: center; padding-bottom: var(--s-2); }
  .prev { z-index: 2; right: auto; width: 26%; }
  .prev:disabled { display: none; }
  .pill { display: inline-flex; align-items: center; min-height: var(--ctl-m); padding: 0 var(--s-7); border-radius: var(--r-full); font: var(--type-row); font-weight: 600;
    transition: transform var(--t-spring) var(--ease-bounce); }
  .next:active .pill { transform: scale(0.95); transition-duration: var(--t-press); }

  .fin { justify-content: center; gap: var(--s-4); }
  .say { margin: auto 0; font: var(--type-section); letter-spacing: var(--track-section); text-align: center; text-wrap: balance; }
  /* the picture whole, as tall as the room left: placed in a box of its own, so no height has to be known */
  .poster { position: relative; flex: 1 1 0; min-height: 180px; }
  .poster img { position: absolute; inset: 0; margin: auto; max-width: 100%; max-height: 100%; border-radius: var(--r-l);
    box-shadow: 0 0 0 1px var(--line-2), var(--elev-3); animation: pop var(--t-spring) var(--ease-bounce) backwards; }
  @keyframes pop { from { opacity: 0; transform: scale(0.94); } }
  /* the best way out a row of its own, the others side by side, or one under another where their words are too wide */
  .acts { flex: none; display: flex; flex-wrap: wrap; gap: var(--s-2); min-height: var(--ctl-m); }
  .acts > :global(*) { flex: 1 1 40%; }
  .acts > :global(:first-child) { flex-basis: 100%; }
  .again { flex: none; display: flex; justify-content: center; margin-top: calc(-1 * var(--s-1)); }
  @media (prefers-reduced-motion: reduce) { .line, .poster img { animation: none; } }
</style>
