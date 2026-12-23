<script lang="ts">
  // A channel post's comments, read and written in the app (server fchannel.comment_*, thread): the post's whole talk,
  // the app's and the Telegram group's (those with their Telegram display name), oldest first. Mine go to the bot, which
  // posts them under the post in the channel's discussion under my short name or a mask of their own (the composer's
  // "Send as"), after the same AI look and the same moderators as an anonymous author's reply; they say where they stand
  // until they're out, each deletable (my Telegram ones too: the bot deletes them in the group). Anyone else's has Report (as /report in the group).
  // It reads as the talk it mirrors: the others' on the left, mine on the right, each by its face or mask; a tap on one opens
  // its menu (copy, delete or report), so no row carries a button nobody needs most days. The post's words lead it,
  // quoted, with the round button that opens the talk in Telegram for whoever wants it there.
  // On my own anonymous post the composer uses its existing mask and the anonymous-author reply route.
  // Reply (the menu's first item, or a swipe left as in Telegram) quotes the comment above the field; mine goes out as a
  // reply to it in the group, quoted in its bubble here, and its author hears from the bot (never who: server answered()).
  import { tick, untrack } from 'svelte';
  import Image from '@lucide/svelte/icons/image';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import Trash2 from '@lucide/svelte/icons/trash-2';
  import Flag from '@lucide/svelte/icons/flag';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import Row from '../../ui/Row.svelte';
  import Group from '../../ui/Group.svelte';
  import Copy from '@lucide/svelte/icons/copy';
  import Reply from '@lucide/svelte/icons/reply';
  import X from '@lucide/svelte/icons/x';
  import { api, ApiErr, type ChannelComment, type Id } from '../../lib/api';
  import { touched, updateChannelPosts } from '../../lib/state/channel.svelte';
  import { hear } from '../../lib/state/wire';
  import { session } from '../../lib/state/session.svelte';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, type Key } from '../../lib/i18n/index.svelte';
  import { nickName } from '../../lib/i18n/nicks';
  import { broken, type Rule } from '../../lib/forumRules';
  import { haptic, openLink } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { ago, nowTs } from '../../lib/time';
  import Sheet from '../../ui/Sheet.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Composer from '../../ui/Composer.svelte';
  import CommentPhoto from './CommentPhoto.svelte';
  import CommentPhotoPicker, { clearPhoto, pastedImages, type DraftPhoto } from './CommentPhotoPicker.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import { menuAction, type MenuItem } from '../../ui/menu';
  import { copyText } from '../../ui/copy';

  let { overlay, post }: { overlay: Overlay; post: { id: Id; body: string; mine: boolean; anon: boolean; link: string; sensitive?: boolean } } = $props();
  const pid = untrack(() => post.id);
  let items = $state<ChannelComment[] | null>(null);
  let loadFailed = $state(false);
  let draft = $state(''), why = $state<string | null>(null), anon = $state(false);
  let savingSensitive = $state(false);
  let photos = $state<DraftPhoto[]>([]);
  let picker = $state<ReturnType<typeof CommentPhotoPicker>>();
  let privately = $state(false), sensitive = $state(untrack(() => post.sensitive ?? false));
  const attaching = $derived(!privately && !session.me?.demo);
  const waitingForPhotos = $derived(attaching && photos.some((p) => !p.id));
  let list = $state<HTMLDivElement>(), compose = $state<HTMLDivElement>();
  let replying = $state<ChannelComment | null>(null); // the comment mine answers
  const student = $derived(session.me?.demo || (!!session.me?.student && !session.me.student.manual));
  const postMask = $derived(post.mine && post.anon);
  // only one out in the group can be answered there: not a private answer, the assistant's, or one still on its way
  const canReply = (c: ChannelComment) => student && !session.me?.demo && c.id > 0 && c.state === 'sent' && !c.private && !c.assistant;
  const whoOf = (c: { anon: boolean; nick: [number, number] | null; name: string | null }) => c.anon ? nickName(c.nick) ?? t('bd.asAnon') : c.name ?? '';
  const keyOf = (c: { id: Id; tg: boolean }) => `${c.tg ? 't' : 'a'}${c.id}`;
  const shown = $derived(sensitive ? items?.filter((c) => !c.assistant) ?? null : items);
  /** One person's comments in a row (within ten minutes of each other) read as one: the face and the name once, at the
   *  first; the time and state once, at the last. */
  const author = (c: ChannelComment) => c.assistant ? 's' : c.private ? `p${c.id}` : 
    `${c.mine}${c.anon ? `m${c.mine ? '' : c.nick ?? c.id}` : c.person ? `u${c.person.id}` : `t${c.name}`}`; // my mask is one under a post
  const together = (a: ChannelComment | undefined, b: ChannelComment | undefined) =>
    !!a && !!b && b.at - a.at < 600 && author(a) === author(b);
  const rule = $derived(broken(draft));
  const HINT: Record<Rule, Key> = { link: 'fc.noLink', mention: 'fc.noMention', phone: 'fc.noPhone', signature: 'fc.signature' };

  // "goes out in a few seconds": looked at again until none of mine is on its way
  let again: ReturnType<typeof setTimeout> | undefined, closed = false, loadTurn = 0;
  let missed = false, going = 0; // mine on their way
  let line: Promise<unknown> = Promise.resolve(); // they go one after another, in the order written; the field is free at once
  function load() {
    if (going) { missed = true; return; } // after mine went out: its row and its stand-in never show both
    const turn = ++loadTurn;
    api.channelThread(pid).then((l) => {
      if (closed || turn !== loadTurn) return;
      loadFailed = false;
      items = [...l, ...(items ?? []).filter((c) => c.id < 0)];
      clearTimeout(again);
      if (l.some((c) => c.mine && (c.state === 'soon' || c.state === 'checking'))) again = setTimeout(load, 12_000);
    }).catch(() => { if (!closed && turn === loadTurn) loadFailed = true; });
  }
  $effect(() => { untrack(load); return () => { closed = true; clearTimeout(again); for (const photo of photos) clearPhoto(photo, true); }; });
  // someone wrote, edited or deleted here: read again
  $effect(() => hear((news) => { if (news.reset || news.topics?.fc?.includes(pid)) load(); }));

  function reason(e: unknown): string {
    const k: Key = !(e instanceof ApiErr) ? 'common.error' : e.code === 'rate_limited' ? 'fct.slow'
      : e.message === 'links' ? 'fc.links' : e.message === 'signature' ? 'fc.signature' : e.message === 'to' ? 'fct.gone'
      : e.message === 'duplicate' ? 'fct.dup' : e.message === 'long' ? 'fc.long' : 'common.error';
    return t(k);
  }

  function send() {
    const text = draft.trim();
    const attached = attaching ? photos : [];
    if ((!attached.length && text.length < 2) || waitingForPhotos || rule || (privately && !session.me?.forumPlus)) return;
    if (attached.length && text.length > 900) { why = t('fc.long'); return; }
    const ids = attached.map((photo) => photo.id!);
    const masked = anon || postMask, re = privately ? null : replying;
    const to = re ? { id: re.id, tg: re.tg } : undefined;
    const temp: ChannelComment = { id: -Date.now(), body: text, at: nowTs(), state: 'checking', mine: true, anon: masked, nick: null, name: masked ? null : session.me?.name ?? null, person: masked ? null : session.me ?? null, tg: false, private: privately || undefined,
      photos: attached.map((p) => ({ url: p.url, thumb: p.url, w: 0, h: 0, blur: '' })),
      to: re ? { id: re.id, tg: re.tg, body: re.body.slice(0, 140), photo: !!re.photos?.length, mine: re.mine, anon: re.anon, nick: re.nick, name: re.name } : null };
    going++;
    items = [...(items ?? []), temp]; draft = ''; replying = null; if (attached.length) photos = []; why = null; haptic.select();
    void tick().then(() => list?.lastElementChild?.scrollIntoView({ block: 'end', behavior: 'smooth' })); // mine, in sight above the field
    line = line.then(() => deliver(temp, text, attached, ids, re, to));
  }

  async function deliver(temp: ChannelComment, text: string, attached: DraftPhoto[], ids: string[], re: ChannelComment | null, to: { id: Id; tg: boolean } | undefined) {
    try {
      const r = temp.private ? await api.newPrivateChannelAnswer(pid, text, temp.anon)
        : postMask ? await api.newChannelReply(pid, text, '', to, ids) : await api.newChannelComment(pid, text, temp.anon, to, ids);
      const placed = { ...temp, id: r.id, at: r.at, state: r.state, body: r.body, photos: r.photos, nick: r.nick ?? null };
      items = (items ?? []).filter((c) => c.id !== r.id || c.private !== placed.private || c.tg || c.assistant)
        .map((c) => c.id === temp.id ? placed : c);
      attached.forEach((photo) => clearPhoto(photo));
      haptic.ok(); count('do.comment');
      if (r.state === 'held') say(t('fcr.heldSay'), 'thinking_face_3d');
      else if (temp.private && !closed) load();
      else if (!temp.private && !closed) { clearTimeout(again); again = setTimeout(load, 22_000); } // one timer, cleared as the sheet closes
    } catch (e) {
      items = (items ?? []).filter((c) => c.id !== temp.id);
      // a resend of one that went in (its reply was lost): the thread shows it, the words aren't put back
      if (e instanceof ApiErr && e.message === 'duplicate') {
        attached.forEach((photo) => clearPhoto(photo));
        if (!closed) load();
      } else if (!closed) { // back into the field, before what was typed since
        draft = [text, draft].filter(Boolean).join('\n'); photos = [...attached, ...photos]; if (!temp.private) replying ??= re;
      }
      else attached.forEach((photo) => clearPhoto(photo, true));
      why = reason(e); haptic.error();
    } finally {
      going--;
      if (missed && !going) { missed = false; if (!closed) load(); }
    }
  }

  async function drop(c: ChannelComment) {
    if (!(await sheets.ask({ title: t('fcr.deleteAsk'), text: t(c.private ? 'fplus.deletePrivate' : 'fct.deleteText'), ok: t('fc.delete'), cancel: t('common.cancel'), danger: true }))) return;
    const before = items;
    items = (items ?? []).filter((x) => x.id !== c.id || x.tg !== c.tg || x.private !== c.private || x.assistant !== c.assistant); haptic.ok();
    try {
      await api.deleteChannelComment(pid, c);
      if (c.private && !closed) load();
    } catch { items = before; haptic.error(); say(t('common.error'), 'pleading_face_3d'); }
  }

  async function report(c: ChannelComment) {
    if (!(await sheets.ask({ title: t('cm.report'), text: c.body.slice(0, 120) || t('fc.photo'), ok: t('cm.report'), cancel: t('common.cancel'), danger: true }))) return;
    haptic.ok();
    try { await api.reportChannelComment(pid, c); say(t('fct.reported'), 'locked_3d'); } catch { haptic.error(); say(t('common.error'), 'pleading_face_3d'); }
  }

  async function markSensitive(value: boolean) {
    if (savingSensitive) return;
    const before = sensitive;
    const show = (value: boolean) => { sensitive = value; touched(); updateChannelPosts((posts) => posts.map((p) => p.id === pid ? { ...p, sensitive: value } : p)); };
    savingSensitive = true; show(value); haptic.select();
    try {
      await api.setChannelSensitive(pid, value);
      if (!closed) load();
    }
    catch { show(before); haptic.error(); say(t('common.error'), 'pleading_face_3d'); }
    finally { savingSensitive = false; }
  }

  function reply(c: ChannelComment) {
    replying = c; privately = false; why = null; haptic.select();
    requestAnimationFrame(() => compose?.querySelector('textarea')?.focus());
  }
  // a tap on a reply's quote brings up the comment it answers
  const jump = (to: { id: Id; tg: boolean }) => list?.querySelector(`[data-c="${keyOf(to)}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  /** Telegram's swipe (as CommentsSheet's): the comment follows the finger left, the arrow at the right grows; past 56 px
   *  it ticks and gives, and let go there it replies. A drag that starts more down than sideways is the list's scroll;
   *  a swipe is never also the bubble's tap. */
  let swipedAt = 0;
  function swipe(node: HTMLElement, c: ChannelComment) {
    const body = node.lastElementChild as HTMLElement, arrow = node.firstElementChild as HTMLElement, FAR = 56;
    let x0 = 0, y0 = 0, id = -1, mode = '', hit = false;
    const set = (dx: number, ease = '') => {
      body.style.transition = arrow.style.transition = ease;
      body.style.transform = dx ? `translateX(${dx}px)` : '';
      const k = Math.min(1, -dx / FAR);
      arrow.style.opacity = String(k); arrow.style.transform = `scale(${hit ? 1.1 : 0.5 + 0.5 * k})`;
    };
    const down = (e: PointerEvent) => {
      if (!canReply(c) || e.button > 0) return;
      x0 = e.clientX; y0 = e.clientY; id = e.pointerId; mode = ''; hit = false;
    };
    const move = (e: PointerEvent) => {
      if (e.pointerId !== id) return;
      const mx = e.clientX - x0, my = e.clientY - y0;
      if (!mode) {
        if (Math.abs(mx) < 8 && Math.abs(my) < 8) return;
        mode = mx < 0 && Math.abs(mx) > Math.abs(my) ? 'x' : 'y';
        if (mode === 'y') { id = -1; return; }
        node.setPointerCapture(id); getSelection()?.removeAllRanges();
      }
      const dx = Math.min(0, mx < -FAR ? -FAR + (mx + FAR) * 0.3 : mx); // rubber past the tick
      if (dx <= -FAR !== hit) { hit = dx <= -FAR; if (hit) haptic.select(); }
      set(dx);
    };
    const up = (e: PointerEvent) => {
      if (e.pointerId !== id) return;
      id = -1;
      if (mode !== 'x') return;
      swipedAt = performance.now();
      const go = hit && e.type === 'pointerup';
      hit = false; set(0, 'transform 0.34s var(--ease-spring), opacity 0.2s ease');
      if (go) reply(c);
    };
    node.addEventListener('pointerdown', down); node.addEventListener('pointermove', move);
    node.addEventListener('pointerup', up); node.addEventListener('pointercancel', up);
    return { update: (n: ChannelComment) => (c = n) };
  }
  const viewerUrls = new Set<string>();
  $effect(() => () => viewerUrls.forEach((url) => URL.revokeObjectURL(url)));
  async function openPhotos(c: ChannelComment) {
    const result = await Promise.allSettled((c.photos ?? []).map(async (p, i) => {
      const url = await api.forumCommentPhoto(p.url);
      if (closed) { URL.revokeObjectURL(url); throw new Error('closed'); }
      viewerUrls.add(url);
      return { ...p, id: i + 1, url, thumb: url, by: null, mine: false, canDelete: false };
    }));
    const found = result.flatMap((r) => r.status === 'fulfilled' ? [r.value] : []);
    if (found.length && !closed) sheets.photos(found, 0);
  }
  // a tap on a comment: what can be done with it (Reply first, as in Telegram)
  function more(c: ChannelComment) {
    const items: MenuItem[] = c.body || !c.photos?.length || c.id < 0 ? [{ label: t('tgc.copy'), icon: Copy, onselect: () => void copyText(c.body, t('tgc.copied')) }] : [];
    if (c.id > 0 && c.photos?.length) items.push({ label: t('fc.photo'), icon: Image, onselect: () => void openPhotos(c) });
    if (canReply(c)) items.unshift({ label: t('fct.reply'), icon: Reply, onselect: () => reply(c) });
    if (c.mine && c.id > 0) items.push({ label: t('fc.delete'), icon: Trash2, destructive: true, onselect: () => void drop(c) });
    else if (!c.mine && !c.private && !c.assistant && student && !session.me?.demo) items.push({ label: t('cm.report'), icon: Flag, destructive: true, onselect: () => void report(c) });
    return menuAction(items, { align: c.mine ? 'end' : 'start' })!;
  }
</script>

<Sheet {overlay} icon={MessageCircle} tall title={t('fct.title')}>
  <div class="top">
    <div class="quote"><p class="post">{post.body}</p></div>
    {#if !session.me?.demo}<IconButton icon={TelegramMark} size="s" label={t('fct.tg')} onclick={() => { haptic.tap(); openLink(post.link); }} />{/if}
  </div>
  {#if session.me?.forumPlus && post.mine}
    <Group footnote={t('fplus.sensitiveHint')}><Row title={t('fplus.sensitive')} accessory="switch" checked={sensitive} disabled={savingSensitive} onchange={markSensitive} /></Group>
  {/if}
  {#if loadFailed && !shown?.length}
    <EmptyState title={t('common.offline')} onretry={load} />
  {:else if shown === null}
    <Skeleton kind="rows" n={2} />
  {:else if !shown.length}
    <EmptyState icon={MessageCircle} title={t('fct.empty')} />
  {:else}
    <div class="list" bind:this={list}>
      {#each shown as c, i (`${c.private ? 'p' : c.assistant ? 's' : c.tg ? 't' : 'a'}${c.id}`)}
        {@const action = more(c)}
        {@const who = c.assistant ? t('fplus.assistant') : whoOf(c)}
        {@const to = c.to && !('gone' in c.to) ? c.to : null}
        {@const next = together(shown[i - 1], c)}
        <div class="cw" class:next use:swipe={c}>
        <!-- the swipe's arrow: the round button's look, never a stop of its own (the swipe is the tap) -->
        <span class="sw" aria-hidden="true" inert><IconButton icon={Reply} size="s" label={t('fct.reply')} /></span>
        <div class="c" class:mine={c.mine} data-c={c.private || c.assistant ? undefined : keyOf(c)}>
          {#if next}<!-- the face stands at the first of them -->
          {:else if c.assistant}<span class="mask" aria-hidden="true"><Sparkles size={16} strokeWidth={2} /></span>
          {:else if c.anon}<span class="mask" aria-hidden="true"><VenetianMask size={16} strokeWidth={2} /></span>
          {:else}<Avatar person={c.person ?? { id: (c.name ?? '?').charCodeAt(0), name: c.name ?? '?' }} size={32} tappable={false} />{/if}
          <div class="col">
            <button class="b" class:new={c.id < 0} class:wait={c.mine && (c.state === 'checking' || c.state === 'soon')} aria-haspopup={action.haspopup} aria-label={action.haspopup ? undefined : [action.label, who, c.body].filter(Boolean).join(' · ')}
              onclick={(e) => { if (performance.now() - swipedAt < 400) return; haptic.tap(); if (to && (e.target as Element).closest('.q')) jump(to); else action.run(e); }}>
              {#if !c.mine && !next}<span class="who"><b class="ellipsis">{who}</b><i>{ago(c.at)}</i></span>{/if}
              {#if c.to}<span class="q" class:gone={!to}><b class="ellipsis">{to ? whoOf(to) : t('fct.gone')}</b>{#if to}<span class="ellipsis">{to.body || (to.photo ? t('fc.photo') : '')}</span>{/if}</span>{/if}
              {#each c.photos ?? [] as photo (photo.url)}<CommentPhoto {photo} />{/each}
              {#if c.body}<span class="tx">{c.body}{#if !action.haspopup}<Copy size={14} aria-hidden="true" />{/if}</span>{/if}
            </button>
            {#if c.private}<span class="st">{t('fplus.privateLabel')}</span>{/if}
            <!-- mine: the mask's name, when, and where it stands until it is out -->
            {#if c.mine && !(together(c, shown[i + 1]) && (c.state === 'sent' || c.state === shown[i + 1].state))}<span class="st">{#if c.anon}{who} · {/if}{ago(c.at)}{#if c.state !== 'sent'}{' · '}<span class:warn={c.state === 'held' || c.state === 'maybe'}>{t(`fcr.st.${c.state}` as Key)}</span>{/if}</span>{/if}
          </div>
        </div>
        </div>
      {/each}
    </div>
  {/if}

  {#snippet footer()}
    {#if student}
      <div class="compose" bind:this={compose}>
        {#if session.me?.forumPlus || privately}
          <Group footnote={privately ? t('fplus.privateHint') : undefined}>
            <Row title={t('fplus.replyPrivate')} accessory="switch" checked={privately} onchange={(value) => { privately = value; haptic.select(); }} />
          </Group>
        {/if}
        {#if why}<span class="hint" role="status">{why}</span>
        {:else if rule}<span class="hint" role="status">{t(HINT[rule])}</span>{/if}
        {#if replying && !privately}
          <div class="to"><span class="q"><b class="ellipsis">{t('cm.replyTo', { name: whoOf(replying) })}</b><span class="ellipsis">{replying.body || (replying.photos?.length ? t('fc.photo') : '')}</span></span>
            <IconButton icon={X} kind="plain" size="s" label={t('common.cancel')} onclick={() => { replying = null; haptic.select(); }} /></div>
        {/if}
        {#if attaching}<CommentPhotoPicker bind:photos />{/if}
        <div class="bar"><Composer pill bind:value={draft} placeholder={t(anon || postMask ? 'fct.phAnon' : 'fct.ph')} maxlength={attaching && photos.length ? 900 : 1000} hasAttachment={attaching && !!photos.length} blocked={waitingForPhotos}
          onpaste={attaching ? (event) => picker?.add(pastedImages(event)) : undefined} label={t(privately ? 'fplus.replyPrivate' : 'cm.send')} onsend={send}
          as={session.me && !postMask ? { me: session.me, anon, onchange: (v) => (anon = v) } : undefined}>
          {#snippet tools()}{#if attaching}<CommentPhotoPicker controls bind:this={picker} bind:photos />{/if}{/snippet}
        </Composer></div>
      </div>
    {/if}
  {/snippet}
</Sheet>

<style>
  /* the post the talk is about: its words quoted beside a bar, three lines; Telegram's button at the row's end */
  .top { display: flex; align-items: center; gap: var(--s-3); margin: var(--s-1) 0 var(--s-5); }
  .quote { position: relative; flex: 1; min-width: 0; padding-left: 13px; }
  .quote::before { content: ''; position: absolute; left: 0; top: 2px; bottom: 2px; width: 3px; border-radius: var(--r-full); background: var(--text-3); }
  .post { font: 450 var(--fs-sub)/1.4 var(--font-text); color: var(--text-2); white-space: pre-line; overflow-wrap: anywhere;
    display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
  .list { display: flex; flex-direction: column; gap: var(--s-3); padding-bottom: var(--s-2); }
  /* the face at the bubble's foot, the corner beside it tight; mine mirrored on my side, what stands with it under it */
  .c { display: flex; align-items: flex-start; gap: var(--s-2); }
  .c.mine { flex-direction: row-reverse; }
  .col { min-width: 0; max-width: 80%; display: flex; flex-direction: column; align-items: flex-start; gap: var(--s-1); }
  .mine .col { align-items: flex-end; }
  .next { margin-top: calc(var(--s-1) - var(--s-3)); }
  .next .c { padding-left: calc(32px + var(--s-2)); }
  .next .c.mine { padding: 0 calc(32px + var(--s-2)) 0 0; }
  .cw.next .b { border-radius: var(--r-l); }
  .mask { flex: none; width: 32px; height: 32px; display: grid; place-items: center; border-radius: var(--r-full); background: var(--fill-2); color: var(--text); }
  .b { min-width: 0; max-width: 100%; padding: 8px 14px 9px; border-radius: var(--r-xs) var(--r-l) var(--r-l) var(--r-l); background: var(--surface); text-align: left;
    font: var(--type-body); letter-spacing: var(--track-body); color: var(--text); transition: transform var(--t-fast) var(--ease), opacity var(--t-fast) var(--ease); }
  .b:active { transform: scale(0.98); opacity: 0.85; }
  .mine .b { border-radius: var(--r-l) var(--r-xs) var(--r-l) var(--r-l); background: var(--fill-2); transform-origin: 100% 0; }
  /* on its way (the AI's look, the bot's send): paler until it is out */
  .b.wait { opacity: 0.6; }
  .b.new { animation: send var(--t-base) var(--ease) backwards; }
  @keyframes send { from { opacity: 0; transform: translateY(14px) scale(0.92); } }
  .who { display: flex; align-items: baseline; gap: 6px; min-width: 0; margin-bottom: 1px; color: var(--text-2); }
  .who b { min-width: 0; font: 600 var(--fs-sub)/1.3 var(--font-text); }
  .who i { flex: none; font: 450 var(--fs-micro)/1.3 var(--font-text); color: var(--text-3); }
  .tx { display: block; white-space: pre-wrap; overflow-wrap: anywhere; }
  .st { margin-right: var(--s-1); font: 450 var(--fs-micro)/1.3 var(--font-text); color: var(--text-3); }
  .warn { color: var(--warning-text); }
  .compose { display: flex; flex-direction: column; gap: var(--s-2); width: 100%; }
  /* a reply's quote: the comment it answers, a bar and its name over one line of its words (CommentsSheet's) */
  .q { display: flex; flex-direction: column; gap: 1px; min-width: 0; margin: 2px 0 4px; padding: 4px 10px; border-left: 2.5px solid var(--text-3);
    border-radius: var(--r-xs); background: var(--fill); font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .q b { font: 600 var(--fs-cap)/1.2 var(--font-text); color: var(--text); }
  .q.gone b { font-weight: 450; font-style: italic; color: var(--text-3); }
  .mine .q { background: var(--fill-2); }
  .to { display: flex; align-items: center; gap: 6px; padding-left: var(--s-1); }
  .to .q { flex: 1; margin: 0; }
  .cw { position: relative; touch-action: pan-y; }
  .sw { position: absolute; right: 2px; top: 50%; margin-top: calc(var(--ctl-s) / -2); display: flex; opacity: 0; transform: scale(0.5); pointer-events: none; }
  /* the field's translucent ground on the sheet's own colour: what scrolls under the footer never shows through it */
  .bar { border-radius: var(--r-xl); background: var(--sheet); }
  .hint { padding: 0 var(--s-3); font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--danger-text); }
  @media (prefers-reduced-motion: reduce) { .b.new { animation: none; } .b:active { transform: none; } }
</style>
