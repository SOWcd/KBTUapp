<script lang="ts">
  // The semester recap (startapp=recap, only while session.me.recap): one fact a page, then the picture to share; a guest
  // gets the campus's pages and the sign-in. shortcut: a plain sheet that proves the data and the sharing road; the
  // designed story replaces this file and paint().
  import { onMount } from 'svelte';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import { t } from '../../lib/i18n/index.svelte';
  import { rw } from '../../lib/i18n/recap';
  import { loadRecap, type Page } from '../../lib/recap';
  import { H, picture, share, W, ways, type Way } from '../../lib/recapShare';
  import { asStudent, session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { count } from '../../lib/stats';
  import Button from '../../ui/Button.svelte';
  import Sheet from '../../ui/Sheet.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  let pages = $state.raw<Page[]>([]), i = $state(0), pic = $state.raw<Blob | null>(null), busy = $state<Way | null>(null);
  const student = $derived(!!session.me?.student), last = $derived(pages.length > 0 && i === pages.length - 1);
  const failed = () => say(t('common.error'), 'pleading_face_3d');

  onMount(() => { loadRecap().then((p) => { pages = p; if (p.length === 1) end(); }, () => { failed(); close(overlay.id); }); });
  function next() { i++; if (last) end(); }
  function end() {
    count('do.recapend');
    if (student) picture(paint).then((b) => { pic = b; }, failed); // ready before the tap (recapShare.ts)
  }

  function paint(g: CanvasRenderingContext2D) {
    g.fillStyle = 'black'; g.fillRect(0, 0, W, H);
    g.fillStyle = 'white';
    g.font = '700 84px system-ui, sans-serif'; g.fillText(rw('mine'), W / 2, 330);
    pages.filter((p) => p.own).slice(0, 6).forEach((p, k) => {
      g.font = '700 72px system-ui, sans-serif'; g.fillText(String(p.value), W / 2, 520 + k * 205, W - 160);
      g.font = '400 34px system-ui, sans-serif'; g.fillText(p.line, W / 2, 575 + k * 205, W - 120);
    });
  }

  async function go(way: Way) {
    if (busy || !pic) return;
    busy = way;
    try { await share(way, pic); } catch { failed(); } finally { busy = null; }
  }
</script>

<Sheet {overlay} title={rw('title')} icon={Sparkles}>
  {#if pages[i]}
    {@const p = pages[i]}
    <div class="page" aria-live="polite">
      <p class="t-callout">{rw(p.own ? 'mine' : 'campus')}</p>
      <h2 class="t-h1">{p.value}</h2>
      <p>{p.line}</p>
      {#if last && !student}<p class="t-callout">{rw('guest')}</p>{/if}
    </div>
  {/if}
  {#snippet footer()}
    <div class="acts">
      {#if !last}<Button size="l" full kind="primary" disabled={!pages.length} onclick={next}>{rw('next')}</Button>
      {:else if !student}<Button size="l" full kind="primary" onclick={() => { close(overlay.id); asStudent(() => sheets.recap(), 'recap'); }}>{rw('signIn')}</Button>
      {:else if pic}{#each ways(pic) as way (way)}<Button full loading={busy === way} onclick={() => go(way)}>{rw(way)}</Button>{/each}{/if}
    </div>
  {/snippet}
</Sheet>

<style>
  .page { display: flex; flex-direction: column; justify-content: center; gap: var(--s-3); min-height: 240px; text-align: center; }
  .page h2 { overflow-wrap: anywhere; }
  .page p { text-wrap: balance; }
  .acts { display: flex; flex-direction: column; gap: var(--s-1); }
</style>
