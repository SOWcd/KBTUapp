<script lang="ts">
  // One tap after the event (checked-in people): a face sends the rating at once, a comment can follow; rated before,
  // one quiet line until tapped to change. Under it the organizers' summary (the faces' spread and the comments).
  import { FACES } from '../../../lib/faces';
  import Emoji from '../../../ui/Emoji.svelte';
  import Field from '../../../ui/Field.svelte';
  import Button from '../../../ui/Button.svelte';
  import type { EventFull, Id } from '../../../lib/api';
  import { say } from '../../../lib/state/ui.svelte';
  import { phrase, saveEventRating } from '../../../lib/state/data.svelte';
  import { t, tn, fmtNum } from '../../../lib/i18n/index.svelte';
  import { haptic } from '../../../lib/tg';

  let { id, detail, onchange, oops }: { id: Id; detail: EventFull; onchange: (d: EventFull) => void; oops: () => void } = $props();

  let rated = $state<number | null>(null);
  $effect(() => { rated = detail.myRating; });
  let note = $state(''), noted = $state(false);
  let rating = $state(false); // rated before: one quiet line until tapped to change (the full faces again)
  let ratingSaving = false;
  async function rateIt(score: number, comment?: string) {
    if (ratingSaving) return;
    ratingSaving = true;
    const was = rated;
    rated = score; rating = true; haptic.select();
    try {
      const fresh = await saveEventRating(id, score, comment);
      if (!fresh) { rated = was; return; }
      onchange(fresh);
      if (comment) { noted = true; haptic.ok(); say(t('rate.saved'), 'sparkles_3d'); }
      else say(phrase('say.rated'), FACES[score - 1]);
    } catch { rated = was; oops(); }
    finally { ratingSaving = false; }
  }
</script>

{#if rated && !rating}
  <!-- rated before: one quiet line; a tap brings the faces back to change it -->
  <button class="mine" disabled={!detail.canRate} onclick={() => { rating = true; haptic.tap(); }}>
    <span>{t('rate.mine')}</span><Emoji name={FACES[rated - 1]} size={22} /></button>
{:else if detail.canRate || detail.myRating != null}
  <section class="rate">
    <b class="rq">{rated ? t('rate.thanks') : t('rate.ask')}</b>
    <div class="faces" role="group" aria-label={t('rate.ask')}>
      {#each FACES as f, i (i)}<button class:on={rated === i + 1} aria-pressed={rated === i + 1} class:dim={!!rated && rated !== i + 1} disabled={!detail.canRate} onclick={() => rateIt(i + 1, note.trim() || undefined)} aria-label={String(i + 1)}><Emoji name={f} size={34} /></button>{/each}
    </div>
    {#if rated && detail.canRate && !noted}
      <!-- Enter sends too: the form's submit (the button is disabled, so is Enter, while the field is empty) -->
      <form class="rin" onsubmit={(ev) => { ev.preventDefault(); if (note.trim()) void rateIt(rated!, note.trim()); }}>
        <Field label={t('rate.comment')} bind:value={note} maxlength={300} enterkeyhint="send" />
        <Button kind="secondary" size="s" type="submit" disabled={!note.trim()}>{t('rate.add')}</Button>
      </form>
    {/if}
    <p class="fs-sub faint">{t('rate.anon')}</p>
  </section>
{/if}

{#if detail.ratings}
  {@const r = detail.ratings}
  <section class="rsum">
    <div class="rs-top">{#if r.avg != null}<span class="avg num">{fmtNum(r.avg)}</span>{/if}<span><b>{t('rate.title')}</b><i class="fs-sub dim">{tn('rate.count', r.count)}{r.avg == null ? ' · ' + t('rate.few') : ''}</i></span></div>
    {#each [...r.dist].reverse() as n, i (i)}
      <div class="rs-row"><span class="rf"><Emoji name={FACES[4 - i]} size={18} /></span><span class="rbar"><span style="width:{r.count ? (n / r.count) * 100 : 0}%"></span></span><span class="rn num">{n}</span></div>
    {/each}
    {#each r.comments.slice(0, 20) as c, i (i)}<p class="rc"><Emoji name={FACES[c.score - 1]} size={18} />{c.body}</p>{/each}
  </section>
{/if}

<style>
  /* one tap after the event: bespoke (the faces), on a group's surface */
  .rate { display: flex; flex-direction: column; gap: 10px; padding: var(--s-4); border-radius: var(--r-group); background: var(--surface); text-align: center; }
  .rq { font: 700 var(--fs-row)/1.2 var(--font-display); letter-spacing: -0.015em; }
  .mine { align-self: flex-start; display: flex; align-items: center; gap: 8px; padding: 0 var(--s-1); color: var(--text-2); font: 500 var(--fs-body)/1.2 var(--font-text); }
  .mine:disabled { opacity: 1; }
  .faces { display: flex; justify-content: space-between; gap: 6px; }
  .faces button { flex: 1; aspect-ratio: 1; max-width: 62px; border-radius: var(--r-m); display: flex; align-items: center; justify-content: center; background: var(--fill);
    line-height: 1; transition: transform 260ms cubic-bezier(.2, 1.6, .4, 1), opacity var(--t-base), background-color var(--t-base); }
  .faces button:active { transform: scale(0.9); }
  .faces button.on { transform: scale(1.12); background: var(--accent-soft); box-shadow: inset 0 0 0 2px var(--accent); }
  .faces button.on :global(.emoji) { animation: hop 520ms cubic-bezier(.2, 1.6, .4, 1); }
  @keyframes hop { 30% { transform: translateY(-9px) scale(1.25) rotate(-8deg); } 60% { transform: translateY(0) scale(0.95); } }
  .faces button.dim { opacity: 0.4; }
  .rin { display: flex; flex-direction: column; align-items: flex-end; gap: var(--s-2); text-align: left; }
  .rin > :global(*:first-child) { align-self: stretch; }
  .rsum { display: flex; flex-direction: column; gap: 6px; padding: var(--s-4); border-radius: var(--r-group); background: var(--surface); }
  .rs-top { display: flex; align-items: center; gap: 12px; margin-bottom: 4px; }
  .avg { font: 800 var(--fs-title)/1 var(--font-display); letter-spacing: -0.03em; }
  .rs-top span:last-child { display: flex; flex-direction: column; gap: 2px; }
  .rs-top b { font: 600 var(--fs-body)/1.2 var(--font-text); }
  .rs-top i { font-style: normal; }
  .rs-row { display: flex; align-items: center; gap: 8px; }
  .rf { width: 22px; display: flex; justify-content: center; }
  .rbar { flex: 1; height: 6px; border-radius: var(--r-full); background: var(--fill); overflow: hidden; }
  .rbar > span { display: block; height: 100%; border-radius: var(--r-full); background: var(--grad-accent); }
  .rn { width: 24px; text-align: right; font: 600 var(--fs-cap)/1 var(--font-text); color: var(--text-2); }
  .rc { display: flex; gap: 8px; padding-top: 8px; margin-top: 2px; border-top: 0.5px solid var(--separator); font: 450 var(--fs-body)/1.4 var(--font-text); }
  .rc :global(.emoji) { flex: none; }
</style>
