<script lang="ts" module>
  import { t, type Key } from '../../lib/i18n/index.svelte';
  // one answer each; the exams and the way to pass may be several
  const QS: { q: Key; n: number; many?: boolean }[] = [
    { q: 'rq.grade', n: 3 }, { q: 'rq.attend', n: 3 }, { q: 'rq.exams', n: 4, many: true }, { q: 'rq.pass', n: 3, many: true },
  ];
  /** the questions as the words name them, in their order */
  export const askLabels = (): string[] => [t('rq.teacher'), ...QS.map((x) => t(x.q))];
</script>

<script lang="ts">
  // A subject's review in taps (over the composer's words): the teacher's name, then one row of answers per question.
  // Every answer is a line of the words themselves (lib/subjects withAnswer), so the draft keeps it through a lost
  // connection; here it is said once, by its chip: the field under it shows the free words alone (Field). Nothing
  // is asked for: any one answer, or the words alone, is a review.
  import { answerOf, withAnswer } from '../../lib/subjects';
  import { haptic } from '../../lib/tg';

  let { text = $bindable() }: { text: string } = $props();
  const labels = $derived(askLabels());
  const put = (label: string, value: string) => { text = withAnswer(text, labels, label, value); };
  const picked = (label: string) => answerOf(text, label).split(', ').filter(Boolean);
  function tap(label: string, a: string, many = false) {
    haptic.select();
    const now = picked(label), on = now.includes(a);
    put(label, (many ? (on ? now.filter((x) => x !== a) : [...now, a]) : on ? [] : [a]).join(', '));
  }
</script>

<div class="ask">
  <input type="text" maxlength="60" autocomplete="off" enterkeyhint="next" aria-label={t('rq.teacher')} placeholder="{t('rq.teacher')}: {t('rq.teacherPh')}"
         value={answerOf(text, labels[0])} oninput={(e) => put(labels[0], e.currentTarget.value)} />
  {#each QS as x (x.q)}
    {@const label = t(x.q)}
    <div class="q" role="group" aria-label={label}>
      <span class="ql" aria-hidden="true">{label}</span>
      <div class="chips">
        {#each Array.from({ length: x.n }, (_, i) => t(`${x.q}.${i + 1}` as Key)) as a (a)}
          <button aria-pressed={picked(label).includes(a)} class:on={picked(label).includes(a)} onclick={() => tap(label, a, x.many)}>{a}</button>
        {/each}
      </div>
    </div>
  {/each}
  <p class="fine">{t('rq.fair')}</p>
</div>

<style>
  .ask { flex: none; display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--s-2); } /* never wider than the card: the answers scroll, not the card */
  input { height: var(--tap); padding: 0 var(--s-3); border: 0; outline: 0; border-radius: var(--r-s); background: var(--fill); color: var(--text); font: 450 var(--fs-row)/1.3 var(--font-text); }
  input:focus { box-shadow: inset 0 0 0 1.5px var(--text); }
  input::placeholder { color: var(--text-3); }
  /* a question and its answers on one line: the questions in one column, the answers scroll sideways on a narrow
     phone; the chips are the composer's own (its poll's days, a build's worlds) */
  .q { display: grid; grid-template-columns: 6.5rem minmax(0, 1fr); align-items: center; gap: var(--s-2); }
  .ql { font: var(--type-cap); color: var(--text-2); overflow-wrap: anywhere; }
  .chips { display: flex; align-items: center; gap: var(--s-2); overflow-x: auto; scrollbar-width: none; padding-block: 6px; margin-block: -6px; }
  .chips::-webkit-scrollbar { display: none; }
  .chips button { position: relative; flex: none; height: 32px; padding: 0 var(--s-3); border: 0; border-radius: var(--r-full); background: var(--fill); color: var(--text-2); font: var(--type-label); }
  .chips button::after { content: ''; position: absolute; inset: -6px 0; }
  .chips button.on { background: var(--text); color: var(--bg); }
  .fine { margin: 0; font: var(--type-sub); color: var(--text-3); }
</style>
