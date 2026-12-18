<script lang="ts">
  // A channel post's comments, read and written in the app (server fchannel.comment_*, thread): the post's whole talk,
  // the app's and the Telegram group's (those with their Telegram display name), oldest first. Mine go to the bot, which
  // posts them under the post in the channel's discussion under my short name or a mask of their own (the composer's
  // "Send as"), after the same AI look and the same moderators as an anonymous author's reply; they say where they stand
  // until they're out, each deletable (my Telegram ones too: the bot deletes them in the group). Anyone else's has Report (as /report in the group).
  // It reads as the talk it mirrors: the others' on the left, mine on the right, each by its face or mask; a tap on one opens
  // its menu (copy, delete or report), so no row carries a button nobody needs most days. The post's words lead it,
  // quoted, with the round button that opens the talk in Telegram for whoever wants it there.
  // My own anonymous post has no composer: I answer it as the mask (ChannelReply), a signed comment would pair us.
  import { tick, untrack } from 'svelte';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import Trash2 from '@lucide/svelte/icons/trash-2';
  import Flag from '@lucide/svelte/icons/flag';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import Row from '../../ui/Row.svelte';
  import Group from '../../ui/Group.svelte';
  import Copy from '@lucide/svelte/icons/copy';
  import { api, ApiErr, type ChannelComment, type Id } from '../../lib/api';
  import { touched, updateChannelPosts } from '../../lib/state/channel.svelte';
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
  import EmptyState from '../../ui/EmptyState.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import { menuAction, type MenuItem } from '../../ui/menu';
  import { copyText } from '../../ui/copy';

  let { overlay, post }: { overlay: Overlay; post: { id: Id; body: string; mine: boolean; anon: boolean; link: string; sensitive?: boolean } } = $props();
  const pid = untrack(() => post.id);
  let items = $state<ChannelComment[] | null>(null);
  let draft = $state(''), sending = $state(false), why = $state<string | null>(null), anon = $state(false);
  let savingSensitive = $state(false);
  let privately = $state(false), sensitive = $state(untrack(() => post.sensitive ?? false));
  let list = $state<HTMLDivElement>();
  const student = $derived(session.me?.demo || (!!session.me?.student && !session.me.student.manual));
  const postMask = $derived(post.mine && post.anon);
  const mayWrite = $derived(student && (!postMask || !!session.me?.forumPlus || privately));
  const shown = $derived(sensitive ? items?.filter((c) => !c.assistant) ?? null : items);
  const rule = $derived(broken(draft));
  const HINT: Record<Rule, Key> = { link: 'fc.noLink', mention: 'fc.noMention', phone: 'fc.noPhone', signature: 'fc.signature' };

  // "goes out in a few seconds": looked at again until none of mine is on its way
  let again: ReturnType<typeof setTimeout> | undefined, closed = false, loadTurn = 0;
  function load() {
    const turn = ++loadTurn;
    api.channelThread(pid).then((l) => {
      if (closed || turn !== loadTurn) return;
      items = [...l, ...(items ?? []).filter((c) => c.id < 0)];
      clearTimeout(again);
      if (l.some((c) => c.mine && (c.state === 'soon' || c.state === 'checking'))) again = setTimeout(load, 12_000);
    }).catch(() => { if (!closed && turn === loadTurn) items ??= []; });
  }
  $effect(() => { untrack(load); return () => { closed = true; clearTimeout(again); }; });

  function reason(e: unknown): string {
    const k: Key = !(e instanceof ApiErr) ? 'common.error' : e.code === 'rate_limited' ? 'fct.slow'
      : e.message === 'links' ? 'fc.links' : e.message === 'signature' ? 'fc.signature' : 'common.error';
    return t(k);
  }

  async function send() {
    const text = draft.trim();
    if (text.length < 2 || rule || sending || (privately ? !session.me?.forumPlus : postMask)) return;
    const masked = anon || postMask;
    const temp: ChannelComment = { id: -Date.now(), body: text, at: nowTs(), state: 'checking', mine: true, anon: masked, nick: null, name: masked ? null : session.me?.name ?? null, person: masked ? null : session.me ?? null, tg: false, private: privately || undefined };
    sending = true;
    items = [...(items ?? []), temp]; draft = ''; why = null; haptic.select();
    void tick().then(() => list?.lastElementChild?.scrollIntoView({ block: 'end', behavior: 'smooth' })); // mine, in sight above the field
    try {
      const r = temp.private ? await api.newPrivateChannelAnswer(pid, text, temp.anon) : await api.newChannelComment(pid, text, temp.anon);
      const placed = { ...temp, id: r.id, at: r.at, state: r.state, body: r.body, nick: r.nick ?? null };
      items = (items ?? []).filter((c) => c.id !== r.id || c.private !== placed.private || c.tg || c.assistant)
        .map((c) => c.id === temp.id ? placed : c);
      haptic.ok(); count('do.comment');
      if (r.state === 'held') say(t('fcr.heldSay'), 'thinking_face_3d');
      else if (temp.private && !closed) load();
      else if (!temp.private && !closed) { clearTimeout(again); again = setTimeout(load, 22_000); } // one timer, cleared as the sheet closes
    } catch (e) {
      items = (items ?? []).filter((c) => c.id !== temp.id);
      draft ||= text; why = reason(e); haptic.error();
    } finally {
      sending = false;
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
    if (!(await sheets.ask({ title: t('cm.report'), text: c.body.slice(0, 120), ok: t('cm.report'), cancel: t('common.cancel'), danger: true }))) return;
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

  // a tap on a comment: what can be done with it
  function more(c: ChannelComment) {
    const items: MenuItem[] = [{ label: t('tgc.copy'), icon: Copy, onselect: () => void copyText(c.body, t('tgc.copied')) }];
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
  {#if shown === null}
    <Skeleton kind="rows" n={2} />
  {:else if !shown.length}
    <EmptyState icon={MessageCircle} title={t('fct.empty')} />
  {:else}
    <div class="list" bind:this={list}>
      {#each shown as c (`${c.private ? 'p' : c.assistant ? 's' : c.tg ? 't' : 'a'}${c.id}`)}
        {@const action = more(c)}
        {@const who = c.assistant ? t('fplus.assistant') : c.anon ? nickName(c.nick) ?? t('bd.asAnon') : c.name}
        <div class="c" class:mine={c.mine}>
          {#if c.assistant}<span class="mask" aria-hidden="true"><Sparkles size={16} strokeWidth={2} /></span>
          {:else if c.anon}<span class="mask" aria-hidden="true"><VenetianMask size={16} strokeWidth={2} /></span>
          {:else}<Avatar person={c.person ?? { id: (c.name ?? '?').charCodeAt(0), name: c.name ?? '?' }} size={32} tappable={false} />{/if}
          <div class="col">
            <button class="b" class:new={c.id < 0} class:wait={c.mine && (c.state === 'checking' || c.state === 'soon')} aria-haspopup={action.haspopup} aria-label={action.haspopup ? undefined : [action.label, who, c.body].filter(Boolean).join(' · ')}
              onclick={(e) => { haptic.tap(); action.run(e); }}>
              {#if !c.mine}<span class="who"><b class="ellipsis">{who}</b><i>{ago(c.at)}</i></span>{/if}
              <span class="tx">{c.body}{#if !action.haspopup}<Copy size={14} aria-hidden="true" />{/if}</span>
            </button>
            {#if c.private}<span class="st">{t('fplus.privateLabel')}</span>{/if}
            <!-- mine: the mask's name, when, and where it stands until it is out -->
            {#if c.mine}<span class="st">{#if c.anon}{who} · {/if}{ago(c.at)}{#if c.state !== 'sent'} · <span class:warn={c.state === 'held' || c.state === 'maybe'}>{t(`fcr.st.${c.state}` as Key)}</span>{/if}</span>{/if}
          </div>
        </div>
      {/each}
    </div>
  {/if}

  {#snippet footer()}
    {#if mayWrite}
      <div class="compose">
        {#if session.me?.forumPlus || privately}
          <Group footnote={privately ? t('fplus.privateHint') : undefined}>
            <Row title={t('fplus.replyPrivate')} accessory="switch" checked={privately} disabled={sending} onchange={(value) => { privately = value; haptic.select(); }} />
          </Group>
        {/if}
        {#if why}<span class="hint" role="status">{why}</span>
        {:else if rule}<span class="hint" role="status">{t(HINT[rule])}</span>{/if}
        {#if !postMask || privately}
          <div class="bar"><Composer pill bind:value={draft} placeholder={t(anon || postMask ? 'fct.phAnon' : 'fct.ph')} maxlength={1000} {sending} label={t(privately ? 'fplus.replyPrivate' : 'cm.send')} onsend={send}
            as={session.me && !postMask ? { me: session.me, anon, onchange: (v) => (anon = v) } : undefined} /></div>
        {:else}
          <p class="fs-sub dim off">{t('fct.own')}</p>
        {/if}
      </div>
    {:else if post.mine && post.anon}
      <p class="fs-sub dim off">{t('fct.own')}</p>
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
  /* the field's translucent ground on the sheet's own colour: what scrolls under the footer never shows through it */
  .bar { border-radius: var(--r-xl); background: var(--sheet); }
  .hint { padding: 0 var(--s-3); font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--danger-text); }
  .off { width: 100%; padding: var(--s-3); text-align: center; }
  @media (prefers-reduced-motion: reduce) { .b.new { animation: none; } .b:active { transform: none; } }
</style>
