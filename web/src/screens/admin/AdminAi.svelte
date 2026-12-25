<script lang="ts">
  // Admin → AI: the translator of event and club texts (ai.py):
  // on or off, what it did today (UTC), its last error, how much is done, waits or failed three times (the failed can
  // get three more tries); and the AI chain (llm.py), each link's answers, failures and average answer time today (Google's lead first); the assistant's feedback (30 days, none of it tied to a person).
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import { api, type AdminAi } from '../../lib/api';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { sw, swn } from '../../lib/i18n/staff';
  import { haptic } from '../../lib/tg';
  import { dateInput, dayMonthShort, nowTs } from '../../lib/time';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay);
  let ai = $state<AdminAi | null>(null), busy = $state(false);
  const load = () => api.adminAi().then((x) => (ai = x)).catch(() => say(sw('common.error'), 'warning_3d'));
  $effect(() => { void load(); });
  // Munito's answers as rows: plain fields as they are, anything nested as short JSON
  const flat = (x: unknown): [string, string][] => (x && typeof x === 'object' ? Object.entries(x as Record<string, unknown>) : [])
    .map(([k, v]) => [k, typeof v === 'object' ? JSON.stringify(v).slice(0, 80) : String(v)]);
  async function retry() {
    busy = true;
    try { await api.aiRetry(); haptic.ok(); say(sw('ai.retried'), 'sparkles_3d'); await load(); }
    catch { haptic.error(); say(sw('common.error'), 'warning_3d'); }
    finally { busy = false; }
  }
</script>

