<script module lang="ts">
  import type { Penpal } from '../../lib/api';
  export const CONSENT = 'pp1'; // the feature's own consent (server penpal.CONSENT): the rules' box, "I am 18" in it
  let last = $state<Penpal | null>(null); // the last answer: a reopened sheet shows it in the tap's frame, then reads again
  let tmp = 0; // pending messages can outlive the sheet that sent them
  let pending = 0, revision = 0; // a read from before a write must never replace the result of that write
</script>

<script lang="ts">
  // The New Year pen pal (server penpal.view), one sheet for its four states: the rules with their one box (first time,
  // or after a pair ended), waiting for the day's batch, the chat, and a pair that ended. The other side is only ever a
  // mask (pp.mask0..15); a message says only whether it is mine. Poll while the chat is open and the app is visible;
  // the bot's push without words brings people back. A send shows in the same frame and is put back if it
  // fails; ⋯ leaves or reports (both asked first); a report shuts the thread for both and sends it to the app's staff.
  // From Dec 31 a live pair also holds the reveal's question (yes / no, changeable until the deadline), then its answer.
  // As tall as what it says (a long chat scrolls inside): Profile and my badge stay in sight above it.
  import { onMount, tick } from 'svelte';
  import Check from '@lucide/svelte/icons/check';
  import Mail from '@lucide/svelte/icons/mail';
  import { api, ApiErr, type SantaMsg } from '../../lib/api';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic, openTelegramLink } from '../../lib/tg';
  import { pw } from '../../lib/i18n/penpal';
  import { dayNo, nowTs, time } from '../../lib/time';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import Composer from '../../ui/Composer.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';

  const POLL_MS = 750;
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

  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopped = false, reading = false, full = false;

  function schedule(delay: number) {
    clearTimeout(timer);
    if (!stopped && !overlay.closing && !document.hidden && (full || (live && !last?.why))) timer = setTimeout(poll, delay);
  }

  async function poll() {
    clearTimeout(timer);
    if (stopped || overlay.closing || document.hidden || reading) return;
    if (pending) { schedule(POLL_MS); return; }
    reading = true;
    const started = revision;
    const version = full ? undefined : last?.v;
    full = false;
    let delay = POLL_MS;
    try {
      const next = await api.penpal(version);
      if (next && !stopped && !overlay.closing && started === revision) takePoll(next);
    } catch (e) {
      if (!stopped && started === revision) {
        if (e instanceof ApiErr && ['forbidden', 'not_found'].includes(e.code)) last = null;
        if (!last) say(t('common.error'), 'warning_3d');
      }
      delay = 3000;
    } finally {
      reading = false;
      schedule(full ? 0 : delay);
    }
  }

  function takePoll(next: Penpal) {
    const current = last?.pair, incoming = next.pair;
    if (current && incoming && !incoming.ended && current.at === incoming.at && current.me === incoming.me && current.other === incoming.other
      && current.msgs.some((m) => m.id < 0)) {
      // A write may already be in this snapshot while its acknowledgement is still on the way. Keep its optimistic bubble.
      const known = new Set(current.msgs.map((m) => m.id));
      incoming.msgs = [...current.msgs, ...incoming.msgs.filter((m) => !m.mine && !known.has(m.id))];
    }
    last = next;
  }

  function read() {
    if (document.hidden) { clearTimeout(timer); return; }
    full = true;
    void poll();
  }

  onMount(() => {
    read();
    document.addEventListener('visibilitychange', read);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', read);
    };
  });
  $effect(() => { if (pair?.msgs.length) void tick().then(() => list?.lastElementChild?.scrollIntoView({ block: 'end' })); });

  async function change(request: () => Promise<Penpal>) {
    revision++;
    pending++;
    try { last = await request(); } finally { pending--; }
  }

  const fail = (e: unknown) => {
    const code = e instanceof ApiErr ? e.code : '';
    haptic.error(); say(t(code === 'rate_limited' ? 'pp.limit' : code === 'closed' ? 'pp.closed' : 'common.error'), 'warning_3d');
    if (code === 'closed') read(); // the other side left meanwhile: show the pp.left screen, not only the pp.closed toast
  };
  async function join() {
    if (busy || (!last?.consent && !agree)) return;
    busy = true; haptic.tap();
    try { await change(() => api.penpalJoin(CONSENT)); again = false; haptic.ok(); if (live) schedule(POLL_MS); }
    catch (e) { fail(e); read(); } finally { busy = false; }
  }
  function send() {
    const text = draft.split(/\s+/).filter(Boolean).join(' ');
    const p = last?.pair;
    if (!text || !p || p.ended) return;
    const mine: SantaMsg = { id: --tmp, mine: true, text, at: nowTs() };
    p.msgs.push(mine); draft = ''; haptic.tap();
    void api.penpalWrite(text).then((m) => {
      revision++;
      const i = last?.pair?.msgs.findIndex((x) => x.id === mine.id) ?? -1;
      if (i >= 0) last!.pair!.msgs[i] = m; // the server's copy: links and numbers cut
      if (last) last.v = undefined; // pick up any messages from my other devices skipped while the send was pending
    }, (e) => {
      revision++;
      if (last?.pair) last.pair.msgs = last.pair.msgs.filter((x) => x.id !== mine.id);
      if (!draft) draft = text;
      fail(e); read();
    });
  }
  async function leave() {
    if (!(await sheets.ask({ title: t('pp.leaveAsk'), text: t('pp.leaveText'), ok: t('pp.leave'), cancel: t('common.cancel'), danger: true }))) return;
    try { await change(api.penpalLeave); haptic.soft(); } catch (e) { fail(e); }
  }
  async function report() {
    if (!(await sheets.ask({ title: t('pp.reportAsk'), text: t('pp.reportText'), ok: t('pp.reportGo'), cancel: t('common.cancel'), danger: true }))) return;
    try { await change(api.penpalReport); haptic.soft(); say(t('pp.reported'), 'locked_3d'); } catch (e) { fail(e); }
  }
  async function reveal(yes: boolean) {
    const r = last?.pair?.reveal;
    if (!r || r.mine === yes) return;
    const was = r.mine;
    r.mine = yes; haptic.tap();
    try { await change(() => api.penpalReveal(yes)); } catch (e) { if (last?.pair?.reveal) last.pair.reveal.mine = was; fail(e); }
  }
  async function stopWaiting() {
    try { await change(api.penpalLeave); haptic.soft(); } catch (e) { fail(e); }
  }
  const more = $derived([
    { label: t('cm.report'), onselect: report },
    { label: t('pp.leave'), destructive: true, onselect: leave },
  ]);
  const at = $derived(last?.waiting ? time(last.waiting) : '');
  const today = $derived(!!last?.waiting && dayNo(last.waiting) === dayNo(nowTs()));
