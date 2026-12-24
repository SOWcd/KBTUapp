<script lang="ts">
  // The one report window for everything: a post, a comment, an event, a profile, a photo, a request, a chat.
  // Each reason is a tile with its own glyph, read before its words; the picked one turns ink (its glyph, its mark, a
  // rim). The words are optional and live with Send in one glass bar that floats over the sheet and rides the keyboard:
  // a tap on a reason and a tap on Send is the longest way. The moderators see the reasons and the words, never who.
  //   chat  a thing with nothing to pick (a pen pal or Santa chat, a comment in the group: their reports carry no
  //         reason): what will happen in the caller's own words, and the one Send, which runs the caller's `run`
  import Flag from '@lucide/svelte/icons/flag';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import MessageCircleWarning from '@lucide/svelte/icons/message-circle-warning';
  import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import Ban from '@lucide/svelte/icons/ban';
  import ImageOff from '@lucide/svelte/icons/image-off';
  import Hand from '@lucide/svelte/icons/hand';
  import EyeOff from '@lucide/svelte/icons/eye-off';
  import Check from '@lucide/svelte/icons/check';
  import { api, ApiErr, type Id, type ReportReason } from '../../lib/api';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { data } from '../../lib/state/data.svelte';
  import { haptic } from '../../lib/tg';
  import { grow } from '../../ui/grow';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';

  type Target = 'comment' | 'post' | 'event' | 'user' | 'photo' | 'ask' | 'fpost';
  type Chat = { heading: string; fact: string; go: string; run: () => Promise<void> };
  let { overlay, target, id, about = '', onsent, chat }: { overlay: Overlay; target?: Target; id?: Id; about?: string; onsent?: () => void; chat?: Chat } = $props();

  const ICON = { spam: Megaphone, insult: MessageCircleWarning, danger: TriangleAlert, other: Ellipsis, rules: Ban, offtopic: ImageOff, me: Hand } satisfies Record<ReportReason, unknown>;
  // a photo's own three with the Gallery on (GALLERY): it breaks the rules, isn't from the event (a meme), or I'm in it and against it
  const REASONS = $derived<ReportReason[]>(target === 'photo' && data.galleryPost ? ['rules', 'offtopic', 'me'] : ['spam', 'insult', 'danger', 'other']);
  const why = $derived(chat ? chat.heading : target ? t(`rep.why.${target}`) : '');
  const hid = `rep${overlay.id}`;
  let reason = $state<ReportReason | null>(null), note = $state(''), busy = $state(false);

  async function send() {
    if (busy) return;
    if (chat) {
      busy = true;
      try { await chat.run(); } finally { busy = false; }
      close(overlay.id);
      return;
    }
    if (!reason || !target || id == null) return;
    busy = true;
    try {
      await api.report(target, id, reason, note.trim() || undefined);
      haptic.ok();
      // a photo goes from my album at once; anything else waits for a moderator
      say(t(target === 'photo' ? 'rep.sentHidden' : 'rep.sent'), 'raising_hands_3d_default');
      onsent?.();
      close(overlay.id);
    } catch (x) {
      haptic.error();
      const code = x instanceof ApiErr ? x.code : '';
      say(t(code === 'rate_limited' ? 'rep.tooMany' : code === 'not_found' ? 'rep.gone' : 'common.error'), 'pleading_face_3d');
      if (code === 'not_found') close(overlay.id);
    } finally { busy = false; }
  }
</script>

