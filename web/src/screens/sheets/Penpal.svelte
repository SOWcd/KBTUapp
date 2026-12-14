<script module lang="ts">
  import type { Penpal } from '../../lib/api';
  export const CONSENT = 'pp1'; // the feature's own consent (server penpal.CONSENT): the rules' box, "I am 18" in it
  let last = $state<Penpal | null>(null); // the last answer: a reopened sheet shows it in the tap's frame, then reads again
  let tmp = 0; // pending messages can outlive the sheet that sent them
</script>

<script lang="ts">
  // The New Year pen pal (server penpal.view), one sheet for its four states: the rules with their one box (first time,
  // or after a pair ended), waiting for the day's batch, the chat, and a pair that ended. The other side is only ever a
  // mask (pp.mask0..15); a message says only whether it is mine. Read as it opens and as the app comes back (no
  // polling: the bot's push without words brings people back). A send shows in the same frame and is put back if it
  // fails; ⋯ leaves or reports (both asked first); a report shuts the thread for both and sends it to the app's staff.
  // As tall as what it says (a long chat scrolls inside): Profile and my badge stay in sight above it.
  import { tick } from 'svelte';
  import Mail from '@lucide/svelte/icons/mail';
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import { api, ApiErr, type SantaMsg } from '../../lib/api';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { dayNo, nowTs, time } from '../../lib/time';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import Composer from '../../ui/Composer.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import { menu } from '../../ui/menu';

  let { overlay }: { overlay: Overlay } = $props();
  const mask = (n: number) => t(`pp.mask${n}` as 'pp.mask0');
  let agree = $state(false);
  let busy = $state(false);
  let draft = $state('');
  let list = $state<HTMLDivElement>();
  const pair = $derived(last?.pair);
  const live = $derived(!!pair && !pair.ended);
  // the rules: never agreed, or a pair just ended and a new one is asked for
  let again = $state(false);
  const rules = $derived(!!last && !last.why && last.open && !last.waiting && (!pair || again) && last.joinsLeft > 0);

  const read = () => { if (!document.hidden) api.penpal().then((s) => { last = s; }).catch(() => { if (!last) say(t('common.error'), 'warning_3d'); }); };
  $effect(() => { read(); document.addEventListener('visibilitychange', read); return () => document.removeEventListener('visibilitychange', read); });
  $effect(() => { if (pair?.msgs.length) void tick().then(() => list?.lastElementChild?.scrollIntoView({ block: 'end' })); });

  const fail = (e: unknown) => {
    const code = e instanceof ApiErr ? e.code : '';
    haptic.error(); say(t(code === 'rate_limited' ? 'pp.limit' : code === 'closed' ? 'pp.closed' : 'common.error'), 'warning_3d');
    if (code === 'closed') read(); // the other side left meanwhile: show the pp.left screen, not only the pp.closed toast
  };
  async function join() {
    if (busy || (!last?.consent && !agree)) return;
    busy = true; haptic.tap();
    try { last = await api.penpalJoin(CONSENT); again = false; haptic.ok(); } catch (e) { fail(e); read(); } finally { busy = false; }
  }
  function send() {
    const text = draft.split(/\s+/).filter(Boolean).join(' ');
    const p = last?.pair;
    if (!text || !p || p.ended) return;
    const mine: SantaMsg = { id: --tmp, mine: true, text, at: nowTs() };
    p.msgs.push(mine); draft = ''; haptic.tap();
    api.penpalWrite(text).then((m) => {
      const i = last?.pair?.msgs.findIndex((x) => x.id === mine.id) ?? -1;
      if (i >= 0) last!.pair!.msgs[i] = m; // the server's copy: links and numbers cut
    }, (e) => {
      if (last?.pair) last.pair.msgs = last.pair.msgs.filter((x) => x.id !== mine.id);
      if (!draft) draft = text;
      fail(e); read();
    });
  }
  async function leave() {
    if (!(await sheets.ask({ title: t('pp.leaveAsk'), text: t('pp.leaveText'), ok: t('pp.leave'), cancel: t('common.cancel'), danger: true }))) return;
    try { last = await api.penpalLeave(); haptic.soft(); } catch (e) { fail(e); }
  }
  async function report() {
    if (!(await sheets.ask({ title: t('pp.reportAsk'), text: t('pp.reportText'), ok: t('pp.reportGo'), cancel: t('common.cancel'), danger: true }))) return;
    try { last = await api.penpalReport(); haptic.soft(); say(t('pp.reported'), 'locked_3d'); } catch (e) { fail(e); }
  }
  async function stopWaiting() {
    try { last = await api.penpalLeave(); haptic.soft(); } catch (e) { fail(e); }
  }
  const more = (e: MouseEvent) => menu(e.currentTarget as Element, [
    { label: t('cm.report'), onselect: report },
    { label: t('pp.leave'), destructive: true, onselect: leave },
  ], 'end');
  const at = $derived(last?.waiting ? time(last.waiting) : '');
  const today = $derived(!!last?.waiting && dayNo(last.waiting) === dayNo(nowTs()));
