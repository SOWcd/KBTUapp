<script lang="ts">
  // A club, from anywhere its name or logo shows (one sheet for "Subscribe" and "Join"). It opens with the club's own
  // badge (ui/ClubCover: who they are, my place there or its recruiting, its people and rating at the foot); under it
  // the ways to reach it and to ask KRI as tiles, its words, then cards on one 16 px rhythm, each with its own head: awards, chats, the
  // team as a shelf of faces, events, news. Subscribe and Apply float as an island and answer at once (optimistic,
  // data.svelte.ts); a club can be written to: a DM to its President (lib/clubdm; in the footer once applications
  // are closed). Its Vice+ change the logo and the rest by tapping the medallion (it is looked for here, not in Studio).
  import { service } from '../../lib/clubs';
  import ClubCover from '../../ui/ClubCover.svelte';
  import Bell from '@lucide/svelte/icons/bell';
  import BellCheck from '@lucide/svelte/icons/bell-check';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import Users from '@lucide/svelte/icons/users';
  import Lock from '@lucide/svelte/icons/lock';
  import HeartHandshake from '@lucide/svelte/icons/heart-handshake';
  import Award from '@lucide/svelte/icons/award';
  import Star from '@lucide/svelte/icons/star';
  import FolderPlus from '@lucide/svelte/icons/folder-plus';
  import ChatAvatar from '../../ui/ChatAvatar.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import AiBadge from '../../ui/AiBadge.svelte';
  import KriIcon from '../../ui/KriIcon.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import { TAB_ICON } from '../../ui/icons';
  import EventRow from '../../ui/EventRow.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Notice from '../../ui/Notice.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import SocialIcon from '../../ui/SocialIcon.svelte';
  import { castingStatus, castingWhen } from '../../lib/posts';
  import { translated, type Id, type Org, type Post } from '../../lib/api';
  import { focusPos } from '../../lib/photo';
  import { clubPage, type ClubPage } from '../../lib/state/cards';
  import { data } from '../../lib/state/data.svelte';
  import { toggleJoin, toggleSub } from '../../lib/state/going';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { t, tn, fmtNum } from '../../lib/i18n/index.svelte';
  import { cw } from '../../lib/i18n/club';
  import { roleLabel } from '../../lib/perms';
  import { irisFrom, sheets } from '../../lib/state/sheets';
  import { social } from '../../lib/social';
  import { ago, dayMonth, relDay } from '../../lib/time';
  import { openLink, haptic } from '../../lib/tg';
  import { compact, APP_FOLDER } from '../../lib/chats';
  import { joinClubChat } from '../../lib/clubchat';
  import { clubDm } from '../../lib/clubdm';
  import { session, kriOn } from '../../lib/state/session.svelte';

  let { overlay, id }: { overlay: Overlay; id: Id } = $props();

  // The list's card shows at once; the rest of the page (the store's clubPage: its people and chats, what's coming,
  // Recent, the news) lands as one piece under it, so what is on screen never moves: no section comes in above one
  // already shown. Opened before: the kept page is there in the first frame.
  let page = $state<ClubPage | null>(null), failed = $state(false);
  let late = $state(false); // the page came after the sheet showed: it fades in (the kept one is simply there)
  let reading: Promise<ClubPage> | undefined;
  const fetched = $derived(page?.org ?? null);
  const settled = $derived(!!page || failed); // read, or not coming: the Afisha's own events for this club still show
  const past = $derived(page?.past ?? (failed ? [] : null)); // its latest few that are over (Recent)
  // the club's news, every post (the circles on Afisha keep 30 days): newest first here, played oldest first
  const posts = $derived(page?.posts ?? null);
  function play(p: Post) {
    if (!o || !posts) return;
    const list = posts.filter((x) => x.title).sort((a, b) => a.createdAt - b.createdAt); // a deleted casting has nothing to open
    sheets.stories([{ org: posts[0].org, items: list.map((post) => ({ post })), unread: list.some((x) => !x.read), cast: false }], 0, list.indexOf(p));
  }
  // the afisha already holds the club's upcoming events (the server's list is the same filter): they show at once
  const events = $derived(page?.events ?? (data.eventsReady ? data.events.filter((e) => e.org.id === id || e.coHost?.id === id) : null)); // and the ones it co-hosts
  // the catalog's copy when there is one, so the bell here and in Clubs is the same state
  const o = $derived(data.orgs.find((x) => x.id === id) ?? fetched);
  const eventRating = $derived(fetched ? fetched.eventRating : o?.eventRating);
  const leaders = $derived(fetched?.leaders ?? []); // the catalog's copy has none
  // its Telegram chats, the main channel first (the server's order), all the same rows; a closed one has no way in
  const chats = $derived(fetched?.chats ?? []);
  const tap = (url: string) => { haptic.tap(); openLink(url); };
  let raw = $state(false); // the description as typed, not the AI's translation
  function load() {
    failed = false;
    const kept = clubPage(id), had = !!kept.page;
    if (kept.page) page = kept.page;
    (reading = kept.p).then((x) => {
      late = !had; page = x;
      // the catalog's copy may predate my acceptance or the club's answer: my own marks come from the page
      const c = data.orgs.find((y) => y.id === id);
      if (c) Object.assign(c, { myRole: x.org.myRole, myRequest: x.org.myRequest, round: x.org.round });
    }, () => (failed = true));
  }
  $effect(load);
  const joinable = $derived(o?.kind === 'club' || o?.kind === 'school' || o?.kind === 'council'); // a school is joined like a club
  // "Message the club": a DM to its President (or the next with a @username), the draft naming the club (lib/clubdm)
  const contact = $derived(fetched?.contact ?? null);
  // whether there is anyone to write to: the page's word once it is in, the list's until then, so the footer and the
  // tile are laid out once (the page not coming: no button that would have no one to open)
  const writable = $derived(fetched ? !!contact : !failed && !!o?.writable);
  const dm = (to: string, org: Org) => openLink(clubDm(to, org, session.me?.memberships ?? []));
  function write() {
    const org = o; if (!org) return;
    haptic.tap();
    if (contact) dm(contact, org);
    else void reading?.then((x) => { if (x.org.contact) dm(x.org.contact, org); }, () => {}); // tapped before the page is in: its name comes with it
  }
  // in the footer while the club takes no applications; otherwise a tile beside its links (collabs, questions)
  // the second button: apply, the pending application, or "write to the club" once it's closed
  const join = $derived(!!o && joinable && !!(o.round || o.myRequest || o.recruiting || writable));
  const rowWrite = $derived(!!o && writable && !o.myRole && (!join || !!(o.round || o.myRequest || o.recruiting)));
  const shut = $derived(!!o && joinable && !o.myRole && !o.round && !o.recruiting && !o.myRequest); // takes no applications
  const all = $derived(fetched?.members ?? o?.members ?? 0);
  // KBTU's psychological service with booking on for me (session.me.psych): its sheet instead of the service's site
  const book = $derived(!!session.me?.psych && !!o && (o.slug === 'psy' || o.links.some((l) => /bookings7@kbtu\.kz/i.test(l))));
