<script lang="ts">
  // The students' assistant (server logic/assistant.py: "where is my dean's office?" and the app knows
  // the school, the year, the timetable, the campus, what's on). Suggestions to start, the answer with up to
  // three buttons (a room or the whole map, an event, a club, my classes, a Settings page, the Gallery, the news, a tab,
  // my tickets, friends, awards, the subjects, a new forum post, my club's Studio or a new event there), checked by the
  // server against what it told the model; a button only opens a screen. The bar's corner opens it (Nav), so the map,
  // which was there, is the round button beside the field. Under an answer 👍/👎 (on 👎, the student may send that one question
  // and answer); when the server sees distress, its fixed help card with the helplines (nothing of
  // it is kept or sent by us; the student calls or writes themselves). When KRI didn't know, "Ask a person" (ASK): the
  // help desk's composer with the question in it, sent only on the student's tap.
  // Black and white: its one object is the sphere of particles (Particles), the colour stays in the content.
  import { untrack } from 'svelte';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import Navigation from '@lucide/svelte/icons/navigation';
  import { eventPlace } from '../../lib/map';
  import MapIcon from '@lucide/svelte/icons/map';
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
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import HeartHandshake from '@lucide/svelte/icons/heart-handshake';
  import { api, ApiErr } from '../../lib/api';
  import { say, close, goTab, overlays, toTickets, type Overlay, type Tab } from '../../lib/state/ui.svelte';
  import { sheets, openMapFrom, takeIris } from '../../lib/state/sheets';
  import { data, eventById } from '../../lib/state/data.svelte';
  import { conversation, rememberConversation, type AskCtx, type Turn } from '../../lib/state/assistant.svelte';
  import { answer } from '../../lib/answer';
  import { power } from '../../lib/state/power.svelte';
  import RotateCw from '@lucide/svelte/icons/rotate-cw';
  import { session, asStudent, areaOn } from '../../lib/state/session.svelte';
  import type { AssistAction } from '../../lib/api/types';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic, openLink } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { PSYCHOLOGIST } from '../../lib/academic';
  import Sheet from '../../ui/Sheet.svelte';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Composer from '../../ui/Composer.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import Particles from './Particles.svelte';
  import { keyboard as kbd } from '../../lib/state/keyboard.svelte';
  import { resting, rest, setKriGoogle } from '../../lib/kriGoogle';
  // Three looks for the owner to pick from pictures (?kri=a|b|c): a, the search (a list of questions, answers as
  // pages); b, the conversation (answers as cards); c, the sphere alone. The two he doesn't pick go, with this line
  const look = (() => { const v = new URLSearchParams(location.search).get('kri'); return v === 'b' || v === 'c' ? v : 'a'; })();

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
  const covered = $derived(overlays.some((o) => o.id > overlay.id && !o.closing)); // another sheet over this one: the sphere rests
  const SUGGEST = $derived(chat.ctx?.kind === 'event' ? ['as.e1', 'as.e2', 'as.e3'] as const
    : chat.ctx?.kind === 'club' ? ['as.c1', 'as.c2'] as const : ['as.s1', 'as.s2', 'as.s3', 'as.s4'] as const);
  let qi = $state(0); // look c: the question on show, one at a time
  $effect(() => {
    // power saving, less motion: the first question stays; a hidden tab: it waits
    if (look !== 'c' || chat.turns.length || power.lite || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const n = SUGGEST.length, id = setInterval(() => { if (!document.hidden) qi = (qi + 1) % n; }, 3600);
    return () => clearInterval(id);
  });
  const pick = (k: (typeof SUGGEST)[number]) => { haptic.tap(); void ask(t(k)); };
  // Gemini's card (lib/kriGoogle.ts): one quiet question on the empty opening of a student who hasn't answered, over
  // the field. "Turn on": the yes at once; "Not now": rests 30 days on this phone
  const offer = untrack(() => session.me?.kriGoogle === false && !resting());
  let later = $state(false);
  const asking = $derived(offer && session.me?.kriGoogle === false && !later);
  function gemini(on: boolean) {
    if (on) void setKriGoogle(true);
    else { haptic.tap(); rest(); later = true; }
  }
  // The keyboard: Sheet raises the footer over the body and the body stays as it is. Look a stands at the top, clear
  // of it; in b and c the words at the foot ride up with the footer and c's sphere goes to the middle of what is left,
  // smaller (transforms, no layout), or fades when there is no room for it
  let listH = $state(0), wordsH = $state(0);
  const tight = $derived(kbd.h > 0 && listH - kbd.h - wordsH < 150);
  const down = () => setTimeout(() => list?.lastElementChild?.scrollIntoView({ block: 'end', behavior: 'smooth' }), 30);
  $effect(() => { void chat.turns.length; untrack(down); });

  // the newest answer, the light's place while nothing is on its way (thinking: it is beside the word)
  const top = $derived.by(() => { if (busy) return -1; for (let i = chat.turns.length - 1; i >= 0; i--) if (chat.turns[i].role === 'assistant') return i; return -1; });
  async function ask(q: string) {
    q = q.trim();
    if (!q || busy) return;
    const history = chat.turns.filter((m) => m.text).slice(-6).map(({ role, text }) => ({ role, text }));
    chat.turns.push({ role: 'user', text: q });
    draft = ''; chat.busy = true;
    try {
      const a = await api.assistant(q, history, chat.ctx ? { kind: chat.ctx.kind, id: chat.ctx.id } : undefined);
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
  const ICON = { map: MapPin, event: CalendarDays, club: Users, timetable: CalendarClock, settings: Settings, gallery: Images, news: Newspaper, ask: MessageCircleQuestion,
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
  const iconOf = (a: AssistAction) => a.type === 'map' && !a.room ? MapIcon : ICON[a.type];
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
  const openMap = openMapFrom;
  // opening with the keyboard: the plain rise. The iris holds the sheet in place while the keyboard resizes it under
  // the circle, and the whole opening stutters on a phone; dropped here before Sheet takes it
  // svelte-ignore state_referenced_locally
  if (focus) takeIris();
  // optimistic: the tap shows at once; a failed call quietly takes it back
  function vote(m: Turn, v: 'up' | 'down') {
    if (m.vote || !m.mark) return;
    m.vote = v;
    api.assistantVote(m.mark, v).catch((e) => { if (!(e instanceof ApiErr && e.code === 'conflict')) m.vote = undefined; }); // conflict: counted already
  }
  function send(m: Turn) {
    if (m.sent || !m.q || !m.mark || !m.pair) return;
    m.sent = true;
    api.assistantSend(m.mark, m.pair, m.q, m.text).catch((e) => {
      m.sent = false; haptic.error();
      say(t(e instanceof ApiErr && e.code === 'rate_limited' ? 'as.sendFull' : 'common.error'), 'pleading_face_3d'); // past the day's cap: not kept, said so
    });
  }
</script>

<Sheet {overlay} {opener} icon={Sparkles} tall shut title={t('as.title')}>
  <div class={['list', look]} bind:this={list} bind:clientHeight={listH}>
    {#if !chat.turns.length}
      <div class={['empty', { up: kbd.h > 0, tight }]} style:--kb="{kbd.h}px">
        <i class="mark"><Particles size={look === 'c' ? 220 : look === 'a' ? 72 : 56} energy={draft.trim() ? 0.5 : 0} hold={covered || (look === 'c' && tight)} /></i>
        <div class="words" bind:clientHeight={wordsH}>
          <h2 class="greeting clamp-2">{#if chat.ctx}{t('as.about', { title: chat.ctx.title })}{:else}{hello[0]}{first ? ', ' : ''}<b>{first}</b>{hello[1]}{/if}</h2>
          {#if look === 'a'}
            <!-- the starters as a list of questions, a tap asks one -->
            <div class="sg">{#each SUGGEST as k, i (k)}<button style:--t={i} onclick={() => pick(k)}><span>{t(k)}</span><ArrowUpRight size={18} strokeWidth={1.75} /></button>{/each}</div>
          {:else if look === 'c'}
            <!-- every question in one cell: the tallest holds the height, a change moves nothing. The one on show goes up
                 out of the line as the next rises into it -->
            <button class="rot" onclick={() => pick(SUGGEST[qi])}>
              {#each SUGGEST as k, i (k)}<span class:on={i === qi} class:was={i === (qi + SUGGEST.length - 1) % SUGGEST.length} aria-hidden={i !== qi}>{t(k)}<ArrowUpRight size={18} strokeWidth={1.75} /></span>{/each}
            </button>
          {/if}
        </div>
      </div>
    {:else if chat.ctx}
      <!-- engine: ui/Tag could truncate a long label with "…" (an event's title); till then this label is local -->
      <p class="ctx"><Sparkles size={13} strokeWidth={2.2} /><span class="ellipsis">{chat.ctx.title}</span></p>
    {/if}
    {#each chat.turns as m, i (i)}
      {#if m.role === 'user'}
        <p class={['q selectable', { new: i >= born }]}>{m.text}</p>
      {:else if m.text}
        {@const p = answer(m.text)}
        <div class={['ans', { new: i >= born, err: m.err != null }]}>
          {#if look === 'c' && i === top}<i class="mark"><Particles size={24} hold={covered} /></i>{/if}
          <!-- the answer in the first line, a fact a line, its emoji hanging beside it -->
          <div class={['say selectable', { one: p.lines.length === 1 }]}>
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
          {#if m.vote === 'down' && !m.care}
            <div class="offer">{#if m.sent}<p>{t('as.sent')}</p>{:else}
              <Button kind="plain" size="s" onclick={() => send(m)}>{t('as.sendQ')}</Button><p>{t('as.sendNote')}</p>{/if}</div>
          {/if}
          {#if m.actions?.some(shown) || m.err}
            <!-- the answer's buttons as plain rows: › opens a screen here, ↗ leaves the app (2GIS); a failed call: once more -->
            {#if look === 'b'}
              <!-- inside the answer's own card: rows on its ground, hairlines between -->
              <div class="acts in">
                {#each (m.actions ?? []).filter(shown) as a, k (k)}
                  {@const Icon = iconOf(a)}
                  <button onclick={() => { haptic.tap(); go(a, m.q); }}><Icon size={20} strokeWidth={1.75} /><span class="ellipsis">{label(a)}</span>{#if a.type === 'route'}<ArrowUpRight size={18} strokeWidth={1.75} />{:else}<ChevronRight size={18} strokeWidth={1.75} />{/if}</button>
                {/each}
                {#if m.err}<button onclick={() => { haptic.tap(); retry(i); }}><RotateCw size={20} strokeWidth={1.75} /><span class="ellipsis">{t('common.retry')}</span></button>{/if}
              </div>
            {:else}
              <div class="acts"><Group>
                {#each (m.actions ?? []).filter(shown) as a, k (k)}
                  <Row dense icon={iconOf(a)} title={label(a)} accessory={a.type === 'route' ? 'external' : 'chevron'} onclick={() => go(a, m.q)} />
                {/each}
                {#if m.err}<Row dense icon={RotateCw} title={t('common.retry')} tone="action" onclick={() => retry(i)} />{/if}
              </Group></div>
            {/if}
          {/if}
        </div>
      {/if}
      {#if m.care && m.help}
        <div class="help" class:new={i >= born}>
          <p class="selectable">{m.help}</p>
          <!-- ponytail: a tel: link; Telegram's openLink takes http(s) only. If a client won't dial, the number is in the text above -->
          <!-- engine: Button href (a link drawn as a primary Button); till then this one link is styled here -->
          <a class="first" href="tel:1303" onclick={() => haptic.tap()}><Phone size={17} />{t('as.call1303')}</a>
          <Group>
            <Row icon={MessageCircle} title={t('as.write150')} accessory="external" onclick={() => openLink('https://wa.me/77081060810')} />
            <Row icon={HeartHandshake} title={t('as.psych')} accessory="external" onclick={() => openLink(PSYCHOLOGIST)} />
          </Group>
        </div>
      {/if}
    {/each}
    {#if busy}<div class="think" role="status"><Particles size={24} energy={1} hold={covered} /><span>{t('as.thinking')}</span></div>{/if}
  </div>

  {#snippet footer()}
    {#if !chat.turns.length}
      {#if asking}
        <div class="gem">
          <p class="gt">{t('kri.gT')}</p>
          <p class="gx">{t('kri.gText')}</p>
          <div class="btns gb">
            <Button kind="primary" size="s" full onclick={() => gemini(true)}>{t('kri.gOn')}</Button>
            <Button kind="secondary" size="s" full onclick={() => gemini(false)}>{t('kri.gLater')}</Button>
          </div>
        </div>
      {:else if look === 'b'}
        <!-- the starters in one line over the field: they ride over the keyboard with it, the rest a swipe away -->
        <div class="chips">{#each SUGGEST as k, i (k)}<button style:--t={i} onclick={() => pick(k)}>{t(k)}</button>{/each}</div>
      {/if}
    {/if}
    <div class="bar">
      <!-- the map, one tap away as when it had the bar's corner: beside the field, there with or without a conversation -->
      {#if areaOn('map')}<button class="mapb" aria-label={t('as.map')} onclick={openMap}><MapIcon size={20} /></button>{/if}
      <div class="inp"><Composer bind:value={draft} placeholder={t('as.ph')} maxlength={300} sending={busy} label={t('cm.send')} onsend={() => ask(draft)} pill {focus} /></div>
    </div>
    <p class="note">{t('as.note')}</p>
  {/snippet}
</Sheet>

<style>
  .list { display: flex; flex-direction: column; gap: var(--s-3); min-height: 100%; padding: 6px 0 4px; }
  .list:has(> .empty) { padding: 0; }
  .list { --calm: cubic-bezier(.16, 1, .3, 1); }
  @keyframes soft { from { opacity: 0; translate: 0 8px; } }

  /* ---- the opening ---- */
  .empty { display: flex; flex-direction: column; }
  .mark { flex: none; display: block; animation: land 900ms var(--calm) backwards; }
  @keyframes land { from { opacity: 0; scale: 0.9; } }
  .words { animation: soft 700ms var(--calm) 80ms backwards; }
  .greeting { max-width: 100%; overflow-wrap: anywhere; text-wrap: balance; }
  .greeting b { font-weight: inherit; }
  .empty, .mark, .words { transition: transform 250ms cubic-bezier(.2, .8, .3, 1), opacity 180ms ease-out; }

  /* a, the search: everything on the left edge from the top, clear of the keyboard. The sphere, the greeting in
     display type (two weights, two tones), then the questions as a plain list on hairlines */
  .a .empty { gap: var(--s-4); padding: var(--s-6) var(--s-1) 0; }
  .a .mark { margin-left: -6px; }
  .a .greeting, .c .greeting { font: var(--fw-light) var(--fs-title)/1.08 var(--font-display); letter-spacing: -0.045em; color: var(--text-2); }
  .a .greeting b, .c .greeting b { font-weight: 600; color: var(--text); }
  .sg { display: flex; flex-direction: column; margin-top: var(--s-5); }
  .sg button { display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); min-height: 54px; padding: var(--s-2) 0; border-top: 0.5px solid var(--separator);
    color: var(--text); text-align: left; font: var(--type-row); letter-spacing: var(--track-row);
    transition: opacity var(--t-fast); animation: soft 700ms var(--calm) calc(180ms + var(--t, 0) * 60ms) backwards; }
  .sg button:last-child { border-bottom: 0.5px solid var(--separator); }
  .sg button:active { opacity: 0.5; }
  .sg button > span { min-width: 0; overflow-wrap: anywhere; }
  .sg :global(svg) { flex: none; color: var(--text-3); }

  /* b, the conversation: the sphere and the greeting at the foot like a first message, the starters a line of
     capsules over the field (the footer) */
  .b .empty { flex: 1; justify-content: flex-end; gap: var(--s-3); padding: 0 var(--s-1) var(--s-4); }
  .b .mark { margin-left: -4px; }
  .b .greeting { font: var(--type-title); letter-spacing: var(--track-title); }
  .b .empty.up { transform: translateY(calc(var(--kb) * -1)); }
  .chips { display: flex; gap: var(--s-2); margin-bottom: var(--s-3); overflow-x: auto; scrollbar-width: none;
    -webkit-mask-image: linear-gradient(90deg, black 86%, transparent); mask-image: linear-gradient(90deg, black 86%, transparent); }
  .chips::-webkit-scrollbar { display: none; }
  .chips button { flex: none; height: var(--ctl-m); padding: 0 var(--s-4); border-radius: var(--r-full); background: var(--fill); color: var(--text);
    font: 450 var(--fs-body)/1 var(--font-text); white-space: nowrap; transition: transform var(--t-fast), opacity var(--t-fast);
    animation: soft 700ms cubic-bezier(.16, 1, .3, 1) calc(120ms + var(--t, 0) * 60ms) backwards; }
  .chips button:last-child { margin-right: var(--s-8); }
  .chips button:active { transform: scale(0.97); opacity: 0.7; }

  /* c, the sphere alone: it stands in the middle of the air, the words under it at the foot, one question at a time */
  .c .empty { flex: 1; justify-content: flex-end; align-items: center; text-align: center; padding: 0 var(--s-2) var(--s-5); }
  .c .empty > .mark { margin: auto; }
  .c .empty.up > .mark { transform: translateY(calc(var(--kb) / -2)) scale(0.45); }
  .c .empty.up .words { transform: translateY(calc(var(--kb) * -1)); }
  .c .empty.tight > .mark { opacity: 0; }
  .rot { display: grid; justify-items: center; max-width: 100%; margin: var(--s-1) auto 0; padding: var(--s-1) 0; color: var(--text-3); text-align: center;
    font: var(--fw-light) var(--fs-sec)/1.2 var(--font-display); letter-spacing: -0.03em; overflow: hidden; transition: opacity var(--t-fast); }
  .rot:active { opacity: 0.6; }
  /* the ticker in its clipped line: the one on show goes up and out as the next rises in from under it. The rest
     wait below unseen, with no transition (the one that left drops back there without crossing the line) */
  .rot span { --io: cubic-bezier(.65, 0, .35, 1); grid-area: 1 / 1; align-self: center; opacity: 0; transform: translateY(100%); }
  .rot span.on { opacity: 1; transform: none; transition: opacity 850ms var(--io), transform 850ms var(--io); }
  .rot span.was { transform: translateY(-100%); transition: opacity 850ms var(--io), transform 850ms var(--io); }
  .rot :global(svg) { display: inline; margin-left: 6px; vertical-align: -1px; }

  /* ---- the conversation ---- */
  .ctx { align-self: center; display: inline-flex; align-items: center; gap: 6px; max-width: 86%; height: 28px; padding: 0 12px; border-radius: var(--r-full);
    background: var(--fill); color: var(--text-2); font: 600 var(--fs-cap)/1 var(--font-text); }
  @keyframes up { from { opacity: 0; transform: translateY(10px); } }
  .q.new, .ans.new, .help.new, .think { animation: up 360ms var(--ease) backwards; }
  /* my question: in b and c a quiet bubble on the right */
  .q { align-self: flex-end; max-width: 86%; margin-top: var(--s-2); padding: 9px 14px; border-radius: var(--r-l); background: var(--fill);
    font: 450 var(--fs-body)/1.45 var(--font-text); white-space: pre-wrap; overflow-wrap: anywhere; }
  .q:first-child { margin-top: 0; }
  /* a: the question is the page's heading in the light display voice, the answer under it; a hairline between pages */
  .a .q { align-self: stretch; max-width: none; margin: var(--s-3) var(--s-1) 0; padding: 0; border-radius: 0; background: none; color: var(--text-2);
    font: var(--fw-light) var(--fs-sec)/1.2 var(--font-display); letter-spacing: -0.03em; }
  .a .q:not(:first-child) { margin-top: var(--s-4); padding-top: var(--s-6); border-top: 0.5px solid var(--separator); }
  /* b: KRI's turn is one card, its words, its source and its buttons on the same ground */
  .b .q { background: var(--text); color: var(--bg); }
  .b .ans, .b .think { align-self: flex-start; max-width: 100%; padding: var(--s-4); border-radius: var(--r-group); background: var(--surface); box-shadow: var(--elev-1); }
  .b .ans { align-self: stretch; }

  .ans { display: flex; flex-direction: column; padding: 0 var(--s-1); }
  .ans > .mark { margin: 2px 0 var(--s-2) -2px; animation: none; }
  .err { color: var(--text-2); }
  .say { display: flex; flex-direction: column; gap: 7px; }
  .say p { display: flex; gap: 8px; font: 450 var(--fs-body)/1.42 var(--font-text); letter-spacing: -0.008em; overflow-wrap: anywhere; }
  .say p > span:last-child { flex: 1; min-width: 0; }
  .say p:first-child { font: 600 var(--fs-row)/1.3 var(--font-text); letter-spacing: -0.014em; }
  .say.one p { font-weight: 450; line-height: 1.38; }
  .say p + p:nth-child(2) { margin-top: 3px; }
  .em { flex: none; width: 20px; text-align: center; }
  .meta { display: flex; align-items: center; min-height: 36px; margin: 2px -6px 0 0; --plain-ink: var(--text-3); }
  .meta :global(.btn[aria-pressed='true']) { color: var(--text); opacity: 1; }
  .src { flex: 1; min-width: 0; padding-right: var(--s-2); font: 450 var(--fs-cap)/1.3 var(--font-text); color: var(--text-3); overflow-wrap: anywhere; }
  .acts { margin: var(--s-2) calc(-1 * var(--s-1)) 0; }
  .acts.in { display: flex; flex-direction: column; margin: var(--s-2) 0 calc(-1 * var(--s-2)); }
  .acts.in button { display: flex; align-items: center; gap: var(--s-3); min-height: var(--row-dense); border-top: 0.5px solid var(--separator); color: var(--text); text-align: left;
    font: var(--type-body); letter-spacing: var(--track-body); transition: opacity var(--t-fast); }
  .acts.in button:active { opacity: 0.5; }
  .acts.in span { flex: 1; min-width: 0; }
  .acts.in :global(svg) { flex: none; color: var(--text-2); }
  .acts.in :global(svg:last-child) { color: var(--text-3); }
  .offer { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; margin: 0 0 var(--s-1) -6px; animation: up 300ms var(--ease) backwards; }
  .offer p { padding: 0 6px; font: 450 var(--fs-sub)/1.35 var(--font-text); color: var(--text-3); }
  .help { display: flex; flex-direction: column; gap: var(--s-2); }
  .help p { padding: 0 var(--s-1) var(--s-1); font: 450 var(--fs-body)/1.45 var(--font-text); white-space: pre-wrap; overflow-wrap: anywhere; }
  /* the one call: the app's primary, the calm ink capsule */
  .first { display: flex; align-items: center; justify-content: center; gap: var(--s-2); height: var(--ctl-m); padding: 0 var(--s-5); border-radius: var(--r-full);
    background: var(--text); color: var(--bg); font: 600 var(--fs-body)/1 var(--font-text); text-decoration: none; }
  .first:active { opacity: 0.8; }
  .think { display: flex; align-items: center; gap: 10px; padding: 2px var(--s-1); font: 450 var(--fs-body)/1 var(--font-text); color: var(--text-3); }
  .think span::after { content: '…'; }
  .b .think { padding: var(--s-3) var(--s-4); }

  /* ---- the footer ---- */
  .gem { display: flex; flex-direction: column; gap: 4px; margin-bottom: var(--s-2); padding: var(--s-3); border-radius: var(--r-m); background: var(--fill);
    animation: soft 700ms cubic-bezier(.16, 1, .3, 1) 200ms backwards; }
  .gt { font: 600 var(--fs-body)/1.25 var(--font-text); }
  .gx { font: 450 var(--fs-sub)/1.35 var(--font-text); color: var(--text-2); text-wrap: pretty; }
  .gb { display: flex; gap: var(--s-2); margin-top: var(--s-2); }
  .bar { display: flex; align-items: flex-end; gap: var(--s-2); }
  .inp { flex: 1; min-width: 0; }
  /* flat, the field's own ground: a control in the sheet, not floating chrome */
  .mapb { flex: none; display: grid; place-items: center; width: 44px; height: 44px; border-radius: var(--r-full); background: var(--fill); color: var(--text-2);
    transition: transform var(--t-fast); }
  .mapb:active { transform: scale(0.92); }
  .note { margin: var(--s-2) 4px 0; text-align: center; font: 450 var(--fs-cap)/1.3 var(--font-text); color: var(--text-3); }

  /* less motion asked: nothing moves at all, everything is in its place */
  @media (prefers-reduced-motion: reduce) {
    .list *, .gem, .chips button { animation: none !important; transition: none !important; }
  }
</style>
