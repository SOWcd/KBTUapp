<script module lang="ts">
  import type { Appeal } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';
  import { dayMonth } from '../../lib/time';

  const CONSENT = 'ask2'; // the policy's help desk section (server appeals.ASK_CONSENT)
  /** a list row's grey line: the status (or overdue) and the day it was sent */
  export const statusOf = (a: Appeal): string => (a.overdue && a.status !== 'closed' ? t('apl.overdue') : t(`apl.st.${a.status}`));
  export const lineOf = (a: Appeal): string => `${a.topic ? t(`apl.t.${a.topic}`) + ' · ' : ''}${dayMonth(a.at)}`;
  export const headOf = (a: Appeal): string => { const s = a.text.split('\n')[0]; return s.length > 70 ? s.slice(0, 68) + '…' : s; };
  // a send outlives its sheet: closed and opened again meanwhile, the new sheet waits on the same send (it showed the
  // words as unsent with Send free, and a second tap sent them twice)
  let going: { body: string; job: Promise<unknown> } | undefined;
</script>

<script lang="ts">
  // The help desk's composer (server logic/appeals.py): KRI's "Ask a person", with the question in it (q, editable, sent
  // only on the tap), Anonymous, Send. Named drafts stay on this phone, and anonymous drafts stay in the open form. My
  // questions under it. The desk's own consent: asked once, on the first send.
  import { onMount, untrack } from 'svelte';
  import MessageCircleQuestion from '@lucide/svelte/icons/message-circle-question-mark';
  import { api, ApiErr } from '../../lib/api';
  import { data } from '../../lib/state/data.svelte';
  import { loadAsks } from '../../lib/state/lists';
  import { useDraft } from '../../lib/draft';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Field from '../../ui/Field.svelte';

  let { overlay, q }: { overlay: Overlay; q?: string } = $props();

  type Draft = { text: string };
  const draft = useDraft<Draft>('kb-ask');
  const stored = draft.read();
  const kept = typeof stored?.text === 'string' ? { text: stored.text } : null;
  draft.track(kept);
  let text = $state(untrack(() => q?.trim() || kept?.text || '')), anon = $state(false), sending = $state(false);

  $effect(() => draft.track(text.trim() && !anon ? { text } : null));
  function setAnonymous(on: boolean) {
    haptic.select();
    if (on) draft.discard(); // cancel pending writes and erase the named copy immediately
    anon = on;
  }
  onMount(() => {
    if (going) void settle(going.body, going.job);
    void loadAsks();
  });

  async function discard() {
    if (!(await sheets.ask({ title: t('ed.leaveAsk'), text: t('ed.leaveText'), ok: t('ed.leaveGo'), cancel: t('ed.stay'), danger: true }))) return;
    draft.discard();
    close(overlay.id);
  }

  /** undefined: agreed before; the version: just agreed; null: said no */
  async function agree(): Promise<string | undefined | null> {
    if (session.me?.ask?.consent) return undefined;
    const yes = await sheets.ask({ title: t('ask.consentT'), text: t('ask.consentText'), ok: t('apl.consentOk'), cancel: t('common.cancel') });
    return yes ? CONSENT : null;
  }
  const mine = $derived(data.asks ?? []);

  // the button spins at once; the draft goes and "Received" shows only once the server has it: a failure keeps every word
  async function send() {
    const body = text.trim();
    if (!body || sending) return;
    const consent = await agree();
    if (consent === null) return;
    const sentAt = draft.stamp();
    const key = crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    // what the send itself does happens once, whichever sheet is open when it lands
    const job = api.sendAsk({ text: body, anon, key, consent }).then((a) => {
      if (session.me?.ask) session.me.ask.consent = true;
      data.asks = [a, ...(data.asks ?? [])];
      draft.discard(sentAt);
      haptic.ok(); say(t('ask.sent'), 'raising_hands_3d_default');
    }, (e) => {
      haptic.error();
      say(t(e instanceof ApiErr && e.code === 'rate_limited' ? 'ask.slow' : e instanceof ApiErr && e.code === 'unavailable' ? 'common.offline' : 'common.error'), 'pleading_face_3d');
      throw e;
    });
    going = { body, job };
    await settle(body, job);
  }
  async function settle(body: string, job: Promise<unknown>) {
    sending = true;
    try {
      await job;
      if (text.trim() === body) text = ''; // words typed while it went stay
    } catch { /* said by the send: every word stays */ } finally {
      sending = false;
      if (going?.job === job) going = undefined;
    }
  }
</script>

<Sheet {overlay} title={t('cap.question')} icon={MessageCircleQuestion} full hold={() => overlay.byUser === true && !!text.trim()} onhold={discard}>
  <div class="page">
    <Field label={t('ask.text')} placeholder={t('ask.ph')} bind:value={text} multiline rows={5} maxlength={4000} />
    <Group footnote={anon ? t('ask.anonOn') : t('ask.anonOff')}>
      <Row title={t('apl.anon')} accessory="switch" checked={anon} onchange={setAnonymous} />
    </Group>
    <p class="fs-sub faint fine">{t('ask.who')}</p>

    {#if mine.length}
      <Group caption={t('ask.mine')}>
        {#each mine as a (a.id)}
          <Row dense title={headOf(a)} subtitle={`${statusOf(a)} · ${lineOf(a)}`} accessory="chevron"
            onclick={() => { if (a.id > 0) { haptic.tap(); sheets.myAsk(a.id); } }} />
        {/each}
      </Group>
    {/if}
  </div>

  {#snippet footer()}
    <Button kind="primary" size="l" full loading={sending} disabled={!text.trim()} onclick={send}>{t('apl.send')}</Button>
  {/snippet}
</Sheet>

<style>
  .page { display: flex; flex-direction: column; gap: var(--s-4); }
  .fine { padding: 0 var(--s-4); }
</style>
