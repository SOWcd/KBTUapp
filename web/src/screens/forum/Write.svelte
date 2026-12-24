<script lang="ts" module>
  import { flushSync } from 'svelte';
  import { open, overlays } from '../../lib/state/ui.svelte';
  import type { Draft } from './shared.svelte';
  import Self from './Write.svelte';

  /** The writing field over the feed: a new post, a subject's review (draft.topic), my live post again (draft.edit),
   *  words a refusal gave back. Called in a tap: the field takes the focus in that same tap (flushSync mounts it
   *  first), or a phone won't bring its keyboard up. */
  export function compose(draft?: Draft): void {
    // words given back while the next post is already being written: a field of their own over it, or they would be lost
    // (the open field returns as it is) and its draft with them
    const loose = draft?.body != null && !draft.edit && overlays.some((o) => o.key === 'forum:new' && !o.closing);
    open(Self, { draft, loose }, 'sheet.compose', draft?.edit ? `forum:edit:${draft.edit.id}` : loose ? `forum:back:${Date.now()}` : 'forum:new');
    flushSync();
    const fields = document.querySelectorAll<HTMLTextAreaElement>('.write textarea'), f = fields[fields.length - 1]; // the last: an old one may still be leaving
    f?.focus({ preventScroll: true });
    f?.setSelectionRange(f.value.length, f.value.length);
  }
</script>

