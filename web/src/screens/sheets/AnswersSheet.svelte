<script lang="ts">
  // An event's own questions at sign-up: asked in the "I'm going" tap, sent with it. A question that asks for my own name
  // is answered by my profile: printed on the ticket with the event, never a field. The rest is the ticket's stub, filled
  // in here: a line to type on, or a choice's options, all in sight. Closed without answering: no sign-up. Who sees the answers and for how long stands under them.
  import { onDestroy, untrack } from 'svelte';
  import type { Question } from '../../lib/api';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { ownName } from '../../lib/i18n/ownName';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import MessageCircleQuestion from '@lucide/svelte/icons/message-circle-question';
  import Check from '@lucide/svelte/icons/check';
  import Button from '../../ui/Button.svelte';

  let { overlay, title, questions, done }: { overlay: Overlay; title: string; questions: Question[]; done: (a: { q: string; a: string }[] | null) => void } = $props();
  const names = untrack(() => questions.map((q) => (q.kind === 'choice' ? '' : ownName(q.label, session.me?.student)))); // the sheet asks one fixed list
  let answers = $state([...names]);
  const all = untrack(() => questions.map((q, i) => ({ q, i })));
  const mine = all.filter(({ i }) => names[i]), rest = all.filter(({ i }) => !names[i]);
  const lastText = rest.filter(({ q }) => q.kind !== 'choice').at(-1)?.i;
  let page = $state<HTMLDivElement>();
  let tried = $state(false);
  let sent = false;
  const missing = (i: number) => questions[i].required && !answers[i].trim();
  function go() {
    tried = true;
    const first = questions.findIndex((_, i) => missing(i));
    if (first >= 0) {
      haptic.error();
      const el = page?.querySelector(`[data-q="${first}"]`);
      el?.scrollIntoView({ block: 'center' });
      el?.querySelector('input')?.focus({ preventScroll: true });
      return;
    }
    sent = true; done(answers.map((a, i) => ({ q: questions[i].label, a: a.trim() }))); close(overlay.id); // each with its question: an edit meanwhile is caught
  }
  // a choice's columns: sizes (S, M, L) in a row, an even few of short words in pairs, anything longer one under another
  function columns(o: string[]) {
    const long = Math.max(...o.map((x) => x.length));
    return long <= 5 ? 'repeat(auto-fit, minmax(56px, 1fr))' : long <= 12 && o.length % 2 === 0 ? 'repeat(2, minmax(0, 1fr))' : undefined;
  }
  // the keyboard's own key: on to the next line, down after the last
  function enter(e: KeyboardEvent & { currentTarget: HTMLInputElement }) {
    if (e.key !== 'Enter' || e.isComposing) return;
    const lines = [...(page?.querySelectorAll('input') ?? [])], next = lines[lines.indexOf(e.currentTarget) + 1];
    if (next) next.focus(); else e.currentTarget.blur();
  }
  onDestroy(() => { if (!sent) done(null); }); // closed some other way: not signed up
</script>

