<script lang="ts" module>
  import type { ChannelPollDraft, Id, OrgRef } from '../../lib/api';
  import type { Shot } from './shared.svelte';
  export type { Shot };
  /** What the field hands over: the words, who signs them, the photos already on the server, a poll, or an answer for
   *  the post's author alone. org: signed as my club. */
  export type Message = { body: string; anon: boolean; org?: OrgRef | null; private: boolean; photos: Shot[]; poll: ChannelPollDraft | null };
</script>

<script lang="ts">
  // The one place words are written: a new post (`post`: a glass card with room to think) and an answer (`answer`: a
  // smaller glass card at the screen's end). Who signs is said three ways at once: the face on the field (my photo, or
  // a mask), the words by it, and the one switch for it, "Anonymous", beside Send, the same in both (the owner, Dec 24:
  // a plain toggle, in the field itself; a face that flips on a tap was found by nobody).
  // The card is two parts: the words with what goes with them (a post's scroll when the keyboard leaves little room)
  // and under them the tools' row, which never scrolls away: the switch and Send are always in reach.
  // A tap on anything but the words never takes the keyboard away (keep).
  // Nothing stands between the thumb and Send but the words themselves: what holds a send is said in a line on the
  // field, as it is typed (a link, a number) or on the tap (too short, a photo still on its way).
  // Words not sent are kept with their photos and their poll (shared.svelte.ts draft) and are there when the field
  // opens again. Sending never takes the focus: the keyboard stays for the next one.
  import { onMount, tick, untrack, type Snippet } from 'svelte';
  import ArrowUp from '@lucide/svelte/icons/arrow-up';
  import ImageIcon from '@lucide/svelte/icons/image';
  import Vote from '@lucide/svelte/icons/vote';
  import Lock from '@lucide/svelte/icons/lock';
  import Lightbulb from '@lucide/svelte/icons/lightbulb';
  import X from '@lucide/svelte/icons/x';
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import Avatar from '../../ui/Avatar.svelte';
  import Chip from '../../ui/Chip.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import { api, type ForumWhy } from '../../lib/api';
  import { shrink } from '../../lib/photoFile';
  import { uploadForumCommentPhoto } from '../../lib/api/forumPhoto';
  import { fw as t } from '../../lib/i18n/forumb';
  import type { Key } from '../../lib/i18n/index.svelte';
  import { haptic, onIos } from '../../lib/tg';
  import { say } from '../../lib/state/ui.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { pastedImages } from './CommentPhotoPicker.svelte';
  import { draft, face, flip, me, who, type Draft } from './shared.svelte';
  import ReviewAsk, { askLabels } from './ReviewAsk.svelte';
  import { freeWords, withWords } from '../../lib/subjects';

  const HIDDEN = /[\p{Cf}\p{Co}\p{Cn}͏ᅟᅠㅤﾠ\u{e0100}-\u{e01ef}]/gu; // the server's invisible ones (logic/fchannel.py _visible)
  let { mode, id, start, as, myPost = false, to = null, onclearto, onsend, autofocus = false, held = null, veil = false, canPrivate = false, noPhotos = false, revealed = null, ontyped, onbrowse, top, ph, needs = null }: {
    mode: 'post' | 'answer';
    /** the draft's key (a post's id; 0: a new post; 'sj:<id>': a review; 'e:<id>': my live post's edit); null: nothing kept */
    id: Id | string | null;
    /** what it opens with: words, photos, a poll, an edit of my live post, a refusal's reason */
    start?: Draft;
    /** who signs, when it is not mine to choose (an edit keeps the post's) */
    as?: 'me' | 'mask';
    /** under my own anonymous post: starts masked every time; taking the mask off is this field's alone, never the phone's */
    myPost?: boolean;
    to?: { name: string; body: string } | null; onclearto?: () => void;
    onsend: (m: Message) => void; autofocus?: boolean;
    /** what holds Send from outside (the pace), said on the field */
    held?: string | null;
    /** under a masked post the field starts masked for everyone until they take it off once (who.face): its author's
     *  always is (on the author's own phone alone, once they took it off elsewhere, that tells whose post it is) */
    veil?: boolean;
    canPrivate?: boolean; noPhotos?: boolean; revealed?: number | null; ontyped?: () => void;
    /** the phone's photo picker is about to cover the screen (and take the keyboard) */
    onbrowse?: () => void;
    /** what a post of a kind has over its words, inside the card (a build's place); ph: the words' own invitation */
    top?: Snippet; ph?: string;
    /** what the post still lacks outside its words (a build's coordinates): Send waits, and a tap on it says so */
    needs?: string | null;
  } = $props();

  const init = untrack(() => start), edit = init?.edit, review = !!init?.topic; // what it opened with: read once
  const OPTIONS_MAX = 6, DAYS = [1, 3, 7] as const; // the server's own limits
  let ta: HTMLTextAreaElement, file: HTMLInputElement, note = $state<HTMLElement>();
  let seq = 0;
  // typed here before and not sent (an edit put away half done: over the post's own words). Words given back onto a
  // draft put away go before it, as into an open field (giveBack): under the more hidden face of the two, none lost
  const had = untrack(() => (id != null ? draft.get(id) : undefined));
  const kept = init?.body == null || edit ? had : undefined, under = kept ? undefined : had;
  const first = kept?.text ?? [init?.body, under?.text].filter(Boolean).join('\n');
  let text = $state(first);
  let base = $state(under ? first : init?.body ?? ''); // the words a refusal's reason is about
  // a kept draft's photos are its own list: one still on its way when the field was put away lands in it
  seq = Math.max(0, ...(under?.shots ?? []).map((x) => x.key));
  let shots = $state<Shot[]>(kept?.shots ?? [...(init?.photos ?? []).map((p) => ({ key: ++seq, url: p.thumb, id: p.id ?? null, media: p })), ...(under?.shots ?? [])]);
  seq = Math.max(seq, ...shots.map((x) => x.key));
  let poll = $state<{ options: string[]; days: 1 | 3 | 7 } | null>(kept?.poll ?? under?.poll ?? (init?.poll ? { options: [...init.poll.options, ''].slice(0, OPTIONS_MAX), days: init.poll.days } : null));
  let secret = $state(!!had?.secret); // an answer for the post's author alone: a kept one stays so, whatever my plan is now
  let own = $state(under ? !!init?.anon || under.anon : init?.anon ?? kept?.anon); // this field's own choice (words given back, a draft, words under way); else the phone's one
  const lent = init?.anon != null; // words given back keep their own face: the phone's choice stays as it was
  let about = $state(false); // the anonymity's details, a tap deeper
  const stops = new Map<number, AbortController>();

  // a leader may write as their club: chosen by a tap each time a field opens, seen on the face, never remembered on the
  // phone. A club and a mask are never both: either one switched on lets go of the other
  // Words begun as a club stay the club's even if it is no longer mine to speak for: the server refuses them then, they
  // never go out under my own name unsaid. An answer for the author alone is a person's: the club waits till the lock is off
  let picked = $state<OrgRef | null>(untrack(() => (own ? null : init?.org ?? kept?.org ?? under?.org ?? null)));
  const club = $derived(secret ? null : picked);
  const clubs = $derived.by(() => {
    const mine = !edit && !review && !myPost ? session.clubs : []; // under my own anonymous post: the mask or my name alone
    return !edit && picked && !mine.some((x) => x.id === picked!.id) ? [...mine, picked] : mine;
  });
  const anon = $derived(as ? as === 'mask' : club ? false : own ?? (myPost || (veil ? !who.face : who.anon)));
  // words under way keep the face they are typed under: the phone's choice changing elsewhere (another field's switch,
  // a sign-out) never signs a text written under a mask
  function pin() { own ??= anon; }
  function turn() { if (as) { haptic.error(); say(t('forumb.maskOnly'), 'locked_3d'); return; } haptic.select(); const next = !anon; picked = null; if (myPost) { own = next; return; } if (veil) { if (!lent) face(!next); if (own !== undefined) own = next; return; } if (!lent && who.anon !== next) flip(); if (own !== undefined) own = next; }
  function speak(o: OrgRef | null) {
    if (as) { haptic.error(); say(t('forumb.maskOnly'), 'locked_3d'); return; } // as the switch says it
    haptic.select(); picked = o;
    if (!o && anon) turn();
  }
  function tell() { about = !about; if (about) void tick().then(() => note?.scrollIntoView({ block: 'nearest' })); }

  const options = $derived(poll?.options.map((o) => o.replace(HIDDEN, '').trim().replace(/\s+/g, ' ')).filter(Boolean) ?? []);
  const pollBad = $derived(!!poll && (options.length < 2 || options.some((o) => [...o].length > 80)
    || new Set(options.map((o) => o.toLowerCase())).size !== options.length));
  const PHOTOS_MAX = edit ? edit.ids.length : 4; // an edit replaces photos one for one
  const MAX = $derived(poll ? 300 : shots.length || edit?.comment?.photo ? 900 : 1000); // under photos: a caption
  const busy = $derived(shots.some((s) => s.id == null));
  const blank = $derived(!text.trim() && !shots.length && !edit?.comment?.photo);
  // what holds Send, the first said on a tap: too long, empty, a photo still on its way, an edit that changes
  // nothing. What the words may say is the server's alone (its switch, fchannel_free): a refusal comes back with them
  const hold = $derived<Key | null>(text.length > MAX ? 'fc.long' : busy ? 'fc.uploading'
    : secret && shots.length ? 'fc.privatePhoto' // only words given back can join the two: never sent with the photos dropped unsaid
    : mode === 'answer' ? null
    : !text.trim() && !edit?.comment?.photo ? 'fc.empty' : pollBad ? 'fc.pollInvalid'
    : edit && shots.length !== edit.ids.length ? 'fc.editPhotos'
    : edit && text.trim() === edit.was && shots.every((s, i) => s.id === edit.ids[i]) ? 'fc.editSame' : null);
  const ready = $derived(!blank && !hold && !held && !needs);
  let missed = $state(false); // Send was tapped with `needs` unmet: said until it is met
  // the reason a tap on Send got, shown until the words or the photos change
  let tapped = $state<{ key: Key; text: string; n: number } | null>(null);
  const nudged = $derived(tapped && (tapped.key === 'fc.pollInvalid' ? pollBad : tapped.text === text && tapped.n === shots.length) ? tapped.key : null);
  // a refusal's reason (the server's, or the AI's own with its advice): until I change the words
  let said = $state<string | null>(init?.why ?? null);
  const why = $derived(said && text === base ? said : null);
  const tip = $derived<ForumWhy | null>(init?.tip && text === base ? init.tip : null);
  const hints = $derived([...new Set([...(text.length > MAX ? [t('fc.long')] : []), ...(nudged ? [t(nudged)] : []),
    ...(why ? [why] : []), ...(held ? [held] : []), ...(needs && missed ? [needs] : [])])]);
  const left = $derived(MAX - text.length);
  // a subject's review: its answers are lines of the text and stand in the questions' chips, the field shows the rest
  const asks = !edit && !!init?.topic?.startsWith('sj:');
  const words = $derived(asks ? freeWords(text, askLabels()) : text);

  $effect(() => { if (id != null) draft.set(id, text.trim() || shots.length || poll ? { text, anon, secret, shots, poll, org: picked } : null); });
  let typed = false;
  $effect(() => { if (!typed && text.trim() && text !== base) { typed = true; ontyped?.(); } });
  // the field is as tall as its words, up to a part of the screen; then it scrolls inside
  function grow() {
    if (!ta) return;
    ta.style.height = 'auto';
    ta.style.height = `${Math.min(ta.scrollHeight, mode === 'post' ? Math.min(240, innerHeight * 0.3) : 120)}px`;
  }
  $effect(() => { void text; grow(); });
  // put away with a draft kept: a photo on its way goes on into it
  onMount(() => { if (autofocus) focus(); return () => { if (id == null) stops.forEach((s) => s.abort()); }; });
  export function focus(): void { ta.focus({ preventScroll: true }); ta.setSelectionRange(ta.value.length, ta.value.length); }
  /** Words the server did not take come back, before what was typed since, with its reason. They keep the face and
   *  the lock they were sent under; joined with words typed since, the field takes the more hidden of the two, so
   *  nothing written under a mask or for the author alone can go out signed or to everyone. */
  export function giveBack(m: Message, reason: string): void {
    const typed = !!text.trim() || shots.length > 0 || !!poll || secret;
    own = typed ? m.anon || anon : m.anon; secret = typed ? m.private || secret : m.private;
    picked = own ? null : m.org ?? (typed ? picked : null);
    text = [m.body, text].filter(Boolean).join('\n'); shots = [...m.photos, ...shots]; said = reason || null; base = text;
    if (m.poll && !poll && shots.length === 0) poll = { options: [...m.poll.options, ''].slice(0, OPTIONS_MAX), days: m.poll.days };
    haptic.error();
  }

  // A tap on anything in the field but its words never takes the keyboard away: the press moves no focus (the mouse
  // press an iPhone makes of a touch moves it too, whatever the pointer's one was told), and a field that lost the
  // focus all the same has it back before the tap ends, inside the tap, so the keyboard stays.
  const typing = (el: unknown): el is HTMLElement => el instanceof HTMLTextAreaElement || (el instanceof HTMLInputElement && el.type === 'text');
  const keep = (node: HTMLElement) => {
    let had: HTMLElement | null = null;
    const press = (e: Event) => {
      if (e.type === 'pointerdown') { const a = document.activeElement; had = typing(a) && node.contains(a) ? a : null; }
      if (!typing(e.target)) e.preventDefault();
    };
    const tap = (e: Event) => { if (had?.isConnected && !typing(e.target) && !typing(document.activeElement)) had.focus({ preventScroll: true }); had = null; };
    node.addEventListener('pointerdown', press); node.addEventListener('mousedown', press); node.addEventListener('click', tap);
    return () => { node.removeEventListener('pointerdown', press); node.removeEventListener('mousedown', press); node.removeEventListener('click', tap); };
  };

  // a new post that asks something is offered a poll in words, on the name's line (not before: an empty field stays
  // calm). The tool below stays the way to take it off again.
  const pollAsk = $derived(mode === 'post' && !edit && !review && !poll && !shots.length && text.includes('?'));
  function ask() { haptic.select(); poll = { options: ['', ''], days: 3 }; }

  const photosOn = $derived(!noPhotos && !poll && !secret);
  function add(files: File[]) {
    for (const f of files.slice(0, Math.max(0, PHOTOS_MAX - shots.length))) {
      if (f.size > 30 * 1024 * 1024) say(t('ed.photoBig'), 'pleading_face_3d'); else void upload(f);
    }
  }
  function browse() { onbrowse?.(); file.click(); }
  // back from the picker: the words take the focus again where a phone lets a script do it (an iPhone brings no
  // keyboard for one: there the next tap in the words does)
  function pick() { const files = [...(file.files ?? [])]; file.value = ''; add(files); if (!onIos) ta.focus({ preventScroll: true }); }
  function paste(e: ClipboardEvent) { if (!photosOn) return; const files = pastedImages(e); if (files.length) { e.preventDefault(); add(files); } }
  async function upload(f: File) {
    const key = ++seq, stop = new AbortController();
    pin(); // a photo alone is a message under way too
    stops.set(key, stop);
    shots.push({ key, url: URL.createObjectURL(f), id: null, media: null });
    try {
      const blob = await shrink(f);
      const got = mode === 'post' ? await api.uploadChannelPhoto(blob) : await uploadForumCommentPhoto(blob, () => {}, stop.signal);
      const shot = shots.find((s) => s.key === key);
      if (!shot || stop.signal.aborted) { if (!shot && typeof got.id === 'string') void api.discardForumCommentPhoto(got.id).catch(() => {}); return; }
      shot.id = got.id;
      shot.media = 'url' in got ? got : { url: shot.url, thumb: shot.url, w: 0, h: 0, blur: '' };
    } catch {
      if (!stop.signal.aborted) { drop(key); say(t('fct.photoFailed'), 'warning_3d'); }
    }
  }
  function drop(key: number) {
    const i = shots.findIndex((s) => s.key === key), shot = shots[i];
    if (!shot) return;
    stops.get(key)?.abort();
    if (typeof shot.id === 'string') void api.discardForumCommentPhoto(shot.id).catch(() => {});
    if (shot.url.startsWith('blob:')) URL.revokeObjectURL(shot.url);
    shots.splice(i, 1); // in place: the list may be a kept draft's
  }

  function send() {
    if (blank) return;
    if (hold || held || needs) { haptic.error(); tapped = hold ? { key: hold, text, n: shots.length } : null; missed = !hold && !held; return; } // stays in place and says why
    const m: Message = { body: text.trim(), anon, org: club, private: secret, poll: poll ? { options, days: poll.days } : null, photos: $state.snapshot(shots) as Shot[] };
    haptic.select();
    text = ''; shots = []; poll = null; said = null; tapped = null; // gone in the tap's frame; given back if the server says no
    if (anon && !as && !myPost) face(false); // sent masked: the next one never drops to my name by itself
    if (!lent) own = undefined; // the next one follows the phone's choice again
    if (id != null) draft.set(id, null);
    onsend(m);
  }
  function keys(e: KeyboardEvent) { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); send(); } }