<script lang="ts">
  // A post is written without leaving the feed: the round "+" opens into the glass field over the dimmed feed, and the
  // post lands on top of the feed in the tap's frame (a stand-in until the server answers). What the server says then
  // is said on that row, never in a window: out, with a moderator, "Not sent" with a way to try again, or refused by
  // the AI with its reason, Edit and the way to a moderator (Post). Back, or a tap on the dimmed feed, puts the field
  // away; the words stay as a draft.
  import { onMount, untrack } from 'svelte';
  import SquarePen from '@lucide/svelte/icons/square-pen';
  import { calm } from '../../ui/fold';
  import { wrapTab } from '../../ui/tabWrap';
  import { burst } from '../../ui/burst';
  import { api, ApiErr, type ChannelFeedPost } from '../../lib/api';
  import { t, type Key } from '../../lib/i18n/index.svelte';
  import { close, hideChrome, removeOverlay, say, type Overlay } from '../../lib/state/ui.svelte';
  import { keyboard, KB_MS } from '../../lib/state/keyboard.svelte';
  import { channel, loadChannel, touched, updateChannelPosts } from '../../lib/state/channel.svelte';
  import { unsent } from '../../lib/state/channelActions.svelte';
  import { count } from '../../lib/stats';
  import { haptic } from '../../lib/tg';
  import { nowTs } from '../../lib/time';
  import { land, pace, refused, stand, unstand, type Editing, type Pic } from './shared.svelte';
  import Field, { type Message } from './Field.svelte';

  let { overlay, draft, loose = false }: { overlay: Overlay; draft?: Draft; loose?: boolean } = $props();
  const d = untrack(() => draft), edit = d?.edit, topic = d?.topic ?? null;
  let root: HTMLElement, scrim: HTMLElement, card: HTMLElement;
  let gone = false, sent = false, typed = false;
  const EASE = 'cubic-bezier(.32,.72,0,1)';

  // the pace (when I may post again) and how many masks were ever lifted: asked once the field is up
  let revealed = $state<number | null>(null), clock = $state(nowTs());
  const wait = $derived(pace.next && pace.next > clock ? Math.ceil((pace.next - clock) / 60) : 0);

  onMount(() => {
    const undo = hideChrome();
    if (!d?.why) count(edit ? 'edit.open' : 'post.open');
    scrim.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 220, easing: 'ease-out' });
    card.animate(calm() ? [{ opacity: 0 }, { opacity: 1 }] : [{ transform: 'scale(0.2)', opacity: 0 }, { transform: 'scale(1)', opacity: 1 }], { duration: calm() ? 160 : 380, easing: EASE });
    const wrap = (e: KeyboardEvent) => wrapTab(e, root);
    root.addEventListener('keydown', wrap);
    api.channelRevealed().then((r) => { revealed = r.revealed; pace.next = r.next; }).catch(() => {});
    const tick = setInterval(() => { clock = nowTs(); }, 10_000);
    return () => { clearInterval(tick); undo(); };
  });
  function leave() {
    if (gone) return;
    gone = true;
    if (!sent && !edit && typed) count('post.drop');
    (document.activeElement as HTMLElement | null)?.blur?.();
    scrim.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200, fill: 'forwards' });
    card.animate(calm() ? [{ opacity: 1 }, { opacity: 0 }] : [{ transform: 'scale(1)', opacity: 1 }, { transform: 'scale(0.2)', opacity: 0 }], { duration: calm() ? 140 : 240, easing: 'ease-in', fill: 'forwards' })
      .onfinish = () => removeOverlay(overlay.id);
  }
  $effect(() => { if (overlay.closing) untrack(leave); });
  $effect(() => { overlay.title = t(edit ? 'fc.editTitle' : 'fc.new'); overlay.icon = SquarePen; }); // the capsule names the screen

  function reason(e: unknown, polling: boolean): string {
    if (!(e instanceof ApiErr)) return t('common.error');
    if (e.message === 'polls') return t('fc.pollSlow');
    if (e.message === 'poll') return t('fc.pollInvalid');
    if (polling && (e.message === 'noise' || e.message === 'ad')) return t('fc.pollRefused');
    const why: Record<string, Key> = { long: 'fc.long', links: 'fc.links', signature: 'fc.signature', short: 'fc.short', duplicate: 'fc.dup',
      noise: 'fc.editNoise', ad: 'fc.editAd', same: 'fc.editSame', photos: 'fc.editPhotos', editing: 'fc.editBusy' };
    return t(e.code === 'rate_limited' ? 'fc.slow' : why[e.message] ?? 'common.error');
  }
  /** the server's "wait": kept for the field's own line; true when that line says it all */
  function paced(e: unknown): boolean {
    if (!(e instanceof ApiErr) || e.code !== 'rate_limited' || typeof e.data.retry !== 'number') return false;
    pace.next = e.data.retry;
    return e.data.retry > nowTs();
  }

  function send(m: Message) {
    if (sent) return; // once: a second tap while it closes sends nothing
    sent = true;
    const photos = m.photos.map((p): Pic => ({ ...p.media!, id: p.id as number }));
    if (edit) return void save(edit, m, photos);
    if (d?.replaces != null) unstand(d.replaces); // the refused row these words come from
    const temp = stand(m.body, m.anon, false, photos, m.help, m.poll);
    close(overlay.id, false);
    let again = false;
    const back = (why?: string) => compose({ body: m.body, anon: m.anon, photos, help: m.help, topic, poll: m.poll, why });
    const go = async () => {
      try {
        const p = await api.newChannelPost(m.body, m.anon, photos.map((x) => x.id!), m.help, topic, m.poll);
        count('do.forum'); count('post.sent');
        const photo = p.status === 'held' && m.anon && photos.length > 0;
        land(temp, p, p.status === 'held' && (!!p.ai || photo || !!m.poll), photo ? { kind: 'photo', explain: null } : undefined);
        haptic.ok();
        if (p.status === 'live') burst(); // out: the row on top says the rest (Publishing…, then it is anyone's)
        else {
          say(t('fc.heldSay'), 'thinking_face_3d');
          if (p.ai) api.channelPostWhy(p.id, m.body).then((x) => { if (x.explain) channel.why[p.id] = x.explain; }).catch(() => {});
        }
      } catch (e) {
        haptic.error(); count('post.fail');
        // no answer (the network, a restart): the row stays, "Not sent" with a retry; nothing is typed again
        if (!(e instanceof ApiErr) || e.code === 'unavailable') { unsent[temp.id] = () => { delete unsent[temp.id]; again = true; void go(); }; return; }
        // the first try went in, only its answer was lost
        if (again && e.message === 'duplicate') { unstand(temp.id); void loadChannel(); return; }
        // the AI said no: the row stays in my feed, to me alone, with the verdict; its own reason comes when it is ready
        if (!m.poll && (e.message === 'noise' || e.message === 'ad') && typeof e.data.post === 'number') {
          const post = e.data.post;
          refused[temp.id] = { post, kind: e.message === 'ad' ? 'ad' : 'noise', appeal: e.data.appeal === true, topic };
          api.channelPostWhy(post, m.body).then((x) => x.explain, () => null).then((ex) => { if (refused[temp.id]) refused[temp.id].ex = ex; });
          return;
        }
        unstand(temp.id); // not gone: the words wait in the field, with why
        const quiet = paced(e);
        back(quiet ? undefined : reason(e, !!m.poll));
      }
    };
    void go();
  }

  // my live post's new words (and photos): on the row at once; the AI's yes keeps them (the bot edits the channel's
  // message), a moderator's look puts the live words back meanwhile, a refusal too, and the field comes back saying why
  async function save(e: Editing, m: Message, photos: Pic[]) {
    const was = channel.feed?.find((x) => x.id === e.id);
    const back = (extra: Partial<ChannelFeedPost> = {}) => updateChannelPosts((posts) => posts.map((x) => (x.id === e.id && was ? { ...was, ...extra } : x)));
    updateChannelPosts((posts) => posts.map((x) => (x.id === e.id ? { ...x, body: (e.head ?? '') + m.body, photos, edited: true, edit: undefined } : x)));
    close(overlay.id, false);
    try {
      const r = await api.editChannelPost(e.id, m.body, photos.map((x) => x.id!));
      touched(); count('edit.saved');
      if (r.state === 'done') { haptic.ok(); say(t('fc.editedSay'), 'raising_hands_3d_default'); }
      else if (r.state === 'held') { back({ edit: 'held' }); say(t('fc.editHeldSay'), 'thinking_face_3d'); }
      else back();
    } catch (err) {
      back(); haptic.error(); count('edit.fail');
      if (err instanceof ApiErr && err.code === 'not_found') { say(t('fc.gone'), 'thinking_face_3d'); return; }
      const quiet = paced(err);
      compose({ body: m.body, anon: m.anon, photos, edit: e, why: quiet ? undefined : reason(err, false) });
    }
  }
