<script lang="ts" module>
  import type { ChannelPollDraft, Media } from '../../lib/api';
  /** What the field hands over: the words, who signs them, the photos already on the server, a poll or an ask for help. */
  export type Message = { body: string; anon: boolean; photos: { id: number | string; media: Media }[]; poll: ChannelPollDraft | null; help: number | null };
</script>

<script lang="ts">
  // The one place words are written: a new post (`post`: a glass card with room to think) and an answer (`answer`: a
  // glass pill at the screen's end). Who signs is the face on the field itself: my photo, or a mask; a tap flips it,
  // and the line beside it says the same in words, so the choice is read at the very spot the thumb types.
  // Words not sent are kept (shared.svelte.ts draft) and are there when the field opens again.
  import { onMount } from 'svelte';
  import ArrowUp from '@lucide/svelte/icons/arrow-up';
  import ImageIcon from '@lucide/svelte/icons/image';
  import Vote from '@lucide/svelte/icons/vote';
  import Hand from '@lucide/svelte/icons/hand';
  import X from '@lucide/svelte/icons/x';
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import Avatar from '../../ui/Avatar.svelte';
  import { api } from '../../lib/api';
  import { shrink } from '../../lib/photo';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { say } from '../../lib/state/ui.svelte';
  import { draft, flip, me, who } from './shared.svelte';

  let { mode, id, to = null, onclearto, onsend, autofocus = false }: {
    mode: 'post' | 'answer'; id: number; to?: { name: string; body: string } | null; onclearto?: () => void;
    onsend: (m: Message) => Promise<void>; autofocus?: boolean;
  } = $props();

  const BODY_MAX = 1000, PHOTOS_MAX = 4, OPTIONS_MAX = 6, DAYS = [1, 3, 7] as const; // the server's own limits
  type Shot = { key: number; url: string; id: number | string | null; media: Media | null };
  let ta: HTMLTextAreaElement, file: HTMLInputElement;
  const kept = () => draft.get(id);
  let text = $state(kept());
  let shots = $state<Shot[]>([]);
  let poll = $state<{ options: string[]; days: 1 | 3 | 7 } | null>(null);
  let help = $state(false);
  const stops = new Map<number, AbortController>();
  let seq = 0;

  const options = $derived(poll?.options.map((o) => o.trim()).filter(Boolean) ?? []);
  const busy = $derived(shots.some((s) => s.id == null));
  const ready = $derived(!busy && (poll ? !!text.trim() && options.length >= 2 : !!text.trim() || shots.length > 0));
  const left = $derived(BODY_MAX - text.length);

  $effect(() => draft.set(id, text));
  // the field is as tall as its words, up to a part of the screen; then it scrolls inside
  function grow() {
    if (!ta) return;
    ta.style.height = 'auto';
    ta.style.height = `${Math.min(ta.scrollHeight, mode === 'post' ? Math.min(240, innerHeight * 0.3) : 120)}px`;
  }
  $effect(() => { void text; grow(); });
  onMount(() => { if (autofocus) ta.focus({ preventScroll: true }); return () => stops.forEach((s) => s.abort()); });
  export function focus(): void { ta.focus({ preventScroll: true }); }

  // a tool's tap must not take the keyboard away
  const hold = (e: Event) => e.preventDefault();

  function pick() {
    const files = [...(file.files ?? [])].slice(0, PHOTOS_MAX - shots.length);
    file.value = '';
    for (const f of files) void upload(f);
  }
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
      shot.media = 'url' in got ? got : { url: shot.url, thumb: shot.url, w: 1, h: 1, blur: '' };
    } catch {
      if (!stop.signal.aborted) { drop(key); say(t('common.error'), 'warning_3d'); }
    }
  }
  function drop(key: number) {
    const shot = shots.find((s) => s.key === key);
    if (!shot) return;
    stops.get(key)?.abort();
    if (typeof shot.id === 'string') void api.discardForumCommentPhoto(shot.id).catch(() => {});
    URL.revokeObjectURL(shot.url);
    shots = shots.filter((s) => s.key !== key);
  }

  async function send() {
    if (!ready) return;
    const was = { text, shots, poll, help };
    const m: Message = {
      body: text.trim(), anon: who.anon, poll: poll ? { options, days: poll.days } : null, help: help ? 3 : null,
      photos: shots.flatMap((s) => (s.id != null && s.media ? [{ id: s.id, media: s.media }] : [])),
    };
    haptic.ok();
    text = ''; shots = []; poll = null; help = false; // gone in the tap's frame; back if the server says no
    try { await onsend(m); } catch { if (!text && !shots.length) { text = was.text; shots = was.shots; poll = was.poll; help = was.help; } }
  }
  function keys(e: KeyboardEvent) { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void send(); } }
