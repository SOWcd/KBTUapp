<script lang="ts">
  // One post, the same in the feed's column and at the top of its own screen (so it can rise out of its row with
  // nothing changing under the eye): the author's face, the line "name · when", the words, photos, a poll, an ask for
  // help, then two quiet counters: reactions and answers. In the feed the whole post is one tap (it opens); on its
  // own screen a double tap is a heart. A held press on the reactions offers the five.
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import Heart from '@lucide/svelte/icons/heart';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import Hand from '@lucide/svelte/icons/hand';
  import Vote from '@lucide/svelte/icons/vote';
  import Copy from '@lucide/svelte/icons/copy';
  import Flag from '@lucide/svelte/icons/flag';
  import Trash2 from '@lucide/svelte/icons/trash-2';
  import Linked from '../../ui/Linked.svelte';
  import { menu, type MenuItem } from '../../ui/menu';
  import { longPress } from '../../ui/longpress';
  import { api, type ChannelFeedPost } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';
  import { ago } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { say } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { openers } from '../../lib/state/openers';
  import { discardUnsent, pendingVotes, removeChannelPost, toggleComing, toggleReaction, unsent, votePoll } from '../../lib/state/channelActions.svelte';
  import { FIVE, reactionsOf, showPhotos, signOf } from './shared.svelte';
  import Who from './Who.svelte';

  let { post, full = false, onopen, onanswer, ongone }: {
    post: ChannelFeedPost; full?: boolean; onopen?: (row: HTMLElement) => void; onanswer?: () => void; ongone?: () => void;
  } = $props();

  let el: HTMLElement;
  const live = $derived(post.id > 0 && post.status === 'live');
  const rx = $derived(reactionsOf(post));
  const poll = $derived(pendingVotes[post.id] ?? post.poll);
  const canVote = $derived(!!poll && live && !!post.msg && !poll.voted && !poll.closed && poll.closes != null);
  const most = $derived(Math.max(1, ...(poll?.counts ?? [])));
  let shown = $state(false); // a sensitive post's words, once asked for
  const veiled = $derived(!!post.sensitive && !shown && !post.mine);
  const failed = () => say(t('common.error'), 'warning_3d');

  // ---- reactions
  let five = $state(false);
  function react(emoji: string) {
    five = false;
    if (!live) return;
    haptic.soft();
    toggleReaction(post, emoji).catch(failed);
  }
  const mine = () => FIVE.find((f) => f.key === rx.pick)?.emoji;
  $effect(() => {
    if (!five) return;
    const off = (e: Event) => { if (!(e.target as Element).closest?.('.five')) five = false; };
    addEventListener('pointerdown', off, true);
    return () => removeEventListener('pointerdown', off, true);
  });

  // a double tap on the post's own screen: a heart where the finger was (never taken back by a second double tap)
  let burst = $state<{ x: number; y: number; n: number } | null>(null);
  const doubleTap = (node: HTMLElement) => {
    let at = 0, x = 0, y = 0;
    const up = (e: PointerEvent) => {
      if ((e.target as Element).closest('button, a')) return;
      if (e.timeStamp - at < 300 && Math.hypot(e.clientX - x, e.clientY - y) < 28) {
        const box = node.getBoundingClientRect();
        burst = { x: e.clientX - box.left, y: e.clientY - box.top, n: (burst?.n ?? 0) + 1 };
        if (rx.pick !== FIVE[0].key) react(FIVE[0].emoji); else haptic.soft();
        at = 0;
      } else { at = e.timeStamp; x = e.clientX; y = e.clientY; }
    };
    node.addEventListener('pointerup', up);
    return () => node.removeEventListener('pointerup', up);
  };

  // ---- the menu behind the dots
  async function remove() {
    if (!await sheets.ask({ title: t('forumb.delete') + '?', ok: t('forumb.delete'), cancel: t('common.cancel'), danger: true })) return;
    const undo = removeChannelPost(post.id);
    ongone?.();
    try { await api.deleteChannelPost(post.id); say(t('forumb.deleted')); } catch { undo(); failed(); }
  }
  function more(e: MouseEvent) {
    const items: MenuItem[] = [{ label: t('forumb.copy'), icon: Copy, onselect: () => void navigator.clipboard?.writeText(post.body).catch(() => {}) }];
    if (post.mine) items.push({ label: t('forumb.delete'), icon: Trash2, destructive: true, onselect: () => void remove() });
    else items.push({ label: t('forumb.report'), icon: Flag, onselect: () => void openers.report('fpost', post.id, post.body.slice(0, 80)) });
    menu(e.currentTarget as Element, items, 'end');
  }

  const note = $derived(unsent[post.id] ? t('forumb.unsent') : post.status === 'held' || post.edit === 'held' ? t('forumb.checking') : post.status === 'hidden' ? t('forumb.hidden') : '');
  const why = $derived(post.status !== 'live' ? post.review?.explain?.reason ?? '' : '');
