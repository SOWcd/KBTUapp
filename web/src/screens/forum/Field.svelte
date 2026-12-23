<script lang="ts" module>
  import type { ChannelPollDraft, Id, Media } from '../../lib/api';
  /** A photo in the field: the phone's own preview at once, the server's id once it is up (a post's: with its media). */
  export type Shot = { key: number; url: string; id: Id | string | null; media: Media | null };
  /** What the field hands over: the words, who signs them, the photos already on the server, a poll or an ask for help
   *  (hours), or an answer for the post's author alone. */
  export type Message = { body: string; anon: boolean; private: boolean; photos: Shot[]; poll: ChannelPollDraft | null; help: number | null };
</script>

<script lang="ts">
  // The one place words are written: a new post (`post`: a glass card with room to think) and an answer (`answer`: a
  // glass pill at the screen's end). Who signs is the face on the field itself: my photo, or a mask; a tap flips it,
  // and the line beside it says the same in words, so the choice is read at the very spot the thumb types.
  // Nothing stands between the thumb and Send but the words themselves: what holds a send is said in a line on the
  // field, as it is typed (a link, a number) or on the tap (too short, a photo still on its way).
  // Words not sent are kept (shared.svelte.ts draft) and are there when the field opens again. Sending never takes the
  // focus: the keyboard stays for the next one.
  import { onMount, untrack } from 'svelte';
  import ArrowUp from '@lucide/svelte/icons/arrow-up';
  import ImageIcon from '@lucide/svelte/icons/image';
  import Vote from '@lucide/svelte/icons/vote';
  import Hand from '@lucide/svelte/icons/hand';
  import Lock from '@lucide/svelte/icons/lock';
  import Lightbulb from '@lucide/svelte/icons/lightbulb';
  import X from '@lucide/svelte/icons/x';
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import Avatar from '../../ui/Avatar.svelte';
  import { api, HELP_HOURS, type ForumWhy } from '../../lib/api';
  import { shrink } from '../../lib/photo';
  import { fw as t } from '../../lib/i18n/forumb';
  import type { Key } from '../../lib/i18n/index.svelte';
  import { brokenAll, meaningful, HIDDEN, type Rule } from '../../lib/forumRules';
  import { haptic } from '../../lib/tg';
  import { say } from '../../lib/state/ui.svelte';
  import { pastedImages } from './CommentPhotoPicker.svelte';
  import { draft, flip, me, who, type Draft } from './shared.svelte';

  let { mode, id, start, as, to = null, onclearto, onsend, autofocus = false, held = null, canPrivate = false, noPhotos = false, revealed = null, ontyped }: {
    mode: 'post' | 'answer';
    /** the draft's key (a post's id; 0: a new post; 'sj:<id>': a review); null: nothing kept (an edit) */
    id: Id | string | null;
    /** what it opens with: words, photos, a poll, an edit of my live post, a refusal's reason */
    start?: Draft;
    /** who signs, when it is not mine to choose (an edit keeps the post's; my anonymous post is answered by its mask) */
    as?: 'me' | 'mask';
    to?: { name: string; body: string } | null; onclearto?: () => void;
    onsend: (m: Message) => void; autofocus?: boolean;
    /** what holds Send from outside (the pace), said on the field */
    held?: string | null;
    canPrivate?: boolean; noPhotos?: boolean; revealed?: number | null; ontyped?: () => void;
  } = $props();

  const init = untrack(() => start), edit = init?.edit, review = !!init?.topic; // what it opened with: read once
  const OPTIONS_MAX = 6, DAYS = [1, 3, 7] as const; // the server's own limits
  const HINT: Record<Rule, Key> = { link: 'fc.noLink', mention: 'fc.noMention', phone: 'fc.noPhone', signature: 'fc.signature' };
  let ta: HTMLTextAreaElement, file: HTMLInputElement;
  let seq = 0;
  const kept = untrack(() => (init?.body == null && id != null ? draft.get(id) : undefined)); // typed here before and not sent
  let text = $state(init?.body ?? kept?.text ?? '');
  let base = $state(init?.body ?? ''); // the words a refusal's reason is about
  let shots = $state<Shot[]>((init?.photos ?? []).map((p) => ({ key: ++seq, url: p.thumb, id: p.id ?? null, media: p })));
  let poll = $state<{ options: string[]; days: 1 | 3 | 7 } | null>(init?.poll ? { options: [...init.poll.options, ''].slice(0, OPTIONS_MAX), days: init.poll.days } : null);
  let help = $state<number | null>(init?.help ?? null); // an ask for help: how many hours it stays up
  let secret = $state(false); // an answer for the post's author alone
  let own = $state(init?.anon ?? kept?.anon); // this field's own choice (a review, words given back); else the phone's one
  let about = $state(false); // the anonymity's details, a tap deeper
  const stops = new Map<number, AbortController>();

  // an ask for help is signed: its author is who people come to
  const anon = $derived(as ? as === 'mask' : !help && (own ?? who.anon));
  function turn() { haptic.select(); if (own === undefined) flip(); else own = !own; }

  const options = $derived(poll?.options.map((o) => o.replace(HIDDEN, '').trim().replace(/\s+/g, ' ')).filter(Boolean) ?? []);
  const pollBad = $derived(!!poll && (options.length < 2 || options.some((o) => [...o].length > 80 || brokenAll(o).length > 0)
    || new Set(options.map((o) => o.toLowerCase())).size !== options.length));
  const PHOTOS_MAX = edit ? edit.ids.length : 4; // an edit replaces photos one for one
  const MAX = $derived(poll ? 300 : shots.length ? 900 : 1000); // under photos: a caption
  const busy = $derived(shots.some((s) => s.id == null));
  const rules = $derived(brokenAll(text));
  const blank = $derived(!text.trim() && !shots.length);
  // what holds Send, the first said on a tap: the words' rules (said as I type), too long, too short, a photo still on
  // its way, an edit that changes nothing
  const hold = $derived<Key | null>(rules.length ? HINT[rules[0]] : text.length > MAX ? 'fc.long' : busy ? 'fc.uploading'
    : mode === 'answer' ? (!shots.length && text.trim().length < 2 ? 'fc.short' : null)
    : !text.trim() ? 'fc.empty' : !meaningful(text) ? 'fc.short' : pollBad ? 'fc.pollInvalid'
    : edit && shots.length !== edit.ids.length ? 'fc.editPhotos'
    : edit && text.trim() === edit.was && shots.every((s, i) => s.id === edit.ids[i]) ? 'fc.editSame' : null);
  const ready = $derived(!blank && !hold && !held);
  // the reason a tap on Send got, shown until the words or the photos change
  let tapped = $state<{ key: Key; text: string; n: number } | null>(null);
  const nudged = $derived(tapped && (tapped.key === 'fc.pollInvalid' ? pollBad : tapped.text === text && tapped.n === shots.length) ? tapped.key : null);
  // a refusal's reason (the server's, or the AI's own with its advice): until I change the words
  let said = $state<string | null>(init?.why ?? null);
  const why = $derived(said && text === base ? said : null);
  const tip = $derived<ForumWhy | null>(init?.tip && text === base ? init.tip : null);
  const hints = $derived([...new Set([...rules.map((r) => t(HINT[r])), ...(text.length > MAX ? [t('fc.long')] : []), ...(nudged && !rules.length ? [t(nudged)] : []),
    ...(why ? [why] : []), ...(held ? [held] : [])])]);
  const left = $derived(MAX - text.length);

  $effect(() => { if (id != null) draft.set(id, text, anon); });
  let typed = false;
  $effect(() => { if (!typed && text.trim() && text !== base) { typed = true; ontyped?.(); } });
  // the field is as tall as its words, up to a part of the screen; then it scrolls inside
  function grow() {
    if (!ta) return;
    ta.style.height = 'auto';
    ta.style.height = `${Math.min(ta.scrollHeight, mode === 'post' ? Math.min(240, innerHeight * 0.3) : 120)}px`;
  }
  $effect(() => { void text; grow(); });
  onMount(() => { if (autofocus) focus(); return () => stops.forEach((s) => s.abort()); });
  export function focus(): void { ta.focus({ preventScroll: true }); ta.setSelectionRange(ta.value.length, ta.value.length); }
  /** Words the server did not take come back, before what was typed since, with its reason. They keep the face and
   *  the lock they were sent under; joined with words typed since, the field takes the more hidden of the two, so
   *  nothing written under a mask or for the author alone can go out signed or to everyone. */
  export function giveBack(m: Message, reason: string): void {
    const typed = !!text.trim() || shots.length > 0;
    own = typed ? m.anon || anon : m.anon; secret = typed ? m.private || secret : m.private;
    text = [m.body, text].filter(Boolean).join('\n'); shots = [...m.photos, ...shots]; said = reason; base = text;
    haptic.error();
  }

  // a tool's tap must not take the keyboard away
  const stay = (e: Event) => e.preventDefault();

  const photosOn = $derived(!noPhotos && !poll && !secret);
  function add(files: File[]) {
    for (const f of files.slice(0, Math.max(0, PHOTOS_MAX - shots.length))) {
      if (f.size > 30 * 1024 * 1024) say(t('ed.photoBig'), 'pleading_face_3d'); else void upload(f);
    }
  }
  function pick() { const files = [...(file.files ?? [])]; file.value = ''; add(files); }
  function paste(e: ClipboardEvent) { if (!photosOn) return; const files = pastedImages(e); if (files.length) { e.preventDefault(); add(files); } }
  async function upload(f: File) {
    const key = ++seq, stop = new AbortController();
    stops.set(key, stop);
    shots.push({ key, url: URL.createObjectURL(f), id: null, media: null });
    try {
      const blob = await shrink(f);
      const got = mode === 'post' ? await api.uploadChannelPhoto(blob) : await api.uploadForumCommentPhoto(blob, () => {}, stop.signal);
      const shot = shots.find((s) => s.key === key);
      if (!shot || stop.signal.aborted) return;
      shot.id = got.id;
      shot.media = 'url' in got ? got : { url: shot.url, thumb: shot.url, w: 0, h: 0, blur: '' };
    } catch {
      if (!stop.signal.aborted) { drop(key); say(t('fct.photoFailed'), 'warning_3d'); }
    }
  }
  function drop(key: number) {
    const shot = shots.find((s) => s.key === key);
    if (!shot) return;
    stops.get(key)?.abort();
    if (typeof shot.id === 'string') void api.discardForumCommentPhoto(shot.id).catch(() => {});
    if (shot.url.startsWith('blob:')) URL.revokeObjectURL(shot.url);
    shots = shots.filter((s) => s.key !== key);
  }

  function send() {
    if (blank) return;
    if (hold || held) { haptic.error(); tapped = hold ? { key: hold, text, n: shots.length } : null; return; } // stays in place and says why
    const m: Message = { body: text.trim(), anon, private: secret, poll: poll ? { options, days: poll.days } : null, help, photos: $state.snapshot(shots) as Shot[] };
    haptic.select();
    text = ''; shots = []; poll = null; help = null; said = null; tapped = null; // gone in the tap's frame; given back if the server says no
    if (id != null) draft.set(id, '', false);
    onsend(m);
  }
  function keys(e: KeyboardEvent) { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); send(); } }