</script>

<div class="field glass {mode}" class:glass-pill={mode === 'answer'}>
  {#if to}
    <div class="to">
      <span class="tn">{to.name}</span><span class="tb">{to.body}</span>
      <button class="x" aria-label={t('forumb.remove')} onpointerdown={hold} onclick={onclearto}><X size={14} /></button>
    </div>
  {/if}

  <div class="row">
    <button class="face" class:anon={who.anon} role="switch" aria-checked={who.anon} aria-label={t('forumb.face')} onpointerdown={hold}
            onclick={() => { haptic.select(); flip(); }}>
      <span class="coin">
        <span class="side"><Avatar person={me()} size={mode === 'post' ? 40 : 34} tappable={false} eager /></span>
        <span class="side back"><VenetianMask size={mode === 'post' ? 22 : 19} strokeWidth={1.8} /></span>
      </span>
    </button>
    <div class="col">
      {#if mode === 'post'}<span class="as">{who.anon ? t('forumb.anon') : me().name}</span>{/if}
      <textarea bind:this={ta} bind:value={text} rows="1" maxlength={BODY_MAX} enterkeyhint="enter" onkeydown={keys}
                aria-label={mode === 'post' ? t('forumb.new') : t('forumb.reply')}
                placeholder={mode === 'post' ? t('forumb.write') : who.anon ? t('forumb.answerAnon') : t('forumb.answerAs', { name: me().name })}></textarea>
    </div>
    {#if mode === 'answer'}{@render tools()}{/if}
  </div>

  {#if poll}
    <div class="poll">
      {#each poll.options as _, i (i)}
        <input type="text" maxlength="80" bind:value={poll.options[i]} placeholder={t('forumb.option', { n: i + 1 })} aria-label={t('forumb.option', { n: i + 1 })}
               oninput={() => { if (poll && i === poll.options.length - 1 && poll.options[i] && poll.options.length < OPTIONS_MAX) poll.options.push(''); }} />
      {/each}
      <div class="days" role="radiogroup" aria-label={t('forumb.poll')}>
        {#each DAYS as d (d)}
          <button role="radio" aria-checked={poll.days === d} class:on={poll.days === d} onpointerdown={hold} onclick={() => { if (poll) poll.days = d; }}>{t('forumb.days', { n: d })}</button>
        {/each}
      </div>
    </div>
  {/if}

  {#if shots.length}
    <div class="thumbs">
      {#each shots as s (s.key)}
        <span class="thumb" class:busy={s.id == null}>
          <img src={s.url} alt="" />
          <button class="x" aria-label={t('forumb.remove')} onpointerdown={hold} onclick={() => drop(s.key)}><X size={14} /></button>
        </span>
      {/each}
    </div>
  {/if}

  {#if mode === 'post'}<div class="row end">{@render tools()}</div>{/if}
  <input bind:this={file} class="file" type="file" accept="image/*" multiple tabindex="-1" aria-hidden="true" onchange={pick} />
</div>

{#snippet tools()}
  <button class="tool" aria-label={t('forumb.photo')} disabled={!!poll || shots.length >= PHOTOS_MAX} onpointerdown={hold} onclick={() => file.click()}><ImageIcon size={20} /></button>
  {#if mode === 'post'}
    <button class="tool" class:on={!!poll} aria-label={t('forumb.poll')} aria-pressed={!!poll} disabled={shots.length > 0 || help} onpointerdown={hold}
            onclick={() => (poll = poll ? null : { options: ['', ''], days: 3 })}><Vote size={20} /></button>
    <button class="tool" class:on={help} aria-label={t('forumb.help')} aria-pressed={help} disabled={!!poll} onpointerdown={hold} onclick={() => (help = !help)}><Hand size={20} /></button>
    {#if help}<span class="hint">{t('forumb.help')}</span>{/if}
    <span class="gap"></span>
    {#if left < 100}<span class="left">{left}</span>{/if}
  {/if}
  <button class="send" class:ready aria-label={t('forumb.send')} disabled={!ready} onpointerdown={hold} onclick={send}><ArrowUp size={20} strokeWidth={2.4} /></button>
{/snippet}

<style>
  .field { display: flex; flex-direction: column; gap: var(--s-2); color: var(--text); }
  .answer { padding: 7px; border-radius: var(--r-xl); }
  .post { padding: var(--s-4); border-radius: var(--r-xl); gap: var(--s-3); }
  .row { display: flex; align-items: flex-end; gap: var(--s-2); }
  .post .row { align-items: flex-start; gap: var(--s-3); }
  .post .row.end { align-items: center; gap: var(--s-1); }
  .col { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .as { font: 600 var(--fs-body)/1.3 var(--font-text); }

  textarea { display: block; width: 100%; min-height: 34px; padding: 6px 0; border: 0; outline: 0; resize: none; background: none; color: inherit;
    font: 450 var(--fs-row)/1.3 var(--font-text); overflow-y: auto; scrollbar-width: none; }
  textarea::placeholder { color: var(--text-3); }
  .post textarea { min-height: 72px; padding: 2px 0 0; }
  .answer textarea { padding-left: var(--s-1); }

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
  .hint, .left { font: var(--type-sub); color: var(--text-3); font-variant-numeric: tabular-nums; }
  .left { margin-right: var(--s-2); }

  .to { display: flex; align-items: center; gap: var(--s-2); padding: 2px var(--s-2) 0 var(--s-3); font: var(--type-sub); color: var(--text-2); min-width: 0; }
  .tn { flex: none; max-width: 40%; font-weight: 600; color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tb { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .x { position: relative; flex: none; width: 22px; height: 22px; display: grid; place-items: center; padding: 0; border: 0; border-radius: var(--r-full); background: var(--fill-2); color: var(--text); }
  .x::after { content: ''; position: absolute; inset: -11px; }

  .poll { display: grid; gap: var(--s-2); }
  .poll input { height: var(--tap); padding: 0 var(--s-4); border: 0; outline: 0; border-radius: var(--r-s); background: var(--fill); color: inherit; font: var(--type-body); }
  .poll input::placeholder { color: var(--text-3); }
  .poll input:focus-visible { box-shadow: inset 0 0 0 1.5px var(--text); }
  .days { display: flex; gap: var(--s-2); }
  .days button { height: 32px; padding: 0 var(--s-3); border: 0; border-radius: var(--r-full); background: var(--fill); color: var(--text-2); font: var(--type-label); }
  .days button.on { background: var(--text); color: var(--bg); }

  .thumbs { display: flex; gap: var(--s-2); padding: 0 var(--s-1); }
  .thumb { position: relative; width: 64px; height: 64px; border-radius: var(--r-s); overflow: hidden; background: var(--fill); }
  .thumb img { width: 100%; height: 100%; object-fit: cover; transition: opacity var(--t-base); }
  .thumb.busy img { opacity: 0.4; }
  .thumb .x { position: absolute; top: 4px; right: 4px; background: var(--glass-solid); }
  .file { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
  @media (prefers-reduced-motion: reduce) { .coin, .send { transition-duration: 1ms; } }
</style>
