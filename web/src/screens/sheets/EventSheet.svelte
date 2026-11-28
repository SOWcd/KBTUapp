<script lang="ts">
  // Event sheet, tinted by the poster colour, in the Afisha hero's language: what, when and where are words on the
  // picture itself (EventHero); under it one slab of facts (the price and the seats, the way there, which friends go),
  // then the one action in the bottom bar, alone (EventFooter). Everything secondary follows as plain rows; the
  // organizing team's tools are one group under its own heading (EventOrganizer).
  // `preview`: the editor's unsaved form, shown exactly as students will see it (no team tools, buttons inert).
  import Share from '@lucide/svelte/icons/share';
  import Lock from '@lucide/svelte/icons/lock';
  import HandHeart from '@lucide/svelte/icons/hand-heart';
  import MessagesSquare from '@lucide/svelte/icons/messages-square';
  import VideoCall from '@lucide/svelte/icons/video';
  import Ticket from '@lucide/svelte/icons/ticket';
  import TournamentRows from './TournamentRows.svelte';
  import Hourglass from '@lucide/svelte/icons/hourglass';
  import Gift from '@lucide/svelte/icons/gift';
  import Eye from '@lucide/svelte/icons/eye';
  import UserPlus from '@lucide/svelte/icons/user-plus';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import { coverFor, shrink } from '../../lib/photo';
  import { burst } from '../../ui/burst';
  import { fly } from '../../ui/fly';
  import { onMount } from 'svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import Sheet from '../../ui/Sheet.svelte';
  import CalendarHeart from '@lucide/svelte/icons/calendar-heart';
  import Button from '../../ui/Button.svelte';
  import { eventPlace } from '../../lib/map';
  import Santa from './Santa.svelte';
  import Tag from '../../ui/Tag.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import EventPlaceRow from '../../ui/EventPlaceRow.svelte';
  import { meetHost } from '../../lib/meet';
  import { api, ApiErr, type AlbumPhoto, type EventFull, type EventUpdate, type Id, type MeetingAnswer } from '../../lib/api';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { eventById, eventDetails, eventTeamChunk, galleryGone, loadGallery, studioChanged, phrase } from '../../lib/state/data.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { may, withNick, inner } from '../../lib/perms';
  import { t, tn, money, friendsLine, placeOf } from '../../lib/i18n/index.svelte';
  import { time, nowTs, dayMonthShort, ago } from '../../lib/time';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import { openLink, haptic, inTelegram, shareCard } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { sheets } from '../../lib/state/sheets';
  import { nameOf, schoolName } from '../../lib/short';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Section from '../../ui/Section.svelte';
  import Notice from '../../ui/Notice.svelte';
  import Field from '../../ui/Field.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import { groupMeetingAnswers } from './eventSheetDetails';
  import EventHero from './EventHero.svelte';
  import EventFooter from './EventFooter.svelte';
  import EventAlbum from './EventAlbum.svelte';
  import EventRatings from './EventRatings.svelte';
  import EventOrganizer from './EventOrganizer.svelte';
  import EventAbout from './EventAbout.svelte';

  // `from` animates the tapped poster into the header. `album` opens the guests' album from the bot's ph_ link.
  let { overlay, id, preview, from, album }: { overlay: Overlay; id: Id; preview?: EventFull; from?: Element | null; album?: boolean } = $props();

  let detail = $state<EventFull | null>(null);
  // a school's own event opened by another school's student (its link): whose it is, nothing else (server seats._event)
  // unset: a verified student with no school known, sent to Settings; the school picked there asks again (the read below)
  // missing: deleted, or a draft (an old bot link, a forwarded one): said so, never a blank sheet
  let onlyFor = $state(''), unset = $state(false), missing = $state(false);
  $effect(() => {
    void session.me?.student?.school;
    if (!preview) eventDetails(id).then((d) => (detail = d)).catch((x) => { detail = null; missing = x instanceof ApiErr && x.code === 'not_found'; if (x instanceof ApiErr && x.message === 'school') { onlyFor = String(x.data.school ?? ''); unset = !!x.data.unset; } });
  });

  // the shared card is the live source (it changes when you tap Going); details add the text
  const e = $derived(preview ?? eventById(id) ?? detail);
  // an online event's link: the row says where it leads, its host always in sight (a typed link may be any https host)
  // the link only from the event just loaded (a card the app holds may carry one since changed or removed); https, a
  // plain host, never Telegram's own (it would open inside Telegram as a deep link): the server's rule, checked again
  const meetUrl = $derived(preview ? preview.onlineUrl : detail?.id === id ? detail.onlineUrl : null);
  const meetAt = $derived(meetHost(meetUrl));
  let hero = $state<HTMLDivElement>();
  let land = () => {};
  onMount(() => { if (from && hero) land = fly(from, hero, coverFor(e?.cover, 'card')?.focus); return () => land(); });
  let soon = $state(false), later = $state(false);
  // each a task after a frame was drawn (a frame's own requestAnimationFrame runs before that same frame is drawn when
  // the tap was a touch): the header first, the first screen next, then what is below it
  const after = (fn: () => void) => { let k = 0; const f = requestAnimationFrame(() => (k = setTimeout(fn) as unknown as number)); return () => { cancelAnimationFrame(f); clearTimeout(k); }; };
  onMount(() => { let stop = after(() => { soon = true; stop = after(() => (later = true)); }); return () => stop(); });
  $effect(() => { if (overlay.closing) land(); });
  const st = $derived(e?.my?.status);
  // a team event: my team follows my sign-up (made or joined with the same tap, server evteams.signup)
  let seenSt: string | null = null;
  $effect(() => {
    const now = st ?? '';
    if (!preview && (e?.teamMax || e?.santa) && seenSt !== null && now !== seenSt) api.event(id).then((d) => (detail = d)).catch(() => {});
    seenSt = now;
  });
  const going = $derived(st === 'going');
  const full = $derived(!!e && e.seats != null && e.taken >= e.seats && st !== 'going' && st !== 'hold');
  const cancelled = $derived(e?.status === 'cancelled');
  // what it costs, said once under the title (a club's own meeting or a partner's event names no price)
  const cost = $derived(!e ? '' : e.price ? money(e.price) : e.guestHost || inner(e) || e.meeting ? '' : t('event.free'));
  const seatsLeft = $derived(!e?.seats ? '' : e.taken >= e.seats ? t('event.full') : tn('event.seatsLeft', e.seats - e.taken));
  // a place that leads somewhere has a row (our map for a room or a campus spot, 2GIS, the meeting's link); the picture says it in words
  const leads = $derived(!e ? false : e.online ? !!(meetUrl && meetAt) : !!eventPlace(e.place, e.placeUrl));
  const started = $derived(!!e && e.startsAt <= nowTs());
  const canInvite = $derived(!preview && !!session.me?.student && !!e && e.status === 'published' && !started && (e.visibility ?? 'public') === 'public');
  const over = $derived(!!e && (e.endsAt ?? e.startsAt + 3 * 3600) <= nowTs());

  const mem = $derived(session.me?.memberships.find((m) => m.org.id === e?.org.id) ?? null);
  const crew = $derived(!preview && !!e && e.status === 'published' && may(mem, 'door'));
  const head = $derived(may(mem, 'events'));
  const coMem = $derived(e?.coHost ? session.me?.memberships.find((m) => m.org.id === e.coHost!.id) ?? null : null);
  // volunteering: a short "why", then the organizers answer
  let volWriting = $state(false), volNote = $state('');
  async function volApply() {
    if (!session.me?.student) { sheets.login(); return; }
    try { detail = await api.volunteer(id, volNote); volWriting = false; haptic.ok(); say(t('vol.sentSay'), 'raising_hands_3d_default'); }
    catch (x) { haptic.error(); say(t(x instanceof ApiErr && x.message === 'first_year' ? 'vol.noFirst' : x instanceof ApiErr && x.message === 'full' ? 'vol.full' : 'common.error'), 'pleading_face_3d'); }
  }
  async function volLeave() {
    try { detail = await api.volunteerLeave(id); haptic.soft(); say(phrase('say.volLeft'), 'waving_hand_3d_default'); } catch { haptic.error(); }
  }

  // ---- a leaders meeting: DMP sees every club's answers ----
  let answers = $state<import('../../lib/api').LeadersAnswer[] | null>(null);
  $effect(() => { if (e?.visibility === 'leaders' && head && crew) api.leadersAnswers(id).then((l) => (answers = l)).catch(() => {}); });

  // ---- a club meeting: "can't" says why; the club's Head+ see everyone expected, and after it who came ----
  let meet = $state<MeetingAnswer[] | null>(null);
  const loadMeet = () => api.meetingAnswers(id).then((l) => (meet = l)).catch(() => {});
  $effect(() => { if (e?.meeting && head && crew) void loadMeet(); });
  const meetGroups = $derived(groupMeetingAnswers(meet, over));

  // ---- the organizer's updates: the newest under the title, the rest one tap away; Head+ write here ----
  const ups = $derived(detail?.updates ?? []);
  let allUps = $state(false), writing = $state(false), draft = $state(''), sending = $state(false);
  async function sendUpdate() {
    sending = true;
    try {
      const fresh = await api.postUpdate(id, draft.trim());
      if (detail) detail = { ...detail, updates: fresh };
      draft = ''; writing = false;
      haptic.ok(); say(t('upd.sent'), 'party_popper_3d');
    } catch (err) { haptic.error(); say(err instanceof ApiErr && err.code === 'rate_limited' ? t('upd.tooMany') : t('common.error'), 'warning_3d'); }
    finally { sending = false; }
  }
  // my rating: EventRatings changes it at once, the loaded details set it back
  let rated = $state<number | null>(null);
  $effect(() => { if (detail) rated = detail.myRating; });
  // The album and the footer share the picker and its upload progress.
  const photos = $derived(detail?.photos ?? []);
  let picker = $state<HTMLInputElement>();
  let adding = $state(0);
  async function addPhotos(ev: Event) {
    const el = ev.currentTarget as HTMLInputElement, files = [...(el.files ?? [])].slice(0, 10);
    el.value = '';
    let added = 0;
    adding = files.length;
    for (const file of files) {
      try { detail = await api.addAlbumPhoto(id, await shrink(file)); added++; count('do.photo'); }
      catch (err) {
        haptic.error();
        if (err instanceof ApiErr && err.code === 'forbidden') { say(t('album.full'), 'pleading_face_3d'); break; }
        say(t('ed.photoBad'), 'pleading_face_3d');
      } finally { adding = Math.max(0, adding - 1); }
    }
    adding = 0;
    if (added) { haptic.ok(); burst(); say(tn('album.added', added), 'camera_with_flash_3d'); void loadGallery(); }
  }
  async function removePhoto(p: AlbumPhoto): Promise<AlbumPhoto[] | null> {
    try { detail = await api.removeAlbumPhoto(id, p.id); galleryGone(p); return detail.photos; }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); return null; }
  }

  const hidePhoto = (p: AlbumPhoto) => { galleryGone(p); if (detail) detail = { ...detail, photos: detail.photos.filter((x) => x.id !== p.id) }; }; // reported: gone for me
  // A tile opens its viewer from the tile. The header, "+N" and the footer open the grid.
  let mosaic = $state<HTMLDivElement>();
  const viewAlbum = (i = 0) => sheets.photos(photos, i, removePhoto, hidePhoto, (p) => mosaic?.querySelector(`[data-id="${p.id}"]`));
  const allPhotos = () => sheets.album(() => photos, removePhoto, hidePhoto, detail?.canAddPhotos ? () => picker?.click() : undefined, () => adding);
  let albumDone = false;
  $effect(() => { if (album && detail && !albumDone) { albumDone = true; if (detail.photos.length) allPhotos(); } });

  async function removeUpdate(u: EventUpdate) {
    if (!(await sheets.ask({ title: t('upd.deleteAsk'), ok: t('upd.delete'), cancel: t('common.cancel'), danger: true }))) return;
    try { await api.deleteUpdate(id, u.id); if (detail) detail = { ...detail, updates: detail.updates.filter((x) => x.id !== u.id) }; haptic.soft(); say(t('say.updDeleted'), 'waving_hand_3d_default'); }
    catch { say(t('common.error'), 'warning_3d'); }
  }

  async function cancelEvent() {
    if (!(await sheets.ask({ title: t('studio.cancelAsk'), text: t('studio.cancelText'), ok: t('studio.cancelGo'), cancel: t('tk.keep'), danger: true }))) return;
    try { await api.cancelEvent(id); studioChanged(); haptic.warn(); say(t('say.eventCancelled'), 'crying_face_3d'); }
    catch { say(t('common.error'), 'warning_3d'); }
  }

  function share() {
    if (!e) return; // the Button gives the tap
    count('do.share');
    // absolute date: the card is read later, when "tomorrow" is wrong
    shareCard({ kind: 'ev', id: String(id) }).then((sent) => { if (sent) say(phrase('say.shared'), 'party_popper_3d'); })
      .catch(() => { haptic.error(); say(t('common.error'), 'warning_3d'); });
  }
  // the web app: Share is the top pill (Overlay.action), the save stays on the picture; inside Telegram both stay there
  $effect(() => { if (!inTelegram) overlay.action = e && !preview ? { icon: Share, label: t('event.share'), run: share } : null; });
