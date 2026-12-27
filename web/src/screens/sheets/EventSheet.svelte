<script lang="ts">
  // Event sheet: the poster whole, under it whose it is, what, when and where (EventHero), save and share
  // beside the organisation; then one slab of facts (the price and the seats, the way there, which friends go), then the
  // one action in the bottom bar, alone (Going / price / ticket / waitlist). Cancelling a sign-up lives on the ticket.
  // Everything secondary follows as plain rows.
  // The organizing team's tools are one group under its own heading: the door (Member+), attendees, edit, cancel (Head+).
  // `preview`: the editor's unsaved form, shown exactly as students will see it (no team tools, buttons inert).
  // `tall`: its header shows in the tap's frame and the rest comes after (the page a frame later, the details from the
  // server), so the sheet has its full height from the start and the island its place: neither moves as they arrive.
  // Its parts live in ./event/: the header, the album, the rating, the team's tools, the classes that day, volunteers,
  // a meeting's answers and the footer's action.
  import Linked from '../../ui/Linked.svelte';
  import Share from '@lucide/svelte/icons/share';
  import Lock from '@lucide/svelte/icons/lock';
  import MessagesSquare from '@lucide/svelte/icons/messages-square';
  import VideoCall from '@lucide/svelte/icons/video';
  import Ticket from '@lucide/svelte/icons/ticket';
  import TournamentRows from './TournamentRows.svelte';
  import Hourglass from '@lucide/svelte/icons/hourglass';
  import Gift from '@lucide/svelte/icons/gift';
  import Eye from '@lucide/svelte/icons/eye';
  import UserPlus from '@lucide/svelte/icons/user-plus';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import Link from '@lucide/svelte/icons/link';
  import Send from '@lucide/svelte/icons/send';
  import FileText from '@lucide/svelte/icons/file-text';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import { appStartParam } from '../../lib/links';
  import { fw } from '../../lib/i18n/forumb';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import KriIcon from '../../ui/KriIcon.svelte';
  import CalendarHeart from '@lucide/svelte/icons/calendar-heart';
  import { onMount } from 'svelte';
  import AiBadge from '../../ui/AiBadge.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import DiscordMark from '../../ui/DiscordMark.svelte';
  import Santa from './Santa.svelte';
  import Tag from '../../ui/Tag.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import EventPlaceRow from '../../ui/EventPlaceRow.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Section from '../../ui/Section.svelte';
  import Notice from '../../ui/Notice.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import EventHero from './event/EventHero.svelte';
  import EventAlbum from './event/EventAlbum.svelte';
  import EventRating from './event/EventRating.svelte';
  import EventTools from './event/EventTools.svelte';
  import EventDay from './event/EventDay.svelte';
  import EventVolunteers from './event/EventVolunteers.svelte';
  import MeetingAnswers from './event/MeetingAnswers.svelte';
  import EventAction from './event/EventAction.svelte';
  import { eventPlace } from '../../lib/map';
  import { meetHost } from '../../lib/meet';
  import { eventDescription, eventLinks } from '../../lib/eventLinks';
  import { endOf } from '../../lib/eventTime';
  import { api, ApiErr, translated, type EventCard, type EventFull, type EventUpdate, type Id, type Media } from '../../lib/api';
  import { say, ui, type Overlay } from '../../lib/state/ui.svelte';
  import { data, eventById, eventDetails, eventTeamChunk, studioChanged, phrase } from '../../lib/state/data.svelte';
  import { toggleJoin } from '../../lib/state/going';
  import { session, kriOn, onMap } from '../../lib/state/session.svelte';
  import { may, inner, onTeam } from '../../lib/perms';
  import { t, tn, money, friendsLine, placeOf } from '../../lib/i18n/index.svelte';
  import { time, nowTs, dayMonthShort, ago } from '../../lib/time';
  import { inApp } from '../../lib/native';
  import { openLink, haptic, shareCard } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { irisFrom, sheets } from '../../lib/state/sheets';
  import { nameOf, schoolName } from '../../lib/short';
  import { eventLook } from '../../lib/ux';

  // album: the bot's ph_ link, the guests' album opens over the sheet once its details are in
  let { overlay, id, preview, album }: { overlay: Overlay; id: Id; preview?: EventFull; album?: boolean } = $props();

  // EventHero's ticket look: the picture takes the sheet's top edge to edge
  const bleed = $derived(!preview && eventLook === 'ticket');
  let detail = $state<EventFull | null>(null);
  // a school's own event opened by another school's student (its link): whose it is, nothing else (server seats._event)
  // unset: a verified student with no school known, sent to Settings; the school picked there asks again (the read below)
  // missing: deleted, or a draft (an old bot link, a forwarded one): said so, never a blank sheet
  // club: a team-only event opened by its link from outside the club (server seats._event): the club and its way in
  let onlyFor = $state(''), unset = $state(false), missing = $state(false), club = $state<{ id: Id; name: string } | null>(null);
  let loading = $state(true), loadFailed = $state(false), retry = $state(0);
  // the club's own way in: its open round, else a request while it takes them, else its page (its footer says what is possible)
  const joinClub = (id: Id) => {
    const o = [...data.orgs, ...data.small].find((x) => x.id === id);
    if (o?.round && !o.round.applied) sheets.roundApply(id, 'link');
    else if (o?.recruiting && !o.round && !o.myRequest) toggleJoin(id);
    else sheets.club(id);
  };
  const oops = () => { haptic.error(); say(t('common.error'), 'warning_3d'); };
  const reload = () => api.event(id).then((d) => (detail = d)).catch(() => {});
  const setDetail = (d: EventFull) => (detail = d);
  const put = (p: Partial<EventFull>) => { if (detail) detail = { ...detail, ...p }; };
  // a change on the shared card and the details at once
  const patch = (p: Partial<EventCard>) => { const card = eventById(id); if (card) Object.assign(card, p); put(p); };
  $effect(() => {
    void session.me?.student?.school; void session.me?.memberships?.length; // joined the club meanwhile: the event opens
    void retry;
    if (preview) return;
    let active = true;
    loading = true; loadFailed = false; onlyFor = ''; unset = false; missing = false; club = null;
    eventDetails(id).then((d) => { if (active) { detail = d; club = null; } }).catch((x) => {
      if (!active) return;
      detail = null; missing = x instanceof ApiErr && x.code === 'not_found';
      const school = x instanceof ApiErr && x.message === 'school';
      const members = x instanceof ApiErr && x.message === 'members_only';
      if (school) { onlyFor = String(x.data.school ?? ''); unset = !!x.data.unset; }
      club = members ? x.data.club as { id: Id; name: string } : null;
      loadFailed = !missing && !school && !members;
    }).finally(() => { if (active) loading = false; });
    return () => { active = false; };
  });

  // the shared card is the live source (it changes when you tap Going); details add the text
  const e = $derived(preview ?? eventById(id) ?? detail);
  // an online event's link: the row says where it leads, its host always in sight (a typed link may be any https host)
  // the link only from the event just loaded (a card the app holds may carry one since changed or removed); https, a
  // plain host, never Telegram's own (it would open inside Telegram as a deep link): the server's rule, checked again
  const meetUrl = $derived(preview ? preview.onlineUrl : detail?.id === id ? detail.onlineUrl : null);
  const meetAt = $derived(meetHost(meetUrl));
  let soon = $state(false), later = $state(false);
  // each a task after a frame was drawn (a frame's own requestAnimationFrame runs before that same frame is drawn when
  // the tap was a touch): the header first, the first screen next, then what is below it
  const after = (fn: () => void) => { let k = 0; const f = requestAnimationFrame(() => (k = setTimeout(fn) as unknown as number)); return () => { cancelAnimationFrame(f); clearTimeout(k); }; };
  onMount(() => { let stop = after(() => { soon = true; stop = after(() => (later = true)); }); return () => stop(); });
  let raw = $state(false); // the description as typed, not the AI's translation
  const aiAbout = $derived(!preview && !!detail && translated(detail, 'description'));
  // The description's original addresses keep their destinations even when the prose is translated.
  const links = $derived(eventLinks(preview ? preview.description : detail?.orig?.description ?? detail?.description,
    [meetUrl, e?.externalUrl, detail?.chat, detail?.discuss]));
  // the Minecraft server's event: its builds' place in the Forum, one tap from here (when that place is on)
  const smp = $derived(!!session.me?.forumMc && !preview && !!e?.externalUrl && appStartParam(e.externalUrl) === 'mc');
  const about = $derived(eventDescription((preview?.description ?? (aiAbout && raw ? detail?.orig?.description : detail?.description)) ?? '',
    links.map((link) => link.url)));
  const st = $derived(e?.my?.status);
  // a team event: my team follows my sign-up (made or joined with the same tap, server evteams.signup)
  let seenSt: string | null = null;
  $effect(() => {
    const now = st ?? '';
    if (!preview && (e?.teamMax || e?.santa) && seenSt !== null && now !== seenSt) void reload();
    seenSt = now;
  });
  const going = $derived(st === 'going');
  const full = $derived(!!e && e.seats != null && e.taken >= e.seats && st !== 'going' && st !== 'hold');
  const cancelled = $derived(e?.status === 'cancelled');
  // what it costs, said once under the title (a club's own meeting or a partner's event names no price)
  const cost = $derived(!e ? '' : e.price ? money(e.price) : e.guestHost || inner(e) || e.meeting ? '' : t('event.free'));
  const seatsLeft = $derived(!e?.seats ? '' : e.taken >= e.seats ? t('event.full') : tn('event.seatsLeft', e.seats - e.taken));
  // pictures that are no one's album photos (the header's, a document's pages) in the photo viewer
  const viewPics = (list: Media[], i: number) => sheets.photos(list.map((x, k) => ({ ...x, id: x.id ?? -k - 1, by: null, mine: true, canDelete: false })), i);
  // a place that leads somewhere has a row (our map for a room or a campus spot, 2GIS, the meeting's link); the picture says it in words
  const found = $derived(e && !e.online ? onMap(eventPlace(e.place, e.placeUrl)) : null);
  const leads = $derived(!e ? false : e.online ? !!(meetUrl && meetAt) : !!found);
  const started = $derived(!!e && e.startsAt <= nowTs());
  // the registration deadline closes "Going" for those not in yet
  const inLine = $derived(st === 'going' || st === 'hold' || st === 'waitlist');
  const regShut = $derived(!!e?.regUntil && e.regUntil <= nowTs() && !inLine);
  const canInvite = $derived(!preview && !!session.me?.student && !!e && e.status === 'published' && !started && (e.visibility ?? 'public') === 'public');
  const over = $derived(!!e && endOf(e) <= nowTs());
  const shut = $derived(started && !e?.lateSignup); // late sign-up: "Going" stays until the end (over comes first)

  const mem = $derived(session.me?.memberships.find((m) => m.org.id === e?.org.id) ?? null);
  const crew = $derived(!preview && !!e && e.status === 'published' && may(mem, 'door'));
  const head = $derived(may(mem, 'events'));
  // a co-hosted event's other club (server cohosts.py): its people get their tools (EventTools), not the report button
  const coMem = $derived(e?.coHost ? session.me?.memberships.find((m) => m.org.id === e.coHost!.id) ?? null : null);
  // the host club's own people come as guests by its President's or a Vice's yes (server seats.team_ask); a yes turns
  // this back into the usual Going
  const teamOnly = $derived(!preview && !!e && !going && st !== 'hold' && !e.guestHost && onTeam(e, session.me?.memberships));
  // a leaders meeting's invitee, or a club meeting's member: the footer asks yes or no
  const asked = $derived(!!e && ((e.visibility === 'leaders' && !crew) || (e.meeting && crew)) && !going && !started);
  // the footer's button signs me up (or puts me in line when full): its own branches in EventAction, in short
  const canGo = $derived(!!e && !preview && !cancelled && !inLine && (asked || !(over || e.externalUrl || teamOnly || e.guestList || shut || regShut)));
  // the sign-up funnel's "could": once a sheet, as the footer first shows (a tap changes my status before the answer)
  let judged = false;
  $effect(() => { if (judged || !e || !soon) return; judged = true; if (canGo) count('signup.can'); });

  // ---- a leaders meeting: DMP sees every club's answers ----
  let answers = $state<import('../../lib/api').LeadersAnswer[] | null>(null);
  $effect(() => { if (e?.visibility === 'leaders' && head && crew) api.leadersAnswers(id).then((l) => (answers = l)).catch(() => {}); });

  // ---- the organizer's updates: the newest under the title, the rest one tap away; Head+ write them in EventTools ----
  const ups = $derived(detail?.updates ?? []);
  let allUps = $state(false);
  async function removeUpdate(u: EventUpdate) {
    if (!(await sheets.ask({ title: t('upd.deleteAsk'), ok: t('upd.delete'), cancel: t('common.cancel'), danger: true }))) return;
    try { await api.deleteUpdate(id, u.id); if (detail) put({ updates: detail.updates.filter((x) => x.id !== u.id) }); haptic.soft(); say(t('say.updDeleted'), 'waving_hand_3d_default'); }
    catch { say(t('common.error'), 'warning_3d'); }
  }
  // ---- the guests' album (EventAlbum): the footer's "Add photos" and "See" reach it, its uploads show on both ----
  let albumBox = $state<ReturnType<typeof EventAlbum>>();
  let adding = $state(0);

  async function cancelEvent() {
    if (!(await sheets.ask({ title: t('studio.cancelAsk'), text: t('studio.cancelText'), ok: t('studio.cancelGo'), cancel: t('tk.keep'), danger: true }))) return;
    try { await api.cancelEvent(id); studioChanged(); haptic.warn(); say(t('say.eventCancelled'), 'crying_face_3d'); }
    catch { say(t('common.error'), 'warning_3d'); }
  }

  // mine: "My link", the same card as Share (every student's card carries their share code, server seats.ev_ref), so who signs up by it counts for me (EventManage's "Who brought")
  function share(mine = false) {
    if (!e) return; // the Button gives the tap
    if (mine) haptic.tap();
    count('do.share');
    // absolute date: the card is read later, when "tomorrow" is wrong
    shareCard({ kind: 'ev', id: String(id) })
      .then((sent) => { if (sent) say(mine ? t('event.myLinkSent') : phrase('say.shared'), 'party_popper_3d'); })
      .catch(oops);
  }
  // with the side pills (ui.pills): Share is the top pill (Overlay.action), the save stays in the header; on a phone
  // inside Telegram both stay there
  $effect(() => { overlay.action = !ui.pills ? undefined : e && !preview ? { icon: Share, label: t('event.share'), run: () => share() } : null; });