</script>

<Sheet {overlay} title={t('cap.penpal')} icon={Mail} heading={live && pair ? mask(pair.other) : t('pp.title')}>
  {#snippet actions()}
    {#if live}<Button kind="gray" size="s" round label={t('pp.more')} menu={more} />{/if}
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
      <!-- an empty ring until it is ticked: the button below waits for it -->
      <button class="ck" role="checkbox" aria-checked={agree} onclick={() => { haptic.tap(); agree = !agree; }}>
        <span class="box" class:on={agree}>{#if agree}<Check size={16} strokeWidth={3} />{/if}</span><span>{t('pp.accept')}</span></button>
      <p class="note">{t('pp.privacy')}</p>
    {/if}
  {:else if last.waiting}
    <EmptyState icon={Mail} title={t('pp.waitT')} text={t(today ? 'pp.waitToday' : 'pp.waitTomorrow', { time: at })} />
  {:else if pair?.ended}
    <EmptyState icon={Mail} title={t(pair.ended === 'left' ? 'pp.left' : 'pp.reported')}
      text={last.joinsLeft > 0 && last.open ? t('pp.againText') : t('pp.noMore')} />
    {#if pair.reveal?.other}{@render handle(pair.reveal.other)}{/if}
  {:else if pair}
    <p class="fs-sub sub">{t('pp.youAre', { mask: mask(pair.me) })}</p>
    {#if pair.reveal}
      {@const r = pair.reveal}
      {#if r.other}
        {@render handle(r.other)}
      {:else if r.other === ''}
        <p class="fs-sub sub">{pw('noName')}</p>
      {:else if r.handle === undefined}
        <p class="fs-sub sub">{pw('secret')}</p>
      {:else}
        <div class="reveal">
          <p class="fs-body ask">{pw('ask')}</p>
          <Group>
            <Row title={pw('yes')} accessory="check" checked={r.mine === true} onclick={() => reveal(true)} />
            <Row title={pw('no')} accessory="check" checked={r.mine === false} onclick={() => reveal(false)} />
          </Group>
          <p class="note">{pw('until')}</p>
          {#if !r.handle}<p class="note">{pw('noHandle')}</p>{/if}
        </div>
      {/if}
    {/if}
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
      <Button kind="gray" size="l" full onclick={stopWaiting}>{t('pp.stop')}</Button>
    {:else if pair?.ended && last && last.joinsLeft > 0 && last.open && !last.why}
      <Button kind="primary" size="l" full onclick={() => { haptic.tap(); again = true; if (last?.consent) void join(); }}>{t('pp.findNew')}</Button>
    {:else if live}
      <Composer bind:value={draft} placeholder={t('pp.ph')} maxlength={500} onsend={send} />
    {/if}
  {/snippet}
</Sheet>

{#snippet handle(name: string)}
  <!-- the reveal's answer: kept after the pair ends, so neither side can take it back -->
  <Group>
    <Row title={pw('is')} value={`@${name}`} accessory="external" onclick={() => openTelegramLink(`https://t.me/${encodeURIComponent(name)}`)} />
  </Group>
{/snippet}

<style>
  .rules { display: flex; flex-direction: column; gap: var(--s-3); margin: 0 var(--s-1) var(--s-4); }
  .rules p { margin: 0; color: var(--text); }
  .ck { display: flex; align-items: center; gap: var(--s-3); width: 100%; min-height: var(--row-h2); padding: var(--s-3) var(--s-4); border-radius: var(--r-group);
    background: var(--surface); box-shadow: var(--card-rim); color: var(--text); text-align: left; font: 600 var(--fs-body)/1.35 var(--font-text); }
  .box { flex: none; display: grid; place-items: center; width: 26px; height: 26px; border-radius: 50%; color: var(--bg); box-shadow: inset 0 0 0 1.5px var(--text-3); }
  .box.on { background: var(--text); box-shadow: none; }
  .note { margin: var(--s-2) var(--s-1) 0; color: var(--text-3); font: 450 var(--fs-cap)/1.35 var(--font-text); }
  .sub { margin: 0 var(--s-1) var(--s-4); color: var(--text-2); }
  .ask { margin: 0 var(--s-1) var(--s-2); color: var(--text); }
  .note + .note { margin-top: var(--s-1); }
  .reveal { margin-bottom: var(--s-4); }
  .list { display: flex; flex-direction: column; align-items: flex-start; gap: var(--s-2); padding-bottom: var(--s-2); }
  .b { max-width: 86%; margin: 0; padding: 9px 14px; border-radius: var(--r-l); background: var(--fill); color: var(--text);
    font: 450 var(--fs-body)/1.45 var(--font-text); white-space: pre-wrap; overflow-wrap: anywhere; animation: b-in 320ms var(--ease) backwards; }
  /* mine as in the Forum's comments: my side, a step stronger, the corner tight */
  .mine { align-self: flex-end; background: var(--fill-2); border-radius: var(--r-l) var(--r-xs) var(--r-l) var(--r-l); }
  @keyframes b-in { from { opacity: 0; transform: translateY(6px); } }
  @media (prefers-reduced-motion: reduce) { .b { animation: none; } }
</style>
