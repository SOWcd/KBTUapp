<script lang="ts">
  // The students' assistant (server logic/assistant.py: "where is my dean's office?" and the app knows
  // the school, the year, the timetable, the campus, what's on). Suggestions to start, the answer with up to
  // three buttons (a room or the whole map, an event, a club, my classes, a Settings page, the Gallery, the news, a tab,
  // my tickets, friends, awards, the subjects, a new forum post, my club's Studio or a new event there), checked by the
  // server against what it told the model; a button only opens a screen. It takes the whole screen (Back alone leaves it);
  // its bar is the one floating glass piece: what it is (the ⓘ, the facts on a tap), the field, the mic (voice into
  // text on our own server after my own yes, server assistant.VOICE_YES; nothing of the recording is kept), send.
  // Under an answer 👍/👎 (a 👎 sends that one question and answer, no name, to the team, on my own yes);
  // when the server sees distress, its fixed help card with the helplines (nothing of
  // it is kept or sent by us; the student calls or writes themselves). When KRI didn't know, "Ask a person" (ASK): the
  // help desk's composer with the question in it, sent only on the student's tap.
  // It reads as a chat: my question is my own message on the right, the answer plain words on the left, and while the
  // answer is being written a small turning ball waits in its place.
  // Black and white: its one object is the folded particle ribbon (Particles), the colour stays in the content.
  import { untrack } from 'svelte';
  import Navigation from '@lucide/svelte/icons/navigation';
  import { eventPlace } from '../../lib/map';
  import MapIcon from '@lucide/svelte/icons/map';
  import Info from '@lucide/svelte/icons/info';
  import Mic from '@lucide/svelte/icons/mic';
  import Check from '@lucide/svelte/icons/check';
  import Ticket from '@lucide/svelte/icons/ticket';
  import UserRound from '@lucide/svelte/icons/user-round';
  import Trophy from '@lucide/svelte/icons/trophy';
  import BookOpen from '@lucide/svelte/icons/book-open';
  import SquarePen from '@lucide/svelte/icons/square-pen';
  import LayoutDashboard from '@lucide/svelte/icons/layout-dashboard';
  import CalendarPlus from '@lucide/svelte/icons/calendar-plus';
  import { TAB_ICON } from '../../ui/icons';
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import Users from '@lucide/svelte/icons/users';
  import CalendarClock from '@lucide/svelte/icons/calendar-clock';
  import Settings from '@lucide/svelte/icons/settings';
  import Images from '@lucide/svelte/icons/images';
  import Newspaper from '@lucide/svelte/icons/newspaper';
  import MessageCircleQuestion from '@lucide/svelte/icons/message-circle-question-mark';
  import ThumbsUp from '@lucide/svelte/icons/thumbs-up';
  import ThumbsDown from '@lucide/svelte/icons/thumbs-down';
  import Phone from '@lucide/svelte/icons/phone';
  import HeartHandshake from '@lucide/svelte/icons/heart-handshake';
  import { api, ApiErr } from '../../lib/api';
  import { say, close, goTab, overlays, toTickets, type Overlay, type Tab } from '../../lib/state/ui.svelte';
  import { sheets, takeIris } from '../../lib/state/sheets';
  import { data, eventById } from '../../lib/state/data.svelte';
  import { conversation, rememberConversation, supportOffered, type AskCtx, type Turn } from '../../lib/state/assistant.svelte';
  import { answer } from '../../lib/answer';
  import RotateCw from '@lucide/svelte/icons/rotate-cw';
  import { session, asStudent } from '../../lib/state/session.svelte';
  import type { AssistAction } from '../../lib/api/types';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic, openLink } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { PSYCHOLOGIST } from '../../lib/academic';
  import Sheet from '../../ui/Sheet.svelte';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import Prompt from '../../ds/Button.svelte';
  import { calm } from '../../ui/fold';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Composer from '../../ui/Composer.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Particles from './Particles.svelte';
  import './orb';
  import { rise } from '../../ui/rise';
  import { keyboard as kbd } from '../../lib/state/keyboard.svelte';
  import { resting, rest, setKriGoogle } from '../../lib/kriGoogle';

  // ctx: opened from a card's "Ask AI" (an event, a club); another card, or none, starts a fresh conversation
  let { overlay, ctx, focus = false, keyboard, opener }: { overlay: Overlay; ctx?: AskCtx; focus?: boolean; keyboard?: HTMLInputElement | null; opener?: HTMLElement | null } = $props();
  // focus (a fresh one): the keyboard comes up with it, App's stand-in held it from the tap; a conversation to read: down
  const chat = untrack(() => conversation(ctx));
  $effect(() => {
    if (!overlay.closing && !overlays.some((o) => o.id > overlay.id && !o.closing)) rememberConversation(chat);
  });
  let born = $state(untrack(() => chat.turns.length)); // what was said before this opening stands still; only the new comes in
  function retry(i: number) {
    const q = chat.turns[i].q;
    if (!q || busy) return;
    chat.turns.splice(i - 1, 2); born = Math.min(born, i - 1);
    void ask(q);
  }
  const first = $derived((session.me?.student?.firstName || session.me?.tg.firstName || '').trim());
  const hello = $derived(t('as.hello', { name: '\n' }).split('\n')); // the words round the name: it is set in its own weight
  let draft = $state(untrack(() => keyboard?.value ?? ''));
  const busy = $derived(chat.busy);
  let list = $state<HTMLDivElement>();
  const covered = $derived(overlays.some((o) => o.id > overlay.id && !o.closing)); // pause the artwork under another sheet
  // Three questions to start from. Anywhere: out of what students really ask (the anonymous topics the server counts),
  // the next three at each opening, so it is never the same list twice in a row. From a card: that card's own.
  const POOL = ['as.s2', 'as.s1', 'as.s3', 'as.s5', 'as.s4', 'as.s6', 'as.s7', 'as.s8'] as const;
  const turn = untrack(() => {
    try { const n = Number(localStorage.getItem('kri.sug')) || 0; localStorage.setItem('kri.sug', String(n + 1)); return n; } catch { return 0; }
  });
  const SUGGEST = $derived(chat.ctx?.kind === 'event' ? ['as.e1', 'as.e2', 'as.e3'] as const
    : chat.ctx?.kind === 'club' ? ['as.c1', 'as.c2'] as const : [0, 1, 2].map((i) => POOL[(turn * 3 + i) % POOL.length]));
  const pick = (k: (typeof POOL)[number] | 'as.e1' | 'as.e2' | 'as.e3' | 'as.c1' | 'as.c2') => { haptic.tap(); void ask(t(k)); };
  let info = $state(false); // the ⓘ: what KRI is and what is kept, one line over the bar

  // ---- voice: tap the mic, speak (30 s at most), tap again; the words land in the field to read before sending
  const canHear = typeof MediaRecorder !== 'undefined' && !!navigator.mediaDevices?.getUserMedia;
  let rec = $state<MediaRecorder | null>(null), hearing = $state(false);
  let starting = false, gone = false; // a second tap while the phone asks; the sheet closed while it asked
  async function mic() {
    if (rec) { rec.stop(); return; }
    const me = session.me;
    if (!me || hearing || starting) return;
    haptic.tap(); starting = true;
    try { await listen(me); } finally { starting = false; }
  }
  async function listen(me: NonNullable<typeof session.me>) {
    // my own yes first, before the phone is asked for its microphone
    const yes = !me.kriVoice;
    if (yes && !(await sheets.ask({ title: t('kri.vT'), text: t('kri.vText'), ok: t('kri.gOn'), cancel: t('common.cancel') })) || gone) return;
    let stream: MediaStream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { haptic.error(); say(t('as.micNo'), 'warning_3d'); return; }
    if (gone) { stream.getTracks().forEach((x) => x.stop()); return; }
    const parts: Blob[] = [], r = new MediaRecorder(stream, { audioBitsPerSecond: 32000 });
    const stop = setTimeout(() => r.stop(), 30_000);
    r.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
    r.onstop = async () => {
      clearTimeout(stop); stream.getTracks().forEach((x) => x.stop());
      if (rec !== r) return; // the sheet closed mid-word: nothing is sent
      rec = null; hearing = true;
      try {
        const { text } = await api.kriVoice(new Blob(parts, { type: r.mimeType }), yes);
        me.kriVoice = true;
        if (text) { draft = (draft.trim() + ' ' + text).trim().slice(0, 300); haptic.soft(); }
        else say(t('as.heard0'), 'warning_3d');
      } catch (e) {
        haptic.error();
        if (e instanceof ApiErr && e.message === 'voice_consent') me.kriVoice = false; // taken back elsewhere: the next tap asks again
        say(t(e instanceof ApiErr && e.code === 'bad_input' ? 'as.heard0' : e instanceof ApiErr && e.code === 'unavailable' ? 'as.busy' : 'common.error'), 'warning_3d');
      } finally { hearing = false; }
    };
    rec = r; r.start();
  }
  // closed while recording: the microphone goes off, the recording is dropped
  $effect(() => () => { const r = untrack(() => rec); gone = true; rec = null; r?.stop(); });
  // Gemini's card (lib/kriGoogle.ts): one quiet question on the empty opening of a student who hasn't answered, over
  // the field. "Turn on": the yes at once; "Not now": rests 30 days on this phone
  const offer = untrack(() => session.me?.kriGoogle === false && !resting());
  let later = $state(false);
  const asking = $derived(offer && session.me?.kriGoogle === false && !later);
  function gemini(on: boolean) {
    if (on) void setKriGoogle(true);
    else { haptic.tap(); rest(); later = true; }
  }
  // Sheet supplies the scroll room and moves the composer as the keyboard rises.
  // Scroll only for a conversation. A fresh welcome always opens at its top.
  $effect(() => {
    const length = chat.turns.length;
    if (!length || !list) return;
    const behavior = length > born && !calm() ? 'smooth' : 'auto';
    const timer = setTimeout(() => list?.lastElementChild?.scrollIntoView({ block: 'end', behavior }), 30);
    return () => clearTimeout(timer);
  });

  async function ask(q: string) {
    q = q.trim();
    if (!q || busy) return;
    const history = chat.turns.filter((m) => m.text).slice(-6).map(({ role, text }) => ({ role, text }));
    chat.turns.push({ role: 'user', text: q });
    draft = ''; chat.busy = true;
    try {
      const a = await api.assistant(q, history, chat.ctx ? { kind: chat.ctx.kind, id: chat.ctx.id } : undefined, supportOffered(chat));
      chat.turns.push({ role: 'assistant', ...a, q });
      haptic.soft(); count('do.kri');
    } catch (e) {
      const why = e instanceof ApiErr ? e.code : '';
      chat.turns.push({ role: 'assistant', text: t(why === 'rate_limited' ? 'as.limit' : why === 'unavailable' ? 'as.busy' : why === 'forbidden' ? 'as.consent' : 'common.error'),
        q, err: why !== 'rate_limited' && why !== 'forbidden' });
      haptic.error();
      if (why === 'forbidden') sheets.consent(); // the new policy first: here it is
    } finally { chat.busy = false; }
  }
  // labels from our own strings and store, never the model's words
  const SET = { school: 'look.school', course: 'pd.course', notify: 'me.notifications' } as const;
  const mine = (id: number) => session.me?.memberships.find((m) => m.org.id === id)?.org.name ?? t('as.club');
  const PLAIN = { timetable: 'list.classes', gallery: 'gallery.title', ask: 'ask.button', news: 'page.news', afisha: 'tab.afisha', forum: 'tab.forum',
    clubs: 'page.clubs', profile: 'tab.profile', tickets: 'as.tickets', friends: 'page.friends', awards: 'page.awards', subjects: 'sj.title', post: 'as.post' } as const;
  const label = (a: AssistAction) => a.type === 'map' ? (a.room ? t('as.onMap', { room: a.room }) : t('as.map'))
    : a.type === 'event' ? eventById(a.id)?.title ?? t('as.event') : a.type === 'route' ? t('event.route')
    : a.type === 'club' ? [...data.orgs, ...data.small].find((o) => o.id === a.id)?.name ?? t('as.club')
    : a.type === 'studio' ? t('as.studio', { name: mine(a.id) }) : a.type === 'new_event' ? t('as.newEvent', { name: mine(a.id) })
    : a.type === 'settings' ? t(SET[a.kind]) : t(PLAIN[a.type]);
  const ICON = { map: MapIcon, event: CalendarDays, club: Users, timetable: CalendarClock, settings: Settings, gallery: Images, news: Newspaper, ask: MessageCircleQuestion,
    afisha: TAB_ICON.afisha, forum: TAB_ICON.forum, clubs: TAB_ICON.club, profile: TAB_ICON.profile, tickets: Ticket, friends: UserRound, awards: Trophy,
    subjects: BookOpen, post: SquarePen, studio: LayoutDashboard, new_event: CalendarPlus, route: Navigation };
  // an off-campus event's way there: its 2GIS link, or 2GIS's search for its typed address (the event page's own rule)
  const gisOf = (id: number) => {
    const e = eventById(id), place = e && !e.online ? eventPlace(e.place, e.placeUrl) : null;
    return place && 'url' in place ? place.url : null;
  };
  const shown = (a: AssistAction) => {
    if (a.type === 'club' && chat.ctx?.kind === 'club' && a.id === chat.ctx.id) return false;
    return a.type !== 'route' || !!gisOf(a.id);
  };
  /** a tab: every sheet over the tabs goes (this one and the card it was asked from), the tab shows (the screens below
   *  are the app's own openers) */
  function tab(k: Tab) { for (const o of overlays) close(o.id, false); goTab(k); }
  function go(a: AssistAction, q?: string) {
    if (a.type === 'route') { const u = gisOf(a.id); if (u) openLink(u); }
    else if (a.type === 'map') sheets.map(a.room);
    else if (a.type === 'event') sheets.event(a.id);
    else if (a.type === 'club') sheets.club(a.id);
    else if (a.type === 'settings') sheets.settings(a.kind);
    else if (a.type === 'timetable') sheets.week();
    else if (a.type === 'gallery') sheets.gallery();
    else if (a.type === 'ask') sheets.askHuman(q);
    else if (a.type === 'news') sheets.news();
    else if (a.type === 'afisha') tab('afisha');
    else if (a.type === 'tickets') { tab('afisha'); toTickets.fn?.(); } // Afisha drops its search, its ticket in view (List.svelte)
    else if (a.type === 'forum' || a.type === 'profile') tab(a.type);
    else if (a.type === 'clubs') tab('club');
    else if (a.type === 'friends') sheets.friends();
    else if (a.type === 'awards') sheets.awards();
    else if (a.type === 'subjects') sheets.subjects();
    else if (a.type === 'studio') { tab('club'); sheets.studio(a.id); } // as App's toClub
    else if (a.type === 'new_event') sheets.editor(a.id);
    else { tab('forum'); void write(); }
  }
  // the forum's + (Channel.svelte write): KBTU-confirmed students write, the rest sign in first
  async function write() {
    const { compose } = await import('../forum/ChannelCompose.svelte');
    const me = session.me;
    if (!me?.student) asStudent(() => compose());
    else if (me.student.manual) sheets.login();
    else compose();
  }
  // opening with the keyboard: the plain rise. The iris holds the sheet in place while the keyboard resizes it under
  // the circle, and the whole opening stutters on a phone; dropped here before Sheet takes it
  // svelte-ignore state_referenced_locally
  if (focus) takeIris();
  // svelte-ignore state_referenced_locally
  const door = focus ? undefined : rise();
  // optimistic: the tap shows at once; a failed call quietly takes it back
  // the first 👎 asks whether its words may be sent; closed without an answer: only counted, asked again next time
  async function vote(m: Turn, v: 'up' | 'down') {
    if (m.vote || !m.mark) return;
    m.vote = v;
    const me = session.me;
    let send: boolean | null = null;
    if (v === 'down' && me && me.kriDislike == null) {
      send = await sheets.choose({ title: t('kri.dT'), text: t('kri.dText'), ok: t('kri.dOk'), cancel: t('kri.dNo') });
    }
    const choice = send === null ? {} : { consent: 'kri-d1' as const, send };
    api.assistantVote(m.mark, v, v === 'down' ? { pair: m.pair, q: m.q, a: m.text, ...choice } : {})
      .then((r) => {
        if (me && send !== null) me.kriDislike = send;
        if (r.sent) say(t('as.sent'), 'raising_hands_3d_default'); // only once it is stored (past the day's cap only the vote counts)
      })
      .catch((e) => { if (!(e instanceof ApiErr && e.code === 'conflict')) m.vote = undefined; }); // conflict: counted already
  }