</script>

<div class="pen glass {mode}" class:glass-pill={mode === 'answer'}>
  {#if to && !secret}
    <div class="to">
      <span class="tn">{to.name}</span><span class="tb">{to.body || t('fc.photo')}</span>
      <button class="x" aria-label={t('common.cancel')} onpointerdown={stay} onclick={onclearto}><X size={14} /></button>
    </div>
  {/if}
  {#if hints.length || tip || secret}
    <div class="says" role="status">
      {#each hints as h (h)}<p class="warn">{h}</p>{/each}
      {#if tip}<p>{tip.reason}</p>{#if tip.fix}<p class="fix"><Lightbulb size={15} aria-hidden="true" /><span>{tip.fix}</span></p>{/if}{/if}
      {#if secret}<p>{t('fplus.privateHint')}</p>{/if}
    </div>
  {/if}

  <div class="row">
    {#if as || help}
      <span class="face" class:anon aria-hidden="true">{@render coin()}</span>
    {:else}
      <button class="face" class:anon role="switch" aria-checked={anon} aria-label={t('forumb.face')} onpointerdown={stay} onclick={turn}>{@render coin()}</button>
    {/if}
    <div class="col">
      {#if mode === 'post'}<span class="as" aria-live="polite">{anon ? t('forumb.anon') : me().name}{#if help} · {t('fc.help')}{:else if review} · {t('rv.to')}{/if}</span>{/if}
      <textarea bind:this={ta} bind:value={text} rows="1" maxlength={MAX} enterkeyhint="enter" onkeydown={keys} onpaste={paste} aria-invalid={rules.length > 0}
                aria-label={mode === 'post' ? t(edit ? 'fc.editTitle' : 'fc.ph') : t('forumb.reply')}
                placeholder={mode === 'post' ? t(poll ? 'fc.pollQuestion' : 'forumb.write') : secret ? t('fplus.replyPrivate') : anon ? t('forumb.answerAnon') : t('forumb.answerAs', { name: me().name })}></textarea>
    </div>
    {#if mode === 'answer'}{@render tools()}{/if}
  </div>

  {#if poll}
    <div class="poll">
      {#each poll.options as _, i (i)}
        <input type="text" maxlength="80" bind:value={poll.options[i]} placeholder={t('forumb.option', { n: i + 1 })} aria-label={t('forumb.option', { n: i + 1 })}
               oninput={() => { if (poll && i === poll.options.length - 1 && poll.options[i] && poll.options.length < OPTIONS_MAX) poll.options.push(''); }} />
      {/each}
      <div class="chips" role="radiogroup" aria-label={t('fc.pollDuration')}>
        {#each DAYS as d (d)}
          <button role="radio" aria-checked={poll.days === d} class:on={poll.days === d} onpointerdown={stay} onclick={() => { if (poll) poll.days = d; }}>{t('forumb.days', { n: d })}</button>
        {/each}
      </div>
      <p class="fine">{t('fc.pollCreateNote')}</p>
    </div>
  {/if}

  {#if help}
    <div class="chips" role="radiogroup" aria-label={t('fc.helpFor')}>
      <span class="cl">{t('fc.helpFor')}</span>
      {#each HELP_HOURS as h (h)}
        <button role="radio" aria-checked={help === h} class:on={help === h} onpointerdown={stay} onclick={() => (help = h)}>{t('fc.hours', { n: h })}</button>
      {/each}
    </div>
    <p class="fine">{t('fc.helpNote')}</p>
  {/if}

  {#if shots.length}
    <div class="thumbs">
      {#each shots as s (s.key)}
        <span class="thumb" class:busy={s.id == null}>
          <img src={s.url} alt="" />
          <button class="x" aria-label={t('fc.photoOff')} onpointerdown={stay} onclick={() => drop(s.key)}><X size={14} /></button>
        </span>
      {/each}
    </div>
  {/if}

  {#if mode === 'post'}
    <div class="row end">{@render tools()}</div>
    <!-- the rules in one quiet line; with the mask, the honest line about it and the rest a tap deeper -->
    <p class="fine">{t('fc.rules')}{#if anon}. {t('fc.anonHidden')} <button class="link" aria-expanded={about} onpointerdown={stay} onclick={() => (about = !about)}>{t('fc.about')}</button>{/if}</p>
    {#if anon && shots.length}<p class="fine strong">{t('fc.photoAnon')}</p>{/if}
    {#if anon && about}<p class="fine">{t('fc.asAnon')}{#if revealed != null}<br />{t('fc.revealed', { n: revealed })}{/if}</p>{/if}
  {/if}
  <input bind:this={file} class="file" type="file" accept="image/*" multiple tabindex="-1" aria-hidden="true" onchange={pick} />
</div>

{#snippet coin()}
  <span class="coin">
    <span class="side"><Avatar person={me()} size={mode === 'post' ? 40 : 34} tappable={false} eager /></span>
    <span class="side back"><VenetianMask size={mode === 'post' ? 22 : 19} strokeWidth={1.8} /></span>
  </span>
{/snippet}

{#snippet tools()}
  {#if PHOTOS_MAX && photosOn}
    <button class="tool" aria-label={t('fc.addPhoto')} disabled={shots.length >= PHOTOS_MAX} onpointerdown={stay} onclick={() => file.click()}><ImageIcon size={20} /></button>
  {/if}
  {#if mode === 'post' && !edit}
    {#if !review && !help && !shots.length}
      <button class="tool" class:on={!!poll} aria-label={t('forumb.poll')} aria-pressed={!!poll} onpointerdown={stay}
              onclick={() => (poll = poll ? null : { options: ['', ''], days: 3 })}><Vote size={20} /></button>
    {/if}
    {#if !poll}
      <button class="tool" class:on={!!help} aria-label={t('forumb.help')} aria-pressed={!!help} onpointerdown={stay} onclick={() => (help = help ? null : 3)}><Hand size={20} /></button>
    {/if}
  {/if}
  {#if mode === 'answer' && canPrivate}
    <button class="tool" class:on={secret} aria-label={t('fplus.replyPrivate')} aria-pressed={secret} onpointerdown={stay} onclick={() => { secret = !secret; haptic.select(); }}><Lock size={18} /></button>
  {/if}
  {#if mode === 'post'}
    <span class="gap"></span>
    {#if left < 100}<span class="left">{left}</span>{/if}
  {/if}
  <!-- never disabled once there is something to send: held, a tap says why -->
  <button class="send" class:ready aria-label={t(mode === 'post' ? 'fc.post' : 'forumb.send')} disabled={blank} onpointerdown={stay} onclick={send}><ArrowUp size={20} strokeWidth={2.4} /></button>
{/snippet}

<style>
  .pen { display: flex; flex-direction: column; gap: var(--s-2); color: var(--text); }
  .answer { padding: 7px; border-radius: var(--r-xl); }
  .post { padding: var(--s-4); border-radius: var(--r-xl); gap: var(--s-3); max-height: calc(var(--app-h, 100vh) - var(--kb, 0px) - var(--page-top) - var(--s-4)); overflow-y: auto; scrollbar-width: none; }
  .row { display: flex; align-items: flex-end; gap: var(--s-2); }
  .post .row { align-items: flex-start; gap: var(--s-3); }
  .post .row.end { align-items: center; gap: var(--s-1); }
  .col { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .as { font: 600 var(--fs-body)/1.3 var(--font-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

  textarea { display: block; width: 100%; min-height: 34px; padding: 6px 0; border: 0; outline: 0; resize: none; background: none; color: inherit;
    font: 450 var(--fs-row)/1.3 var(--font-text); overflow-y: auto; scrollbar-width: none; }
  textarea::placeholder { color: var(--text-3); }
  .post textarea { min-height: 72px; padding: 2px 0 0; }
  .answer textarea { padding-left: var(--s-1); }

  /* what the field has to say: why a send is held, a refusal's reason, the AI's advice */
  .says { display: grid; gap: 2px; padding: 2px var(--s-2) 0 var(--s-3); font: var(--type-sub); color: var(--text-2); }
  .post .says { padding: 0; }
  .says p { margin: 0; }
  .says .warn { color: var(--danger-text); font-weight: 500; }
  .fix { display: flex; gap: 6px; color: var(--text); }
  .fix :global(svg) { flex: none; margin-top: 1px; }
  .fine { margin: 0; font: var(--type-sub); color: var(--text-3); }
  .fine.strong { color: var(--text-2); font-weight: 600; }
  .link { position: relative; display: inline; padding: 0; border: 0; background: none; color: var(--text); font: inherit; font-weight: 600; text-decoration: underline; text-underline-offset: 2px; }
  .link::after { content: ''; position: absolute; inset: -12px -6px; }

  /* the face: a coin with my photo on one side and a mask on the other */
  .face { position: relative; flex: none; padding: 0; border: 0; background: none; border-radius: var(--r-full); perspective: 240px; }
  .face::after { content: ''; position: absolute; inset: -5px; }
  .coin { display: grid; transform-style: preserve-3d; transition: transform var(--t-spring) var(--ease-spring); }
  .anon .coin { transform: rotateY(180deg); }
  .side { grid-area: 1 / 1; display: grid; place-items: center; border-radius: var(--r-full); backface-visibility: hidden; -webkit-backface-visibility: hidden; }
  .side :global(*) { pointer-events: none; }
  .back { transform: rotateY(180deg); background: var(--text); color: var(--bg); }

  .tool, .send { position: relative; flex: none; width: 34px; height: 34px; display: grid; place-items: center; padding: 0; border: 0; border-radius: var(--r-full);
    background: none; color: var(--text-2); }
  .tool::after, .send::after { content: ''; position: absolute; inset: -5px; }
  .post .tool { width: 40px; height: 40px; }
  .tool.on { background: var(--fill-2); color: var(--text); }
  .tool:disabled { opacity: 0.35; }
  .send { background: var(--fill); color: var(--text-3); transition: transform var(--t-base) var(--ease-bounce), background-color var(--t-fast); transform: scale(0.86); }
  .send.ready { background: var(--text); color: var(--bg); transform: none; }
  .send:disabled { opacity: 1; }
  .gap { flex: 1; }
  .left { margin-right: var(--s-2); font: var(--type-sub); color: var(--text-3); font-variant-numeric: tabular-nums; }

  .to { display: flex; align-items: center; gap: var(--s-2); padding: 2px var(--s-2) 0 var(--s-3); font: var(--type-sub); color: var(--text-2); min-width: 0; }
  .tn { flex: none; max-width: 40%; font-weight: 600; color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tb { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .x { position: relative; flex: none; width: 22px; height: 22px; display: grid; place-items: center; padding: 0; border: 0; border-radius: var(--r-full); background: var(--fill-2); color: var(--text); }
  .x::after { content: ''; position: absolute; inset: -11px; }

  .poll { display: grid; gap: var(--s-2); }
  .poll input { height: var(--tap); padding: 0 var(--s-4); border: 0; outline: 0; border-radius: var(--r-s); background: var(--fill); color: inherit; font: var(--type-body); }
  .poll input::placeholder { color: var(--text-3); }
  .poll input:focus-visible { box-shadow: inset 0 0 0 1.5px var(--text); }
  .chips { display: flex; align-items: center; gap: var(--s-2); overflow-x: auto; scrollbar-width: none; }
  .chips::-webkit-scrollbar { display: none; }
  .cl { flex: none; font: var(--type-sub); color: var(--text-2); }
  .chips button { position: relative; flex: none; height: 32px; padding: 0 var(--s-3); border: 0; border-radius: var(--r-full); background: var(--fill); color: var(--text-2); font: var(--type-label); }
  .chips button::after { content: ''; position: absolute; inset: -6px 0; }
  .chips button.on { background: var(--text); color: var(--bg); }

  .thumbs { display: flex; gap: var(--s-2); padding: 0 var(--s-1); }
  .thumb { position: relative; width: 64px; height: 64px; border-radius: var(--r-s); overflow: hidden; background: var(--fill); }
  .thumb img { width: 100%; height: 100%; object-fit: cover; transition: opacity var(--t-base); }
  .thumb.busy img { opacity: 0.4; }
  .thumb .x { position: absolute; top: 4px; right: 4px; background: var(--glass-solid); }
  .file { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
  @media (prefers-reduced-motion: reduce) { .coin, .send { transition-duration: 1ms; } }
</style>
