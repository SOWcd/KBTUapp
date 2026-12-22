<script lang="ts">
  // The event editor's step one (KRI, editorKri): paste the announcement or say it in a few words; KRI fills the card
  // and asks only what is missing, in this same line; what it didn't say and what now differs, each a tap from its field.
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import Composer from '../../ui/Composer.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import type { Editor } from './editorState.svelte';

  let { ed }: { ed: Editor } = $props();
  const kri = $derived(ed.kri);
  const DIFF_KEY = { date: 'ed.date', start: 'ed.start', end: 'ed.end', place: 'ed.place', price: 'ex.price', onlineUrl: 'ed.onlineLink' } as const;

  // a missing one tapped: its picker, or the place's page
  function jump(k: 'date' | 'time' | 'place') {
    haptic.tap();
    if (k === 'place') { ed.open('place'); return; }
    const el = ed.panel?.querySelector<HTMLInputElement>(`.when input[type=${k}]`);
    el?.scrollIntoView({ block: 'center', behavior: 'smooth' });
    try { el?.showPicker(); } catch { el?.focus(); }
  }
</script>

<section class="kri" class:busy={kri.filling}>
  <p class="kq"><Sparkles size={16} strokeWidth={2.2} /><span>{kri.filling ? t('as.thinking') : sw(`ed.chat.${kri.next}`)}</span></p>
  <Composer bind:value={ed.said} placeholder={sw(kri.next === 'payTo' ? 'ed.payTo' : kri.next === 'payPhone' ? 'ed.payPhone' : kri.turns ? 'ed.chatPh' : 'ed.kriPh')}
    maxlength={4000} sending={kri.filling} onsend={kri.tell} pill />
  {#if kri.lacks.length}
    <!-- what the announcement didn't say: each one tapped goes to its field -->
    <div class="miss">
      <span>{sw('ed.missing')}</span>
      {#each kri.lacks as k (k)}<button class="mk" onclick={() => jump(k)}>{sw(k === 'date' ? 'ed.date' : k === 'time' ? 'ed.time' : 'ed.place')}</button>{/each}
    </div>
  {/if}
  {#if kri.differs.length}
    <!-- the new text says otherwise: the form's value stays; a tap takes the new one -->
    <div class="miss">
      <span>{sw('ed.differs')}</span>
      {#each kri.differs as d (d.k)}<button class="mk" onclick={() => kri.take(d)}>{sw(DIFF_KEY[d.k])}: {d.k === 'price' ? `${d.v} ₸` : d.v}</button>{/each}
    </div>
  {/if}
</section>

<style>
  /* its question as the surface's head, the field under it, then what is missing or differs */
  .kri { display: flex; flex-direction: column; gap: var(--s-3); padding: var(--s-4); border-radius: var(--r-group); background: var(--surface); box-shadow: var(--card-rim); }
  .kq { display: flex; align-items: flex-start; gap: var(--s-2); font: 500 var(--fs-body)/1.35 var(--font-text); color: var(--text); }
  .kq > :global(svg) { flex: none; margin-top: 3px; color: var(--text-2); }
  .kq span { animation: say 320ms var(--ease) backwards; }
  .kri.busy .kq span { color: var(--text-2); animation: pulse 1.2s ease-in-out infinite; }
  @keyframes say { from { opacity: 0; transform: translate3d(0, 4px, 0); } }
  @keyframes pulse { 50% { opacity: 0.5; } }
  .miss { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s-2); }
  .miss > span { font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .mk { padding: 6px var(--s-3); border-radius: var(--r-full); background: var(--fill); color: var(--text); font: 600 var(--fs-sub)/1 var(--font-text); }
  .mk:active { background: var(--fill-2, var(--fill)); transform: scale(0.96); }
</style>
