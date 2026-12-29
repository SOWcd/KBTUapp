<script lang="ts">
  // The universal profile card: the same sheet from any avatar or name in the app, with the same
  // hero as Me. Shows only what the viewer may see — the server filters.
  // Under the badge: the friend action as compact pills (one alone is centred, two share a row), then cards with their
  // own heads, as on Profile. What is rarely needed (report, remove, block) is the ⋯ beside the strap, never rows on the page.
  import { untrack } from 'svelte';
  import { roleName, titleOf } from '../../lib/perms';
  import { achKey, achName, tierName } from '../../lib/awards';
  import Sheet from '../../ui/Sheet.svelte';
  import UserRound from '@lucide/svelte/icons/user-round';
  import Cake from '@lucide/svelte/icons/cake';
  import CalendarPlus from '@lucide/svelte/icons/calendar-plus';
  import Ellipsis from '@lucide/svelte/icons/ellipsis';
  import Flag from '@lucide/svelte/icons/flag';
  import Lock from '@lucide/svelte/icons/lock';
  import IconButton from '../../ui/IconButton.svelte';
  import type { MenuItem } from '../../ui/menu';
  import Hero from '../profile/Hero.svelte';
  import PersonCv from '../profile/PersonCv.svelte';
  import { takeBackContact } from '../../lib/api/friendContact';
  import FriendWrite from '../profile/FriendWrite.svelte';
  import FriendContactQuestion from '../profile/FriendContactQuestion.svelte';
  import Streak from '../profile/Streak.svelte';
  import Medal from '../../ui/Medal.svelte';
  import Pin from '../../ui/Pin.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Tag from '../../ui/Tag.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import EventRow from '../../ui/EventRow.svelte';
  import { api, ApiErr, type Friendship, type Id, type PersonCard } from '../../lib/api';
  import { askFriendWithCv } from '../../lib/api/friendCv';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { phrase } from '../../lib/state/data.svelte';
  import { personCard, keepPerson } from '../../lib/state/cards';
  import { askDm } from '../../lib/state/going';
  import { data } from '../../lib/state/data.svelte';
  import { friendsChanged } from '../../lib/state/lists';
  import { burst } from '../../ui/burst';
  import { sheets, type InviteLanding } from '../../lib/state/sheets';
  import { asStudent, session } from '../../lib/state/session.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { dayMonth, monthYear } from '../../lib/time';
  import { ROLE_NAME } from '../../lib/perms';
  import { updateChannelPosts } from '../../lib/state/channel.svelte';
  import { haptic, openLink } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import { nameOf } from '../../lib/short';
  import { cw } from '../../lib/i18n/cv';
  import { cvDrafts } from '../profile/cvDraft.svelte';
  import ChessPawn from '@lucide/svelte/icons/chess-pawn';
  import { chess, warmChess } from '../../lib/api/chess';
  import { chessError, confirmChessConsent } from '../../lib/games/chess';
  import { cw as chessWord } from '../../lib/i18n/chess';
  import { singleAction } from '../../ui/guard';

  // invite: opened by their invite link (r_<code>, the one link): the landing. A big "Add as a friend" makes
  // friends in one tap, no request (sharing the link was their yes); guests see the card too and sign in at the tap
  let { overlay, id, invite, search: username, question }: { overlay: Overlay; id: Id; invite?: InviteLanding; search?: string; question?: Id } = $props();
  const viewer = untrack(() => session.me?.id);

  // svelte-ignore state_referenced_locally
  const pre = personCard(id); // a sheet is one person for its life
  // svelte-ignore state_referenced_locally
  let p = $state<PersonCard | null>(session.me?.id === id ? null : pre.card ?? null); // mine: data.myCard is fresher
  let profileChecked = $state(false);
  let failed = $state<string | null>(null);  // the error's text: the day's limit of strangers' profiles (audit M2) says so
  $effect(() => {
    // A cached profile can still show its badge while the server checks the current private actions.
    const read = untrack(() => pre.card && (question || pre.card.friendship === 'friends' || pre.card.friendship === 'incoming' || data.friends?.incoming.some((r) => r.person.id === id))
      ? api.person(id) : pre.p);
    read.then((x) => { p = x; profileChecked = true; }).catch((e) => {
      const limit = e instanceof ApiErr && e.code === 'rate_limited';
      if (limit && p) asStranger(); else if (!invite || session.me?.student) failed = t(limit ? 'person.tooMany' : 'common.error'); // the server refuses it now
    });
  });
  // the plain card from what we know waits a moment: the real one usually lands first, and the plain one jumped into it
  let late = $state(false);
  $effect(() => { const k = setTimeout(() => (late = true), 300); return () => clearTimeout(k); });
  // what the app already knows opens the card at once (me; a friend or a request: name, face, course); the rest fills in
  const known = $derived.by((): PersonCard | null => {
    if (session.me?.id === id && data.myCard) return data.myCard;
    const f = data.friends;
    const row = f && ([...f.friends, ...f.incoming, ...f.outgoing].find((r) => r.person.id === id));
    if ((!f || !row) && invite) return { ...invite.card.person, no: null, course: null, school: null, bio: '', attended: -1, clubs: [], past: [], showcase: [], shelf: [],
      awards: { achievements: [], badges: [] }, friendship: invite.card.friendship === 'self' ? 'none' : invite.card.friendship, friendsSince: null, going: [] };
    if (!f || !row) return null;
    const friendship = f.friends.includes(row) ? 'friends' : f.incoming.includes(row) ? 'incoming' : 'requested';
    return { ...row.person, no: null, course: row.course, school: row.school, bio: '', attended: -1, clubs: [], past: [], showcase: [], shelf: [],
      awards: { achievements: [], badges: [] }, friendship, friendsSince: friendship === 'friends' ? row.at : null, going: [] };
  });
  const me = $derived(session.me?.id === id);
  // the card lands in two steps: the badge, then (a task later, the skeleton under it meanwhile) the lists below it;
  // both at once were one long task in the middle of the sheet's rise
  let below = $state(false);
  $effect(() => {
    if (!p || below) return;
    let k = 0;
    const f = requestAnimationFrame(() => (k = setTimeout(() => (below = true)) as unknown as number));
    return () => { cancelAnimationFrame(f); clearTimeout(k); };
  });
  // what they picked for their showcase leads, in their order; the rest after it as the server lists them
  function showcaseFirst<T>(list: T[], key: (x: T) => string): T[] {
    const pick = shown?.shelf ?? [];
    const at = (x: T) => { const i = pick.indexOf(key(x)); return i < 0 ? pick.length : i; };
    return [...list].sort((a, b) => at(a) - at(b));
  }
  // a friend tap moves the card at once (the speed rule): its answer-to-be until the server's card replaces it
  let next = $state<Friendship | null>(null);
  const shown = $derived.by(() => { const c = p ?? (late || me ? known : null); return c && next ? { ...c, friendship: next } : c; });

  const canChallenge = $derived(!!username && !me && shown && !shown.blocked && !shown.closed
    && session.me?.student && !session.me.student.manual && !session.me.student.studentId.startsWith('staff') && session.me.student.consent !== 'staff');
  let challenging = $state(false);
  let challengeSent = $state(false);

  async function challenge() {
    if (!canChallenge || challenging || challengeSent || !viewer) return;
    challenging = true;
    haptic.tap();
    const active = () => !overlay.closing && viewer === session.me?.id && !!canChallenge;
    try {
      const lobby = await warmChess(viewer);
      if (!active() || (!lobby.enrolled && !await confirmChessConsent(lobby.consent, active, true))) return;
      const next = await chess.invite(id, undefined, false, username);
      if (!active()) return;
      challengeSent = next.invites.some((i) => !i.incoming && i.person.id === id);
      haptic.ok();
      say(chessWord('sent'), 'sparkles_3d');
    } catch (e) {
      if (active()) { haptic.error(); say(chessError(e), 'warning_3d'); }
    } finally { challenging = false; }
  }

  // friendship: ask, answer, take back, or end it quietly; the card reloads after a change (where they go)
  let acting = $state(false);

  // the card again after a change. Now a stranger (unfriended, declined, taken back) past the day's limit of strangers,
  // the server refuses it: the stranger's view of what we have then (no card yet: the limit's message); else as before
  const reload = async (stranger = false) => {
    try { p = await api.person(id); keepPerson(p); }
    catch (e) {
      if (!stranger || !(e instanceof ApiErr && e.code === 'rate_limited')) throw e;
      if (!p) { failed = t('person.tooMany'); return; }
      asStranger();
    }
  };
  function asStranger() {
    p = { ...p!, friendship: 'none', friendsSince: null, clubs: [], past: [], going: [], awards: { ...p!.awards, badges: [] },
          shelf: p!.shelf.filter((k) => !k.startsWith('b')), username: null, limited: true };
    keepPerson(p);
  }
  // the card moves first; the server's answer settles it (rolled back on an error) and the card refetches quietly
  async function act<R>(job: () => Promise<R>, done: (r: R) => void, to: Friendship, stranger = false): Promise<boolean> {
    if (acting) return false;
    acting = true; next = to; haptic.tap();
    try { done(await job()); }
    catch (e) {
      next = null; haptic.error();
      const closed = e instanceof ApiErr && e.code === 'closed';  // they switched requests off just now
      if (closed && p) p = { ...p, closed };
      say(e instanceof ApiErr && e.code === 'rate_limited' ? t('fr.tooMany') : closed ? t('fr.closed') : t('common.error'), 'warning_3d');
      return false;
    } finally { acting = false; }
    friendsChanged();
    reload(stranger).catch(() => {}).finally(() => (next = null));
    return true;
  }
  const welcome = () => { haptic.ok(); burst(); say(t('fr.accepted', { name: shown!.name }), 'partying_face_3d'); };
  const asked = (r: { friendship: Friendship }) => { count('do.friend'); if (r.friendship === 'friends') welcome(); else { haptic.ok(); say(t('person.requestSent'), 'raising_hands_3d_default'); setTimeout(() => void askDm(undefined, false, 'friend'), 1300); } };
  const ask = () => act(() => api.askFriend(id), asked, 'requested');
  const canAttach = $derived(cvDrafts.current?.owner === session.me?.id && !!cvDrafts.current?.draft.basics.name && !session.me?.student?.manual);
  const askWithCv = singleAction(async () => {
    const local = cvDrafts.current;
    if (!local || local.owner !== session.me?.id || !canAttach) return;
    const yes = await sheets.ask({ title: cw('attachTitle'), text: cw('attachText'), ok: cw('sendCv'), cancel: t('common.cancel') });
    if (!yes) return;
    const { cvDocument, FRIEND_CV_CONSENT } = await import('../profile/cv');
    if (local.owner !== session.me?.id || overlay.closing || shown?.friendship !== 'none') return;
    await act(() => askFriendWithCv(id, cvDocument(local.draft), FRIEND_CV_CONSENT), asked, 'requested');
  });
  // the invite's tap: a guest signs in first (a Microsoft round trip comes back to this landing: `again`); one tap, friends
  function addByLink() {
    if (!invite) return;
    const { code, alreadyRegistered } = invite;
    asStudent(() => act(() => api.addByLink(code), (r) => {
      if (r.created && alreadyRegistered) { count('do.friend'); haptic.ok(); say(t('ref.alreadyRegistered'), 'partying_face_3d'); }
      else if (r.created || r.friendship !== 'friends') asked(r);
    }, 'friends'), 'r_' + code);
  }
  const accept = () => act(() => api.answerFriend(id, true), welcome, 'friends');
  const decline = () => act(() => api.answerFriend(id, false), () => { haptic.soft(); say(t('fr.declined'), 'waving_hand_3d_default'); }, 'none', true);
  const takeBack = () => act(() => api.takeBackRequest(id), () => { haptic.soft(); say(phrase('say.takenBack'), 'waving_hand_3d_default'); }, 'none', true);
  async function unfriend() {
    if (acting || !shown || !(await sheets.ask({ title: t('fr.removeAsk', { name: shown.name }), text: t('fr.removeText'), ok: t('fr.remove'), cancel: t('common.cancel'), danger: true }))) return;
    await act(() => api.unfriend(id), () => { haptic.soft(); say(t('fr.removed'), 'waving_hand_3d_default'); }, 'none', true);
  }
  // block (the stores' UGC rule: wherever two people meet, and every avatar opens this card): friends no more, no
  // requests either way, gone from each other's forum. Asked first; Unblock undoes it in one tap
  async function block(on: boolean) {
    if (acting || !shown || on && !(await sheets.ask({ title: t('person.blockAsk', { name: shown.name }), text: t('person.blockText', { name: shown.name }),
      ok: t('person.block'), cancel: t('common.cancel'), danger: true }))) return;
    const before = p;
    if (p) p = { ...p, blocked: on, closed: on || undefined };  // the card moves at once; rolled back on an error
    if (!await act(() => api.block(id, on), () => { haptic.soft(); say(t(on ? 'person.blocked' : 'person.unblocked'), 'waving_hand_3d_default');
      // the server leaves their signed posts out (core.NOT_BLOCKED): the feeds and open comments here at once
      if (on) { updateChannelPosts((posts) => posts.filter((x) => x.anon || x.person?.id !== id)); dispatchEvent(new CustomEvent('kb:blocked', { detail: id })); } },
      on ? 'none' : shown.friendship, true)) p = before;
  }
  // the server's card says whether my Yes stands: a No from another screen may have come first
  function answered() { if (p) p = { ...p, contactRequest: undefined }; reload().catch(() => {}); }
  // my Yes to their "Write" taken back: gone from the menu at once, back if the server says no
  async function stopWriting() {
    if (!p) return;
    p = { ...p, contactGiven: undefined }; haptic.tap();
    try { await takeBackContact(id); }
    catch { if (p) p = { ...p, contactGiven: true }; say(t('common.error'), 'warning_3d'); }
  }
  // the ⋯: a nick, an own photo or "about me" that shouldn't be there goes to the admin's queue; the red ones ask first
  const more = $derived.by((): MenuItem[] => {
    if (!shown) return [];
    const name = shown.name, items: MenuItem[] = [{ label: t('person.report'), icon: Flag, onselect: () => sheets.report('user', id, name) }];
    if (profileChecked && shown.contactGiven && shown.friendship === 'friends') items.push({ label: t('fr.writeStop'), onselect: () => void stopWriting() });
    if (shown.blocked) items.push({ label: t('person.unblock'), onselect: () => void block(false) });
    if (shown.friendship === 'friends') items.push({ label: t('fr.remove'), destructive: true, onselect: () => void unfriend() });
    if (!shown.blocked) items.push({ label: t('person.block'), destructive: true, onselect: () => void block(true) });
    return items;
  });
  const tg = () => openLink(`https://t.me/${encodeURIComponent(shown!.username!)}`);
