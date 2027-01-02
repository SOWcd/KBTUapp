<script lang="ts" module>
  import { flushSync } from 'svelte';
  import { open, overlays, say as tell } from '../../lib/state/ui.svelte';
  import type { Id } from '../../lib/api';
  import { draft as kept, type Draft, type Shot } from './shared.svelte';
  import type FieldOf from './Field.svelte';
  import Self from './Write.svelte';
  import { BUILD, headOf, readSpot, spotText, WORLDS, type World } from '../../lib/build';

  /** a build's place as typed and not sent: there when the window opens again, as the words are (in memory alone) */
  const place = $state({ text: '', world: 'overworld' as World });
  const editKey = (e: NonNullable<Draft['edit']>) => e.comment ? `comment:${e.id}` : String(e.id);

  /** the new post's window that is open, by its draft's key: words the server gives back meanwhile go into its field */
  let live: { key: Id | string; field: FieldOf } | null = null;

  /** The writing field over the feed: a new post, a subject's review (draft.topic), my live post again (draft.edit),
   *  words a refusal gave back. Called in a tap: the field takes the focus in that same tap (flushSync mounts it
   *  first), or a phone won't bring its keyboard up. */
  export function compose(draft?: Draft): void {
    // words given back while the next post is already being written: into that field, before its own and under the
    // more hidden face of the two (Field.giveBack); when it writes something else (a review), into their own draft
    // with the reason said. Never a second window: the window lives with the keyboard, and there is one keyboard.
    if (draft?.body != null && !draft.edit && overlays.some((o) => o.key === 'forum:new' && !o.closing)) {
      const key = draft.topic ?? 0, at = Date.now();
      const shots = (draft.photos ?? []).map((p, i): Shot => ({ key: -at - i, url: p.thumb, id: p.id ?? null, media: p }));
      if (live?.key === key) live.field.giveBack({ body: draft.body, anon: !!draft.anon, org: draft.org, private: false, photos: shots, poll: draft.poll ?? null }, draft.why ?? '');
      else {
        kept.add(key, { text: draft.body, anon: !!draft.anon, secret: false, shots, poll: draft.poll ? { options: [...draft.poll.options, ''].slice(0, 6), days: draft.poll.days } : null, org: draft.org });
        if (draft.why) tell(draft.why, 'thinking_face_3d');
      }
      return;
    }
    open(Self, { draft }, 'sheet.compose', draft?.edit ? `forum:edit:${editKey(draft.edit)}` : 'forum:new');
    flushSync();
    const fields = document.querySelectorAll<HTMLTextAreaElement>('.write textarea'), words = fields[fields.length - 1]; // the last: an old one may still be leaving
    // a build starts with its place: the coordinates first while they are not there
    const f = words?.closest('.write')?.querySelector<HTMLInputElement>('.xyz input:placeholder-shown') ?? words;
    f?.focus({ preventScroll: true });
    f?.setSelectionRange(f.value.length, f.value.length);
  }
</script>

