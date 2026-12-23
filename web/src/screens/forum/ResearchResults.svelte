<script lang="ts">
  import ChartNoAxesColumn from '@lucide/svelte/icons/chart-no-axes-column';
  import Send from '@lucide/svelte/icons/send';
  import { api, ApiErr, type ResearchQuestion, type ResearchResults, type ResearchSurvey } from '../../lib/api';
  import { loadResearch } from '../../lib/state/data.svelte';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { t, fmtNum } from '../../lib/i18n/index.svelte';
  import { haptic, tgShare } from '../../lib/tg';
  import { telegramAppLink } from '../../lib/links';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';

  // The author's own survey: its answers without names (server research.results), the CSV, Share and Close.
  let { overlay, survey }: { overlay: Overlay; survey: ResearchSurvey } = $props();
  let res = $state<ResearchResults | null>(null), failed = $state(false), sending = $state(false), arming = $state(false), closing = $state(false);
  const questions = $derived(survey.spec.sections.flatMap((s) => s.questions));
  const closed = $derived(res?.closed ?? !!survey.closed);
  function load() {
    failed = false;
    api.researchResults(survey.slug).then((r) => { res = r; }, () => { failed = true; });
  }
  load();
  const list = (v: string | string[] | undefined) => (v === undefined ? [] : Array.isArray(v) ? v : [v]);
  /** a choice's tallies in its own order; answers outside the options ("Other" words) go with the free texts */
  function tally(q: ResearchQuestion): { label: string; n: number }[] {
    const keys = q.type === 'scale' ? ['1', '2', '3', '4', '5'] : q.options ?? [];
    return keys.map((k) => ({ label: k, n: res!.answers.filter((a) => list(a[q.id]).includes(k)).length }));
  }
  function texts(q: ResearchQuestion): string[] {
    const known = new Set(q.type === 'scale' ? [] : q.options ?? []);
    return res!.answers.flatMap((a) => list(a[q.id]).filter((v) => q.type === 'text' || q.type === 'long' || !known.has(v)));
  }
  function average(q: ResearchQuestion): string {
    const vs = res!.answers.flatMap((a) => list(a[q.id])).map(Number);
    return vs.length ? (vs.reduce((x, y) => x + y, 0) / vs.length).toFixed(1) : '–';
  }
  const share = () => { haptic.tap(); tgShare(telegramAppLink(`rs_${survey.slug}`), t('research.shareText', { title: survey.title })); };
  async function csv() {
    if (sending) return;
    sending = true; haptic.tap();
    try { await api.exportResearch(survey.slug); haptic.ok(); say(t('research.csvSent'), 'raising_hands_3d_default'); }
    catch (e) { haptic.error(); say(t(e instanceof ApiErr && e.message === 'no_dm' ? 'att.noDm' : e instanceof ApiErr && e.code === 'rate_limited' ? 'research.csvSent' : 'common.error'), 'warning_3d'); }
    finally { sending = false; }
  }
  async function shut() {
    if (!arming) { arming = true; haptic.tap(); return; } // a second tap closes: answers stop coming for good
    closing = true;
    try { await api.closeResearch(survey.slug); haptic.ok(); if (res) res.closed = true; say(t('research.closedDone'), 'raising_hands_3d_default'); void loadResearch(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
    finally { closing = false; arming = false; }
  }
</script>

<Sheet {overlay} icon={ChartNoAxesColumn} title={t('cap.results')} heading={survey.title} full>
  <div class="results">
    <p class="t-foot dim">{t('research.mine')}{closed ? ` · ${t('research.closedMark')}` : ''} · {t('research.answers', { n: fmtNum(res ? res.answers.length + res.waiting : survey.answers) })}</p>
    {#if failed}
      <p class="t-foot">{t('common.error')}</p>
      <Button kind="gray" onclick={load}>{t('common.retry')}</Button>
    {:else if !res}
      <p class="t-foot" role="status">{t('research.loading')}</p>
    {:else if !res.answers.length && !res.waiting}
      <p class="t-body">{t('research.noAnswers')}</p>
    {:else}
      {#if res.waiting}<p class="t-foot dim">{t('research.waiting', { n: fmtNum(res.waiting) })}</p>{/if}
      {#each questions as q (q.id)}
        <section class="question surface">
          <h3 class="t-h3">{q.label}</h3>
          {#if q.type !== 'text' && q.type !== 'long'}
            {@const rows = tally(q)}
            {@const top = Math.max(1, ...rows.map((r) => r.n))}
            {#if q.type === 'scale'}<p class="t-foot dim">⌀ {average(q)}{q.low || q.high ? ` · 1 ${q.low ?? ''} · 5 ${q.high ?? ''}` : ''}</p>{/if}
            {#each rows as r (r.label)}
              <div class="bar"><span class="fill" style:width="{(r.n / top) * 100}%"></span><span class="label">{r.label}</span><b>{fmtNum(r.n)}</b></div>
            {/each}
          {/if}
          {#each texts(q) as text, i (i)}
            <p class="text t-body">{text}</p>
          {/each}
        </section>
      {/each}
    {/if}
    <!-- the rarer actions in the scroll; the footer floats over the body, so it keeps one button -->
    <div class="actions">
      <Button kind="gray" full loading={sending} disabled={!res?.answers.length} onclick={csv}>{t('research.csv')}</Button>
      {#if !closed}<Button kind="gray" destructive full loading={closing} onclick={shut}>{t(arming ? 'research.closeSure' : 'research.close')}</Button>{/if}
    </div>
  </div>
  {#snippet footer()}
    {#if !closed}<Button kind="primary" size="l" full onclick={share}>{#snippet icon()}<Send size={18} />{/snippet}{t('research.share')}</Button>{/if}
  {/snippet}
</Sheet>

<style>
  .results { display: flex; flex-direction: column; gap: var(--s-3); }
  .dim { margin: 0; color: var(--text-2); }
  .question { display: flex; flex-direction: column; gap: var(--s-2); padding: var(--s-4); border-radius: var(--r-l); overflow-wrap: anywhere; }
  .question h3 { margin: 0 0 var(--s-1); }
  .bar { position: relative; display: flex; align-items: center; gap: var(--s-3); min-height: 36px; padding: 0 var(--s-3); border-radius: var(--r-s); background: var(--fill); overflow: hidden; }
  .fill { position: absolute; inset: 0 auto 0 0; background: var(--accent-soft, var(--fill)); }
  .label { position: relative; flex: 1; min-width: 0; font: 450 var(--fs-body)/1.3 var(--font-text); }
  .bar b { position: relative; font: 600 var(--fs-body)/1.3 var(--font-text); font-variant-numeric: tabular-nums; }
  .text { margin: 0; padding: var(--s-2) var(--s-3); border-radius: var(--r-s); background: var(--fill); white-space: pre-wrap; }
  .actions { display: flex; flex-direction: column; gap: var(--s-2); margin-top: var(--s-3); }
</style>
