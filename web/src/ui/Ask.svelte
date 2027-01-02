<script lang="ts">
  import { statusLayer } from '../lib/statusColor';
  import CircleHelp from '@lucide/svelte/icons/circle-help';
  // In-app confirmation. A plain yes/no is the iOS 26 alert in the middle of the screen: glass, the words set left, two capsules (a bottom sheet
  // where a tap outside already says "no" made its cancel button look useless); one that asks for words stays a sheet
  // (the keyboard needs it). Back, Escape, a tap outside (and a pull, on the sheet) count as "no".
  // Destructive actions are always confirmed here, never by a system dialog. With `input`, a few words to write first (at least 2 characters), handed to `done`; with `input.tel`, a phone number (+7XXXXXXXXXX);
  // `input.value` fills it in (an edit), `input.line` makes it one line (a nick: Enter saves), `input.count` a
  // field that grows with the words (all of them in sight, Enter still saves) and the characters used of `max` under it (a bio). `even`: two equal answers, neither bolder nor focused first, and a close
  // without answering is told apart (`gone`). `link`: a consent's policy. `facts`: the few values the question is about
  // (a phone, a school), one per line on a quiet tile, so they read first.
  import { calm } from './fold';
  import { grow } from './grow';
  import { onMount, untrack } from 'svelte';
  import Sheet from './Sheet.svelte';
  import Button from './Button.svelte';
  import { t } from '../lib/i18n/index.svelte';
  import { close, removeOverlay, type Overlay } from '../lib/state/ui.svelte';
  import { fmtPhone, kzPhone } from '../lib/phone';
  import { openLink } from '../lib/tg';
  import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
  import Check from '@lucide/svelte/icons/check';
  import type { Ask } from '../lib/state/sheets';

  type Props = Ask & { overlay: Overlay;
    input?: { placeholder: string; max: number; tel?: boolean; value?: string; line?: boolean; exact?: boolean; count?: boolean }; done: (yes: boolean, written: string, gone?: boolean) => void };
  let { overlay, title, facts, text = '', ok, cancel, danger = false, wait = 0, link, even = false, choices, alternative, input, done }: Props = $props();

  $effect(() => { overlay.title = t('cap.confirmation'); overlay.icon = CircleHelp; });

  // wait: "ok" stays dim this long (a second confirm: a double tap must not pass both)
  let ready = $state(untrack(() => !wait));
  onMount(() => { if (!wait) return; const id = setTimeout(() => (ready = true), wait); return () => clearTimeout(id); });

  let written = $state(untrack(() => input?.value ?? ''));
  const said = $derived(input?.tel ? kzPhone(written) ?? '' : written.trim().replace(/\s+/g, ' '));
  let answered = false;
  let choice = $state(''); // optional, only in this open confirmation; never saved as a draft
  function answer(yes: boolean) {
    if (!answered) { answered = true; if (yes) choices?.done(choice); choice = ''; done(yes, said); }
    close(overlay.id);
  }
  function instead() {
    if (answered) return;
    answer(false);
    alternative?.run();
  }
  // one line of words, seen on one line or several: Enter saves, never breaks it
  function onkeydown(e: KeyboardEvent) {
    if (e.key !== 'Enter' || e.isComposing) return;
    e.preventDefault();
    if (said.length >= 2) answer(true);
  }
  $effect(() => { if (overlay.closing && !answered) { answered = true; done(false, '', true); } });

  // ---- the alert (no input) ----
  // long labels side by side would wrap: stacked then, the confirm on top (iOS)
  const stack = $derived([ok, cancel].some((l) => l.length > 12));
  const uid = `ask${untrack(() => overlay.id)}`;
  let card = $state<HTMLDivElement>();
  let gone = false;
  onMount(() => {
    if (input || !card) return;
    const opener = document.activeElement as HTMLElement | null;
    (even ? card : card.querySelector<HTMLElement>('.no'))?.focus({ preventScroll: true });
    return () => { if (opener?.isConnected && !opener.matches('input, textarea, [contenteditable]')) opener.focus({ preventScroll: true }); };
  });
  $effect(() => {
    if (input || !overlay.closing || gone) return;
    gone = true;
    if (calm() || !card) return removeOverlay(overlay.id);
    card.parentElement!.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 140, easing: 'ease-in', fill: 'forwards' }).onfinish = () => removeOverlay(overlay.id);
  });
  // the focus stays on the two buttons (a modal): Tab goes round them
  function trap(e: KeyboardEvent) {
    if (e.key !== 'Tab' || !card) return;
    const all = [...card.querySelectorAll<HTMLElement>('button:not(:disabled)')];
    const i = all.indexOf(document.activeElement as HTMLElement);
    e.preventDefault();
    all[(i + (e.shiftKey ? -1 : 1) + all.length) % all.length]?.focus();
  }