</script>

<div class="write" role="dialog" aria-modal="true" aria-label={t(edit ? 'fc.editTitle' : 'fc.new')} bind:this={root} style:--kb="{keyboard.h}px" style:--up={keyboard.h ? 1 : 0} style:--kb-ms="{KB_MS}ms">
  <button class="scrim" bind:this={scrim} aria-label={t('common.close')} tabindex="-1" onclick={() => close(overlay.id, true)}></button>
  <div class="bar"><div class="card" bind:this={card}>
    <Field mode="post" id={edit || loose ? null : topic ?? 0} start={d} as={edit ? (d?.anon ? 'mask' : 'me') : undefined} {revealed}
           held={wait ? t('fc.wait', { n: wait }) : null} onsend={send} ontyped={() => { typed = true; if (!edit && !d?.why) count('post.typed'); }} autofocus />
  </div></div>
</div>

<style>
  .write { position: fixed; inset: 0; bottom: auto; height: var(--app-h, 100%); z-index: var(--z-sheet); }
  :global(:root[data-web]) .write { bottom: 0; height: auto; }
  .scrim { position: absolute; inset: 0; width: 100%; padding: 0; border: 0; border-radius: 0; background: var(--scrim); }
  .bar { position: absolute; left: var(--s-2); right: var(--s-2); bottom: max(var(--safe-bottom), 10px);
    transform: translate3d(0, calc(var(--up) * (max(var(--safe-bottom), 10px) - 8px) - var(--kb)), 0); transition: transform var(--kb-ms) var(--ease); }
  /* it grows out of the round "+" it was opened by: the middle of the feed's end */
  .card { transform-origin: 50% calc(100% + 40px); }
  @media (min-width: 800px) { .bar { width: min(100% - 32px, 600px); margin-inline: auto; left: 0; right: 0; } }
  @media (prefers-reduced-motion: reduce) { .bar { transition-duration: 1ms; } }
</style>
