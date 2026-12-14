<script lang="ts">
  // My birth date, typed: eight digits on the number pad, the dots come by themselves, and the unfilled part of
  // "DD.MM.YYYY" stays in sight behind them. Under it the date in words with its weekday, so a slip shows at once.
  // Saving is the consent (its sentence sits right over the button); a saved date is cleared here too.
  import User from '@lucide/svelte/icons/user';
  import { onMount, untrack } from 'svelte';
  import { ageOn, isoDate, maskDate } from '../../lib/birthday';
  import { i18n, t } from '../../lib/i18n/index.svelte';
  import { dateInput, nowTs } from '../../lib/time';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import Button from '../../ui/Button.svelte';
  import Sheet from '../../ui/Sheet.svelte';

  let { overlay, initial, onpick }: { overlay: Overlay; initial?: string; onpick: (date?: string) => void } = $props();
  const saved = untrack(() => initial);
  let text = $state(saved ? saved.split('-').reverse().join('.') : '');
  const mask = $derived(t('birthday.mask'));
  const iso = $derived(isoDate(text));
  const age = $derived(iso ? ageOn(iso, dateInput(nowTs())) : null);
  const valid = $derived(age != null && age >= 14 && age <= 100);
  const said = $derived(!iso ? '' : new Intl.DateTimeFormat(i18n.lang, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${iso}T00:00:00Z`)));
  const wrong = $derived(text.length < mask.length ? '' : !iso ? t('birthday.noDate') : valid ? '' : t('birthday.age'));

  let field: HTMLInputElement;
  // a new date starts with the keys up; a saved one is first read (or cleared): a tap on it selects it whole, to type over
  onMount(() => { if (!saved) field.focus({ preventScroll: true }); });

  function save(value?: string) {
    if (overlay.closing) return;
    onpick(value);
    close(overlay.id);
  }
</script>

<!-- the capsule keeps the page's name: this is a part of About me, not a place of its own -->
<Sheet {overlay} title={t('set.aboutMe')} icon={User} heading={t('birthday.date')} hold={() => false}>
  <label class="date">
    <span class="ghost" aria-hidden="true"><i>{text}</i>{mask.slice(text.length)}</span>
    <input bind:this={field} value={text} oninput={(e) => { text = e.currentTarget.value = maskDate(e.currentTarget.value); }} onfocus={(e) => e.currentTarget.select()} type="text" inputmode="numeric" autocomplete="off" enterkeyhint="done"
      maxlength={mask.length} aria-label={t('birthday.date')} aria-invalid={!!wrong} aria-describedby="bd-said"
      onkeydown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); }} /><!-- the keys go away; only the button below is the consent -->
  </label>
  <p class="said" class:wrong={!!wrong} id="bd-said" role="status">{wrong || (valid ? said : '')}</p>
  <p class="t-foot">{t('birthday.consent')}</p>
  {#snippet footer()}
    <div class="acts">
      <Button kind="primary" size="l" full disabled={!valid} onclick={() => save(iso!)}>{t('birthday.save')}</Button>
      {#if saved}<Button kind="plain" size="m" full destructive onclick={() => save()}>{t('birthday.clear')}</Button>{/if}
    </div>
  {/snippet}
</Sheet>

<style>
  /* the date is the sheet: one line of large figures, no box around it */
  .date { position: relative; display: block; margin-top: var(--s-2); cursor: text;
    font: 700 var(--fs-title)/1.2 var(--font-display); letter-spacing: -0.02em; font-variant-numeric: tabular-nums; }
  .ghost { display: block; color: var(--text-3); white-space: nowrap; }
  .ghost i { font-style: normal; visibility: hidden; } /* holds the typed part's width, so the rest starts where the caret is */
  .date input { position: absolute; inset: 0; width: 100%; padding: 0; border: 0; background: none; font: inherit; letter-spacing: inherit;
    font-variant-numeric: inherit; color: var(--text); caret-color: var(--text); }
  .date input:focus { outline: none; } /* the caret in a line this size is the focus mark */
  .said { min-height: 1.4em; margin: var(--s-1) 0 var(--s-4); font: 500 var(--fs-body)/1.4 var(--font-text); color: var(--text-2); }
  .said::first-letter { text-transform: uppercase; }
  .wrong { color: var(--danger-text); }
  .acts { display: grid; gap: var(--s-1); }
</style>