</script>

<div class="pen glass {mode}" class:glass-pill={mode === 'answer'} {@attach keep}>
  <!-- the keyboard's room is the card's own ride (Write, Thread): no spacer in here (data-kb-own) -->
  <div class="words" data-kb-own>
    {#if to && !secret}
      <div class="to">
        <span class="tn">{to.name}</span><span class="tb">{to.body || t('fc.photo')}</span>
        <button class="x" aria-label={t('common.cancel')} onclick={onclearto}><X size={14} /></button>
      </div>
    {/if}
    {#if hints.length || tip || secret}
      <div class="says" role="status">
        {#each hints as h (h)}<p class="warn">{h}</p>{/each}
        {#if tip}<p>{tip.reason}</p>{#if tip.fix}<p class="fix"><Lightbulb size={15} aria-hidden="true" /><span>{tip.fix}</span></p>{/if}{/if}
        {#if secret}<p>{t('fplus.privateHint')}</p>{/if}
      </div>
    {/if}
    {#if clubs.length && !secret}
      <div class="from" class:chosen={!!club} role="group" aria-label={t('forumb.from')}>
        <Chip selected={!club && !anon} onclick={() => speak(null)}>{t('cm.asMe')}</Chip>
        {#each clubs as o (o.id)}<Chip selected={club?.id === o.id} onclick={() => speak(o)}><OrgLogo org={o} size={18} />{o.name}</Chip>{/each}
      </div>
      {#if club}<div class="says" role="status"><p>{t('forumb.clubNote')}</p></div>{/if}
    {/if}

    {@render top?.()}
    <!-- a subject's review: its questions first, over the words they write into -->
    {#if asks}<ReviewAsk bind:text />{/if}
    <div class="row">
      <span class="face" class:anon aria-hidden="true">{@render coin()}</span>
      <div class="col">
        {#if mode === 'post'}
          <span class="head">
            <span class="as" aria-live="polite">{anon ? t('forumb.anon') : club?.name ?? me().name}{#if init?.topic?.startsWith('sj:')}{' · '}{t('rv.to')}{/if}</span>
            {#if pollAsk}<button class="ask" onclick={ask}><Vote size={15} aria-hidden="true" />{t('forumb.pollAsk')}</button>{/if}
            {#if left < 100}<span class="left">{left}</span>{/if}
          </span>
        {/if}
        <textarea bind:this={ta} bind:value={() => words, (v) => (text = asks ? withWords(text, askLabels(), v) : v)} rows="1" maxlength={MAX - text.length + words.length} enterkeyhint="enter" oninput={pin} onkeydown={keys} onpaste={paste}
                  aria-label={mode === 'post' ? t(edit?.comment ? 'fct.editTitle' : edit ? 'fc.editTitle' : 'fc.ph') : t('forumb.reply')}
                  placeholder={mode === 'post' ? ph ?? t(poll ? 'fc.pollQuestion' : 'forumb.write') : secret ? t('fplus.replyPrivate') : anon ? t('forumb.answerAnon') : t('forumb.answerAs', { name: club?.name ?? me().name })}></textarea>
      </div>
    </div>

    {#if poll}
      <div class="poll">
        {#each poll.options as _, i (i)}
          <input type="text" maxlength="80" bind:value={poll.options[i]} placeholder={t('forumb.option', { n: i + 1 })} aria-label={t('forumb.option', { n: i + 1 })}
                 oninput={() => { if (poll && i === poll.options.length - 1 && poll.options[i] && poll.options.length < OPTIONS_MAX) poll.options.push(''); }} />
        {/each}
        <div class="chips" role="radiogroup" aria-label={t('fc.pollDuration')}>
          {#each DAYS as d (d)}
            <button role="radio" aria-checked={poll.days === d} class:on={poll.days === d} onclick={() => { if (poll) poll.days = d; }}>{t('forumb.days', { n: d })}</button>
          {/each}
        </div>
        <p class="fine">{t('fc.pollCreateNote')}</p>
      </div>
    {/if}

    {#if shots.length}
      <div class="thumbs">
        {#each shots as s (s.key)}
          <span class="thumb" class:busy={s.id == null}>
            <img src={s.url} alt="" />
            <button class="x" aria-label={t('fc.photoOff')} onclick={() => drop(s.key)}><X size={14} /></button>
          </span>
        {/each}
      </div>
    {/if}

    <!-- under a mask: the honest line about it, and who can ever learn the author a tap deeper, in full -->
    {#if mode === 'post' && anon && !edit?.comment}
      <div class="masked" bind:this={note}>
        <p>{t('fc.anonHidden')} <button class="link" aria-expanded={about} onclick={tell}>{t('fc.about')}</button></p>
        {#if about}<p>{t('fc.asAnon')}{#if revealed != null}<br />{t('fc.revealed', { n: revealed })}{/if}</p>{/if}
        {#if shots.length}<p class="strong">{t('fc.photoAnon')}</p>{/if}
      </div>
    {/if}
  </div>

  <div class="row end">{@render tools()}</div>
  <input bind:this={file} class="file" type="file" accept="image/*" multiple tabindex="-1" aria-hidden="true" onchange={pick} />
</div>

{#snippet coin()}
  <span class="coin">
    <span class="side">{#if club}<OrgLogo org={club} size={mode === 'post' ? 40 : 34} />{:else}<Avatar person={me()} size={mode === 'post' ? 40 : 34} tappable={false} eager />{/if}</span>
    <span class="side back"><VenetianMask size={mode === 'post' ? 22 : 19} strokeWidth={1.8} /></span>
  </span>
{/snippet}

{#snippet tools()}
  {#if PHOTOS_MAX && photosOn}
    <button class="tool" aria-label={t('fc.addPhoto')} disabled={shots.length >= PHOTOS_MAX} onclick={browse}><ImageIcon size={20} /></button>
  {/if}
  {#if mode === 'post' && !edit}
    {#if !review && !shots.length}
      <button class="tool" class:on={!!poll} aria-label={t('forumb.poll')} aria-pressed={!!poll}
              onclick={() => (poll = poll ? null : { options: ['', ''], days: 3 })}><Vote size={20} /></button>
    {/if}
  {/if}
  {#if mode === 'answer' && (canPrivate || secret)}
    <button class="tool" class:on={secret} aria-label={t('fplus.replyPrivate')} aria-pressed={secret} disabled={shots.length > 0 && !secret} onclick={() => { secret = !secret; haptic.select(); }}><Lock size={18} /></button>
  {/if}
  <span class="gap"></span>
  {#if !as || mode === 'answer'}
    <button class="mode" role="switch" aria-checked={anon} aria-label={t('forumb.face')} onclick={turn}>
      <span class="ml" aria-hidden="true">{t('forumb.anon')}</span><span class="track"><span class="knob"></span></span>
    </button>
  {/if}
  <!-- never disabled once there is something to send: held, a tap says why -->
  <button class="send" class:ready aria-label={t(edit?.comment ? 'common.save' : mode === 'post' ? 'fc.post' : 'forumb.send')} disabled={blank} onclick={send}><ArrowUp size={20} strokeWidth={2.4} /></button>
{/snippet}

<style>
  .pen { display: flex; flex-direction: column; gap: var(--s-2); color: var(--text); }
  .answer { padding: var(--s-2) var(--s-2) 6px; border-radius: var(--r-xl); gap: 2px; }
  /* a post's card never outgrows what the keyboard leaves: its words scroll inside, the tools' row stays */
  .post { padding: var(--s-4) var(--s-4) var(--s-3); border-radius: var(--r-xl); gap: var(--s-2); max-height: calc(var(--app-h, 100vh) - var(--kb, 0px) - var(--page-top) - var(--s-4)); }
  .words { display: contents; }
  .post .words { display: flex; flex-direction: column; gap: var(--s-3); flex: 0 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain; scrollbar-width: none; }
  .post .words::-webkit-scrollbar { display: none; }
  .row { display: flex; align-items: flex-end; gap: var(--s-2); }
  .post .row { flex: none; align-items: flex-start; gap: var(--s-3); }
  .row.end { align-items: center; gap: var(--s-1); }
  .post .row.end { margin-left: -6px; }
  .col { position: relative; flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .head { display: flex; align-items: baseline; gap: var(--s-2); }
  .as { flex: 1; min-width: 0; font: 600 var(--fs-body)/1.3 var(--font-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

  /* the poll, offered in words: a quiet chip at the line's end, no taller than the line makes room for */
  .ask { position: relative; flex: none; align-self: center; display: inline-flex; align-items: center; gap: 5px; height: 28px; margin: -4px 0; padding: 0 var(--s-3) 0 10px; border: 0; border-radius: var(--r-full);
    background: var(--fill); color: var(--text); font: var(--type-label); animation: ask var(--t-base) var(--ease) backwards; }
  .ask::after { content: ''; position: absolute; inset: -8px -4px; }
  .ask:active { background: var(--fill-2); }
  @keyframes ask { from { opacity: 0; transform: scale(0.8); } }

  textarea { display: block; width: 100%; min-height: 34px; padding: 6px 0; border: 0; outline: 0; resize: none; background: none; color: inherit;
    font: 450 var(--fs-row)/1.3 var(--font-text); overflow-y: auto; scrollbar-width: none; }
  textarea::placeholder { color: var(--text-3); }
  .post textarea { min-height: 84px; padding: 2px 0 0; }
  .answer textarea { padding-left: var(--s-1); padding-right: var(--s-1); }

  /* what the field has to say: why a send is held, a refusal's reason, the AI's advice */
  .says { display: grid; gap: 2px; padding: 2px var(--s-2) 0 var(--s-3); font: var(--type-sub); color: var(--text-2); }
  .post .says { padding: 0; }
  .says p { margin: 0; }
  .says .warn { color: var(--danger-text); font-weight: 500; }
  .fix { display: flex; gap: 6px; color: var(--text); }
  .fix :global(svg) { flex: none; margin-top: 1px; }
  .fine { margin: 0; font: var(--type-sub); color: var(--text-3); }
  .masked { flex: none; display: grid; gap: var(--s-1); font: var(--type-sub); color: var(--text-2); }
  .masked p { margin: 0; }
  .masked .strong { color: var(--text); font-weight: 600; }
  .link { position: relative; display: inline; padding: 0; border: 0; background: none; color: var(--text); font: inherit; font-weight: 600; text-decoration: underline; text-underline-offset: 2px; }
  .link::after { content: ''; position: absolute; inset: -12px -6px; }

  /* the face: a coin with my photo on one side and a mask on the other */
  .face { position: relative; flex: none; border-radius: var(--r-full); perspective: 240px; }
  .coin { display: grid; transform-style: preserve-3d; transition: transform var(--t-spring) var(--ease-spring); }
  .anon .coin { transform: rotateY(180deg); }
  .side { grid-area: 1 / 1; display: grid; place-items: center; border-radius: var(--r-full); backface-visibility: hidden; -webkit-backface-visibility: hidden;
    transition: visibility 0s calc(var(--t-spring) / 4); }
  .side :global(*) { pointer-events: none; }
  /* the side turned away is off, not only turned: WebKit drew the mask over my face while the words went out signed (Dec 24) */
  .back { transform: rotateY(180deg); background: var(--text); color: var(--bg); visibility: hidden; }
  .anon .back { visibility: visible; }
  .anon .side:not(.back) { visibility: hidden; }

  .tool, .send { position: relative; flex: none; width: 34px; height: 34px; display: grid; place-items: center; padding: 0; border: 0; border-radius: var(--r-full);
    background: none; color: var(--text-2); }
  .tool::after, .send::after { content: ''; position: absolute; inset: -5px; }
  .post .tool, .post .send { width: 40px; height: 40px; }
  .post .tool::after, .post .send::after { inset: -2px; }
  .tool.on { background: var(--fill-2); color: var(--text); }
  .tool:disabled { opacity: 0.35; }
  .send { background: var(--fill); color: var(--text-3); transition: transform var(--t-base) var(--ease-bounce), background-color var(--t-fast); transform: scale(0.86); }
  .send.ready { background: var(--text); color: var(--bg); transform: none; }
  .send:disabled { opacity: 1; }
  .gap { flex: 1; }
  .left { flex: none; font: var(--type-sub); color: var(--text-3); font-variant-numeric: tabular-nums; }

  /* the one switch: who signs. Off, a quiet track; on, the ink's own colour, as the mask on the face */
  .mode { position: relative; flex: 0 1 auto; min-width: 0; height: 40px; display: inline-flex; align-items: center; gap: var(--s-2); margin-right: var(--s-1); padding: 0 0 0 var(--s-2);
    border: 0; border-radius: var(--r-full); background: none; color: var(--text-2); font: var(--type-label); }
  .mode::after { content: ''; position: absolute; inset: -2px 0; }
  .answer .mode { height: 34px; }
  .answer .mode::after { inset: -5px 0; }
  .mode[aria-checked='true'] { color: var(--text); }
  .ml { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; line-height: 1.3; }
  .track { position: relative; flex: none; width: 46px; height: 28px; border-radius: var(--r-full); background: var(--fill-2); transition: background-color var(--t-base); }
  .knob { position: absolute; top: 3px; left: 3px; width: 22px; height: 22px; border-radius: var(--r-full); background: var(--text-2); transition: transform var(--t-base) var(--ease), background-color var(--t-base); }
  .mode[aria-checked='true'] .track { background: var(--text); }
  .mode[aria-checked='true'] .knob { transform: translateX(18px); background: var(--bg); }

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
  .chips button { position: relative; flex: none; height: 32px; padding: 0 var(--s-3); border: 0; border-radius: var(--r-full); background: var(--fill); color: var(--text-2); font: var(--type-label); }
  .chips button::after { content: ''; position: absolute; inset: -6px 0; }
  .chips button.on { background: var(--text); color: var(--bg); }

  /* whose name goes under the words: over a post's always, over an answer's once the field is in use */
  .from { flex: none; display: flex; gap: var(--s-2); padding: 4px 0; overflow-x: auto; scrollbar-width: none; }
  .from::-webkit-scrollbar { display: none; }
  .answer:not(:focus-within) .from:not(.chosen) { display: none; }

  .poll, .thumbs { flex: none; }
  .thumbs { display: flex; gap: var(--s-2); padding: 0 var(--s-1); }
  .thumb { position: relative; width: 64px; height: 64px; border-radius: var(--r-s); overflow: hidden; background: var(--fill); }
  .thumb img { width: 100%; height: 100%; object-fit: cover; transition: opacity var(--t-base); }
  .thumb.busy img { opacity: 0.4; }
  .thumb .x { position: absolute; top: 4px; right: 4px; background: var(--glass-solid); }
  .file { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
  @media (prefers-reduced-motion: reduce) { .coin, .send, .track, .knob { transition-duration: 1ms; } .ask { animation: none; } }
</style>