</script>

{#if !input}
<div class="layer" class:still={calm()}>
  <div class="dim-bg" use:statusLayer={'alert'} onclick={() => close(overlay.id, true)} role="presentation"></div>
  <div class="alert glass" bind:this={card} role="alertdialog" aria-modal="true" aria-labelledby="{uid}t" aria-describedby={text ? `${uid}d` : undefined} tabindex="-1" onkeydown={trap}>
    <div class="say-it">
      <h2 class="t-h3" id="{uid}t">{title}</h2>
      {#if facts?.length}<ul class="facts">{#each facts as f (f)}<li>{f}</li>{/each}</ul>{/if}
      {#if text}<p class="t-foot txt" id="{uid}d">{text}</p>{/if}
      {#if choices}
        <div class="choices" role="group" aria-label={choices.label}>
          {#each choices.items as item (item.value)}
            <button class="choice" class:picked={choice === item.value} aria-pressed={choice === item.value}
              onclick={() => (choice = choice === item.value ? '' : item.value)}>
              <span>{item.label}</span><Check size={16} aria-hidden="true" />
            </button>
          {/each}
        </div>
      {/if}
      {#if link}<button class="t-foot lnk-a" onclick={() => openLink(link.url)}>{link.label}<ArrowUpRight size={14} /></button>{/if}
      {#if alternative}<div class="offer"><Button full onclick={instead}>{alternative.label}</Button></div>{/if}
    </div>
    <div class="acts" class:stack class:even>
      {#if stack}<button class="act yes" class:red={danger} disabled={!ready} onclick={() => answer(true)}>{ok}</button>{/if}
      <button class="act no" onclick={() => answer(false)}>{cancel}</button>
      {#if !stack}<button class="act yes" class:red={danger} disabled={!ready} onclick={() => answer(true)}>{ok}</button>{/if}
    </div>
  </div>
</div>
{:else}

<Sheet {overlay} title={t('cap.confirmation')} icon={CircleHelp} hold={() => false}><!-- a dialog: its few words never ask "leave?" over itself -->
  <h2 class="t-h3 q">{title}</h2>
  {#if text}<p class="t-body dim">{text}</p>{/if}
  {#if link}<div class="lnk"><Button kind="plain" size="m" onclick={() => openLink(link.url)}>{link.label}<ArrowUpRight size={16} /></Button></div>{/if}
  {#if input?.tel}<label class="field say"><input type="tel" inputmode="tel" aria-label={title} autocomplete="tel" placeholder={input.placeholder} bind:value={written} oninput={() => (written = fmtPhone(written))} /></label>
  {:else if input?.count || input?.line}<label class="field say">
    {#if input.count}<textarea bind:value={written} aria-label={title} rows="1" maxlength={input.max} placeholder={input.placeholder} enterkeyhint="done" autocomplete="off" use:grow {onkeydown}></textarea>
    {:else}<input bind:value={written} aria-label={title} maxlength={input.max} placeholder={input.placeholder} enterkeyhint="done" autocomplete="off" autocapitalize={input.exact ? 'off' : undefined} autocorrect={input.exact ? 'off' : undefined} spellcheck={input.exact ? false : undefined} {onkeydown} />{/if}
  </label>
    {#if input.count}<p class="t-foot left">{written.length}/{input.max}</p>{/if}
  {:else if input}<label class="field say"><textarea bind:value={written} aria-label={title} rows="3" maxlength={input.max} placeholder={input.placeholder}></textarea></label>{/if}
  {#snippet footer()}
    <div class="row btns">
      <Button kind="neutral" size="l" full onclick={() => answer(false)}>{cancel}</Button>
      <Button kind={danger ? 'danger' : 'primary'} size="l" full disabled={!ready || !!input && said.length < 2} onclick={() => answer(true)}>{ok}</Button>
    </div>
  {/snippet}
</Sheet>
{/if}

<style>
  .q { margin: 6px 0 8px; }
  .dim { white-space: pre-line; } /* a text in paragraphs (an invite's description, then what saying yes means) */
  .say { margin-top: 12px; }
  .lnk { display: flex; margin: 4px 0 0 -12px; }
  .lnk :global(.lbl) { display: inline-flex; align-items: center; gap: 4px; }
  .say textarea { width: 100%; resize: none; }
  .say input { width: 100%; }
  .left { margin: 6px 4px 0 0; text-align: right; color: var(--text-2); font-variant-numeric: tabular-nums; }
  .row { display: flex; gap: 10px; }

  /* the alert: over every sheet, menu and toast; the page under it stays where it is */
  .layer { position: absolute; inset: 0; z-index: var(--z-ask); display: flex; align-items: center; justify-content: center;
    padding: calc(var(--safe-top) + 16px) 16px calc(var(--safe-bottom) + 16px); touch-action: none; overscroll-behavior: contain; }
  /* the dim and the card fade in each on its own: an opacity animation on their parent (even finished, held by its fill)
     is all Chromium's backdrop filter can see through, so the page under the card stayed sharp */
  .dim-bg { position: absolute; inset: 0; background: var(--scrim); animation: fade 180ms ease-out both; }
  /* the system's own alert (iOS 26): a card of the app's thick glass (it is read: base.css .glass) with a wide continuous corner, the question set left, the two answers
     as capsules on quiet fills, the one that leads a step stronger; no lines, no accent colour */
  .alert { position: relative; width: 100%; max-width: 320px; max-height: 100%; display: flex; flex-direction: column; overflow: hidden;
    border-radius: var(--r-2xl); text-align: start;
    animation: pop 180ms var(--ease-spring) both; }
  /* Android's web views don't blur dependably, and a question must read without it: a solid body there, as under power saving */
  :global(html:is([data-android], .lowfx)) .alert { background-color: var(--surface-solid); -webkit-backdrop-filter: none; backdrop-filter: none; }
  .alert:focus { outline: none; }
  .still .dim-bg, .still .alert { animation: none; }
  .say-it { padding: 24px 24px 10px; overflow-y: auto; overscroll-behavior: contain; touch-action: pan-y; }
  .say-it h2 { font: var(--type-heading); letter-spacing: var(--track-heading); text-wrap: balance; overflow-wrap: break-word; }
  /* the first line leads (a phone's digits, each as wide as the next); the rest sit quieter under it */
  .facts { margin: var(--s-3) 0 var(--s-1); padding: var(--s-3) var(--s-4); border-radius: var(--r-m); background: var(--fill); list-style: none;
    font: 500 var(--fs-body)/1.35 var(--font-text); color: var(--text-2); font-variant-numeric: tabular-nums; overflow-wrap: break-word; }
  .facts li:first-child { font: 600 var(--fs-t3)/1.25 var(--font-display); letter-spacing: -0.02em; color: var(--text); }
  .facts li + li { margin-top: 2px; }
  .txt { margin-top: 8px; font: var(--type-body); letter-spacing: var(--track-body); white-space: pre-line; overflow-wrap: break-word; }
  .choices { display: flex; flex-direction: column; gap: var(--s-1); margin-top: var(--s-3); }
  .choice { display: flex; align-items: center; justify-content: space-between; gap: var(--s-2); min-height: var(--ctl-m);
    padding: var(--s-2) var(--s-3); border-radius: var(--r-s); background: var(--fill); color: var(--text);
    font: var(--type-body); text-align: start; overflow-wrap: anywhere; }
  .choice :global(svg) { flex: none; visibility: hidden; }
  .choice.picked { background: var(--fill-2); font-weight: 600; }
  .choice.picked :global(svg) { visibility: visible; }
  .offer { margin-top: var(--s-3); }
  .lnk-a { position: relative; display: inline-flex; align-items: center; gap: 3px; margin-top: 10px; color: var(--text); text-decoration: underline; text-underline-offset: 3px; }
  .lnk-a::after { content: ''; position: absolute; inset: -13px -8px; } /* 44 to the finger */
  .acts { flex: none; display: flex; gap: 8px; padding: 12px 14px 14px; }
  .act { flex: 1 1 0; min-width: 0; min-height: var(--ctl-l); padding: 10px 12px; border-radius: var(--r-full); background: var(--fill);
    font: 600 var(--fs-row)/1.2 var(--font-text); letter-spacing: -0.012em; color: var(--text); text-align: center; overflow-wrap: break-word;
    transition: transform var(--t-fast), opacity var(--t-fast); }
  .stack { flex-direction: column; }
  .stack .act { flex: none; }
  .yes { background: var(--fill-2); }
  .even .yes { background: var(--fill); } /* as the no: neither answer leads */
  .red { color: var(--danger-text); }
  .act:disabled { opacity: 0.4; }
  .act:active:not(:disabled) { transform: scale(0.97); opacity: 0.85; }
  .act:focus-visible { outline: 2px solid var(--text-2); outline-offset: -2px; }
  @media (hover: hover) { .act:hover:not(:disabled) { opacity: 0.85; } }
  @keyframes fade { from { opacity: 0; } to { opacity: 1; } }
  @keyframes pop { from { opacity: 0; transform: scale(1.06); } }
</style>
