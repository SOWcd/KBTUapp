<script lang="ts">
  // "Check-in", the check-in page: a control room, one obvious action per state.
  // The organizer's side of a check-in session (server checkin.py): Start, the QR on this phone, the lists.
  // Nothing open: a calm hero, "Start check-in" (choose the whole club or a department; anyone may scan and is listed
  // apart). Something open: that session is the page; several: a switcher on top. Past ones at the bottom, each opening
  // the same view. Ways in: Studio (`org`: that club), an event's team (`crew`: made and started on the first tap, then
  // the same one), the capsule (`seed`), Profile's row for whom Studio doesn't lead here (a door handed over).
  import { onMount, untrack } from 'svelte';
  import { api, ApiErr, type Id, type ScreenSession, type VolDoor } from '../../lib/api';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { data, eventById, loadMeetups, loadMeetupSetup } from '../../lib/state/data.svelte';
  import { session, loadMe } from '../../lib/state/session.svelte';
  import { may } from '../../lib/perms';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { downloadFile, haptic, scanQr } from '../../lib/tg';
  import { nameOf } from '../../lib/short';
  import { menu } from '../../ui/menu';
  import { dayMonth, nowTs } from '../../lib/time';
  import Pane from '../../ui/Pane.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Tag from '../../ui/Tag.svelte';
  import ScanQrCode from '@lucide/svelte/icons/scan-qr-code';
  import Play from '@lucide/svelte/icons/play';
  import Square from '@lucide/svelte/icons/square';
  import Download from '@lucide/svelte/icons/download';
  import LogOut from '@lucide/svelte/icons/log-out';
  import LogIn from '@lucide/svelte/icons/log-in';
  import QrCode from '@lucide/svelte/icons/qr-code';
  import DoorOpen from '@lucide/svelte/icons/door-open';
  import ScanLine from '@lucide/svelte/icons/scan-line';
  import UserCheck from '@lucide/svelte/icons/user-check';
  import UserX from '@lucide/svelte/icons/user-x';
  import UserRound from '@lucide/svelte/icons/user-round';

  let { overlay, seed, org, crew }: { overlay: Overlay; seed?: ScreenSession; org?: Id; crew?: Id } = $props();
  // the first frame from the store: the capsule's session (mine, running), else the hero until the list comes
  const mine = untrack(() => { const c = session.me?.checkin; return seed ?? (c && !crew && (!org || c.org === org) ? c : null); });
  let list = $state<ScreenSession[] | null>(untrack(() => seed ? [seed] : data.meetups?.filter((s) =>
    crew ? s.crew === crew : org ? s.org === org && !s.event && !s.crew : true) ?? (mine ? [mine] : null)));
  let note = $state('');      // why there's nothing to do here
  let busy = $state(0);
  let made = $state(untrack(() => seed?.session ?? 0)); // the one session this page is about (the capsule's, the team's)
  let sel = $state<Id>(0);    // the session in view: an open one picked on the switcher, or a past one opened
  // a co-hosted event's session: its co-host starts it; the rest (finish, the CSV) is the host's (server cohosts.py)
  const own = (s: ScreenSession) => { const ev = s.event ? eventById(s.event) : null; return !ev?.coHost || may(session.me?.memberships.find((m) => m.org.id === ev.org.id), 'events'); };

  // Studio's meetups row (org): the club's own meetups only; an event's sessions live on its Mark screen
  const scope = (l: ScreenSession[]) => (made ? l.filter((x) => x.session === made) : org ? l.filter((x) => x.org === org && !x.event && !x.crew) : l);
  // an event's team session is named by the server in English ("… · team"): said in the app's language
  const nm = (s: ScreenSession) => (s.crew ? `${s.title.replace(/ · team$/, '')} · ${t('mk.teamTag')}` : s.title);
  const refresh = () => {
    if (crew && !made) return;
    // the one session this page is about: kept as it was if it left my list (finished over a day ago)
    if (made) {
      void api.screens().then((l) => { const s = l.find((x) => x.session === made); if (s) list = [s]; }).catch(() => {});
      return;
    }
    void loadMeetups().then(() => { if (data.meetups) list = scope(data.meetups); });
  };
  // Existing team sessions open at once; a new one first asks which department to expect.
  async function team(eid: Id, who?: 'club' | Id): Promise<ScreenSession | null> {
    try {
      let s = who === undefined ? await api.existingCrewScreen(eid) : null;
      if (!s) {
        const ev = eventById(eid) ?? await api.event(eid), name = ev.title;
        if (who === undefined) { prepare(ev.org.id); return null; }
        s = await api.crewScreen(eid, `${name.length > 48 ? name.slice(0, 47).trimEnd() + '…' : name} · ${sw('scr.teamMark')}`, who);
      }
      if (!s.started && !s.ended) { const initial = s; s = await api.screenAct(s.session, 'start').catch(() => initial); void loadMe(true); }
      made = s.session; list = [s]; note = '';
      return s;
    } catch (e) { haptic.error(); note = sw(e instanceof ApiErr && e.code === 'rate_limited' ? 'scr.tooMany' : 'common.error'); list = []; return null; }
  }
  onMount(() => {
    for (const m of clubs) void loadMeetupSetup(m.org.id);
    if (crew) void team(crew);
    else void refresh();
    const id = setInterval(() => { void refresh(); for (const k of Object.keys(doors)) void loadDoor(Number(k)); }, 4000); // the count goes up while people scan; a door of mine: answers given in its sheet
    return () => clearInterval(id);
  });

  // finished: the capsule lets go at once, without waiting for the next refresh
  function releaseFinishedSession() {
    const c = session.me?.checkin;
    if (c && list?.some((x) => x.session === c.session && x.ended)) session.me!.checkin = null;
  }
  $effect(releaseFinishedSession);

  // the volunteers ledger's sessions (s.vol): their door, when it is mine (its President, a Vice, the hand-over link's
  // holder; nobody else gets one): who left without checking out, the link. Read as such a session appears or finishes
  let doors = $state<Record<Id, VolDoor>>({});
  const volKey = $derived((list ?? []).filter((s) => s.vol).map((s) => `${s.session}:${s.ended ?? 0}`).join());
  const loadDoor = (id: Id) => api.volDoor(id).then((x) => (doors[id] = x)).catch(() => { delete doors[id]; });
  function refreshVolunteerDoors() {
    if (volKey) for (const k of volKey.split(',')) void loadDoor(Number(k.split(':')[0]));
  }
  $effect(refreshVolunteerDoors);
  const waiting = (s: ScreenSession) => doors[s.session]?.unmarked.filter((x) => x.outAt === null).length ?? 0;
  const handed = (s: ScreenSession) => !!doors[s.session] && !doors[s.session].lead; // the link's holder: the door's work, not the list or the screens

  async function act(s: ScreenSession, a: 'start' | 'finish' | 'out' | 'in') {
    if (busy) return;
    if (a === 'finish' && !(await sheets.ask({ title: sw('scr.finishAsk'), text: sw('scr.finishText'), ok: sw('scr.finish'), cancel: t('scr.keep'), danger: true }))) return;
    busy = s.session;
    try {
      const n = await api.screenAct(s.session, a);
      list = (list ?? []).map((x) => (x.session === n.session ? n : x)); haptic.ok();
      if (a === 'start' || a === 'finish') void loadMe(true); // the capsule
      if (a === 'finish') sel = n.session; // stays in view, finished: its lists and the CSV
      if (a === 'finish' && n.vol) { // who left without checking out: answered for right away
        const door = await api.volDoor(n.session).catch(() => null);
        if (door) { doors[n.session] = door; if (door.unmarked.some((x) => x.outAt === null)) sheets.volDoor(n.session, n.title); }
      }
    } catch { haptic.error(); say(t('common.error'), 'warning_3d'); } finally { busy = 0; }
  }
  // the QR on this phone (EventQr: full screen, its signed codes and lease), started first
  async function showQr(s: ScreenSession) {
    haptic.tap();
    if (s.event) { sheets.eventQr(s.event); return; }
    if (!s.started) await act(s, 'start');
    if (list?.find((x) => x.session === s.session)?.started) sheets.sessionQr(s.session);
  }

  // A new club session starts as soon as its expected audience is chosen.
  const clubs = $derived((session.me?.memberships ?? []).filter((m) => may(m, 'events') && (!org || m.org.id === org)));
  let creating = $state(false);
  let forming = $state<Id>(0);
  function prepare(o: Id) { forming = o; note = ''; void loadMeetupSetup(o); }
  async function launch(who: 'club' | Id) {
    if (creating) return;
    const o = forming;
    forming = 0;
    if (crew) creating = true;
    const s = crew ? await team(crew, who) : await create(o, who);
    creating = false;
    if (!s) forming = o;
  }
  async function create(o: Id, who: 'club' | Id = 'club'): Promise<ScreenSession | null> {
    if (creating) return null;
    creating = true;
    try {
      const s = await api.clubScreen(o, sw('scr.meeting', { date: dayMonth(nowTs()) }), who);
      const n = await api.screenAct(s.session, 'start').catch(() => { say(t('common.error'), 'warning_3d'); return s; }); // made but not started: said, its Start button is on the page
      haptic.ok(); void loadMe(true); // the capsule
      list = [n, ...(list ?? []).filter((x) => x.session !== n.session)]; sel = n.session; note = '';
      return n;
    } catch (e) { haptic.error(); say(sw(e instanceof ApiErr && e.code === 'rate_limited' ? 'scr.tooMany' : 'common.error'), 'warning_3d'); return null; }
    finally { creating = false; }
  }
  // which club, when I run several (Studio's row says which)
  function forClub(ev: MouseEvent, then: (o: Id) => void) {
    haptic.tap();
    if (clubs.length === 1) then(clubs[0].org.id);
    else menu(ev.currentTarget as Element, clubs.map((m) => ({ label: nameOf(m.org), onselect: () => then(m.org.id) })));
  }

  // marked by hand: a student's badge QR (their profile's), when their own scanner fails; the server checks it all
  const BADGE = /\bu_\d+_[A-Z2-7]{10}\b/;
  function byHand(s: ScreenSession) {
    haptic.tap();
    let wrong = '';
    const can = scanQr(sw('scr.byHandAim'), (text) => {
      if (!BADGE.test(text)) { if (text !== wrong) { wrong = text; haptic.error(); } return false; }
      api.screenBadge(s.session, text).then((r) => {
        if (!r.done) { haptic.error(); say(t('ci.hNo'), 'warning_3d'); return; }
        haptic.ok(); say(sw('scr.marked', { name: r.person }), 'sparkles_3d'); void refresh();
      },
        (e) => { haptic.error(); say(sw(e instanceof ApiErr ? (e.message === 'already' ? 'scr.already' : e.message === 'flagged' ? 'scr.flagged' : e.code === 'closed' ? 'scr.closed' : e.code === 'not_found' ? 'scan.notFound' : 'common.error') : 'common.error'), 'warning_3d'); });
      return true;
    });
    if (!can) say(t('give.phone'), 'pleading_face_3d');
  }

  // the three lists (server checkin.people): the members who came, who came not on the list, the members who haven't
  type Who = 'came' | 'other' | 'absent';
  let open = $state<Who | null>(null);
  let people = $state<Record<Id, Record<Who, string[]>>>({});
  function unfold(w: Who) { haptic.tap(); open = open === w ? null : w; }
  // read as a list opens, and again as new scans count while it's open
  function refreshPeople() {
    const id = curId; void curDone;
    if (id && open) api.screenPeople(id).then((p) => (people[id] = p)).catch(() => {});
  }
  $effect(refreshPeople);

  // past: finished, or made and never started for a day (nobody will: not "waiting" any more)
  const over = (x: ScreenSession) => !!x.ended || (!x.started && !!x.created && x.created < nowTs() - 86400);
  const live = $derived((list ?? []).filter((x) => !over(x)));
  const past = $derived((list ?? []).filter(over));
  let showPast = $state(false);
  const cur = $derived((list ?? []).find((x) => x.session === sel) ?? (made ? list?.[0] : live[0]) ?? null);
  const curId = $derived(cur?.session ?? 0), curDone = $derived(cur?.done ?? 0);
  function closePeopleOnSessionChange() { void curId; open = null; }
  $effect(closePeopleOnSessionChange);
  const pastOpen = $derived(!!cur && over(cur) && !made);

  async function csv(s: ScreenSession) {
    haptic.tap();
    try { const l = await api.screenCsv(s.session); downloadFile(location.origin + l.url, l.name); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  const when = (s: ScreenSession) => dayMonth(s.started ?? s.created ?? nowTs());
</script>

<Pane {overlay} title={t('scr.page')} icon={ScanQrCode}>
  <div class="pg">
    {#if forming}
      <Group caption={sw('scr.audience')}>
        <Row title={sw('scr.wholeClub')} accessory="chevron" onclick={() => launch('club')} />
        {#each data.meetupSetup[forming]?.tags.filter((d) => d.department) ?? [] as d (d.id)}
          <Row title={d.name} accessory="chevron" onclick={() => launch(d.id)} />
        {/each}
      </Group>
    {/if}
    {#if note}
      <div class="hero"><span class="mark"><ScanQrCode size={34} strokeWidth={1.6} /></span><p class="lead">{note}</p></div>
    {:else if cur}
      {@const s = cur}
      {#if live.length > 1 && !made && !pastOpen}
        <Group>
          {#each live as x (x.session)}
            <Row title={nm(x)} subtitle={x.department ?? undefined}
              accessory="check" checked={x.session === s.session} onclick={() => { haptic.tap(); sel = x.session; }} />
          {/each}
        </Group>
      {/if}
      <header class="head">
        <h2 class="t-h2 ttl">{nm(s)}</h2>
        {#if s.department}<p class="sub">{s.department}</p>{/if}
        <Tag tone={s.started && !s.ended ? 'accent' : 'neutral'}>{s.ended ? `${sw('scr.closed')} · ${when(s)}` : s.started ? sw('scr.live') : sw('scr.waiting')}</Tag>
      </header>
      <!-- the members who came of the club's members; without a list (an event's guests), everyone counted -->
      <div class="big">
        {#if s.expected}<span class="n">{s.came ?? 0}</span><span class="of">{sw('scr.ofM', { m: s.expected })}</span>
        {:else}<span class="n">{s.done}</span><span class="of">{sw('scr.done')}</span>{/if}
      </div>
      {#if s.pending || s.phase === 'out' || s.departed}
        <p class="sub">{[s.pending ? sw('scr.joining', { n: s.pending }) : '', s.phase === 'out' ? sw('scr.outNow', { n: s.departed }) : s.departed ? sw('scr.leftN', { n: s.departed }) : ''].filter(Boolean).join(' · ')}</p>
      {/if}

      {#if !s.ended}
        <div class="cta">
          {#if s.started}<Button kind="primary" size="l" full onclick={() => showQr(s)}>{#snippet icon()}<QrCode size={19} />{/snippet}{t('aw.show')}</Button>
          {:else}<Button kind="primary" size="l" full loading={busy === s.session} onclick={() => act(s, 'start')}>{#snippet icon()}<Play size={18} />{/snippet}{sw('scr.start')}</Button>{/if}
        </div>
      {/if}

      {#if s.expected && own(s) && !handed(s)}
        {@const p = people[s.session]}
        <Group>
          <Row icon={UserCheck} title={sw('scr.cameL')} value={String(s.came ?? 0)} accessory="disclosure" open={open === 'came'} onclick={() => unfold('came')} />
          {#if open === 'came'}{#each p?.came ?? [] as name, i (i)}<Row dense title={name} />{/each}{/if}
          {#if s.done > (s.came ?? 0)}<Row icon={UserRound} title={sw('scr.other')} value={String(s.done - (s.came ?? 0))} accessory="disclosure" open={open === 'other'} onclick={() => unfold('other')} />
            {#if open === 'other'}{#each p?.other ?? [] as name, i (i)}<Row dense title={name} />{/each}{/if}{/if}
          <Row icon={UserX} title={sw('scr.absentL')} value={String(s.expected - (s.came ?? 0))} accessory="disclosure" open={open === 'absent'} onclick={() => unfold('absent')} />
          {#if open === 'absent'}{#each p?.absent ?? [] as name, i (i)}<Row dense title={name} />{/each}{/if}
        </Group>
      {/if}

      <Group>
        {#if s.started && !s.ended && s.phase !== 'out'}<Row icon={ScanLine} title={sw('scr.byHand')} accessory="chevron" onclick={() => byHand(s)} />{/if}
        {#if s.started && !s.ended && own(s)}<Row icon={s.phase === 'out' ? LogIn : LogOut} title={sw(s.phase === 'out' ? 'scr.toIn' : 'scr.toOut')} onclick={() => act(s, s.phase === 'out' ? 'in' : 'out')} />{/if}
        {#if doors[s.session] && (waiting(s) || (doors[s.session].lead && (!s.ended || doors[s.session].hand)))}<Row icon={DoorOpen} title={waiting(s) ? sw('ledg.unresolvedN', { n: waiting(s) }) : sw('ledg.hand')} accessory="chevron" onclick={() => { haptic.tap(); sheets.volDoor(s.session, s.title); }} />{/if}
        {#if handed(s) && doors[s.session].by}<Row icon={DoorOpen} title={sw('ledg.handedBy', { name: doors[s.session].by!.name })} />{/if}
        {#if s.started && own(s) && !handed(s)}<Row icon={Download} title={sw('scr.csv')} accessory="chevron" onclick={() => csv(s)} />{/if}
      </Group>
      {#if s.started && !s.ended && own(s)}
        <Group><Row tone="destructive" icon={Square} title={sw('scr.finish')} onclick={() => act(s, 'finish')} /></Group>
      {/if}
      {#if clubs.length && !made && !crew && !forming}
        <div class="cta"><Button kind="secondary" size="l" full loading={creating} onclick={(ev) => forClub(ev, (o) => prepare(o))}>{#snippet icon()}<Play size={18} />{/snippet}{sw('scr.newMeetup')}</Button></div>
      {/if}
    {:else if !forming && (list || !(made || crew))}
      <!-- nothing open: what this is, one obvious action -->
      <div class="hero">
        <span class="mark"><ScanQrCode size={36} strokeWidth={1.6} /></span>
        <p class="lead">{sw('scr.heroText')}</p>
        {#if clubs.length}
          <Button kind="primary" size="l" full loading={creating} onclick={(ev) => forClub(ev, (o) => prepare(o))}>{#snippet icon()}<Play size={18} />{/snippet}{sw('scr.start')}</Button>
        {:else if list}<p class="sub">{sw('scr.none')}</p>{/if}
      </div>
    {/if}

    {#if past.length && !made && !note}
      {#if showPast}
        <Group caption={sw('scr.past')}>
          {#each past as x (x.session)}<Row title={nm(x)} subtitle={[when(x), x.department].filter(Boolean).join(' · ')} value={x.expected ? `${x.came ?? 0}/${x.expected}` : String(x.done)} accessory="chevron" onclick={() => { haptic.tap(); sel = x.session; showPast = false; }} />{/each}
        </Group>
      {:else}
        <button class="past" onclick={() => { haptic.tap(); showPast = true; }}>{sw('scr.past')} · {past.length}</button>
      {/if}
    {/if}
  </div>
</Pane>

<style>
  .pg { display: flex; flex-direction: column; gap: var(--gap-group); padding-bottom: calc(var(--s-6) + env(safe-area-inset-bottom)); }
  .hero { display: flex; flex-direction: column; align-items: center; gap: var(--s-3); text-align: center; padding: 12vh var(--s-2) var(--s-4); }
  .mark { display: grid; place-items: center; width: 76px; height: 76px; border-radius: var(--r-l); background: var(--accent-soft, var(--fill-2)); color: var(--accent); margin-bottom: var(--s-2); }
  .lead { margin: 0 0 var(--s-3); font-size: var(--fs-card); line-height: 1.35; color: var(--text-2); max-width: 30ch; }
  .sub { margin: 0; color: var(--text-3); font-size: var(--fs-sub); }
  .head { display: flex; flex-direction: column; align-items: flex-start; gap: var(--s-2); }
  .ttl { margin: 0; overflow-wrap: anywhere; }
  .big { display: flex; align-items: baseline; gap: var(--s-2); margin: var(--s-1) 0 calc(-1 * var(--s-2)); }
  .n { font-size: calc(var(--fs-title) * 1.9); line-height: 1; font-weight: 700; letter-spacing: -0.03em; font-variant-numeric: tabular-nums; }
  .of { font-size: var(--fs-t3); color: var(--text-3); }
  .cta { display: flex; flex-direction: column; gap: var(--s-2); }
  .past { align-self: center; border: 0; background: none; padding: var(--s-2) var(--s-3); color: var(--text-3); font: inherit; font-size: var(--fs-body); }
</style>