</script>

<!-- The ground stays opaque and catches taps until Sheet removes this overlay, including its entrance and exit. -->
{#if !door}<div class="ground" aria-hidden="true"></div>{/if}
<Sheet {overlay} {opener} {door} icon={Sparkles} full shut glassfoot title={t('as.title')}>
  <div class="list" class:welcome={!chat.turns.length} style:--kb="{kbd.h}px" bind:this={list}>
    {#if !chat.turns.length}
      <div class="exhibit ds" class:writing={kbd.h > 0}>
        <div class="stage">
          <div class="sculpture" data-iris-to>
            <Particles size={256} energy={rec || hearing ? 1 : draft.trim() ? 0.5 : 0} hold={covered || overlay.closing} />
          </div>
        </div>
        <h2 class="greeting clamp-2">{#if chat.ctx}{t('as.about', { title: chat.ctx.title })}{:else}{hello[0]}{first ? ', ' : ''}<b>{first}</b>{hello[1]}{/if}</h2>
      </div>
      {#if kbd.h === 0}
        <div class="suggestions ds">
          {#each SUGGEST as k (k)}
            <Prompt onclick={() => pick(k)}>{t(k)}</Prompt>
          {/each}
        </div>
      {/if}
      {#if asking}
        <div class="gem">
          <p class="gt">{t('kri.gT')}</p>
          <p class="gx">{t('kri.gText')}</p>
          <div class="btns gb">
            <Button kind="primary" size="s" full onclick={() => gemini(true)}>{t('kri.gOn')}</Button>
            <Button kind="secondary" size="s" full onclick={() => gemini(false)}>{t('kri.gLater')}</Button>
          </div>
        </div>
      {/if}
    {:else if chat.ctx}
      <!-- engine: ui/Tag could truncate a long label with "…" (an event's title); till then this label is local -->
      <p class="ctx"><Sparkles size={13} strokeWidth={2.2} /><span class="ellipsis">{chat.ctx.title}</span></p>
    {/if}
    {#each chat.turns as m, i (i)}
      {#if m.role === 'user'}
        <p class={['q ds selectable', { new: i >= born }]}>{m.text}</p>
      {:else if m.text}
        {@const p = answer(m.text)}
        <div class={['ans', { new: i >= born, err: m.err != null }]}>
          <!-- the answer in the first line, a fact a line, its emoji hanging beside it -->
          <div class="say ds selectable">
            {#each p.lines as l, k (k)}<p>{#if l.e}<span class="em">{l.e}</span>{/if}<span>{l.t}</span></p>{/each}
          </div>
          {#if (m.mark && !m.care) || p.source}
            <!-- the source and 👍/👎 on one line, right under the words they are about -->
            <div class="meta">
              <p class="src selectable">{p.source}</p>
              {#if m.mark && !m.care}
                <IconButton kind="plain" size="s" icon={ThumbsUp} label={t('as.good')} on={m.vote === 'up'} disabled={!!m.vote} onclick={() => vote(m, 'up')} />
                <IconButton kind="plain" size="s" icon={ThumbsDown} label={t('as.bad')} on={m.vote === 'down'} disabled={!!m.vote} onclick={() => vote(m, 'down')} />
              {/if}
            </div>
          {/if}
          {#if m.actions?.some(shown) || m.err}
            <!-- the answer's buttons as plain rows: › opens a screen here, ↗ leaves the app (2GIS); a failed call: once more -->
              <div class="acts"><Group>
                {#each (m.actions ?? []).filter(shown) as a, k (k)}
                  <Row dense icon={ICON[a.type]} title={label(a)} accessory={a.type === 'route' ? 'external' : 'chevron'} onclick={() => go(a, m.q)} />
                {/each}
                {#if m.err}<Row dense icon={RotateCw} title={t('common.retry')} tone="action" onclick={() => retry(i)} />{/if}
              </Group></div>
          {/if}
        </div>
      {/if}
      {#if m.care && m.help}
        <div class="help" class:new={i >= born}>
          <p class="selectable">{m.help}</p>
          <!-- ponytail: a tel: link; Telegram's openLink takes http(s) only. If a client won't dial, the number is in the text above -->
          <!-- engine: Button href (a link drawn as a primary Button); till then this one link is styled here -->
          <a class="first" href="tel:150" onclick={() => haptic.tap()}><Phone size={17} />{t('as.call150')}</a>
          <Group>
            <Row icon={HeartHandshake} title={t('as.psych')} accessory={session.me?.psych ? 'chevron' : 'external'} onclick={() => (session.me?.psych ? sheets.psych() : openLink(PSYCHOLOGIST))} />
          </Group>
        </div>
      {/if}
    {/each}
    {#if busy}
      <div class="think" role="status">
        <span class="ball" aria-hidden="true"><i></i></span>
        <span>{t('as.thinking')}</span>
      </div>
    {/if}
  </div>

  {#snippet footer()}
    <div class="dock">
      {#if info}<p class="note" id="kri-note">{t('as.note')}</p>{/if}
      <Composer bind:value={draft} placeholder={t(rec ? 'as.listen' : 'as.ph')} maxlength={300} sending={busy} label={t('cm.send')} onsend={() => ask(draft)} glass {focus}>
        {#snippet lead()}<IconButton kind="plain" size="s" icon={Info} label={t('as.info')} on={info} onclick={() => { haptic.tap(); info = !info; }} />{/snippet}
        {#snippet tools()}
          {#if canHear && session.me?.kriVoice != null}<IconButton kind={rec ? 'filled' : 'plain'} size="s" icon={rec ? Check : Mic} label={t(rec ? 'as.stop' : 'as.mic')} loading={hearing} onclick={mic} />{/if}
        {/snippet}
      </Composer>
    </div>
  {/snippet}
</Sheet>

<style>
  .ground { position: absolute; inset: 0; z-index: var(--z-sheet); background: var(--bg); }
  .list, .dock { width: 100%; max-width: 560px; margin-inline: auto; }
  .list { display: flex; flex-direction: column; gap: var(--s-3); min-height: 100%; padding-block: var(--s-2); }
  .welcome { height: calc(100% - var(--kb)); min-height: min-content; padding-block: 0; }

  .exhibit { flex: 1 0 0px; display: flex; flex-direction: column; align-items: center; justify-content: center;
    gap: var(--space-2); padding-block: var(--space-3); }
  .stage { position: relative; display: flex; justify-content: center; width: 100%; flex: 1 1 0px; min-height: 72px; max-height: 256px; }
  .sculpture { position: absolute; top: 0; height: 100%; aspect-ratio: 1; max-width: 100%; }
  .writing .stage { max-height: 124px; min-height: 52px; }
  .greeting { flex: none; max-width: 100%; text-align: center; text-wrap: balance; overflow-wrap: anywhere;
    font: var(--type-display); letter-spacing: var(--tracking-display); color: var(--color-text-1); }
  .greeting:has(b) { font-weight: var(--fw-light); }
  .greeting b { font-weight: 600; }

  .suggestions { flex: none; display: flex; overflow-x: auto; gap: var(--space-2); overscroll-behavior-x: contain;
    margin-inline: calc(-1 * var(--gutter)); padding: var(--space-1) var(--gutter); scrollbar-width: none;
    scroll-snap-type: x proximity; scroll-padding-inline: var(--gutter); }
  .suggestions::-webkit-scrollbar { display: none; }
  .suggestions > :global(button) { flex: none; scroll-snap-align: start; }

  .ctx { align-self: center; display: inline-flex; align-items: center; gap: 6px; max-width: 86%; height: 28px; padding: 0 12px; border-radius: var(--r-full);
    background: var(--fill); color: var(--text-2); font: 600 var(--fs-cap)/1 var(--font-text); }
  @keyframes arrive { from { opacity: 0; transform: translateY(5px); } }
  .new, .think { animation: arrive var(--t-base) var(--ease) backwards; }
  /* my message: a quiet bubble on my side, its corner by the field it left tighter */
  @keyframes send { from { opacity: 0; transform: translateY(14px) scale(0.92); } }
  .q { align-self: flex-end; max-width: 84%; padding: 9px 14px; border-radius: var(--r-l) var(--r-l) var(--r-xs) var(--r-l);
    background: var(--color-fill-2); font: var(--type-body); color: var(--color-text-1);
    white-space: pre-wrap; overflow-wrap: anywhere; text-wrap: pretty; transform-origin: 100% 100%; }
  .q.new { animation-name: send; }
  .ans ~ .q, .help + .q { margin-top: var(--s-4); }
  .ans { display: flex; flex-direction: column; padding-inline: var(--s-1); }
  .err { color: var(--text-2); }
  .say { display: flex; flex-direction: column; gap: var(--space-2); }
  .say p { display: flex; gap: var(--space-2); font: var(--type-body); overflow-wrap: anywhere; }
  .say p > span:last-child { flex: 1; min-width: 0; }
  .say p:first-child:not(:only-child) { font: var(--type-body-strong); }
  .em { flex: none; width: 20px; text-align: center; }
  .meta { display: flex; align-items: center; min-height: 36px; margin: 2px -6px 0 0; --plain-ink: var(--text-3); }
  .meta :global(.btn[aria-pressed='true']) { color: var(--text); opacity: 1; }
  .src { flex: 1; min-width: 0; padding-right: var(--s-2); font: 450 var(--fs-cap)/1.3 var(--font-text); color: var(--text-3); overflow-wrap: anywhere; }
  .acts { margin: var(--s-2) calc(-1 * var(--s-1)) 0; }
  .help { display: flex; flex-direction: column; gap: var(--s-2); }
  .help p { padding: 0 var(--s-1) var(--s-1); font: 450 var(--fs-body)/1.45 var(--font-text); white-space: pre-wrap; overflow-wrap: anywhere; }
  /* the one call: the app's primary, the calm ink capsule */
  .first { display: flex; align-items: center; justify-content: center; gap: var(--s-2); height: var(--ctl-m); padding: 0 var(--s-5); border-radius: var(--r-full);
    background: var(--text); color: var(--bg); font: 600 var(--fs-body)/1 var(--font-text); text-decoration: none; }
  .first:active { opacity: 0.8; }
  .think { display: flex; align-items: center; gap: var(--s-2); padding-inline: var(--s-1);
    font: var(--type-sub); color: var(--text-2); }
  .think { min-height: 36px; }
  /* the answer on its way: a small ball in the answer's place, lit from the top left, a shade turning inside it as it
     breathes (transform alone; the shade stays inside the ball) */
  @keyframes breathe { from { transform: scale(0.82); } to { transform: scale(1); } }
  @keyframes turn { to { transform: rotate(1turn); } }
  .ball { position: relative; flex: none; width: 22px; height: 22px; margin: 0 var(--s-1); border-radius: 50%; overflow: hidden; background: var(--text);
    animation: breathe 700ms ease-in-out infinite alternate; }
  .ball::after { content: ''; position: absolute; inset: 0; border-radius: 50%; background: radial-gradient(circle at 32% 28%, transparent 24%, var(--bg) 130%); }
  .ball i { position: absolute; inset: -30%; background: conic-gradient(transparent 0 52%, var(--bg) 76%, transparent); opacity: 0.6;
    animation: turn 1400ms linear infinite; }

  .gem { flex: none; display: flex; flex-direction: column; gap: var(--s-1); padding: var(--s-4);
    background: var(--bg-raised); border: 1px solid var(--line-2); border-radius: var(--r-m); }
  .gt { font: 600 var(--fs-body)/1.25 var(--font-text); }
  .gx { font: 450 var(--fs-sub)/1.35 var(--font-text); color: var(--text-2); text-wrap: pretty; }
  .gb { display: flex; gap: var(--s-2); margin-top: var(--s-2); }
  .note { margin: 0 0 var(--s-2); padding: 10px 14px; border-radius: var(--r-m); background: var(--bg); border: 1px solid var(--line-2); font: 450 var(--fs-cap)/1.3 var(--font-text); color: var(--text-3); }

  :global(.lowfx) .new, :global(.lowfx) .think, :global(.lowfx) .ball, :global(.lowfx) .ball i { animation: none; }
  @media (prefers-reduced-motion: reduce) {
    .list *, .gem, .note { animation: none !important; transition: none !important; }
  }
</style>