</script>

{#snippet bell()}{#if o?.subscribed}<BellCheck size={19} />{:else}<Bell size={19} />{/if}{/snippet}
{#snippet send()}<TelegramMark size={18} />{/snippet}
{#snippet care()}<HeartHandshake size={19} />{/snippet}
{#snippet head(title: string, n = 0)}<div class="hd"><h3>{title}</h3>{#if n}<span>{n}</span>{/if}</div>{/snippet}

<Sheet {overlay} icon={TAB_ICON.club} title={t(o?.kind === 'school' ? 'look.school' : o?.kind === 'club' ? 'cap.club' : 'cap.organization')} tall>
  {#if o}
    <!-- the caps line: my place there, else its recruiting, else that it takes no one -->
    <ClubCover org={o} sub={service(o) ? t('clubs.office') : o.official ? t('clubs.official') : t('club.initiative')} edit={t('ce.title')} onedit={o.myRights?.includes('profile') ? () => sheets.clubEdit(o.id) : undefined}
      tag={o.myRole ? t('club.myRole', { role: roleLabel({ role: o.myRole, title: o.myTitle, titleKk: o.myTitleKk, titleEn: o.myTitleEn }) }) : o.round && !o.round.closed ? cw('cast.recruiting', { when: dayMonth(o.round.closesAt) }) : shut && o.members ? t('club.closedTag') : undefined}>
      <span class="ellipsis">{tn('club.members', o.members)}{o.subscribers ? ' · ' + tn('clubs.subscribers', o.subscribers) : ''}</span>
      {#if eventRating != null && (o.kind === 'club' || o.kind === 'school')}<span class="rate" role="img" aria-label="{t('rate.orgTitle')}: {t('rate.orgValue', { n: fmtNum(eventRating) })}"><Star size={12} fill="currentColor" />{fmtNum(eventRating)}</span>{/if}
    </ClubCover>

    <div class="body">
      {#if session.me?.memberships.some((m) => m.org.id === id)}
        <Group><Row icon={Users} title={t('club.workspace')} accessory="chevron" onclick={() => sheets.studio(id)} /></Group>
      {/if}
      <!-- the ways to reach it and to ask about it: one tile each, the mark over its name (alone: one wide capsule) -->
      {#if o.links.length || rowWrite || kriOn()}
        <div class="acts hscroll">
          {#if rowWrite}<button class="act press" onclick={write}><TelegramMark size={22} /><span class="ellipsis">{t('join.write')}</span></button>{/if}
          {#if kriOn()}<button class="act press" onclick={(e) => { haptic.tap(); irisFrom(e, true); sheets.assistant({ kind: 'club', id: o.id, title: o.name }); }}><span class="li"><KriIcon size={22} /></span><span class="ellipsis">{t('as.askAi')}</span></button>{/if}
          {#each o.links as url (url)}
            {@const s = social(url)}
            <button class="act press" onclick={() => tap(url)}><SocialIcon kind={s.kind} size={22} /><span class="ellipsis">{s.label}</span></button>
          {/each}
        </div>
      {/if}
      {#if o.description || (shut && !o.members)}
        <div class="about">
          {#if o.description}<p class="t-body selectable">{raw ? o.orig?.description ?? o.description : o.description}</p>
            {#if translated(o, 'description')}<span class="trn"><Button kind="plain" size="s" onclick={() => (raw = !raw)}><AiBadge /> {raw ? t('ai.showTr') : t('ai.showOrig')}</Button></span>{/if}{/if}
          {#if shut && !o.members}<p class="t-foot">{t('join.noTeam')}</p>{/if}
        </div>
      {/if}
      {#if o.awards?.length}
        <!-- KBTU Awards it won: a calm plaque, type and one line icon (never drawn medals); it opens nothing -->
        <div class="card">{#each o.awards as a (a.year + a.title)}<Row icon={Award} title={a.title} subtitle={t('club.award', { year: a.year })} />{/each}</div>
      {/if}
      <!-- the page's own part, all of it in one step (the Afisha's events for this club too: shown first, they were
           pushed down as its chats and its people came in above them) -->
      {#if settled}
      <div class="more" class:late>
      {#if chats.length || o.kind === 'app'}
        <section class="card">
          {@render head(t('oc.title'), chats.length)}
          {#each chats as c (c.id)}
            {@const line = [c.closed ? t('oc.closed') : t(`chats.${c.kind}`), c.members ? tn(c.kind === 'channel' ? 'clubs.subscribers' : 'chats.members', c.members).replace(String(c.members), compact(c.members)) : ''].filter(Boolean).join(' · ')}
            <!-- closed (no url): shown, but nobody gets in from here -->
            <Row dense title={c.title} subtitle={line} accessory={c.url ? 'external' : 'none'} onclick={c.url ? () => tap(c.url!) : undefined}>
              {#snippet lead()}<ChatAvatar title={c.title} photo={c.photo} kind={c.kind} size={36} />{/snippet}
              {#snippet detail()}{#if !c.url}<span class="lock"><Lock size={17} /></span>{/if}{/snippet}
            </Row>
          {/each}
          {#if o.kind === 'app'}<Row icon={FolderPlus} title={t('oc.folder')} accessory="external" onclick={() => tap(APP_FOLDER)} />{/if}
        </section>
      {:else if fetched && o.myRights?.includes('profile')}
        <!-- none yet: shown to the club's own team, who can link them (the app's admin does it in Admin) -->
        <div class="set"><h3>{t('oc.title')}</h3><Notice stack text={t('oc.emptyHint')} action={{ label: t('oc.linkChat'), onclick: () => sheets.clubEdit(o.id, 'chats') }} /></div>
      {/if}
      {#if leaders.length}
        <!-- its President and Vices as faces on a shelf; everyone behind the last tile, which says how many -->
        <section class="card">
          {@render head(t('club.lead'))}
          <div class="team hscroll">
            {#each leaders as m (m.person.id)}
              <button class="me press" onclick={() => sheets.person(m.person.id)}><Avatar person={m.person} size={56} tappable={false} /><b class="ellipsis">{m.person.name}</b><small class="ellipsis">{roleLabel(m)}</small></button>
            {/each}
            {#if all > leaders.length && (!o.membersHidden || o.myRole)}
              <button class="me press" aria-label="{t('club.everyone')} {all}" onclick={() => sheets.people(o.id, o.name)}><span class="rest">{all}</span><b class="clamp-2">{t('club.everyone')}</b></button>
            {/if}
          </div>
        </section>
      {/if}
      <!-- nothing coming but something recent: Recent alone, no empty Coming up above it -->
      {#if events?.length || (events && past && !past.length)}
        <div class="set"><h3>{t('club.upcoming')}</h3>
          {#each events as e (e.id)}<EventRow {e} showDate dateLine={relDay(e.startsAt)} />{:else}<Group><EmptyState inline text={t('club.noEvents')} /></Group>{/each}
        </div>
      {/if}
      {#if past?.length}<div class="set"><h3>{t('club.recent')}</h3>{#each past as e (e.id)}<EventRow {e} showDate dateLine={relDay(e.startsAt)} />{/each}</div>{/if}
      {#if posts?.length}
        <section class="card">
          {@render head(t('page.news'), posts.length)}
          {#each posts.slice(0, 6) as p (p.id)}
            {@const sub = !p.casting ? ago(p.createdAt) : p.title ? `${t('casting.mark')} · ${castingStatus(p.casting)}` : `${castingWhen(p.casting)} · ${p.casting.place}`}
            {#if !p.title}<Row dense title={t('casting.gone')} subtitle={sub} />
            {:else if p.photo}
              {@const ph = p.photo}
              <Row dense title={p.title} subtitle={sub} onclick={() => play(p)}>
                {#snippet lead()}<img draggable="false" class="ph" src={ph.url} alt="" loading="lazy" decoding="async" style:object-position={focusPos(ph)} />{/snippet}
              </Row>
            {:else}<Row dense title={p.title} subtitle={sub} onclick={() => play(p)} />{/if}
          {/each}
        </section>
      {/if}
      </div>
      {/if}
    </div>
  {:else if failed}<EmptyState onretry={load} />
  {:else}<Skeleton kind="cards" n={2} />{/if}
  {#snippet footer()}
    {#if o && book}
      <!-- the psychological service: booking is what its page is for, so it is the one filled button, the bell beside it -->
      <div class="btns">
        {#if !o.myRole}<Button round kind={o.subscribed ? 'neutral' : 'secondary'} size="l" label={t(o.subscribed ? 'club.following' : 'club.follow')} icon={bell} onclick={() => toggleSub(id)} />{/if}
        <Button kind="primary" size="l" full icon={care} onclick={() => sheets.psych()}>{t('as.psych')}</Button>
      </div>
    {:else if o && !o.myRole}
      {@const sub = t(o.subscribed ? 'club.following' : 'club.follow')}
      <div class="btns">
        {#if join}
          <!-- next to a join action the bell needs no words -->
          <Button round kind={o.subscribed ? 'neutral' : 'secondary'} size="l" label={sub} icon={bell} onclick={() => toggleSub(id)} />
          {#if o.round}
            <Button kind={o.round.applied ? 'neutral' : 'primary'} size="l" full onclick={() => sheets.roundApply(o.id)}>{o.round.applied ? cw('cast.applied') : t('join.apply')}</Button>
          {:else if o.myRequest || o.recruiting}
            <Button kind={o.myRequest ? 'neutral' : 'primary'} size="l" full onclick={() => toggleJoin(id)}>{o.myRequest ? t('join.sent') : t('join.apply')}</Button>
          {:else}
            <Button kind="primary" size="l" full icon={send} onclick={write}>{t('join.write')}</Button>
          {/if}
        {:else}
          <Button kind={o.subscribed ? 'neutral' : 'primary'} size="l" full icon={bell} onclick={() => toggleSub(id)}>{sub}</Button>
        {/if}
      </div>
    {:else if o && fetched?.groupLink}
      <!-- a member the club took through a round: its group, one tap (the bot's "you're in" leads here) -->
      {@const link = fetched.groupLink}
      <Button kind="primary" size="l" full icon={send} onclick={() => tap(link)}>{cw('cast.joinGroup')}</Button>
    {:else if o && fetched?.clubChat}
      <Button kind="primary" size="l" full icon={send} onclick={() => { haptic.tap(); void joinClubChat(id); }}>{cw('cast.joinChat')}</Button>
    {/if}
  {/snippet}
</Sheet>
<style>
  .rate { flex: none; display: inline-flex; align-items: center; gap: 3px; }
  .body, .more { display: flex; flex-direction: column; gap: var(--s-4); }
  .body { margin-top: var(--s-4); }
  .more:not(:has(*)) { display: none; } /* a club with nothing below: no gap after the last row */
  .late { animation: more-in var(--t-base) ease-out; }
  @keyframes more-in { from { opacity: 0; } }
  /* a card: the Profile's surface, its title in the card's own head with the count beside it */
  .card { overflow: hidden; border-radius: var(--r-l); background: var(--surface); box-shadow: var(--card-rim, var(--shadow-card)); }
  .hd { display: flex; align-items: baseline; justify-content: space-between; gap: var(--s-3); padding: 14px var(--s-4) 6px; }
  .hd h3 { font: 700 var(--fs-card)/1.2 var(--font-display); letter-spacing: -0.015em; }
  .hd span { font: 600 var(--fs-body)/1 var(--font-text); color: var(--text-3); font-variant-numeric: tabular-nums; }
  /* separate cards under one quiet caption (the events) */
  .set { display: flex; flex-direction: column; gap: var(--s-2); }
  .set h3 { padding: 0 var(--s-4); font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .about { padding: 0 var(--s-1); } /* words to read, on the sheet itself: a plate round a line looked like a field */
  .about > * + p { margin-top: var(--s-2); }
  .trn { display: block; margin: var(--s-1) 0 0 calc(-1 * var(--s-2)); --plain-ink: var(--text-3); }
  .acts { gap: var(--s-2); }
  .act { flex: 1 0 calc(var(--ctl-m) * 2); min-width: 0; display: flex; flex-direction: column; align-items: center; gap: 6px; padding: var(--s-3) var(--s-2); border-radius: var(--r-m);
    background: var(--surface); box-shadow: var(--card-rim, var(--shadow-card)); color: var(--text); font: 600 var(--fs-cap)/1.2 var(--font-text); }
  /* alone it is one row of the page: a single-row group's height and corners */
  .act:only-child { flex-direction: row; justify-content: center; gap: var(--s-2); min-height: var(--row-h); border-radius: var(--r-group); font-size: var(--fs-body); }
  .act span { max-width: 100%; }
  .li { display: grid; } /* the assistant opens out of this mark (irisFrom) */
  .team { gap: var(--s-1); padding: var(--s-2) 10px 14px; scroll-padding-inline: 10px; align-items: flex-start; }
  .me { flex: none; width: calc(var(--ctl-m) * 2); display: flex; flex-direction: column; align-items: center; scroll-snap-align: start; color: var(--text); text-align: center; }
  .me b { max-width: 100%; margin-top: var(--s-2); font: 600 var(--fs-cap)/1.2 var(--font-text); }
  .me small { max-width: 100%; margin-top: 2px; font: 500 var(--fs-micro)/1.2 var(--font-text); color: var(--text-3); }
  .rest { display: grid; place-items: center; width: 56px; height: 56px; border-radius: var(--r-full); background: var(--fill); font: 700 var(--fs-card)/1 var(--font-display); font-variant-numeric: tabular-nums; }
  .ph { width: 40px; height: 40px; border-radius: var(--r-xs); object-fit: cover; }
  .lock { display: inline-flex; color: var(--text-3); }
</style>