</script>

<article class="post" class:full bind:this={el} {@attach full ? doubleTap : undefined}>
  {#if onopen}<button class="open" aria-label="{signOf(post)}: {post.body.slice(0, 80)}" onclick={() => onopen(el)}></button>{/if}
  <div class="face"><Who person={post.person} name={post.anon ? '' : post.sign} size={36} /></div>
  <div class="main">
    <header>
      <span class="name">{signOf(post)}</span>
      <span class="when">{ago(post.at)}{#if post.edited} · {t('forumb.edited')}{/if}</span>
      {#if post.hot}<span class="hot" role="img" aria-label={t('forumb.hot')}></span>{/if}
      {#if post.id > 0}<button class="dots" aria-label={t('common.more')} aria-haspopup="menu" onclick={more}><Ellipsis size={18} /></button>{/if}
    </header>

    {#if veiled}
      <button class="veil" onclick={() => (shown = true)}>{t('forumb.show')}</button>
    {:else}
      {#if post.body}<div class="body" class:clamp={!full}><Linked text={post.body} /></div>{/if}
      {#if post.photos.length}
        <div class="shots" class:one={post.photos.length === 1}>
          {#each post.photos as m, i (m.url)}
            <button class="shot" style:--ar={Math.max(m.w / m.h, post.photos.length === 1 ? 0.8 : 0.56)} style:background-color={m.color ?? null} aria-label={t('forumb.photo')}
                    onclick={(e) => showPhotos(post.photos, i, e.currentTarget)}>
              <img src={post.photos.length === 1 ? m.url : m.thumb} alt="" loading="lazy" decoding="async" width={m.w} height={m.h} />
            </button>
          {/each}
        </div>
      {/if}
    {/if}

    {#if poll}
      <div class="poll">
        {#each poll.options as o, i (i)}
          <button class="opt" disabled={!canVote} onclick={() => { haptic.select(); votePoll(post, i).catch(failed); }}>
            {#if poll.counts}<span class="bar" class:top={poll.counts[i] === most} style:transform="scaleX({poll.total ? poll.counts[i] / poll.total : 0})"></span>{/if}
            <span class="o">{o}</span>
            {#if poll.counts}<span class="pc">{poll.total ? Math.round(poll.counts[i] / poll.total * 100) : 0}%</span>{/if}
          </button>
        {/each}
        <p class="meta"><Vote size={14} /> {poll.total}{#if poll.closed} · {t('forumb.closed')}{:else if poll.voted && !poll.counts} · {t('forumb.pollWait')}{/if}</p>
      </div>
    {/if}

    {#if post.help}
      <button class="coming" class:on={post.help.me} aria-pressed={post.help.me} disabled={!live} onclick={() => toggleComing(post).catch(failed)}>
        <Hand size={16} /> {t('forumb.coming')}{#if post.help.coming} · {post.help.coming}{/if}
      </button>
    {/if}

    {#if note}
      <p class="note">{note}{#if why} · {why}{/if}</p>
      {#if unsent[post.id]}
        <div class="again">
          <button onclick={() => unsent[post.id]?.()}>{t('common.retry')}</button>
          <button onclick={() => discardUnsent(post.id)}>{t('forumb.remove')}</button>
        </div>
      {/if}
    {:else if post.id > 0}
      <footer>
        <div class="rxw">
          <button class="act" class:on={!!rx.pick} aria-label={t('forumb.react')} aria-pressed={!!rx.pick} disabled={!live}
                  onclick={() => react(mine() ?? FIVE[0].emoji)} {@attach longPress(() => (five = true))}>
            {#if rx.list.length}<span class="emo">{#each rx.list.slice(0, 3) as r (r.emoji)}<span>{r.emoji}</span>{/each}</span>{:else}<Heart size={19} />{/if}
            {#if rx.total}<span class="n">{rx.total}</span>{/if}
          </button>
          {#if five}
            <div class="five" role="group" aria-label={t('forumb.react')}>
              {#each FIVE as f (f.key)}<button class:on={rx.pick === f.key} aria-pressed={rx.pick === f.key} onclick={() => react(f.emoji)}>{f.emoji}</button>{/each}
            </div>
          {/if}
        </div>
        <button class="act" aria-label={t('forumb.answers')} onclick={() => (onanswer ? onanswer() : onopen?.(el))}>
          <MessageCircle size={19} />
          {#if post.comments}<span class="n">{post.comments}</span>{/if}
          {#if !full && post.faces.length}
            <span class="faces">{#each post.faces.slice(0, 3) as f, i (i)}<Who name={f.name} person={f.avatar ? { name: f.name, avatar: f.avatar } : null} size={18} tappable={false} />{/each}</span>
          {/if}
        </button>
      </footer>
    {/if}
  </div>
  {#if burst}{#key burst.n}<span class="burst" style:left="{burst.x}px" style:top="{burst.y}px" aria-hidden="true" onanimationend={() => (burst = null)}>❤️</span>{/key}{/if}
</article>

<style>
  .post { position: relative; display: flex; gap: var(--s-3); padding: var(--s-4) var(--gutter) var(--s-3); }
  .post:not(.full) { border-bottom: 0.5px solid var(--separator); }
  /* the whole post is the tap (the feed): its words lie over the button and let the finger through; what has a tap of
     its own stays above it */
  .open { position: absolute; inset: 0; background: none; border: 0; padding: 0; border-radius: 0; }
  .open:active ~ .main, .open:active ~ .face { opacity: 0.6; }
  .face, .main { position: relative; pointer-events: none; transition: opacity var(--t-fast); }
  .face :global(button), .main :global(:is(button, a)) { pointer-events: auto; }
  .full .face, .full .main { pointer-events: auto; }
  .main { flex: 1; min-width: 0; }

  header { display: flex; align-items: baseline; gap: var(--s-2); min-height: 20px; }
  .name { font: 600 var(--fs-body)/1.3 var(--font-text); color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .when { flex: none; font: var(--type-sub); color: var(--text-3); font-variant-numeric: tabular-nums; }
  .hot { flex: none; align-self: center; width: 6px; height: 6px; border-radius: var(--r-full); background: var(--danger); animation: hot 1.6s ease-in-out infinite; }
  @keyframes hot { 50% { opacity: 0.35; } }
  .dots { position: relative; flex: none; align-self: center; margin-left: auto; width: 28px; height: 20px; display: grid; place-items: center;
    background: none; border: 0; padding: 0; color: var(--text-3); }
  .dots::after { content: ''; position: absolute; inset: -12px -8px; }

  .body { margin-top: 2px; font: 450 var(--fs-body)/1.42 var(--font-text); color: var(--text); white-space: pre-wrap; overflow-wrap: anywhere; }
  .full .body { font-size: var(--fs-row); }
  .clamp { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 8; line-clamp: 8; overflow: hidden; }
  .veil { margin-top: var(--s-2); height: 36px; padding: 0 var(--s-4); border: 0; border-radius: var(--r-full); background: var(--fill); color: var(--text); font: var(--type-label); }

  /* one photo whole (as tall as 4:5 at most); several side by side, sliding out to the screen's edge */
  .shots { display: flex; gap: var(--s-2); margin: var(--s-3) calc(-1 * var(--gutter)) 0 0; padding-right: var(--gutter); overflow-x: auto; scrollbar-width: none;
    scroll-snap-type: x proximity; overscroll-behavior-x: contain; }
  .shots::-webkit-scrollbar { display: none; }
  .shot { flex: none; height: 220px; aspect-ratio: var(--ar); max-width: 78%; padding: 0; border: 0; border-radius: var(--r-s); overflow: hidden; background: var(--fill);
    scroll-snap-align: start; box-shadow: inset 0 0 0 0.5px var(--separator); }
  .one { margin-right: 0; padding-right: 0; overflow: visible; }
  .one .shot { width: 100%; max-width: none; height: auto; aspect-ratio: var(--ar); }
  .shot img { display: block; width: 100%; height: 100%; object-fit: cover; }

  .poll { display: grid; gap: var(--s-2); margin-top: var(--s-3); }
  .opt { position: relative; display: flex; align-items: center; gap: var(--s-3); min-height: var(--tap); padding: var(--s-2) var(--s-4); border: 0; border-radius: var(--r-s);
    background: var(--fill); color: var(--text); font: var(--type-body); text-align: left; overflow: hidden; isolation: isolate; }
  .opt:disabled { opacity: 1; }
  .bar { position: absolute; inset: 0; z-index: -1; background: var(--fill); transform-origin: 0 50%; transition: transform var(--t-slow) var(--ease); }
  .bar.top { background: var(--fill-2); }
  .o { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .pc { flex: none; font: var(--type-label); color: var(--text-2); font-variant-numeric: tabular-nums; }
  .meta { display: flex; align-items: center; gap: var(--s-1); margin: 0; font: var(--type-sub); color: var(--text-3); font-variant-numeric: tabular-nums; }

  .coming { display: inline-flex; align-items: center; gap: var(--s-2); margin-top: var(--s-3); height: 36px; padding: 0 var(--s-4); border: 0; border-radius: var(--r-full);
    background: var(--fill); color: var(--text); font: var(--type-label); font-variant-numeric: tabular-nums; }
  .coming.on { background: var(--text); color: var(--bg); }

  .note { margin: var(--s-2) 0 0; font: var(--type-sub); color: var(--text-3); }
  .again { display: flex; gap: var(--s-2); margin-top: var(--s-2); }
  .again button { height: 32px; padding: 0 var(--s-3); border: 0; border-radius: var(--r-full); background: var(--fill); color: var(--text); font: var(--type-label); }

  footer { display: flex; align-items: center; gap: var(--s-5); margin: var(--s-2) 0 0 -8px; min-height: 36px; }
  .rxw { position: relative; }
  .act { position: relative; display: inline-flex; align-items: center; gap: 6px; height: 36px; padding: 0 8px; border: 0; border-radius: var(--r-full); background: none;
    color: var(--text-2); font: var(--type-sub); font-variant-numeric: tabular-nums; -webkit-touch-callout: none; user-select: none; }
  .act::after { content: ''; position: absolute; inset: -4px 0; }
  .act:active { background: var(--fill); }
  .act.on { color: var(--text); }
  .act.on :global(svg) { fill: currentColor; }
  .emo { display: inline-flex; font-size: var(--fs-row); line-height: 1; }
  .emo span + span { margin-left: -3px; }
  .faces { display: inline-flex; margin-left: 2px; }
  .faces :global(*) { pointer-events: none; }
  .faces > :global(* + *) { margin-left: -5px; }

  /* the five, over the counter the finger is on: a solid pill (no blur over the list), growing from that corner */
  .five { position: absolute; left: 0; bottom: calc(100% + 6px); z-index: var(--z-sticky); display: flex; gap: 2px; padding: 4px; border-radius: var(--r-full);
    background: var(--glass-solid); box-shadow: var(--elev-3), inset 0 0 0 0.5px var(--separator); transform-origin: 18px 100%;
    animation: five var(--t-base) var(--ease-bounce) backwards; }
  .five button { width: 44px; height: 44px; border: 0; border-radius: var(--r-full); background: none; font-size: var(--fs-sec); line-height: 1; padding: 0; }
  .five button.on { background: var(--fill-2); }
  @keyframes five { from { transform: scale(0.4); opacity: 0; } }

  .burst { position: absolute; z-index: var(--z-sticky); margin: -32px 0 0 -32px; width: 64px; height: 64px; display: grid; place-items: center; font-size: calc(var(--fs-t1) * 1.8); line-height: 1;
    pointer-events: none; animation: burst 700ms var(--ease-bounce) forwards; }
  @keyframes burst { 0% { transform: scale(0.3); opacity: 0; } 30% { transform: scale(1.15); opacity: 1; } 70% { transform: scale(1) translateY(-8px); opacity: 1; } 100% { transform: scale(1) translateY(-28px); opacity: 0; } }
  @media (prefers-reduced-motion: reduce) { .hot, .five, .burst { animation-duration: 1ms; } }
</style>