<script lang="ts">
  // A post is written without leaving the feed: the round "+" brings the keyboard, and the glass field comes up on it
  // over the dimmed feed. The window lives with the keyboard (the owner, Dec 24): the card stands on the keyboard's
  // top, comes out of the screen's end with it and goes back down with it, one movement; the keyboard put away is the
  // window put away, and Back or a tap on the dimmed feed takes both. The words stay as a draft, with their photos
  // and poll. The tab bar is not sent away and brought back: it lies under the keyboard and is there when it goes.
  // Where no keyboard comes (a computer, a phone with a real one) the card rests at the screen's end until Back, the
  // dimmed feed or Send. The phone's photo picker takes the keyboard too: the window waits for it at the screen's end
  // with the photo in it, and lives with the keyboard again from the next tap in the words.
  // The post lands on top of the feed in the tap's frame (a stand-in until the server answers). What the server says
  // then is said on that row, never in a window: out, with a moderator, "Not sent" with a way to try again, or refused
  // by the AI with its reason, Edit and the way to a moderator (Post).
  import { onMount, untrack } from 'svelte';
  import SquarePen from '@lucide/svelte/icons/square-pen';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import { fw } from '../../lib/i18n/forumb';
  import { calm } from '../../ui/fold';
  import { wrapTab } from '../../ui/tabWrap';
  import { burst } from '../../ui/burst';
  import { api, ApiErr, type ChannelFeedPost } from '../../lib/api';
  import { t, type Key } from '../../lib/i18n/index.svelte';
  import { close, hideChrome, removeOverlay, say, type Overlay } from '../../lib/state/ui.svelte';
  import { KB_EASE, KB_MS } from '../../lib/state/keyboard.svelte';
  import { channel, feedKeys, loadChannel, pages, touched, updateChannelPosts } from '../../lib/state/channel.svelte';
  import { unsent } from '../../lib/state/channelActions.svelte';
  import { count } from '../../lib/stats';
  import { askReplies } from '../../lib/state/going';
  import { haptic } from '../../lib/tg';
  import { nowTs } from '../../lib/time';
  import { land, pace, refused, stand, unstand, type Editing, type Pic } from './shared.svelte';
  import { ride } from './ride.svelte';
  import { forgetCard, loadSubjects, subj } from '../../lib/state/subjects.svelte';
  import Field, { type Message } from './Field.svelte';

  let { overlay, draft }: { overlay: Overlay; draft?: Draft } = $props();
  const d = untrack(() => draft), edit = d?.edit, topic = d?.topic ?? null;
  const key = edit ? `e:${editKey(edit)}` : topic ?? 0; // the draft's
  // a build ('mc'): its coordinates over the words, typed or pasted from the game (which names the world too)
  const build = !edit && topic === BUILD;
  if (build && d?.spot) { place.text = spotText(d.spot); place.world = d.spot.world; }
  const read = $derived(build ? readSpot(place.text) : null);
  const subject = $derived(topic?.startsWith('sj:') ? subj.all?.subjects.find((s) => s.id === topic.slice(3)) : null);
  const prefix = $derived(edit?.head ?? (build && read ? `${headOf({ ...read, world: place.world })}\n\n`
    : d?.prefix ?? (subject ? `\u{1f4da} ${subject.names.ru || Object.values(subject.names)[0]}\n\n` : '')));
  $effect(() => { const w = read?.world; if (w) untrack(() => { place.world = w; }); });
  let root: HTMLElement, bar: HTMLElement;
  let field = $state<Field>();
  let shown = $state(false);
  let gone = false, sent = false, typed = false;
  // up: the keyboard has stood under this window; waiting: the photo picker has the screen (and took the keyboard)
  const lift = ride();
  let up = false, waiting = false;
  $effect(() => {
    if (lift.h > 0) { up = true; waiting = false; }
    else if (up && !waiting) untrack(() => close(overlay.id, false)); // the keyboard put away: the window with it
  });

  // the pace (when I may post again) and how many masks were ever lifted: asked once the field is up
  let revealed = $state<number | null>(null), clock = $state(nowTs());
  const wait = $derived(pace.next && pace.next > clock ? Math.ceil((pace.next - clock) / 60) : 0);

  onMount(() => {
    const undo = hideChrome(true);
    if (!edit && field) live = { key, field };
    if (!d?.why) count(edit ? 'edit.open' : 'post.open');
    void bar.offsetHeight; // it starts under the screen's end: the rise is a transition from there
    shown = true;
    const wrap = (e: KeyboardEvent) => wrapTab(e, root);
    root.addEventListener('keydown', wrap);
    if (edit?.comment) return undo;
    api.channelRevealed().then((r) => { revealed = r.revealed; pace.next = r.next; }).catch(() => {});
    const tick = setInterval(() => { clock = nowTs(); }, 10_000);
    return () => { clearInterval(tick); undo(); if (live?.field === field) live = null; };
  });
  function leave() {
    if (gone) return;
    gone = true;
    if (live?.field === field) live = null;
    if (!sent && !edit && typed) count('post.drop');
    const at = document.activeElement as HTMLElement | null;
    if (at && root.contains(at)) at.blur(); // the keyboard goes, and the card with it
    shown = false;
    setTimeout(() => removeOverlay(overlay.id), calm() ? 0 : KB_MS + 30);
  }
  $effect(() => { if (overlay.closing) untrack(leave); });
  $effect(() => { overlay.title = t(edit?.comment ? 'fct.editTitle' : edit ? 'fc.editTitle' : 'fc.new'); overlay.icon = SquarePen; }); // the capsule names the screen

  function reason(e: unknown, polling: boolean): string {
    if (!(e instanceof ApiErr)) return t('common.error');
    if (e.message === 'polls') return t('fc.pollSlow');
    if (e.message === 'poll') return t('fc.pollInvalid');
    if (polling && (e.message === 'noise' || e.message === 'ad')) return t('fc.pollRefused');
    const why: Record<string, Key> = { long: 'fc.long', links: 'fc.links', signature: 'fc.signature', short: 'fc.short', duplicate: 'fc.dup',
      noise: 'fc.editNoise', ad: 'fc.editAd', same: 'fc.editSame', photos: 'fc.editPhotos', editing: 'fc.editBusy', edit_refused: 'fct.editRefused' };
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
    const spot = build && read ? { x: read.x, y: read.y, z: read.z, world: place.world } : null; // never null for a build: the field waits for it (needs)
    const temp = stand(spot ? `${headOf(spot)}\n\n${m.body}` : prefix + m.body, m.anon, false, photos, m.poll, spot ? BUILD : topic, m.org);
    if (spot) { place.text = ''; place.world = 'overworld'; }
    close(overlay.id, false);
    let again = false;
    const back = (why?: string) => compose({ body: m.body, anon: m.anon, org: m.org, photos, topic, prefix, spot: spot ?? undefined, poll: m.poll, why });
    const go = async () => {
      try {
        const p = await api.newChannelPost(m.body, m.anon, photos.map((x) => x.id!), topic, m.poll, again, spot, m.org?.id);
        count('do.forum'); count('post.sent');
        if (p.status === 'live') askReplies('post');
        const photo = p.status === 'held' && m.anon && photos.length > 0;
        land(temp, p, p.status === 'held' && (!!p.ai || photo || !!m.poll), photo ? { kind: 'photo', explain: null } : undefined);
        if (topic?.startsWith('sj:')) { forgetCard(topic.slice(3)); void loadSubjects(true); }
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
    const was = e.comment ? undefined : feedKeys().map((k) => pages[k]?.posts?.find((x) => x.id === e.id)).find(Boolean);
    const back = (extra: Partial<ChannelFeedPost> = {}) => { if (was) updateChannelPosts((posts) => posts.map((x) => (x.id === e.id ? { ...was, ...extra } : x))); };
    if (!e.comment) updateChannelPosts((posts) => posts.map((x) => (x.id === e.id ? { ...x, body: (e.head ?? '') + m.body, photos, edited: true, edit: undefined } : x)));
    close(overlay.id, false);
    try {
      if (e.comment) {
        await e.comment.save(m.body);
        haptic.ok(); say(t('fct.editSaved'), 'raising_hands_3d_default');
        return;
      }
      const r = await api.editChannelPost(e.id, m.body, photos.map((x) => x.id!));
      touched(); count('edit.saved');
      if (r.state === 'done') { haptic.ok(); say(t('fc.editedSay'), 'raising_hands_3d_default'); }
      else if (r.state === 'held') { back({ edit: 'held' }); say(t('fc.editHeldSay'), 'thinking_face_3d'); }
      else back();
    } catch (err) {
      back(); haptic.error(); count('edit.fail');
      if (err instanceof ApiErr && err.code === 'not_found') { say(t(e.comment ? 'fct.gone' : 'fc.gone'), 'thinking_face_3d'); return; }
      if (e.comment && !e.comment.active()) { // the thread is no longer on top: the words wait in the edit's draft
        kept.add(key, { text: m.body, anon: m.anon, secret: false, shots: [], poll: null, org: m.org });
        say(reason(err, false), 'thinking_face_3d'); return;
      }
      const quiet = !e.comment && paced(err);
      compose({ body: m.body, anon: m.anon, org: m.org, photos, edit: e, why: quiet ? undefined : reason(err, false) });
    }
  }
</script>

<div class="write" class:shown role="dialog" aria-modal="true" aria-label={t(edit?.comment ? 'fct.editTitle' : edit ? 'fc.editTitle' : 'fc.new')} bind:this={root} style:--kb="{lift.h}px" style:--kb-ms="{KB_MS}ms" style:--kb-ease={KB_EASE}>
  <button class="scrim" aria-label={t('common.close')} tabindex="-1" onclick={() => close(overlay.id, true)}></button>
  <div class="bar" bind:this={bar} {@attach lift.on}>
    <Field {prefix} bind:this={field} mode="post" id={key} start={d} as={edit ? (d?.anon ? 'mask' : 'me') : undefined} {revealed} onbrowse={() => { waiting = true; }}
           held={!edit?.comment && wait ? t('fc.wait', { n: wait }) : null} top={build ? at : undefined} ph={build ? fw('forumb.mc.words') : topic?.startsWith('sj:') ? t('rq.ph') : undefined} needs={build && !read ? fw('forumb.mc.spotHint') : null} onsend={send} ontyped={() => { typed = true; if (!edit && !d?.why) count('post.typed'); }} autofocus />
  </div>
</div>

<!-- a build's place: one line for the three numbers (a paste from the game fills it whole, the world too) and the
     three worlds under it, one tap each -->
{#snippet at()}
  <div class="at">
    <label class="xyz">
      <MapPin size={18} aria-hidden="true" />
      <input type="text" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="120" enterkeyhint="next" bind:value={place.text} placeholder="X Y Z" aria-label={fw('forumb.mc.spot')}
             aria-invalid={!!place.text.trim() && !read} onkeydown={(e) => { if (e.key === 'Enter') { e.preventDefault(); field?.focus(); } }} />
    </label>
    <div class="worlds" role="radiogroup" aria-label={fw('forumb.mc.world')}>
      {#each WORLDS as w (w)}
        <button role="radio" aria-checked={place.world === w} class:on={place.world === w} onclick={() => { haptic.select(); place.world = w; }}>{fw(`forumb.mc.${w}`)}</button>
      {/each}
    </div>
  </div>
{/snippet}

<style>
  .write { position: fixed; inset: 0; bottom: auto; height: var(--app-h, 100%); z-index: var(--z-sheet); overflow: hidden; overflow: clip; }
  :global(:root[data-web='']) .write { bottom: 0; height: auto; }
  /* one clock and one curve for the whole window: the keyboard's (--kb-ms, --kb-ease). On a quicker curve the card
     dived under the keyboard and was gone while the keyboard was still half up */
  .scrim { position: absolute; inset: 0; width: 100%; padding: 0; border: 0; border-radius: 0; background: var(--scrim); opacity: 0; transition: opacity var(--kb-ms) var(--kb-ease); }
  .shown .scrim { opacity: 1; }
  /* The card stands on the keyboard: one transform says where, from under the screen's end (not shown) to 8 px over
     the keyboard, or to a floating bar's foot where there is none. Nothing else places it: a bottom that followed the
     home bar's safe area jumped when Telegram dropped that area under the keyboard. */
  .bar { position: absolute; left: var(--s-2); right: var(--s-2); bottom: 0; transform: translate3d(0, calc(100% + var(--s-6)), 0); transition: transform var(--kb-ms) var(--kb-ease); }
  .shown .bar { transform: translate3d(0, calc(-1 * max(var(--kb) + 8px, var(--float-bottom))), 0); }
  /* a build's place: a quiet line in the card, the numbers in even digits; the worlds as the poll's days are picked */
  .at { flex: none; display: grid; gap: var(--s-2); }
  .xyz { display: flex; align-items: center; gap: var(--s-2); height: var(--tap); padding: 0 var(--s-3); border-radius: var(--r-s); background: var(--fill); color: var(--text-2); }
  .xyz:focus-within { box-shadow: inset 0 0 0 1.5px var(--text); }
  .xyz input { flex: 1; min-width: 0; height: 100%; padding: 0; border: 0; outline: 0; background: none; color: var(--text); font: 600 var(--fs-row)/1.3 var(--font-text); font-variant-numeric: tabular-nums; }
  .xyz input::placeholder { color: var(--text-3); font-weight: 450; }
  .xyz input[aria-invalid='true'] { color: var(--danger-text); }
  .worlds { display: flex; gap: var(--s-2); }
  .worlds button { position: relative; flex: none; height: 32px; padding: 0 var(--s-3); border: 0; border-radius: var(--r-full); background: var(--fill); color: var(--text-2); font: var(--type-label); }
  .worlds button::after { content: ''; position: absolute; inset: -6px 0; }
  .worlds button.on { background: var(--text); color: var(--bg); }
  @media (min-width: 800px) { .bar { width: min(100% - 32px, 600px); margin-inline: auto; left: 0; right: 0; } }
  @media (prefers-reduced-motion: reduce) { .bar, .scrim { transition-duration: 1ms; } }
</style>
