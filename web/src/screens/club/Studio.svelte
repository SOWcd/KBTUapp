<script lang="ts">
  // Studio (few buttons, no idle panels; the Admin sheet's way): the name with one + (the Create
  // menu); the event of the day with the door, the screen's one main button; what waits for me; the club's places as
  // plain rows (the Ascent's ladder and the club's profile among them, a tap deeper); then the events by tabs.
  import Plus from '@lucide/svelte/icons/plus';
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import Gift from '@lucide/svelte/icons/gift';
  import QrCode from '@lucide/svelte/icons/qr-code';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import Users from '@lucide/svelte/icons/users';
  import UserPlus from '@lucide/svelte/icons/user-plus';
  import Pencil from '@lucide/svelte/icons/pencil';
  import Eye from '@lucide/svelte/icons/eye';
  import PenLine from '@lucide/svelte/icons/pen-line';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import MountainSnow from '@lucide/svelte/icons/mountain-snow';
  import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
  import X from '@lucide/svelte/icons/x';
  import AscentPane from './AscentPane.svelte';
  import StudioHeader from './StudioHeader.svelte';
  import StudioDay from './StudioDay.svelte';
  import StudioEvents from './StudioEvents.svelte';
  import { splitStudioEvents } from './studioEvents';
  import { api, ApiErr, type CohostInvite, type EventCard, type OfficialPath, type ReviewReason, type Round } from '../../lib/api';
  import { areaOn, loadMe, session } from '../../lib/state/session.svelte';
  import { ui, say, open } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import { data, studioChanged } from '../../lib/state/data.svelte';
  import { loadStudio } from '../../lib/state/lists';
  import { untrack } from 'svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, tn, placeOf } from '../../lib/i18n/index.svelte';
  import { cw } from '../../lib/i18n/club';
  import { sw, swn } from '../../lib/i18n/staff';
  import { relDay, time, nowTs, dayNo, dayMonth, duration } from '../../lib/time';
  import { endOf } from '../../lib/eventTime';
  import Clock from '@lucide/svelte/icons/clock';
  import { may, byRank } from '../../lib/perms';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Poster from '../../ui/Poster.svelte';
  import Section from '../../ui/Section.svelte';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import ReceiptIcon from '@lucide/svelte/icons/receipt';
  import HandHeart from '@lucide/svelte/icons/hand-heart';
  import Mail from '@lucide/svelte/icons/mail';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import { menu, type MenuItem } from '../../ui/menu';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import Crown from '@lucide/svelte/icons/crown';
  import Trash2 from '@lucide/svelte/icons/trash-2';
  import BookUser from '@lucide/svelte/icons/book-user';
  import Network from '@lucide/svelte/icons/network';
  import FileDown from '@lucide/svelte/icons/file-down';
  import { coverFor } from '../../lib/photo';
  import { shareInvite } from '../../lib/invite';
  import { termJustStarted } from '../../lib/semester';
  import { withReportConsent } from '../../lib/reports';
  import { nameOf } from '../../lib/short';
  import { photosFirst } from '../../lib/faces';
  import { SANTA_ON } from '../../lib/santa';
  import Avatar from '../../ui/Avatar.svelte';
  import { creator } from '../../lib/state/creator.svelte';

  // onTitle: in a pane, the club's name scrolled under the capsule (the pane's quiet capsule speaks then)
  let { onTitle }: { onTitle?: (gone: boolean) => void } = $props();
  const mine = $derived([...(session.me?.memberships ?? [])].sort(byRank));
  const m = $derived(mine.find((x) => x.org.id === ui.club) ?? mine[0]);
  const staff = $derived(may(m, 'events'));
  const roster = $derived(may(m, 'team'));
  const presVice = $derived(m?.role === 'president' || m?.role === 'vice');
  const casting = $derived(may(m, 'casting'));  // recruitment rounds
  let round = $state<Round | null>(null);
  let claims = $state(0);  // DMP's list: claims waiting for this club's President (refreshClaims, below)
  const refreshRound = () => { const o = m?.org.id; if (o && casting) api.round(o).then((x) => { if (m?.org.id === o) round = x; }).catch(() => {}); else round = null; };
  $effect(() => { void data.rev; void m?.org.id; void casting; refreshRound(); });

  // the club in view's own reads, again on each visit or change; a late answer for another club is dropped
  function follow<T>(on: () => boolean, read: (org: number) => Promise<T>, set: (x: T | null) => void) {
    $effect(() => {
      const org = m?.org.id;
      void data.rev;
      if (org && on()) read(org).then((x) => { if (m?.org.id === org) set(x); }).catch(() => {});
      else set(null);
    });
  }
  // Roster: the applications row — how many wait, or whether the club takes them
  let waiting = $state(0);
  follow(() => roster, api.joinRequests, (l) => (waiting = l?.length ?? 0));
  // Roster: the removal requests waiting on Team, on its row
  let removals = $state(0);
  follow(() => roster, api.teamSetup, (x) => (removals = x?.removals?.length ?? 0));
  // Vice+: another club asks us to host its event together (server cohosts.py): yes or no right in To do
  let coAsks = $state<CohostInvite[]>([]);
  follow(() => presVice, api.cohostInvites, (l) => (coAsks = l ?? []));
  // what a yes signs (collab-review S3): the description, and for an initiative's event our name on its channel post
  const clip = (s: string) => (s.length > 280 ? s.slice(0, 280).trimEnd() + '…' : s);
  async function coAnswer(x: CohostInvite, yes: boolean, mute = false) {
    haptic.tap();
    const club = nameOf(x.host), org = m?.org;
    if (yes && org && !(await sheets.ask({ title: sw('co.acceptAsk', { club }), ok: t('co.yes'), cancel: t('common.cancel'),
      text: [clip(x.event.description.trim()), x.channel ? sw('co.acceptChannel', { us: nameOf(org), club }) : t('co.acceptPlain')].filter(Boolean).join('\n\n') }))) return;
    coAsks = coAsks.filter((y) => y !== x); // at once; back if the server says no
    try {
      await api.cohostAnswer(x.event.id, yes, mute); haptic.ok();
      if (mute && org) say(sw('co.muted', { club }), 'waving_hand_3d_default', () => void api.cohostUnmute(org.id, x.host.id).catch(() => {}));
      else say(t(yes ? 'co.saidYes' : 'co.saidNo'), yes ? 'party_popper_3d' : 'waving_hand_3d_default');
      if (yes) studioChanged();
    }
    catch { coAsks = [x, ...coAsks]; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  // Head+ of a student initiative: the Ascent (server clubs.py, official_path), its levels read on each visit
  let path = $state<OfficialPath | null>(null);
  follow(() => staff && !m?.org.official, api.officialPath, (x) => (path = x));
  // the creator from Admin (lib/state/creator): "view as" any role of the club's model; the server enforces it too
  const asCreator = $derived(!!m && creator.org === m.org.id);
  // the volunteers ledger's club (server logic/vol.py): the list for its President and whom she grants, my own hours for each volunteer
  const vol = $derived(session.me?.vol && session.me.vol.org === m?.org.id ? session.me.vol : null);
  const volLine = (x: { minutes: number; misses: number; unmarked: number }) => duration(x.minutes * 60) + (x.misses ? ' · ' + swn('ledg.misses', x.misses) : '') + (x.unmarked ? ' · ' + sw('ledg.unmarkedN', { n: x.unmarked }) : '');
  // its ladder and the ask for the ✓ on a page of their own; a row here says the level
  const level = $derived(path ? (['profile', 'round', 'channel', 'collab', 'top'] as const).filter((k) => path!.steps[k]).length : 0);
  const openAscent = () => { if (m && path) { haptic.tap(); open(AscentPane, { org: m.org.id, path, presVice }); } };
  const coNo = (ev: MouseEvent, x: CohostInvite) => menu(ev.currentTarget as Element, [
    { label: sw('co.no'), onselect: () => void coAnswer(x, false) },
    { label: sw('co.mute'), destructive: true, onselect: () => void coAnswer(x, false, true) },
  ]);
  const card = $derived(data.orgs.find((x) => x.id === m?.org.id));
  const recruiting = $derived(card?.recruiting ?? true);
  const members = $derived(card?.members ?? 0);
  // the Team row's faces, from the roster the app loads with it; a dozen is more than a 430 px row holds
  const faces = $derived(photosFirst((m && data.team[m.org.id]) || []).slice(0, 12));

  // kept per club and loaded with the app (the club in view), so Studio opens full; a visit or a change refreshes it
  const events = $derived((m && data.studio[m.org.id]) || []);
  // nothing kept yet: placeholders, never the first-event button over a club's real events; a failed first read: Retry
  let failed = $state(false);
  function refresh() { const o = m?.org.id; if (o) void loadStudio(o).then((ok) => { if (m?.org.id === o) failed = !ok; }); }
  $effect(() => { void data.rev; void m?.org.id; untrack(refresh); });
  const kept = $derived(!!m && m.org.id in data.studio);

  const over = (e: EventCard) => endOf(e) <= nowTs();
  const split = $derived(splitStudioEvents(events, nowTs()));
  const upcoming = $derived(split.upcoming);
  const drafts = $derived(split.drafts);
  const next = $derived(upcoming.find((e) => e.status === 'published'));
  const today = $derived(!!next && dayNo(next.startsAt) === dayNo(nowTs()));
  let seg = $state(0);
  // questions under our events that wait for the club's answer (Head+ see the count), the soonest first
  const asking = $derived(events.filter((e) => (e.questions ?? 0) > 0 && e.status === 'published' && !over(e)));
  // a club's own events open its organizer's screen; one we co-host opens as a student sees it, with our door tools
  // (cohosts.py), or, for our event team while it is ahead or on, its own screen: the door and the place to change
  const ours = (e: EventCard) => e.org.id === m?.org.id;
  const qrDay = $derived(!!next && today && staff && ours(next) && next.status === 'published');
  // Report-only roles go straight from a started event to their club's report.
  // Organizers can still open it from event management.
  const canReport = $derived(!asCreator && !!session.me?.reports && may(m, 'reports'));
  const reports = (e: EventCard) => canReport && e.status === 'published' && e.startsAt <= nowTs();
  const openRow = (e: EventCard) => (e.status === 'draft' ? sheets.editor(e.org.id, e.id)
    : !staff && m && reports(e) ? sheets.eventReport(e.id, ours(e) ? undefined : m.org.id)
    : ours(e) ? (staff ? sheets.manage(e.id) : sheets.event(e.id))
    : m && (reports(e) || staff && e.status === 'published' && !over(e)) ? sheets.manage(e.id, false, m.org.id) : sheets.event(e.id));
  // a file to my chat (the team's log, DMP's rosters): one at a time each; false from send: nothing went
  const sending = $state({ log: false, csv: false });
  async function toChat(key: keyof typeof sending, send: () => Promise<boolean | undefined>, done: string, emoji: string) {
    if (sending[key]) return;
    sending[key] = true;
    try { if (await send()) { haptic.ok(); say(done, emoji); } }
    catch (e) { haptic.error(); say(e instanceof ApiErr && e.message === 'no_dm' ? t('att.noDm') : t('common.error'), 'warning_3d'); }
    finally { sending[key] = false; }
  }
  const exportLog = () => { const oid = m?.org.id; if (oid) void toChat('log', () => withReportConsent(() => api.exportTeamLog(oid).then(() => true)), t('att.sent'), 'party_popper_3d'); };
  // members' drafts sent for approval (server organizing.submit_event): the President's and the Vices' to answer; a
  // member without the "events" right sees their own drafts and where each stands
  let answered = $state<number[]>([]); // answered here: gone from the list at once
  const reviewing = $derived(presVice && staff ? drafts.filter((e) => e.review?.askedAt && !e.review.mine && !answered.includes(e.id)) : []);
  const myDrafts = $derived(staff ? [] : drafts.filter((e) => e.review?.mine));
  const WHY: ReviewReason[] = ['details', 'when', 'cover', 'repeat', 'later'];
  async function answer(e: EventCard, why?: ReviewReason) {
    answered = [...answered, e.id];
    try { await api.reviewEvent(e.id, !why, why); haptic.ok(); say(t(why ? 'rv.returnedSay' : 'rv.approved'), why ? 'sparkles_3d' : 'party_popper_3d'); studioChanged(); }
    catch { answered = answered.filter((x) => x !== e.id); haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  const giveBack = (ev: MouseEvent, e: EventCard) => { haptic.tap(); menu(ev.currentTarget as Element, WHY.map((r) => ({ label: t(`rv.why.${r}`), onselect: () => void answer(e, r) })), 'end'); };
  const checking = $derived(events.filter((e) => e.status !== 'cancelled' && (e.toCheck ?? 0) > 0));
  const volunteering = $derived(upcoming.filter((e) => (e.volunteersAsked ?? 0) > 0)); // volunteers waiting for an answer
  const guesting = $derived(presVice && staff ? upcoming.filter((e) => (e.teamAsks ?? 0) > 0) : []); // our own people asking to come as guests: the President's and the Vices' to answer
  // drafts found in our channel's posts (server autoev.py): check and publish, one tap into the editor
  const found = $derived(staff ? drafts.filter((e) => e.fromPost && !over(e)) : []);
  // the week the coming Wednesday's memo to DMP covers (from Thursday on, the week after next; as the server's _next_week)
  const dayNow = $derived(dayNo(nowTs()));
  const nextWeek = $derived.by(() => { const mon = dayNow + (((2 - ((dayNow + 3) % 7)) % 7) + 7) % 7 + 5; return events.filter((e) => ours(e) && e.status !== 'cancelled' && dayNo(e.startsAt) >= mon && dayNo(e.startsAt) < mon + 7).length; });
  const wednesday = $derived((dayNow + 3) % 7 === 2 && (nowTs() + 5 * 3600) % 86400 < 18 * 3600);
  const memoDue = $derived(may(m, 'memo') && nextWeek > 0 && ((dayNow + 3) % 7 === 1 || wednesday));
  const fresh = $derived(waiting + (round?.counts?.new ?? 0));
  const askRecruit = $derived(roster && (casting || may(m, 'profile')) && !recruiting && !round && termJustStarted());
  // the club's creator alone in it, often not its President: invite them, then hand it over in Team
  // "I am the President" hides it for that club on this device
  const PRES = 'kbtu.presOk';
  let presOk = $state<number[]>((() => { try { return JSON.parse(localStorage.getItem(PRES) ?? '[]'); } catch { return []; } })());
  function iAmPres(id: number) { haptic.tap(); presOk = [...presOk, id]; try { localStorage.setItem(PRES, JSON.stringify(presOk)); } catch { /* blocked */ } }
  // one row: invite them (the ask says how the club is handed over after) or "I am the President"
  const presMenu = (ev: MouseEvent) => { const org = m!.org; menu(ev.currentTarget as Element, [
    { label: sw('studio.invitePres'), onselect: async () => { if (await sheets.ask({ title: sw('studio.invitePres'), text: sw('studio.todoPresHint'), ok: sw('studio.invitePresGo'), cancel: t('common.cancel') })) shareInvite(org); } },
    { label: sw('studio.todoPresMe'), onselect: () => iAmPres(org.id) },
  ], 'end'); };
  const alone = $derived(m?.role === 'president' && !presOk.includes(m.org.id) && (card?.members ?? 2) <= 1);
  const noUser = $derived(m?.role === 'president' && !!session.me && !session.me.tg.username);
  // DMP picked (DMP is an org in Studio with wider rights): its registry of every club (the month's numbers,
  // rosters, the ✓, short names, the week's memos) opens from here, and every roster goes to my chat as a CSV
  const dmp = $derived(!!m?.oversee);
  let memos = $state(0);
  $effect(() => { void data.rev; if (dmp) api.registryMemos().then((l) => (memos = l.length)).catch(() => {}); else memos = 0; });
  const exportCsv = () => void toChat('csv', () => { haptic.tap(); return api.registryExport().then(() => true); }, t('reg.sent'), 'sparkles_3d');
  // DMP's list: students who say they're the one listed under another name, for this club's President to confirm;
  // DMP's Studio: every club's without a President. An admin's fallback is in the Admin sheet
  const claimOrg = $derived(dmp ? undefined : m?.org.id);
  const refreshClaims = () => { if (m?.role === 'president' || dmp) api.rosterRequests(claimOrg).then((l) => (claims = l.length)).catch(() => {}); else claims = 0; };
  $effect(() => { void data.rev; void m?.org.id; void dmp; refreshClaims(); });
  // Waiting applications (or no casting right) open the inbox; otherwise straight to the round's board or its form.
  const recruitTile = $derived(casting || roster);
  const openRecruit = () => (roster && (waiting || !casting) ? sheets.joinInbox(m!.org.id) : round ? sheets.roundBoard(m!.org.id) : sheets.roundSetup(m!.org.id, null, refreshRound));
  // Secret Santa (server santa.py): one row. No game: its welcome (SantaHi, the one place to start it); a game running:
  // how many play, and its management
  const santa = $derived(events.find((e) => e.santa && e.status === 'published' && (e.endsAt ?? e.startsAt) > nowTs()));
  const startSanta = () => { if (m) { haptic.tap(); if (santa) sheets.manage(santa.id); else sheets.santaHi(m.org.id); } };
  // + is a new event, straight into the editor (any member: theirs is a draft the President or a Vice approves). News
  // and a casting post are rare: one row deeper, in the club's group
  const writes = $derived<MenuItem[]>(may(m, 'posts') ? [
    ...(!m?.storiesLocked ? [{ label: sw('studio.postShort'), icon: PenLine, onselect: () => sheets.composer(m!.org.id) }] : []),
    { label: t('casting.mark'), icon: Megaphone, onselect: () => sheets.composer(m!.org.id, undefined, true) },
  ] : []);
  let all = $state(false);
  const going = (e: EventCard) => `${e.taken}${e.seats ? ' / ' + e.seats : ''}`;
  const when = (e: EventCard) => `${relDay(e.startsAt)}, ${time(e.startsAt)} · ${placeOf(e.place, e.online)}`;
  const todoN = $derived(coAsks.length + reviewing.length + found.length + asking.length + checking.length + volunteering.length + guesting.length
    + (claims ? 1 : 0) + (alone ? 1 : 0) + (memoDue ? 1 : 0) + (askRecruit ? 1 : 0) + (noUser ? 1 : 0));
  // a club made by mistake (club presidents): its President deletes it while nobody else is in it and no event
  // went out (the server checks it too, logic.delete_org); otherwise the row says why
  const ownClub = $derived(m?.role === 'president' && m.org.kind === 'club' && !m.org.official);
  const emptyClub = $derived(members <= 1 && events.every((e) => e.status === 'draft'));
  async function deleteClub() {
    if (!m || !emptyClub) return;
    const org = m.org;
    if (!(await sheets.ask({ title: sw('studio.delAsk', { club: nameOf(org) }), text: sw('studio.delText'), ok: sw('studio.del'), cancel: t('common.cancel'), danger: true }))) return;
    try { await api.deleteOrg(org.id); haptic.warn(); say(sw('studio.deleted'), 'waving_hand_3d_default'); await loadMe(); studioChanged(); }
    catch { haptic.error(); say(sw('studio.delNo'), 'warning_3d'); }
  }
</script>

<!-- One calm page on the app's ground, the Profile's way: who we are with the one way to make something (+, a new
     event); the event of the day as the Afisha shows it, with its door; what waits for us; our events; the club's places.
     Each part a solid group with its own head; icons are plain grey glyphs; the only filled button is the one in sight. -->
<div class="page stagger" class:scroll={!onTitle} class:inpane={!!onTitle}>
  {#if m}
    <StudioHeader {m} {mine} {onTitle} {members} {staff} {asCreator}
      showRoll={staff && !(today && next && ours(next))}
      onClub={(org) => { ui.club = org; seg = 0; all = false; }} onRole={() => { seg = 0; }} />

    {#if today && next}
      <StudioDay {next} {staff} ours={ours(next)} {qrDay} {openRow} {when} {going} />
    {/if}

    {#if todoN}
      <Section title={sw('studio.todo')} count={todoN}>
        <Group>
          {#if noUser}<!-- "Message the club" is a DM to the President: without a @username nobody can write (lib/clubdm); the app reads it at launch -->
            <Row icon={TriangleAlert} title={sw('studio.noUserT')} subtitle={sw('studio.noUserHow')} />{/if}
          {#each coAsks as x (x.event.id)}
            <Row title={x.event.title} subtitle={t('co.ask', { club: nameOf(x.host) })}>
              <!-- a row with buttons at its end can't be a button: its picture opens the event, to read before the yes -->
              {#snippet lead()}<button class="lb" onclick={() => sheets.event(x.event.id)} aria-label={x.event.title}>{#if x.event.cover}<img draggable="false" class="cov" src={coverFor(x.event.cover, 'list')!.thumb} alt="" />{:else}<OrgLogo org={x.host} size={30} />{/if}</button>{/snippet}
              {#snippet trailing()}<span class="yn"><IconButton icon={X} size="s" kind="gray" label={sw('co.no')} onclick={(ev) => coNo(ev, x)} />
                <Button kind="secondary" size="s" onclick={() => coAnswer(x, true)}>{t('co.yes')}</Button></span>{/snippet}
            </Row>
          {/each}
          {#each reviewing as e (e.id)}
            <!-- a member's draft: the picture opens it in the editor; a reason from the list sends it back, yes publishes it -->
            <Row title={e.title} subtitle={sw('rv.ask')}>
              {#snippet lead()}<button class="lb" onclick={() => openRow(e)} aria-label={t('studio.edit')}><Poster item={e} size={40} radius={10} /></button>{/snippet}
              {#snippet trailing()}<span class="yn"><IconButton icon={X} size="s" kind="gray" label={t('rv.return')} onclick={(ev) => giveBack(ev, e)} />
                <Button kind="secondary" size="s" onclick={() => { haptic.tap(); void answer(e); }}>{t('rv.approve')}</Button></span>{/snippet}
            </Row>
          {/each}
          {#if claims}<Row icon={UsersRound} title={sw('ro.reqTitle')} count={claims} accessory="chevron" onclick={() => sheets.rosterRequests(refreshClaims, claimOrg)} />{/if}
          {#if alone}<Row icon={Crown} title={sw('studio.todoPres')} accessory="chevron" onclick={presMenu} />{/if}
          {#if memoDue}<Row icon={Mail} title={sw('studio.todoMemo')} subtitle={sw('studio.todoMemoBy', { n: nextWeek })} accessory="chevron" onclick={() => sheets.memo(m.org.id)} />{/if}
          {#if askRecruit}<Row icon={UserPlus} title={sw('studio.todoRecruit')} subtitle={sw('studio.todoRecruitHint')} accessory="chevron" onclick={openRecruit} />{/if}
          {#each asking as e (e.id)}
            <Row icon={MessageCircle} title={e.title} subtitle={sw('studio.questions')} count={e.questions} accessory="chevron" onclick={() => sheets.comments('event', e.id, e.title, () => void refresh())} />
          {/each}
          {#each checking as e (e.id)}
            <Row icon={ReceiptIcon} title={e.title} subtitle={sw('studio.toCheck')} count={e.toCheck} accessory="chevron" onclick={() => sheets.attendees(e.id)} />
          {/each}
          {#each volunteering as e (e.id)}
            <Row icon={HandHeart} title={e.title} subtitle={sw('studio.todoVol')} count={e.volunteersAsked} accessory="chevron" onclick={() => sheets.volunteers(e.id, e.needsVolunteers ?? 0)} />
          {/each}
          {#each found as e (e.id)}
            <!-- the post's picture on it; the eye: as students will see it, the pencil: the editor (EventManage's two doors) -->
            <Row title={e.title} subtitle={sw('studio.fromPost')}>
              {#snippet lead()}<button class="lb" onclick={() => { haptic.tap(); sheets.draftPreview(e.id); }} aria-label={t('ed.preview')}><Poster item={e} size={40} radius={10} /></button>{/snippet}
              {#snippet trailing()}<span class="yn"><IconButton icon={Eye} size="s" label={t('ed.preview')} onclick={() => { haptic.tap(); sheets.draftPreview(e.id); }} />
                <IconButton icon={Pencil} size="s" label={t('studio.edit')} onclick={() => openRow(e)} /></span>{/snippet}
            </Row>
          {/each}
          {#each guesting as e (e.id)}
            <Row icon={UsersRound} title={e.title} subtitle={t('ta.caption')} count={e.teamAsks} accessory="chevron" onclick={() => sheets.manage(e.id)} />
          {/each}
        </Group>
      </Section>
    {/if}

    {#if myDrafts.length}
      <Section title={sw('rv.mine')} count={myDrafts.length}>
        <Group>
          {#each myDrafts as e (e.id)}
            <Row dense title={e.title} accessory="chevron" onclick={() => openRow(e)}
              subtitle={e.review?.reason ? t('rv.returned', { why: t(`rv.why.${e.review.reason}`) }) : e.review?.askedAt ? sw('rv.wait') : sw('rv.draft')}>
              {#snippet lead()}<Poster item={e} size={40} radius={10} />{/snippet}
            </Row>
          {/each}
        </Group>
      </Section>
    {/if}

    <!-- our events: Upcoming, Drafts, Past; each a plain row (its cover small, when and where, how many come) -->
    {#if events.length}
      <StudioEvents {events} {upcoming} {drafts} past={split.past} {today} {next} {staff} bind:seg bind:all {openRow} {when} {going} />
    {:else if !kept}
      {#if failed}<EmptyState onretry={refresh} />{:else}<Skeleton kind="cards" n={2} />{/if}
    {:else}<!-- a club with no event yet: its first one is the screen's one main button (a member's: a draft for approval) -->
      <Button kind="primary" size="l" full onclick={() => sheets.editor(m.org.id)}>{#snippet icon()}<Plus size={20} />{/snippet}{sw('ed.new')}</Button>
    {/if}

    {#if dmp}
      <Section title={t('tab.dmp')}>
        <Group>
          <Row icon={BookUser} title={t('reg.title')} subtitle={sw('reg.studioSub')} count={data.registry?.length ?? 0} accessory="chevron" onclick={() => sheets.registry()} />
          {#if memos}<Row icon={Mail} title={t('reg.memos')} count={memos} accessory="chevron" onclick={() => sheets.registry('memos')} />{/if}
          <Row icon={Network} title={t('ct.dmp')} subtitle={t('ct.dmpSub')} accessory="chevron" onclick={() => sheets.dmpChats()} />
          <Row icon={FileDown} title={sw('reg.export')} subtitle={sw('reg.exportSub')} disabled={sending.csv} onclick={exportCsv} />
        </Group>
      </Section>
    {/if}

    <!-- the club's places, the ones used most first; each a plain row one tap from its page. Writing to followers
         (news, a casting post) lives here, a level under the +: rarer than an event -->
    <Section title={sw('studio.club')}>
      <div class="tools"><Group>
        <Row icon={Users} title={t('page.team')} subtitle={removals ? t('team.removals') : undefined} count={removals} accessory="chevron" onclick={() => sheets.team()}>
          <!-- the faces fill what the row leaves: whole ones only (the line wraps the rest out of sight) -->
          {#snippet detail()}<span class="faces" aria-hidden="true">{#each faces as r (r.person.id)}<Avatar person={r.person} size={28} tappable={false} />{/each}</span>
            <span class="n num">{data.team[m.org.id]?.length ?? members}</span>{/snippet}
        </Row>
        {#if writes.length}<Row icon={PenLine} title={sw('studio.write')} menu={writes} />{/if}
        {#if recruitTile}<Row icon={UserPlus} title={cw('cast.card')} value={fresh ? undefined : round?.open ? cw('cast.until', { when: dayMonth(round.closesAt) }) : cw(round ? 'cast.intakeClosed' : recruiting ? 'jr.always' : 'studio.recruitClosed')} count={fresh} accessory="chevron" onclick={openRecruit} />{/if}
        {#if areaOn('mc') && session.mcOrg === m.org.id && may(m, 'casting')}<Row icon={Users} title="KBTU SMP" accessory="chevron" onclick={() => sheets.mc(true)} />{/if}
        {#if m.ako}<Row icon={GraduationCap} title={t('studio.ako')} accessory="chevron" onclick={() => { haptic.tap(); void import('./AkoDesk.svelte').then((x) => open(x.default, { org: m.org.id, slug: m.org.slug })); }} />{/if}
        {#if may(m, 'memo')}<Row icon={Mail} title={t('studio.memoShort')} accessory="chevron" onclick={() => sheets.memo(m.org.id)} />{/if}
        <!-- the volunteers ledger's club alone keeps the old sessions page: its leaving QR and door hand-over live only there -->
        {#if vol?.ledger && (staff || presVice)}<Row icon={QrCode} title={t('scr.page')} accessory="chevron" onclick={() => { haptic.tap(); sheets.screens(undefined, m.org.id); }} />{/if}
        {#if staff && (SANTA_ON || santa)}<Row icon={Gift} title={t('santa.title')} value={santa ? tn('santa.playing', santa.taken) : undefined} accessory="chevron" onclick={startSanta} />{/if}
        {#if path}<Row icon={MountainSnow} title={t('op.title')} value={path.steps.top ? t('op.atTop') : t('op.level', { n: level })} accessory="chevron" onclick={openAscent} />{/if}
        {#if vol?.ledger}<Row icon={HandHeart} title={sw('ledg.title')} value={data.vol ? swn('ledg.count', data.vol.people.length) : undefined} accessory="chevron" onclick={() => sheets.volLedger()} />{/if}
        {#if vol?.mine}{@const mine = vol.mine}<Row icon={Clock} title={sw('ledg.mine')} value={volLine(mine)} accessory="chevron" onclick={() => sheets.volPerson(mine.id, true)} />{/if}
        <!-- the team's log to my chat as a file (the report's own consent asks first) -->
        {#if canReport}<Row icon={FileDown} title={t('evr.export')} subtitle={t('evr.consentT')} disabled={sending.log} onclick={exportLog} />{/if}
        {#if may(m, 'profile')}<Row icon={Pencil} title={t('ce.title')} accessory="chevron" onclick={() => sheets.clubEdit(m.org.id)} />{/if}
      </Group></div>
    </Section>

    <!-- a club made by mistake: shown only while it can go (nobody else in it, no event out; the server checks too) -->
    {#if ownClub && emptyClub}
      <Group><Row tone="destructive" icon={Trash2} title={sw('studio.del')} onclick={deleteClub} /></Group>
    {/if}
  {/if}
  <div class="tail"></div>
</div>

<style>
  /* the Profile's rhythm: 16 between the parts, each its own head over a solid group */
  .page { position: absolute; inset: 0; display: flex; flex-direction: column; gap: var(--gap-group); padding: var(--page-top) var(--gutter) 0; }
  .page > :global(*) { flex-shrink: 0; }
  .inpane { position: static; padding: 0; } /* the pane is the scroller, with its own edges */

  .yn { display: flex; align-items: center; gap: var(--s-2); }
  .lb { display: flex; padding: 0; border: 0; background: none; cursor: pointer; }
  .lb:active { opacity: 0.7; }
  .cov { width: 30px; height: 30px; border-radius: var(--r-xs); object-fit: cover; }

  /* the Team row's faces: as many whole ones as fit (the wrap hides the rest), overlapping */
  /* engine: Row's detail taking the width the title leaves (here: the title keeps its words, the faces get the rest) */
  .tools :global(.row:has(.faces) .txt) { flex: none; max-width: 42%; }
  .tools :global(.row:has(.faces) .end) { flex: 1 1 auto; min-width: 0; justify-content: flex-end; }
  .faces { flex: 0 1 auto; min-width: 0; height: 32px; padding: 2px; display: flex; flex-wrap: wrap; row-gap: 8px; justify-content: flex-end; overflow: hidden; }
  .faces :global(.av) { box-shadow: 0 0 0 2px var(--surface-solid); }
  .faces :global(.av + .av) { margin-left: -8px; }
  @media (max-width: 359px) { .faces { display: none; } } /* no room for a whole face beside the title */
  .n { margin-left: var(--s-1); color: var(--text-3); font-weight: 450; }
  .tail { height: calc(var(--bottom) + 24px); }
</style>