<Sheet {overlay} title={t('rep.title')} icon={Flag}>
  <div class="page">
    <div class="hd">
      <h2 class="fs-sec" id={hid}>{why}</h2>
      {#if about}<p class="fs-sub faint ellipsis">{about}</p>{/if}
    </div>
    {#if chat}
      <div class="tile fact">
        <span class="glyph"><MessageCircleWarning size={20} strokeWidth={2} /></span>
        <p class="fs-body">{chat.fact}</p>
      </div>
    {:else}
      <div class="reasons" role="radiogroup" aria-labelledby={hid}>
        {#each REASONS as r (r)}
          {@const Icon = ICON[r]}
          <button class="tile" class:on={reason === r} role="radio" aria-checked={reason === r} onclick={() => { haptic.select(); reason = r; }}>
            <span class="glyph"><Icon size={20} strokeWidth={2} /></span>
            <span class="words"><span class="name">{t(`rep.${r}`)}</span><span class="hint">{t(`rep.hint.${r}`)}</span></span>
            <span class="mark" aria-hidden="true"><Check size={14} strokeWidth={3} /></span>
          </button>
        {/each}
      </div>
      <p class="fs-sub seen"><EyeOff size={16} strokeWidth={2} aria-hidden="true" /><span>{t('rep.anon')}</span></p>
    {/if}
  </div>

  {#snippet footer()}
    <div class="island glass glass-pill" class:bar={!chat}>
      {#if !chat}<textarea bind:value={note} rows="1" maxlength={500} placeholder={t('rep.notePh')} aria-label={t('rep.notePh')} use:grow={132}></textarea>{/if}
      <Button size="l" full loading={busy} disabled={!chat && !reason} label={chat ? undefined : reason ? `${t('rep.send')}: ${t(`rep.${reason}`)}` : t('rep.send')} onclick={send}>{chat ? chat.go : t('cm.send')}</Button>
    </div>
  {/snippet}
</Sheet>

<style>
  .page { display: flex; flex-direction: column; gap: var(--s-4); }
  .hd { display: flex; flex-direction: column; gap: var(--s-1); padding: 0 var(--s-1); }
  .reasons { display: flex; flex-direction: column; gap: var(--s-2); }
  /* a tile: a card of its own, so a reason reads as a choice and not as a settings row */
  .tile { display: flex; align-items: center; gap: var(--s-3); width: 100%; min-height: var(--row-h2); padding: var(--s-3) var(--s-4) var(--s-3) var(--s-3);
    border-radius: var(--r-l); background: var(--surface); color: var(--text); text-align: left; }
  .tile.on { box-shadow: inset 0 0 0 1.5px var(--text); }
  /* the glyph in a quiet circle, never a coloured tile; picked, the circle is ink */
  .glyph { flex: none; width: var(--ctl-s); height: var(--ctl-s); display: grid; place-items: center; border-radius: var(--r-full);
    background: var(--fill); color: var(--text-2); transition: background-color var(--t-fast), color var(--t-fast); }
  .on .glyph { background: var(--text); color: var(--bg); }
  .words { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .name { font: 600 var(--fs-row)/1.25 var(--font-text); letter-spacing: var(--track-row); overflow-wrap: break-word; }
  .hint { font: var(--type-sub); color: var(--text-3); overflow-wrap: break-word; }
  .mark { flex: none; width: var(--s-6); height: var(--s-6); display: grid; place-items: center; border-radius: var(--r-full);
    box-shadow: inset 0 0 0 1.5px var(--text-3); color: transparent; }
  .on .mark { background: var(--text); box-shadow: none; color: var(--bg); }
  .on .mark :global(svg) { animation: pop var(--t-spring) var(--ease-bounce); }
  @keyframes pop { from { opacity: 0; transform: scale(0.3); } }
  :global(.lowfx) .on .mark :global(svg) { animation: none; }
  .fact p { flex: 1; min-width: 0; color: var(--text-2); }
  .seen { display: flex; gap: var(--s-2); margin-top: calc(-1 * var(--s-1)); padding: 0 var(--s-1); color: var(--text-3); }
  .seen :global(svg) { flex: none; margin-top: 1px; }

  /* the glass bar: the words and Send side by side; where they don't fit (320 px, large text) Send takes a row of its own */
  .island.bar { --pad: 6px; flex-direction: row; flex-wrap: wrap; align-items: flex-end; gap: var(--s-2); width: 100%; }
  .bar textarea { flex: 999 1 170px; min-width: 0; min-height: var(--ctl-m); padding: 11px var(--s-4); border-radius: calc(var(--ctl-m) / 2); resize: none;
    background: var(--fill); color: var(--text); font: var(--type-row); letter-spacing: var(--track-row); text-shadow: none; }
  .bar textarea::placeholder { color: var(--text-3); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .bar :global(.btn) { flex: 1 0 auto; width: auto; }
</style>
