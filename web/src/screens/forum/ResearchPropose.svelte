<script lang="ts">
  import ChartNoAxesColumn from '@lucide/svelte/icons/chart-no-axes-column';
  import Plus from '@lucide/svelte/icons/plus';
  import { api, ApiErr, type ResearchImport, type ResearchQuestionInput } from '../../lib/api';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { loadResearchRequests } from '../../lib/state/data.svelte';
  import { i18n, t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Field from '../../ui/Field.svelte';
  import Button from '../../ui/Button.svelte';
  import Chip from '../../ui/Chip.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  const CONSENT = '2026-12-08'; // server research.CONSENT
  const MOST = 20; // server research.QUESTIONS
  // what students ask for coursework: one choice, several, a 1-5 scale, free text (a paragraph: 'long')
  const TYPES = [['choice', 'research.qChoice'], ['multi', 'research.qMulti'], ['scale', 'research.qScale'], ['long', 'research.qText']] as const;
  type Draft = { key: number; type: ResearchQuestionInput['type']; label: string; options: string; other: boolean; required: boolean };
  let next = 0;
  const blank = (): Draft => ({ key: next++, type: 'choice', label: '', options: '', other: false, required: true });
  let title = $state(''), goal = $state(''), organizer = $state(''), busy = $state(false), attempted = $state(false);
  let questions = $state<Draft[]>([blank()]);
  // a Google or Microsoft form the student already made: the server reads it; its questions replace only the blank drafts
  let link = $state(''), importing = $state(false), skipped = $state<string[]>([]);
  async function pull() {
    if (importing || !link.trim()) return;
    importing = true;
    try {
      const d: ResearchImport = await api.importResearch(link.trim());
      title = title.trim() ? title : d.title;  // what the student typed stays, like the goal
      goal = goal.trim() ? goal : d.goal;
      const kept = questions.filter((q) => q.label.trim() || q.options.trim());
      const room = Math.max(0, MOST - kept.length);  // the overflow is named with the skipped, never dropped silently
      const got = d.questions.slice(0, room).map((q) => ({ ...blank(), type: q.type, label: q.label, required: !!q.required, options: (q.options ?? []).join('\n'), other: !!q.other }));
      questions = [...kept, ...got];
      if (!questions.length) questions = [blank()];
      skipped = [...d.skipped.map((s) => s.label), ...d.questions.slice(room).map((q) => q.label)];
      haptic.ok(); say(t('research.imported', { n: got.length }), 'raising_hands_3d_default');
    } catch (e) {
      haptic.error();
      const code = e instanceof ApiErr ? e.code : null;
      say(t(code === 'bad_input' ? 'research.importBadLink' : code === 'not_found' ? 'research.importFailed' : code === 'rate_limited' ? 'research.importWait' : 'common.error'), 'warning_3d');
    } finally { importing = false; }
  }
  const choices = (q: Draft) => q.options.split('\n').map((o) => o.trim()).filter(Boolean);
  const optionsBad = (q: Draft) => (q.type === 'choice' || q.type === 'multi') && (choices(q).length < 2 || choices(q).length > 30 || new Set(choices(q)).size !== choices(q).length);
  const valid = $derived(!!title.trim() && !!goal.trim() && !!organizer.trim() && questions.every((q) => q.label.trim() && !optionsBad(q)));
  function payload(q: Draft): ResearchQuestionInput {
    const own = q.type === 'choice' || q.type === 'multi';
    return { type: q.type, label: q.label.trim(), required: q.required, ...(own && { options: choices(q), other: q.other }) };
  }
  async function send() {
    attempted = true;
    if (busy) return;
    if (!valid) { haptic.error(); say(t('research.checkAnswers'), 'warning_3d'); return; }
    busy = true;
    try {
      await api.proposeResearch({ title: title.trim(), goal: goal.trim(), organizer: organizer.trim(), questions: questions.map(payload), consent: CONSENT, lang: i18n.lang });
      haptic.ok(); say(t('research.sent'), 'raising_hands_3d_default'); close(overlay.id);
      void loadResearchRequests();
    } catch (e) {
      haptic.error();
      const code = e instanceof ApiErr ? e.code : null;
      say(t(code === 'rate_limited' ? 'research.cap' : code === 'need_student' ? 'research.studentOnly' : 'common.error'), 'warning_3d');
    } finally { busy = false; }
  }
</script>

<!-- the capsule names the place (owner: an icon alone said nothing); no heading row: the form starts at the top -->
<Sheet {overlay} icon={ChartNoAxesColumn} title={t('research.title')} full>
  <div class="proposal">
    <p class="t-body dim">{t('research.intro')}</p>
    <section class="question surface">
      <p class="t-foot dim">{t('research.importHint')}</p>
      <Field label={t('research.importLink')} bind:value={link} type="url" inputmode="url" autocomplete="off" enterkeyhint="go" maxlength={2000} />
      <Button kind="gray" size="s" loading={importing} onclick={pull}>{t('research.import')}</Button>
      {#if skipped.length}<p class="t-foot dim">{t('research.importSkipped', { list: skipped.join('; ') })}</p>{/if}
    </section>
    <Field label={t('research.name')} bind:value={title} maxlength={120} error={attempted && !title.trim() ? t('research.required') : undefined} />
    <Field label={t('research.goal')} bind:value={goal} multiline rows={2} maxlength={1200} error={attempted && !goal.trim() ? t('research.required') : undefined} />
    <Field label={t('research.organizer')} bind:value={organizer} maxlength={200} error={attempted && !organizer.trim() ? t('research.required') : undefined} />
    <h2 class="t-h3">{t('research.questions')}</h2>
    {#each questions as q, i (q.key)}
      <section class="question surface">
        <Field label={t('research.qLabel', { n: i + 1 })} bind:value={q.label} maxlength={300} error={attempted && !q.label.trim() ? t('research.required') : undefined} />
        <div class="types" role="group" aria-label={t('research.qLabel', { n: i + 1 })}>
          {#each TYPES as [type, label] (type)}
            <Chip selected={q.type === type} onclick={() => { haptic.tap(); q.type = type; }}>{t(label)}</Chip>
          {/each}
        </div>
        {#if q.type === 'choice' || q.type === 'multi'}
          <Field label={t('research.qOptions')} bind:value={q.options} multiline rows={3} maxlength={4000} error={attempted && optionsBad(q) ? t('research.qOptionsBad') : undefined} />
        {/if}
        <Group>
          {#if q.type === 'choice' || q.type === 'multi'}
            <Row title={t('research.qOther')} accessory="switch" checked={q.other} onchange={(on) => { q.other = on; haptic.tap(); }} />
          {/if}
          <Row title={t('research.qRequired')} accessory="switch" checked={q.required} onchange={(on) => { q.required = on; haptic.tap(); }} />
        </Group>
        {#if questions.length > 1}
          <Button kind="gray" size="s" onclick={() => { haptic.tap(); questions = questions.filter((x) => x.key !== q.key); }}>{t('research.qRemove')}</Button>
        {/if}
      </section>
    {/each}
    {#if questions.length < MOST}
      <Button kind="gray" full onclick={() => { haptic.tap(); questions.push(blank()); }}>{#snippet icon()}<Plus size={18} />{/snippet}{t('research.qAdd')}</Button>
    {:else}
      <p class="t-foot dim">{t('research.tooMany')}</p>
    {/if}
    <!-- in the scroll, above the button: the footer floats over the body, so words there ran over the fields -->
    <p class="t-foot dim">{t('research.consent')}</p>
  </div>
  {#snippet footer()}
    <Button kind="primary" size="l" full loading={busy} onclick={send}>{t('research.send')}</Button>
  {/snippet}
</Sheet>

<style>
  .proposal { display: flex; flex-direction: column; gap: var(--s-4); }
  .proposal h2 { margin: var(--s-2) 0 0; }
  .question { display: flex; flex-direction: column; gap: var(--s-3); padding: var(--s-4); border-radius: var(--r-l); }
  .types { display: flex; flex-wrap: wrap; gap: var(--s-2); }
  .dim { margin: 0; color: var(--text-2); }
</style>