</script>

<Sheet {overlay} icon={CalendarHeart} title={preview ? t('ed.preview') : t('cap.event')} tint={e?.tint} float>
  {#if e}
    {#if preview}<p class="pv"><Tag tone="accent"><Eye size={15} />{t('event.preview')}</Tag></p>{/if}
    <EventHero {e} {id} preview={!!preview} {cancelled} {share} bind:hero />

    <!-- the rest of the first screen and the bar a frame later: in the tap's frame the sheet is still below the screen
         (its rise starts there), only the header shows, flying in from the poster -->
    {#if soon}
    <div class="page">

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

    {#if detail && !e.meeting && (photos.length || detail.canAddPhotos)}
      <EventAlbum {photos} canAddPhotos={detail.canAddPhotos} {over} {adding} bind:picker bind:mosaic {allPhotos} {viewAlbum} {addPhotos} />
    {/if}

    <EventRatings {id} bind:detail bind:rated />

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
        {:else}<EventPlaceRow {e} />{/if}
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

    <EventOrganizer {id} {e} bind:detail preview={!!preview} {mem} {coMem} {head} {crew} {cancelled} {started}
      {over} {writing} toggleWriting={() => (writing = !writing)}>
      {#snippet composer()}
        <div class="ups">
          <Field label={t('upd.write')} bind:value={draft} multiline rows={2} maxlength={300} placeholder={t('upd.placeholder')} />
          <div class="up-acts"><span class="fs-sub faint">{t('upd.note')}</span>
            <Button kind="primary" size="s" loading={sending} disabled={draft.trim().length < 2} onclick={sendUpdate}>{t('upd.send')}</Button></div>
        </div>
      {/snippet}
    </EventOrganizer>

    <EventAbout {e} {detail} {preview} {meetUrl} {cancelled} {over} />

    <!-- volunteers: a student applies with a short "why", the organizers answer; the team sees the count -->
    {#if detail?.volunteers && !preview && !cancelled && !started}
      {@const vo = detail.volunteers}
      {@const canAsk = !crew && vo.mine !== 'asked' && vo.mine !== 'yes' && vo.mine !== 'no' && vo.taken < vo.need}
      <Group>
        <Row icon={HandHeart} title={t('vol.title')} subtitle="{t('vol.left', { n: Math.max(0, vo.need - vo.taken), of: vo.need })}{vo.senior ? ' · ' + t('vol.senior') : ''}" />
        {#if head && crew}
          <Row title={t('vol.open')} value={vo.asked ? String(vo.asked) : undefined} accessory="chevron" onclick={() => sheets.volunteers(id, vo.need)} />
        {:else if !crew}
          {#if vo.mine === 'asked'}
            <Row dense title={t('vol.sent')}>{#snippet trailing()}<Button kind="gray" size="s" onclick={volLeave}>{t('vol.leave')}</Button>{/snippet}</Row>
          {:else if vo.mine === 'yes'}
            <Row dense title={t('vol.youAre')}>{#snippet trailing()}<Button kind="gray" size="s" onclick={volLeave}>{t('vol.stepDown')}</Button>{/snippet}</Row>
          {:else if vo.mine === 'no'}
            <Row dense title={t('vol.notThisTime')} />
          {:else if canAsk && !volWriting}
            <Row tone="action" title={t('vol.want')} onclick={() => { haptic.tap(); volWriting = true; }} />
          {/if}
        {/if}
      </Group>
      {#if canAsk && volWriting}
        <Field label={t('vol.whyPh')} bind:value={volNote} multiline rows={2} maxlength={300} />
        <Button kind="primary" size="m" full onclick={volApply}>{t('vol.send')}</Button>
      {/if}
    {/if}

    {#if e.meeting && head && crew && meet}
      <Section title="{over ? t('meet.after') : t('meet.answers')} · {meet.filter((a) => (over ? a.came : a.answer === 'yes')).length} / {meet.length}">
        {#each meetGroups as [title, list] (title)}
          <Group caption="{t(title)} · {list.length}">
            {#each list as a (a.person.id)}
              <Row dense title={withNick(a.fullName, a.person)} subtitle={a.answer === 'no' ? (a.note ?? t('meet.noWhy')) : a.note ? t('meet.saidNo', { why: a.note }) : undefined} />
            {/each}
          </Group>
        {/each}
      </Section>
    {/if}

    <!-- questions and talk, each a row that says where it goes: KRI (the server reads only a public, published event's
         facts: no row where it would know nothing), the event's chat, the talk under the channel post (Telegram's
         replies and reactions); what was asked here before the Telegram talk stays readable -->
    {@const askKri = session.board && !preview && e.status !== 'draft' && (e.visibility ?? 'public') === 'public'}
    {@const chat = !preview && !cancelled && !over ? detail?.chat : null}
    {@const talkTg = !!detail?.discuss && !preview && !cancelled}
    {@const talkOld = !!detail && !preview && !cancelled && ((detail.commentsOn && !detail.discuss) || !!detail.comments)}
    {#if askKri || chat || talkTg || talkOld}
      <Group>
        {#if askKri}<Row icon={Sparkles} title={t('as.askAi')} accessory="chevron" onclick={() => { haptic.tap(); sheets.assistant({ kind: 'event', id, title: e.title }); }} />{/if}
        {#if chat}<Row icon={MessagesSquare} title={t('chat.open')} accessory="external" onclick={() => openLink(chat)} />{/if}
        {#if talkTg}<Row icon={MessageCircle} title={t('cm.titleEvent')} accessory="external" onclick={() => openLink(detail!.discuss!)} />{/if}
        {#if talkOld}
          <Row icon={MessageCircle} title={t('cm.titleEvent')} value={detail?.comments ? String(detail.comments) : undefined} accessory="chevron"
            onclick={() => (session.me?.student ? sheets.comments('event', id, e.title, (n) => { if (detail) detail = { ...detail, comments: n }; }) : sheets.login())} />
        {/if}
      </Group>
    {/if}
    {#if crew && head && !started}<Group><Row tone="destructive" title={t('studio.cancelEvent')} onclick={cancelEvent} /></Group>{/if}
    <!-- the one report sheet: anyone but the event's own crew -->
    {#if !may(mem, 'door') && !coMem && !preview && session.me?.student}<div class="rep"><Button kind="plain" size="s" onclick={() => sheets.report('event', id, e.title)}>{t('cm.report')}</Button></div>{/if}
    {/if}
    </div>
    {/if}
  {:else if onlyFor}
    {@const gone = t('event.schoolOnlyGone', { school: schoolName(onlyFor) })}
    {#if unset}<EmptyState icon={Lock} title={gone} text={t('event.schoolUnset')} action={{ label: t('event.schoolUnsetGo'), onclick: () => sheets.settings('school') }} />
    {:else}<EmptyState icon={Lock} text={gone} />{/if}
  {:else if missing}
    <EmptyState icon={CalendarHeart} text={t('event.gone')} />
  {/if}

  {#snippet footer()}
    {#if e && soon}
      <EventFooter {e} bind:detail {id} preview={!!preview} {crew} {going} {full} {cancelled} {started} {over}
        {adding} pickPhotos={() => picker?.click()} {allPhotos} />
    {/if}
  {/snippet}
</Sheet>

<style>
  /* the stack under the header: one gap between blocks, Groups like Settings */
  .page { display: flex; flex-direction: column; gap: var(--s-5); }
  .pv { display: flex; justify-content: center; margin: 0 0 10px; }
  .note { padding: 0 var(--s-4); }
  .lnk { align-self: flex-start; }
  .rep { display: flex; justify-content: center; --plain-ink: var(--text-3); }

  .ups { display: flex; flex-direction: column; gap: var(--s-2); }
  .up-b { white-space: pre-line; overflow-wrap: anywhere; }
  .up-acts { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding-left: var(--s-4); }

  .stack { display: flex; }
  .stack :global(.av + .av) { margin-left: -8px; }
  .stack :global(.av) { box-shadow: 0 0 0 2px var(--surface-solid); }

</style>