</script>

<Sheet {overlay} icon={UserRound} title={t('cap.person')}>
  {#if shown}
    <div class="top">
      <!-- in the gap beside the strap, where Profile keeps its gear -->
      {#if p && !me && session.me?.student}<span class="more"><IconButton icon={Ellipsis} size="s" label={t('common.more')} menu={more} /></span>{/if}
      <!-- no award shelf on the card here: the sheet lists every award below it, the showcase first ("Awards"
           showed twice) -->
      <Hero p={shown} shelf={false} />
    </div>

    {#if invite && !me && !session.me?.student}<!-- a guest on the landing: the button signs in, then adds -->
      <div class="act">
        <div class="pills"><Button kind="primary" size="m" loading={acting} onclick={addByLink}>{t('person.addFriend')}</Button></div>
        <p class="t-foot quiet">{t('fr.invitesYou')}</p>
      </div>
    {:else if !me && session.me?.student}
      {@const fr = shown.friendship}
      {#if profileChecked && shown.contactRequest && fr === 'friends' && (!question || question === shown.contactRequest)}
        {#key shown.contactRequest}<div class="question"><FriendContactQuestion id={shown.contactRequest} asker={id} name={shown.name} done={answered} /></div>{/key}
      {/if}
      <!-- the landing: one tap, friends (my waiting request too) -->
      {@const landing = !!invite && fr !== 'friends' && fr !== 'incoming'}
      <div class="act">
        <div class="pills">
          {#if fr === 'friends'}
            {#if shown.username}<Button kind="neutral" size="m" onclick={tg}>{#snippet icon()}<TelegramMark size={18} />{/snippet}{t('person.writeShort')}</Button>{:else if session.me.friendWrite}<FriendWrite {id} active={() => !overlay.closing && shown?.friendship === 'friends' && !shown?.blocked} />{/if}
            <Button kind="neutral" size="m" onclick={() => sheets.inviteTo(id, shown!.name)}>{#snippet icon()}<CalendarPlus size={18} />{/snippet}{t('inv.toButton')}</Button>
          {:else}
            <!-- a teammate: straight to their Telegram chat -->
            {#if shown.username}<Button kind="neutral" size="m" onclick={tg}>{#snippet icon()}<TelegramMark size={18} />{/snippet}{t('person.writeShort')}</Button>{/if}
            {#if landing}
              <Button kind="primary" size="m" loading={acting} onclick={addByLink}>{t('person.addFriend')}</Button>
            {:else if fr === 'requested'}
              <Button kind="neutral" size="m" disabled>{t('person.requestSent')}</Button>
              <span class="back"><Button kind="plain" size="m" disabled={acting} onclick={takeBack}>{t('fr.takeBackReq')}</Button></span>
            {:else if fr === 'incoming'}
              <Button kind="neutral" size="m" disabled={acting} onclick={decline}>{t('fr.decline')}</Button>
              <Button kind="primary" size="m" loading={acting} onclick={accept}>{t('fr.acceptReq')}</Button>
            {:else if shown.blocked}<!-- blocked by me: the way back is right here (and in the ⋯) -->
              <Button kind="neutral" size="m" disabled={acting} onclick={() => block(false)}>{t('person.unblock')}</Button>
            {:else if shown.closed}<!-- they take no requests: the place stays, quiet -->
              <Button kind="neutral" size="m" disabled>{t('fr.closed')}</Button>
            {:else}
              <Button kind="primary" size="m" loading={acting} onclick={ask}>{t('person.addFriend')}</Button>
              {#if canAttach}<Button kind="neutral" size="m" disabled={acting} onclick={askWithCv}>{cw('attach')}</Button>{/if}
            {/if}
          {/if}
          {#if canChallenge}
            <Button kind="neutral" size="m" loading={challenging} disabled={challengeSent} onclick={challenge}>
              {#snippet icon()}<ChessPawn size={18} />{/snippet}{chessWord(challengeSent ? 'sent' : 'challengePerson')}
            </Button>
          {/if}
        </div>
        {#if fr === 'friends'}
          {#if profileChecked && shown.contactAllowed && !shown.username}<p class="t-foot quiet">{t('fr.writeAllowed')}</p>{/if}
          <p class="t-foot quiet">{t('person.friendsSince', { date: shown.friendsSince ? dayMonth(shown.friendsSince) : '' })}</p>
        {:else if landing}<p class="t-foot quiet">{t('fr.invitesYou')}</p>{/if}
      </div>
    {/if}

    {#if !p && failed}
      <p class="t-body dim pad">{failed}</p>
    {:else if !p || !below}
      <div class="below"><Skeleton kind="rows" n={2} /></div>
    {:else}
    <!-- everything they have earned, right under the card: achievements with their level, then badges; what they haven't earned yet stays on their own Awards page -->
    {@const earned = showcaseFirst(p.awards.achievements.filter((a) => a.level > 0), (a) => a.code)}
    {@const badges = showcaseFirst(p.awards.badges, (b) => 'b' + b.eventId)}
    {@const streak = p.awards.achievements.find((a) => a.code === 'streak')}
    {@const n = earned.length + badges.length}
    <div class="below">
      {#if profileChecked && viewer && viewer === session.me?.id && session.me?.student && !session.banned && !session.revoked && shown.friendship === 'incoming' && p.cvAvailable}
        <PersonCv sender={id} owner={viewer} />
      {/if}
      {#if p.bday}
        <!-- their birthday today, for the friends they let know -->
        <Group><Row icon={Cake} title={t('bday.friend')} value={t(p.bday.wish ? 'bday.signed' : 'bday.sign')} whole accessory="chevron"
          onclick={() => { haptic.tap(); sheets.bdaySign({ card: p!.bday!, onsign: (wish) => { if (p?.bday) p.bday.wish = wish; } }); }} /></Group>
      {/if}
      <!-- their weeks in a row: the server sends the run to friends only -->
      {#if streak?.now}<Streak a={streak} mine={me} />{/if}
      {#if p.going.length}
        <!-- separate cards (EventRow is one): a quiet caption names the set -->
        <section class="set">
          <h2 class="cap">{t('person.goes')}</h2>
          {#each p.going as e (e.id)}<EventRow {e} />{/each}
        </section>
      {/if}
      <section class="card">
        <header class="ch"><h2 class="hd">{t('person.awards')}</h2>{#if n}<span class="num cn">{n}</span>{/if}</header>
        {#if n}
          <!-- one or two stand in a line with their names beside them; the level is on the medal, said again only to a screen reader -->
          <div class="grid" class:few={n < 3} class:one={n === 1}>
            {#each earned as a (achKey(a))}
              <button class="cell" onclick={() => sheets.award({ key: 'a' + a.code, ach: a, name: achName(a), sub: tierName(a) }, me)}><Medal {a} size={52} /><i>{achName(a)}{#if tierName(a)}<span class="sr">{' ' + tierName(a)}</span>{/if}</i></button>
            {/each}
            {#each badges as b (b.eventId)}
              <button class="cell" onclick={() => sheets.award({ key: 'b' + b.eventId, badge: b, name: b.title, sub: dayMonth(b.at) })}><Pin emoji={b.emoji} color={b.color} size={52} /><i>{b.title}</i></button>
            {/each}
          </div>
        {:else}
          <!-- nothing yet: the shelf's empty places, as on my own badge, each fainter than the last -->
          <div class="ghosts" aria-hidden="true">{#each { length: 6 } as _, i (i)}<i style="--i:{i}"></i>{/each}</div>
        {/if}
        <!-- one grey line at most: what a stranger can't see (their pins may be there), else that there is nothing yet -->
        {#if p.limited}<p class="note"><Lock size={14} strokeWidth={2} /><span>{t('person.limited')}</span></p>
        {:else if !n}<p class="note"><span>{t('person.noAwards')}</span></p>{/if}
      </section>
      {#if p.clubs.length}
        <Group>
          <h2 class="hd in">{t('person.clubs')}</h2>
          {#each p.clubs as m (m.org.id)}
            <Row dense title={nameOf(m.org)} value={m.role ? roleName(m.role, titleOf(m)) : undefined} accessory="chevron" onclick={() => sheets.club(m.org.id)}>{#snippet lead()}<OrgLogo org={m.org} size={28} />{/snippet}</Row>
          {/each}
        </Group>
      {/if}
      {#if p.past?.length}
        <!-- where they were before, written down by itself -->
        <Group>
          <h2 class="hd in">{t('person.past')}</h2>
          {#each p.past as h, i (i)}
            <Row dense accessory="chevron" onclick={() => sheets.club(h.org.id)} title={nameOf(h.org)} subtitle={(h.role ? ROLE_NAME[h.role] + ' · ' : '') + monthYear(h.since) + (monthYear(h.since) === monthYear(h.until) ? '' : ' – ' + monthYear(h.until))}>
              {#snippet lead()}<OrgLogo org={h.org} size={28} />{/snippet}
            </Row>
          {/each}
        </Group>
      {/if}

      {#if p.forum?.skills.length}
        <section class="card">
          <header class="ch"><h2 class="hd">{t('fo.skillsOf')}</h2></header>
          <div class="skills">{#each p.forum.skills as s (s.id)}<Tag>{s.name}</Tag>{/each}{#if p.forum.open}<Tag tone="success">{t('fo.open')}</Tag>{/if}</div>
        </section>
      {/if}
    </div>
    {/if}
  {:else if failed}
    <p class="t-body dim pad">{failed}</p>
  {:else}
    <div class="skel"><span class="s1"></span><span class="s2"></span><span class="s3"></span></div>
  {/if}
</Sheet>

<style>
  /* the ⋯ in the lanyard's gap, at the badge's right edge (Me's gear stands there on Profile) */
  .top { position: relative; }
  .more { position: absolute; top: 10px; right: 0; z-index: 1; display: flex; }

  .question { margin-top: var(--s-4); }
  /* the friend action: compact pills right under the badge, never a bar. One alone is a centred capsule round its
     label; two share the row's width; on the narrowest phone a pair that doesn't fit stands one over the other */
  .act { margin-top: var(--s-4); display: flex; flex-direction: column; align-items: center; gap: var(--s-2); }
  .pills { display: flex; flex-wrap: wrap; justify-content: center; gap: var(--s-2); width: 100%; }
  .pills > :global(.btn.m) { flex: 1 1 auto; max-width: 100%; } /* (.m: over Button's own flex: none whatever the order) */
  .pills > :global(.btn.m:only-child) { flex: 0 1 auto; min-width: min(176px, 100%); }
  /* "Request sent" and its way back: the state fills the row, the undo quiet beside it */
  .back { display: flex; --plain-ink: var(--text-2); }
  .quiet { text-align: center; color: var(--text-2); } /* on the sheet's own grey: --text-3 is under AA there in the light theme */

  .below { display: flex; flex-direction: column; gap: var(--s-4); margin-top: var(--s-5); }

  /* a card with its own head inside it (as Profile's: nothing loose on the ground); Group's shape and rim */
  .card { display: flex; flex-direction: column; gap: var(--s-3); padding: 14px var(--s-4) var(--s-4); border-radius: var(--r-group); background: var(--surface); box-shadow: var(--elev-1); }
  .ch { display: flex; align-items: baseline; justify-content: space-between; gap: var(--s-3); }
  .hd { min-width: 0; font: 700 var(--fs-card)/1.2 var(--font-display); letter-spacing: -0.015em; overflow-wrap: break-word; }
  .hd.in { padding: 14px var(--s-4) 2px; } /* a Group's first child, over its rows */
  .cn { flex: none; font: 600 var(--fs-body)/1 var(--font-text); color: var(--text-3); }
  /* a set of separate cards under one small caption */
  .set { display: flex; flex-direction: column; gap: var(--s-2); }
  .cap { margin: 0 var(--s-1); font: 600 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); }
  .skills { display: flex; flex-wrap: wrap; gap: 6px; }

  /* the medals and pins: their art, in a grid of four */
  .grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: var(--s-3) 6px; padding-top: var(--s-1); }
  .cell { position: relative; display: flex; flex-direction: column; align-items: center; gap: 6px; transition: transform var(--t-fast) var(--ease); }
  .cell:active { transform: scale(0.94); }
  .cell i { font: 500 var(--fs-micro)/1.2 var(--font-text); font-style: normal; color: var(--text-2); text-align: center; }
  .few { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s-3); }
  .one { grid-template-columns: minmax(0, 1fr); }
  .few .cell { flex-direction: row; gap: var(--s-3); min-width: 0; }
  .few .cell i { min-width: 0; font: 600 var(--fs-body)/1.25 var(--font-text); color: var(--text); text-align: start; overflow-wrap: break-word; hyphens: auto; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  /* no awards: six empty places (the badge's shelf on Profile draws the same ones), each fainter than the last */
  .ghosts { display: grid; grid-template-columns: repeat(6, 1fr); justify-items: center; gap: 6px; }
  .ghosts i { width: 100%; max-width: 44px; aspect-ratio: 1; border-radius: var(--r-full); background: var(--surface-2); box-shadow: inset 0 0 0 1.5px var(--line); opacity: calc(1 - var(--i) * 0.15); }
  .note { display: flex; align-items: flex-start; gap: 6px; font: 450 var(--fs-sub)/1.4 var(--font-text); color: var(--text-3); }
  .note :global(svg) { flex: none; margin-top: 2px; }

  .pad { padding: var(--s-5) 0; }
  /* the hero's shape while the card loads (ui/Skeleton has no avatar-and-name shape) */
  .skel { display: flex; flex-direction: column; align-items: center; gap: var(--s-3); padding: var(--s-6) 0 var(--s-10); }
  .skel span { display: block; border-radius: var(--r-full); background: var(--fill); animation: pulse 1.4s ease-in-out infinite alternate; }
  .s1 { width: 92px; height: 92px; }
  .s2 { width: 160px; height: 22px; }
  .s3 { width: 110px; height: 14px; }
  @keyframes pulse { to { opacity: 0.45; } }
</style>
