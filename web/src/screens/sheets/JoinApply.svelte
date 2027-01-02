<script lang="ts">
  // Applying to a club that takes applications any time, when it has questions of its own (toggleJoin opens this;
  // without questions Apply is one tap): the club's mark, its questions, Send. The answers go with the application
  // to the club's inbox (JoinInbox); sent, the sheet closes onto the club, whose button now says so.
  import { onMount, untrack } from 'svelte';
  import ClipboardPen from '@lucide/svelte/icons/clipboard-pen';
  import { api, ApiErr, type Id } from '../../lib/api';
  import { useDraft } from '../../lib/draft';
  import { sheets } from '../../lib/state/sheets';
  import { data, phrase } from '../../lib/state/data.svelte';
  import { askDm } from '../../lib/state/going';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { cw } from '../../lib/i18n/club';
  import { haptic } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { burst } from '../../ui/burst';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Answers, { missing, type Answer } from './Answers.svelte';
  import { askMarks } from '../../lib/marks';

  let { overlay, org }: { overlay: Overlay; org: Id } = $props();

  const o = $derived(data.orgs.find((x) => x.id === org));
  const qs = $derived(o?.joinQuestions ?? []);
  type Draft = { questions: string; answers: Record<string, Answer> };
  const draft = useDraft<Draft>(untrack(() => `kb-join-${org}`));
  const questions = $derived(JSON.stringify(qs));
  const first = untrack(() => draft.read());
  let answers = $state<Record<string, Answer>>({});
  let tried = $state(false), busy = $state(false);
  // a kept draft comes back, and drafts are written, only once its questions are the club's own today (the server's word):
  // offline or changed, it stays stored as it was, never restored against other questions nor written over
  let checkedDraft = $state(!first);
  onMount(() => {
    if (!first) return;
    let open = true;
    void api.org(org).then((fresh) => {
      if (!open || !o || !fresh.recruiting || fresh.myRole || fresh.myRequest) return;
      o.joinQuestions = fresh.joinQuestions;
      if (first.questions !== JSON.stringify(fresh.joinQuestions ?? [])) return;
      answers = { ...first.answers, ...answers }; // a field typed (or cleared) while it was checked stays as typed
      checkedDraft = true;
    }).catch(() => {});
    return () => { open = false; };
  });
  const hasAnswers = $derived(qs.some((q) => ((a) => Array.isArray(a) ? a.length > 0 : !!a?.trim())(answers[q.id])));
  $effect(() => { if (checkedDraft) draft.track(hasAnswers ? { questions, answers } : null); });

  async function discard() {
    if (!(await sheets.ask({ title: t('ed.leaveAsk'), text: t('ed.leaveText'), ok: t('ed.leaveGo'), cancel: t('ed.stay'), danger: true }))) return;
    draft.discard();
    close(overlay.id);
  }

  async function send() {
    tried = true;
    if (!o || qs.some((q) => missing(q, answers))) { haptic.error(); return; }
    const sentAt = draft.stamp();
    busy = true;
    try {
      Object.assign(o, await api.apply(org, Object.fromEntries(qs.map((q) => [String(q.id), answers[q.id] ?? '']))));
      draft.discard(sentAt);
      data.kept++;
      count('join.sent');
      haptic.ok(); burst();
      say(phrase('say.applied'), 'raising_hands_3d_default');
      close(overlay.id);
      setTimeout(() => void askMarks().then(() => askDm(undefined, false, 'join')), 1300);
    } catch (x) {
      haptic.error();
      count('join.fail');
      const code = x instanceof ApiErr ? x.code : '';
      if (code === 'closed' && o) o.recruiting = false;
      say(code === 'closed' ? t('join.closed') : code === 'bad_input' ? t('jr.qsChanged') : t('common.error'), 'warning_3d');
      if (code === 'bad_input') api.org(org).then((x) => o && Object.assign(o, { joinQuestions: x.joinQuestions })).catch(() => {});
    } finally { busy = false; }
  }
</script>

<Sheet {overlay} icon={ClipboardPen} tall title={t('join.apply')} hold={() => overlay.byUser === true && hasAnswers} onhold={discard}>
  <div class="body">
    {#if o}<header class="who"><OrgLogo org={o} size={48} /><h2 class="t-h2">{o.name}</h2></header>{/if}
    <Answers questions={qs} bind:answers {tried} />
  </div>
  {#snippet footer()}
    <p class="t-foot shares">{cw('cast.shares')}</p>
    <Button kind="primary" size="l" full loading={busy} onclick={send}>{cw('cast.send')}</Button>
  {/snippet}
</Sheet>

<style>
  .body { display: flex; flex-direction: column; gap: var(--gap-group); }
  .who { display: flex; align-items: center; gap: var(--s-3); }
  .shares { margin: 0 var(--s-4) var(--s-2); text-align: center; }
</style>