<Sheet {overlay} full title={sw('ai.title')} icon={Sparkles}>
  {#if ai}
    <section class="top surface">
      <span class="st" class:on={ai.on}><i></i>{ai.on ? sw('ai.on') : sw('ai.off')}</span>
      <b class="num">{ai.today}</b><span class="t-foot">{sw('ai.today')}</span>
    </section>
    <h3 class="sec">{sw('ai.chain')}</h3>
    <div class="rows surface">
      {#each ai.chain as l (l)}
        {@const u = ai.usage[dateInput(nowTs())]?.[l]}
        <div class="r link"><span class="ellipsis model">{l}</span><i class="num">{u ? `${u[0]} ✓ · ${u[1]} ✕` : '—'}{#if u?.[3]} · {sw('ai.avg', { s: (u[2] / u[3] / 1000).toFixed(1) })}{/if}</i></div>
      {:else}<p class="t-foot none">{sw('ai.noChain')}</p>{/each}
    </div>
    {#each Object.entries(ai.accounts ?? {}) as [key, acc] (key)}
      <h3 class="sec">{key}</h3>
      <div class="rows surface">
        {#each ['usage', 'limits'] as const as part (part)}
          {#each flat(acc[part]) as [k, val] (k)}<div class="r link"><span class="ellipsis model">{part}.{k}</span><i class="num">{val}</i></div>{/each}
        {/each}
      </div>
    {/each}
    <div class="nums">
      <span class="surface"><b class="num">{ai.events.done}</b><i>{swn('ai.events', ai.events.done)}</i>{#if ai.events.waiting}<em>{sw('ai.waiting', { n: ai.events.waiting })}</em>{/if}</span>
      <span class="surface"><b class="num">{ai.clubs.done}</b><i>{swn('ai.clubs', ai.clubs.done)}</i>{#if ai.clubs.waiting}<em>{sw('ai.waiting', { n: ai.clubs.waiting })}</em>{/if}</span>
    </div>
    {#if ai.error}<p class="err surface"><b>{sw('ai.lastError')}</b><span class="selectable">{ai.error}</span></p>{/if}
    {#if ai.failed.length}
      <h3 class="sec">{sw('ai.failed')}</h3>
      <div class="rows surface">
        {#each ai.failed as f (f.kind + f.id)}
          <button class="r" onclick={() => (f.kind === 'event' ? sheets.event(f.id) : sheets.club(f.id))}><span class="ellipsis">{f.title}</span><i>{f.kind === 'event' ? sw('ai.event') : sw('ai.club')}</i></button>
        {/each}
      </div>
      <div class="go"><Button kind="secondary" size="m" full loading={busy} onclick={retry}>{sw('ai.retry')}</Button></div>
    {/if}
    <p class="t-foot note">{sw('ai.note')}</p>
    {@const as = ai.assistant}
    <h3 class="sec">{sw('ai.assistant')}</h3>
    <div class="rows surface">
      <div class="r link"><span>{sw('ai.votes', { up: as.up, down: as.downs })}</span></div>
      {#each as.care as w (w.week)}<div class="r link"><span class="ellipsis">{sw('ai.care')} · {sw('ai.week', { date: dayMonthShort(w.week * 7 * 86400) })}</span><i class="num">{w.n}</i></div>{/each}
    </div>
    {#each [['ai.unknown', as.unknown], ['ai.downTopics', as.down]] as const as [title, list] (title)}
      {#if list.length}
        <h3 class="sec">{sw(title)}</h3>
        <div class="rows surface">{#each list as x (x.topic)}<div class="r link"><span class="ellipsis">{x.topic}</span><i class="num">{x.n}</i></div>{/each}</div>
      {/if}
    {/each}
    {#if as.sent.length}
      <h3 class="sec">{sw('ai.sent')}</h3>
      <div class="rows surface">
        {#each as.sent as x (x.id)}<div class="qa selectable"><b>{x.q}</b><span>{x.a}</span><i>{dayMonthShort(x.day * 86400)}</i></div>{/each}
      </div>
    {/if}
    <p class="t-foot note">{sw('ai.asNote')}</p>
  {/if}
</Sheet>

<style>
  .top { display: flex; flex-direction: column; gap: 2px; padding: 16px; border-radius: var(--r-l); }
  .top b { font: 800 40px/1 var(--font-display); letter-spacing: -0.03em; margin-top: 10px; }
  .st { display: inline-flex; align-items: center; gap: 6px; align-self: flex-start; height: 26px; padding: 0 10px; border-radius: var(--r-full);
    background: var(--danger-soft); color: var(--danger-text); font: 650 var(--fs-sub)/1 var(--font-text); }
  .st i { width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
  .st.on { background: var(--success-soft); color: var(--success-text); }
  .model { font: 500 13px/1.2 ui-monospace, monospace; }
  .link { display: flex; justify-content: space-between; gap: 10px; }
  .none { padding: 12px 14px; }
  .nums { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 10px; }
  .nums span { display: flex; flex-direction: column; gap: 2px; padding: 14px; border-radius: var(--r-l); }
  .nums b { font: 750 26px/1 var(--font-display); }
  .nums i { font: 500 var(--fs-sub)/1.2 var(--font-text); font-style: normal; color: var(--text-2); }
  .nums em { font: 600 var(--fs-cap)/1.2 var(--font-text); font-style: normal; color: var(--warning-text); }
  .err { display: flex; flex-direction: column; gap: 4px; margin-top: 10px; padding: 12px 14px; border-radius: var(--r-l); font: 500 var(--fs-sub)/1.35 var(--font-text); }
  .err b { color: var(--danger-text); }
  .sec { margin: 22px 4px 10px; font: 760 var(--fs-sec)/1.1 var(--font-display); letter-spacing: -0.025em; }
  .rows { display: flex; flex-direction: column; border-radius: var(--r-l); overflow: hidden; }
  .r { display: flex; align-items: center; gap: 10px; min-height: 48px; padding: 0 14px; text-align: left; font: 600 var(--fs-body)/1.2 var(--font-text); }
  .r + .r { box-shadow: inset 0 1px 0 var(--line); }
  .r span { flex: 1; min-width: 0; }
  .r i { flex: none; font: 500 var(--fs-cap)/1 var(--font-text); font-style: normal; color: var(--text-3); }
  .go { margin-top: 10px; }
  .qa { display: flex; flex-direction: column; gap: 4px; padding: 12px 14px; font: 500 var(--fs-sub)/1.35 var(--font-text); }
  .qa + .qa { box-shadow: inset 0 1px 0 var(--line); }
  .qa span { color: var(--text-2); white-space: pre-wrap; }
  .qa i { font: 500 var(--fs-cap)/1 var(--font-text); font-style: normal; color: var(--text-3); }
  .note { margin: 16px 4px 0; }
</style>
