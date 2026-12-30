<script lang="ts">
  // An event's own questions at sign-up: asked in the "I'm going" tap, sent with it. A question that asks for my own name
  // is answered by my profile: shown first as mine, never a field. The rest is one card: a line to type on, or a choice's
  // options, all in sight. Closed without answering: no sign-up. Who sees the answers and for how long stands under them.
  import { onDestroy, untrack } from 'svelte';
  import type { Question } from '../../lib/api';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { ownName } from '../../lib/i18n/ownName';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import MessageCircleQuestion from '@lucide/svelte/icons/message-circle-question';
  import Lock from '@lucide/svelte/icons/lock';
  import Check from '@lucide/svelte/icons/check';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';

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
  // the keyboard's own key: on to the next line, down after the last
  function enter(e: KeyboardEvent & { currentTarget: HTMLInputElement }) {
    if (e.key !== 'Enter' || e.isComposing) return;
    const lines = [...(page?.querySelectorAll('input') ?? [])], next = lines[lines.indexOf(e.currentTarget) + 1];
    if (next) next.focus(); else e.currentTarget.blur();
  }
  onDestroy(() => { if (!sent) done(null); }); // closed some other way: not signed up
</script>

{#snippet label(q: Question)}<span>{q.label}</span>{#if !q.required}<span class="opt">{t('qs.opt')}</span>{/if}{/snippet}

<Sheet {overlay} icon={MessageCircleQuestion} title={t('cap.questions')} heading={title}>
  <div class="page" bind:this={page}>
    {#if mine.length}
      <Group footnote={rest.length ? undefined : t('qs.sub')}>
        {#each mine as { q, i }, n (i)}
          <div class="cell me">
            <span class="face">{#if !n && session.me}<Avatar person={session.me} size={44} tappable={false} />{/if}</span>
            <span class="who"><span class="lb">{q.label}</span><b class="selectable">{names[i]}</b></span>
            <Lock size={16} strokeWidth={2} aria-hidden="true" />
          </div>
        {/each}
      </Group>
    {/if}
    {#if rest.length}
      <Group footnote={t('qs.sub')}>
        {#each rest as { q, i } (i)}
          {@const bad = tried && missing(i)}
          {#if q.kind === 'choice'}
            <div class="cell" class:bad data-q={i} role="group" aria-labelledby="{overlay.id}q{i}" aria-describedby={bad ? `${overlay.id}e${i}` : undefined}>
              <div class="lb" id="{overlay.id}q{i}">{@render label(q)}</div>
              <div class="opts" class:short={q.options?.every((o) => o.length <= 5)}>
                {#each q.options ?? [] as o (o)}
                  {@const on = answers[i] === o}
                  <button class="o" class:on aria-pressed={on} onclick={() => { answers[i] = on ? '' : o; haptic.select(); }}>
                    <i>{#if on}<Check size={14} strokeWidth={3} />{/if}</i><span>{o}</span>
                  </button>
                {/each}
              </div>
              {#if bad}<p class="err" id="{overlay.id}e{i}">{t('ed.need')}</p>{/if}
            </div>
          {:else}
            <div class="cell" class:bad data-q={i}>
              <label class="lb" for="{overlay.id}f{i}">{@render label(q)}</label>
              <input id="{overlay.id}f{i}" bind:value={answers[i]} maxlength={200} placeholder={t('qs.ph')} autocomplete="off" onkeydown={enter}
                enterkeyhint={i === lastText ? 'done' : 'next'} aria-required={q.required} aria-invalid={bad} aria-describedby={bad ? `${overlay.id}e${i}` : undefined} />
              {#if bad}<p class="err" id="{overlay.id}e{i}">{t('ed.need')}</p>{/if}
            </div>
          {/if}
        {/each}
      </Group>
    {/if}
  </div>
  {#snippet footer()}
    <Button kind="primary" size="l" full onclick={go}>{t('event.go')}</Button>
  {/snippet}
</Sheet>

<style>
  .page { display: flex; flex-direction: column; gap: var(--s-3); }
  .cell { position: relative; display: flex; flex-direction: column; }
  .cell + .cell::before { content: ''; position: absolute; top: 0; left: var(--s-4); right: 0; height: 0.5px; background: var(--separator); }
  /* the label's and the line's paddings meet: the whole cell is the field to the finger */
  .lb { display: flex; align-items: baseline; justify-content: space-between; gap: var(--s-3); padding: 14px var(--s-4) var(--s-1); font: var(--type-sub); color: var(--text-2); overflow-wrap: anywhere; transition: color var(--t-fast); }
  .opt { flex: none; color: var(--text-3); }
  input { width: 100%; min-width: 0; padding: 0 var(--s-4) 14px; font: var(--type-row); letter-spacing: var(--track-row); color: var(--text); }
  input::placeholder { color: var(--text-3); }
  .cell:focus-within .lb { color: var(--text); }
  .bad .lb, .bad:focus-within .lb { color: var(--danger-text); }
  .err { padding: 0 var(--s-4) 14px; margin-top: calc(-1 * var(--s-2)); font: var(--type-sub); color: var(--danger-text); }

  .me { flex-direction: row; align-items: center; gap: var(--s-3); min-height: 72px; padding: var(--s-3) var(--s-4); color: var(--text-3); }
  .me > :global(svg) { flex: none; }
  .face { flex: none; width: 44px; }
  .who { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .me .lb { padding: 0; }
  .who b { font: 600 var(--fs-row)/1.25 var(--font-text); letter-spacing: var(--track-row); color: var(--text); overflow-wrap: anywhere; }

  .o { display: flex; align-items: center; gap: var(--s-3); width: 100%; min-height: var(--ctl-m); padding: var(--s-2) var(--s-4); text-align: left; font: var(--type-row); letter-spacing: var(--track-row); color: var(--text); }
  .opts { padding-bottom: 6px; }
  .short { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); } /* sizes (S, M, L): three in a row */
  .o span { min-width: 0; overflow-wrap: anywhere; }
  .o:active { background: var(--fill); }
  .o i { flex: none; display: grid; place-items: center; width: 22px; height: 22px; border-radius: 50%; box-shadow: inset 0 0 0 1.5px var(--text-3); color: var(--bg); }
  .on { font-weight: 600; }
  .on i { background: var(--text); box-shadow: none; }
</style>