</script>

<Sheet {overlay} title={t('pp.title')} icon={Mail} heading={live && pair ? mask(pair.other) : t('pp.title')}>
  {#snippet actions()}
    {#if live}<Button kind="secondary" size="s" round label={t('pp.more')} onclick={more}>{#snippet icon()}<Ellipsis size={18} />{/snippet}</Button>{/if}
  {/snippet}

  {#if !last}
    <Skeleton kind="rows" n={3} />
  {:else if last.why && !pair}
    <EmptyState icon={Mail} title={t(`pp.why_${last.why}` as 'pp.why_staff')} />
  {:else if rules}
    <div class="rules">
      <p class="fs-body">{t('pp.rules1')}</p>
      <p class="fs-body">{t('pp.rules2')}</p>
      <p class="fs-body">{t('pp.rules3')}</p>
      <p class="fs-body">{t('pp.rules4')}</p>
    </div>
    {#if !last.consent}
      <Group>
        <Row title={t('pp.accept')} accessory="check" checked={agree} onclick={() => { haptic.tap(); agree = !agree; }} />
      </Group>
      <p class="note">{t('pp.privacy')}</p>
    {/if}
  {:else if last.waiting}
    <EmptyState icon={Mail} title={t('pp.waitT')} text={t(today ? 'pp.waitToday' : 'pp.waitTomorrow', { time: at })} />
  {:else if pair?.ended}
    <EmptyState icon={Mail} title={t(pair.ended === 'left' ? 'pp.left' : 'pp.reported')}
      text={last.joinsLeft > 0 && last.open ? t('pp.againText') : t('pp.noMore')} />
  {:else if pair}
    <p class="fs-sub sub">{t('pp.youAre', { mask: mask(pair.me) })}</p>
    {#if !pair.msgs.length}
      <EmptyState icon={Mail} title={t('pp.empty')} text={t('pp.emptyText')} />
    {:else}
      <div class="list" bind:this={list} role="log">
        {#each pair.msgs as m (m.id)}<p class="b selectable" class:mine={m.mine}>{m.text}</p>{/each}
      </div>
    {/if}
  {:else}
    <EmptyState icon={Mail} title={t('pp.over')} />
  {/if}

  {#snippet footer()}
    {#if rules}
      <Button kind="primary" size="l" full loading={busy} disabled={!last?.consent && !agree} onclick={join}>{t('pp.find')}</Button>
    {:else if last?.waiting}
      <Button kind="secondary" size="l" full onclick={stopWaiting}>{t('pp.stop')}</Button>
    {:else if pair?.ended && last && last.joinsLeft > 0 && last.open && !last.why}
      <Button kind="primary" size="l" full onclick={() => { haptic.tap(); again = true; if (last?.consent) void join(); }}>{t('pp.findNew')}</Button>
    {:else if live}
      <Composer bind:value={draft} placeholder={t('pp.ph')} maxlength={500} onsend={send} />
    {/if}
  {/snippet}
</Sheet>

<style>
  .rules { display: flex; flex-direction: column; gap: var(--s-3); margin: 0 var(--s-1) var(--s-4); }
  .rules p { margin: 0; color: var(--text); }
  .note { margin: var(--s-2) var(--s-1) 0; color: var(--text-3); font: 450 var(--fs-cap)/1.35 var(--font-text); }
  .sub { margin: 0 var(--s-1) var(--s-4); color: var(--text-2); }
  .list { display: flex; flex-direction: column; align-items: flex-start; gap: var(--s-2); padding-bottom: var(--s-2); }
  .b { max-width: 86%; margin: 0; padding: 9px 14px; border-radius: var(--r-l); background: var(--fill); color: var(--text);
    font: 450 var(--fs-body)/1.45 var(--font-text); white-space: pre-wrap; overflow-wrap: anywhere; animation: b-in 320ms var(--ease) backwards; }
  .mine { align-self: flex-end; background: var(--accent-soft); }
  @keyframes b-in { from { opacity: 0; transform: translateY(6px); } }
  @media (prefers-reduced-motion: reduce) { .b { animation: none; } }
</style>