</script>

<Sheet {overlay} icon={CalendarHeart} title={preview ? t('cap.preview') : t('cap.event')} tall glassfoot bleed={bleed && !!e}>
  {#if e}
    {#if preview}<p class="pv"><Tag tone="accent"><Eye size={15} />{t('event.preview')}</Tag></p>{/if}
    <EventHero {id} {e} preview={!!preview} route={found?.kind} view={viewPics} share={() => share()} />

    <!-- the rest of the first screen and the bar a frame later: in the tap's frame the sheet is still the tapped poster
         (its rise starts there, ui/rise.ts), only the header shows -->
    {#if soon}
    <div class="page" class:stagger={!preview && eventLook !== 'card'}>

    {#if going && detail?.mySanta && !cancelled}<Santa {id} {e} mine={detail.mySanta} />{/if}
    <!-- Secret Santa's terms (server santa.py), the same for the whole team: the gift's budget; the wishlists' deadline
         for one not in yet (one who is in reads the draw's time on their card); the gifts day by its name -->
    {#if e.santa && !cancelled && !over}
      <Group>
        {#if e.santa.budget}<Row icon={Gift} title={t('santa.budget')} value={t('santa.upTo', { sum: money(e.santa.budget) })} />{/if}
        {#if !e.santa.drawn && e.regUntil && !going}<Row icon={Hourglass} title={t('santa.until')} value="{dayMonthShort(e.regUntil)}, {time(e.regUntil)}" whole />{/if}
        <Row icon={CalendarHeart} title={t('santa.day')} value="{dayMonthShort(e.startsAt)}, {time(e.startsAt)}" whole />
      </Group>
    {/if}

    {#if detail}
      <!-- the guests' album first, right under the header (after the event it's what the sheet is about) -->
      <EventAlbum bind:this={albumBox} bind:adding {id} {detail} meeting={!!e.meeting} {over} open={!!album} onchange={setDetail} {oops} />
      <EventRating {id} {detail} onchange={setDetail} {oops} />
    {/if}

    {#if e.visibility === 'leaders' && head && crew && answers}
      <Group caption="{t('lead.answers')} · {answers.reduce((n, a) => n + a.people.filter((p) => p.answer === 'yes').length, 0)} / {answers.reduce((n, a) => n + a.people.length, 0)}">
        {#each answers as a (a.org.id)}
          <Row dense title={nameOf(a.org)} subtitle={a.people.map((p) => `${p.answer === 'yes' ? '✓' : p.answer === 'no' ? '✕' : '…'} ${p.fullName}`).join(' · ')}>
            {#snippet lead()}<OrgLogo org={a.org} size={28} />{/snippet}
          </Row>
        {/each}
      </Group>
    {/if}

    {#if ups.length}
      <!-- the organizer's updates: the newest under the facts' head in the accent, the rest one tap away -->
      <div class="ups">
        {#each allUps ? ups : ups.slice(0, 1) as u, i (u.id)}
          <Notice tone={i > 0 ? 'neutral' : 'accent'} icon={Megaphone} title="{t('upd.title')} · {ago(u.at)}"
            action={u.canDelete ? { label: t('upd.delete'), onclick: () => removeUpdate(u) } : undefined}><p class="fs-body up-b">{u.body}</p></Notice>
        {/each}
        {#if ups.length > 1 && !allUps}<span class="lnk"><Button kind="plain" size="s" onclick={() => (allUps = true)}>{t('upd.more', { n: ups.length - 1 })}</Button></span>{/if}
      </div>
    {/if}

    <!-- the facts in one slab: what it costs and what is left, the way there (a row only when it leads somewhere: a
         chevron opens the map, an arrow leaves for 2GIS or the meeting), who of mine goes and calling the rest -->
    {#if (!cancelled && !over && (cost || e.seats)) || leads || (!cancelled && (e.friends.length || canInvite))}
    <Group>
      {#if !cancelled && !over && (cost || e.seats)}
        <Row icon={Ticket} title={cost || seatsLeft} value={cost ? seatsLeft || undefined : undefined} invalid={full && !!cost} whole
          subtitle={e.price && e.freeFirst && !started ? (e.freeLeft ? t('event.freeFirst', { n: e.freeLeft, of: e.freeFirst }) : t('event.freeFirstGone')) : undefined} />
      {/if}
      {#if leads}
        <!-- online: the meeting opens outside, the server checked the link (core.online_url) -->
        {#if e.online}<Row icon={VideoCall} title={placeOf(e.place, true)} subtitle={meetAt ?? undefined} accessory="external" onclick={() => openLink(meetUrl!, true)} />
        {:else if found}<EventPlaceRow place={e.place} {found} />{/if}
      {/if}
      {#if !cancelled && e.friends.length}
        <Row title={friendsLine(e.friends.map((f) => f.name), over)}>
          {#snippet lead()}<span class="stack">{#each e.friends.slice(0, 4) as f (f.id)}<Avatar person={f} size={28} />{/each}</span>{/snippet}
          {#snippet trailing()}{#if canInvite}<IconButton icon={UserPlus} kind="tinted" size="s" label={t('inv.title')} onclick={() => sheets.invite(id, e.title)} />{/if}{/snippet}
        </Row>
      {:else if !cancelled && canInvite}<Row icon={UserPlus} title={t('inv.title')} accessory="chevron" onclick={() => sheets.invite(id, e.title)} />{/if}
    </Group>
    {/if}

    {#if (e.meeting || e.visibility === 'leaders') && st === 'cancelled' && e.my?.cancelReason === 'self' && !started}
      <p class="fs-sub dim note">{e.my.note ? t('meet.yourNo', { why: e.my.note }) : t('meet.yourNoBare')}</p>{/if}
    {#if e.my?.status === 'cancelled' && (e.my.cancelReason === 'receipt_rejected' || e.my.cancelReason === 'hold_expired') && !over}
      <Notice tone="warning" text={t(e.my.cancelReason === 'receipt_rejected' ? 'pay.rejected' : 'pay.holdGone')} />
    {/if}

    <!-- below the first screen: built a frame after the sheet appears, so its rise starts at once -->
    {#if later}
    {#if detail?.teams && !preview && !cancelled}
      {#await eventTeamChunk()}
        <Skeleton n={1} />
      {:then { default: EventTeam }}
        <EventTeam {detail} {going} onchange={(d) => (detail = d)} />
      {:catch}
        <Notice text={t('common.offline')} />
      {/await}
    {/if}
    {#if e.teamMax && !preview}<TournamentRows {id} manage={head} standalone />{/if}

    <EventTools {id} {e} {detail} preview={!!preview} {mem} {coMem} {crew} {head} {over} {started} {cancelled} {share} {reload}
      onchange={setDetail} {put} {patch} {oops} />

    {#if !cancelled && !over}<EventDay {e} />{/if}

    {#if about || links.length || smp}
      <Section title={t('event.about')}>
        {#if about}<p class="fs-body desc selectable"><Linked text={about} compact /></p>{/if}
        {#if aiAbout}<span class="lnk trn"><Button kind="plain" size="s" onclick={() => (raw = !raw)}>{#snippet icon()}<AiBadge />{/snippet}{raw ? t('ai.showTr') : t('ai.showOrig')}</Button></span>{/if}
        {#if links.length || smp}
          <div class="resources">
            {#if smp}<Button kind="neutral" onclick={() => sheets.smp()}>{#snippet icon()}<MapPin size={20} />{/snippet}{fw('forumb.mc.row')}</Button>{/if}
            {#each links as l (l.url)}
              {@const discord = l.host === 'discord.gg' || l.host === 'discord.com'}
              {@const telegram = l.host === 't.me' || l.host === 'telegram.me'}
              {@const docs = l.host === 'docs.google.com'}
              <Button kind="neutral" onclick={() => openLink(l.url)}>
                {#snippet icon()}
                  {#if discord}<DiscordMark />{:else if docs}<FileText size={20} />{:else if telegram}<Send size={20} />{:else}<Link size={20} />{/if}
                {/snippet}
                {discord ? t('event.discordServer') : docs ? t('event.doc') : telegram ? 'Telegram' : l.host}
              </Button>
            {/each}
          </div>
        {/if}
      </Section>
    {/if}

    {#if detail?.doc}
      {@const d = detail.doc}
      <Group caption={t('event.links')}>
        <Row icon={FileText} title={d.title ?? t('event.doc')} subtitle={tn('ed.docPages', d.pages.length)} accessory="chevron" onclick={() => viewPics(d.pages, 0)} />
      </Group>
    {/if}

    {#if detail?.volunteers && !preview && !cancelled && !started}<EventVolunteers {id} vo={detail.volunteers} {crew} {head} onchange={setDetail} />{/if}

    {#if e.meeting && head && crew}<MeetingAnswers {id} {over} />{/if}

    <!-- questions and talk, each a row that says where it goes: KRI (the server reads only a public, published event's
         facts: no row where it would know nothing), the event's chat, the talk under the channel post (Telegram's
         replies and reactions); what was asked here before the Telegram talk stays readable -->
    {@const askKri = kriOn() && !preview && e.status !== 'draft' && (e.visibility ?? 'public') === 'public'}
    {@const chat = !preview && !cancelled && !over ? detail?.chat : null}
    {@const talkTg = !!detail?.discuss && !preview && !cancelled}
    {@const talkOld = !!detail && !preview && !cancelled && ((detail.commentsOn && !detail.discuss) || !!detail.comments)}
    {#if askKri || chat || talkTg || talkOld}
      <Group>
        {#if askKri}<Row icon={KriIcon} title={t('as.askAi')} accessory="chevron" onclick={(ev) => { haptic.tap(); irisFrom(ev, true); sheets.assistant({ kind: 'event', id, title: e.title }); }} />{/if}
        {#if chat}<Row icon={MessagesSquare} title={t('chat.open')} accessory="external" onclick={() => openLink(chat)} />{/if}
        {#if talkTg}<Row icon={MessageCircle} title={t('cm.titleEvent')} accessory="external" onclick={() => openLink(detail!.discuss!)} />{/if}
        {#if talkOld}
          <Row icon={MessageCircle} title={t('cm.titleEvent')} value={detail?.comments ? String(detail.comments) : undefined} accessory="chevron"
            onclick={() => (session.me?.student ? sheets.comments('event', id, e.title, (n) => put({ comments: n })) : sheets.login())} />
        {/if}
      </Group>
    {/if}
    {#if crew && head && !started}<Group><Row tone="destructive" title={t('studio.cancelEvent')} onclick={cancelEvent} /></Group>{/if}
    <!-- the one report sheet: anyone but the event's own crew -->
    {#if !may(mem, 'door') && !coMem && !preview && (session.me?.student || inApp)}<div class="rep"><Button kind="plain" size="s" onclick={() => sheets.report('event', id, e.title)}>{t('cm.report')}</Button></div>{/if}
    {/if}
    </div>
    {/if}
  {:else if onlyFor}
    {@const gone = t('event.schoolOnlyGone', { school: schoolName(onlyFor) })}
    {#if unset}<EmptyState icon={Lock} title={gone} text={t('event.schoolUnset')} action={{ label: t('event.schoolUnsetGo'), onclick: () => sheets.settings('school') }} />
    {:else}<EmptyState icon={Lock} text={gone} />{/if}
  {:else if club}
    {@const c = club}
    <EmptyState icon={Lock} text={t('event.membersOnly', { name: c.name })} action={{ label: t('join.apply'), onclick: () => joinClub(c.id) }} />
  {:else if missing}
    <EmptyState icon={CalendarHeart} text={t('event.gone')} />
  {:else if loading}
    <Skeleton kind="cards" n={1} />
  {:else if loadFailed}
    <EmptyState title={t('common.offline')} onretry={() => retry++} />
  {/if}

  {#snippet footer()}
    {#if e && soon}
      <EventAction {id} {e} {detail} preview={!!preview} {crew} {going} {inLine} {full} {cancelled} {started} {over} {shut} {regShut} {teamOnly} asked={!!asked}
        {adding} pick={() => albumBox?.pick()} all={() => albumBox?.all()} />
    {/if}
  {/snippet}
</Sheet>

<style>
  .resources { display: flex; flex-wrap: wrap; gap: var(--s-2); }
  .resources :global(.btn) { max-width: 100%; }
  /* the stack under the header: one gap between blocks, Groups like Settings */
  .page { display: flex; flex-direction: column; gap: var(--s-5); }
  .pv { display: flex; justify-content: center; margin: 0 0 10px; }
  .note { padding: 0 var(--s-4); }
  .lnk { align-self: flex-start; }
  .trn { margin: -6px 0 0 -8px; --plain-ink: var(--text-3); }
  .desc { color: var(--text); white-space: pre-line; padding: 0 var(--s-1); }
  .rep { display: flex; justify-content: center; --plain-ink: var(--text-3); }

  .ups { display: flex; flex-direction: column; gap: var(--s-2); }
  .up-b { white-space: pre-line; overflow-wrap: anywhere; }

  .stack { display: flex; }
  .stack :global(.av + .av) { margin-left: -8px; }
  .stack :global(.av) { box-shadow: 0 0 0 2px var(--surface-solid); }
</style>