{#snippet label(q: Question)}{q.label}{#if !q.required}<span class="opt">{'\u00a0· '}{t('qs.opt')}</span>{/if}{/snippet}

<Sheet {overlay} icon={MessageCircleQuestion} title={t('cap.questions')}>
  <div class="page" bind:this={page}>
    <div class="ticket">
      <div class="pass theme-dark">
        <h2>{title}</h2>
        {#if mine.length}
          <dl class:two={mine.length > 1}>
            {#each mine as { q, i } (i)}<div><dt>{q.label}</dt><dd class="selectable">{names[i]}</dd></div>{/each}
          </dl>
        {/if}
      </div>
      {#if rest.length}
        <div class="stub">
          {#each rest as { q, i } (i)}
            {@const bad = tried && missing(i)}
            {@const err = bad ? `${overlay.id}e${i}` : undefined}
            {#if q.kind === 'choice'}
              {@const cols = columns(q.options ?? [])}
              <div class="q" class:bad data-q={i} role="group" aria-labelledby="{overlay.id}q{i}" aria-describedby={err}>
                <div class="lb" id="{overlay.id}q{i}">{@render label(q)}</div>
                <div class="opts" class:cols style:grid-template-columns={cols}>
                  {#each q.options ?? [] as o (o)}
                    {@const on = answers[i] === o}
                    <button class="o" class:on aria-pressed={on} onclick={() => { answers[i] = on ? '' : o; haptic.select(); }}>
                      <span>{o}</span>{#if on && !cols}<Check size={20} strokeWidth={2.4} />{/if}
                    </button>
                  {/each}
                </div>
                {#if bad}<p class="err" id={err}>{t('ed.need')}</p>{/if}
              </div>
            {:else}
              <div class="q" class:bad data-q={i}>
                <label class="lb" for="{overlay.id}f{i}">{@render label(q)}</label>
                <input id="{overlay.id}f{i}" bind:value={answers[i]} maxlength={200} placeholder={t('qs.ph')} autocomplete="off" onkeydown={enter}
                  enterkeyhint={i === lastText ? 'done' : 'next'} aria-required={q.required} aria-invalid={bad} aria-describedby={err} />
                {#if bad}<p class="err" id={err}>{t('ed.need')}</p>{/if}
              </div>
            {/if}
          {/each}
        </div>
      {/if}
    </div>
    <p class="note">{t('qs.sub')}</p>
  </div>
  {#snippet footer()}
    <Button kind="primary" size="l" full onclick={go}>{t('event.go')}</Button>
  {/snippet}
</Sheet>

<style>
  .page { display: flex; flex-direction: column; gap: var(--s-3); padding-top: var(--s-2); }
  /* the ticket I'm about to get: its printed part is the ticket's black in both themes, the stub is the page's own card */
  .ticket { border-radius: var(--r-l); box-shadow: var(--elev-1); }
  .pass { display: flex; flex-direction: column; gap: var(--s-5); padding: var(--s-5) var(--s-5) var(--s-6); border-radius: var(--r-l) var(--r-l) 0 0; background: var(--bg); }
  .pass:last-child { border-radius: var(--r-l); }
  h2 { font: var(--type-section); letter-spacing: var(--track-section); overflow-wrap: break-word; }
  dl { display: grid; gap: var(--s-3) var(--s-4); }
  .two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  dt { font: var(--type-sub); color: var(--ticket-text-2); }
  dd { margin: 2px 0 0; font: 600 var(--fs-row)/1.25 var(--font-text); letter-spacing: var(--track-row); overflow-wrap: anywhere; }

  .stub { position: relative; display: flex; flex-direction: column; gap: var(--s-6); padding: var(--s-6) var(--s-5) var(--s-5); border-radius: 0 0 var(--r-l) var(--r-l); background: var(--surface); }
  /* the perforation: the sheet seen through a hole at each end of the seam and a row of small ones between */
  .stub::before { content: ''; position: absolute; top: -10px; left: 0; right: 0; height: 20px;
    background: radial-gradient(circle at 0 50%, var(--sheet) 9.5px, transparent 10px) 0 0 / 50% 100% no-repeat, radial-gradient(circle at 100% 50%, var(--sheet) 9.5px, transparent 10px) 100% 0 / 50% 100% no-repeat; }
  .stub::after { content: ''; position: absolute; top: -2px; left: 18px; right: 18px; height: 4px; background: radial-gradient(circle, var(--sheet) 1.6px, transparent 2px) 0 0 / 9px 4px round; }

  .q { display: flex; flex-direction: column; gap: 10px; }
  .lb { font: 600 var(--fs-row)/1.25 var(--font-text); letter-spacing: var(--track-row); overflow-wrap: anywhere; }
  .opt { font-weight: 450; color: var(--text-3); }
  input { width: 100%; min-width: 0; height: var(--ctl-l); padding: 0 var(--s-4); border-radius: var(--r-m); background: var(--fill); font: var(--type-row); letter-spacing: var(--track-row); color: var(--text); transition: box-shadow var(--t-fast); }
  input::placeholder { color: var(--text-3); }
  input:focus { box-shadow: inset 0 0 0 2px var(--text); }
  .opts { display: grid; gap: var(--s-2); }
  .o { display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); min-height: var(--ctl-l); padding: var(--s-2) var(--s-4); border-radius: var(--r-m); background: var(--fill); font: var(--type-row); letter-spacing: var(--track-row); }
  .o span { min-width: 0; overflow-wrap: anywhere; }
  .o > :global(svg) { flex: none; }
  .cols .o { justify-content: center; padding-inline: var(--s-2); text-align: center; }
  .on { background: var(--text); color: var(--bg); font-weight: 600; }
  .bad .lb { color: var(--danger-text); }
  .bad input:not(:focus) { box-shadow: inset 0 0 0 1.5px var(--danger); }
  .err { margin-top: -2px; font: var(--type-sub); color: var(--danger-text); }
  .note { padding: 0 var(--s-4); font: 450 var(--fs-sub)/1.4 var(--font-text); color: var(--text-3); }
</style>
