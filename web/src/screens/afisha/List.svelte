<script lang="ts">
  // A day is one card, one timeline: events and the optional timetable's classes by start time.
  import ListRating from './ListRating.svelte';
  import ListRows from './ListRows.svelte';
  import { createListDays } from './listDays.svelte';
  import { createListHero } from './listHero.svelte';
  import MapIcon from '@lucide/svelte/icons/map';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import CalendarPlus from '@lucide/svelte/icons/calendar-plus';
  import { onMount, tick } from 'svelte';
  import type { EventCard } from '../../lib/api';
  import { count } from '../../lib/stats';
  import { data, loadAfisha, loadMyPast } from '../../lib/state/data.svelte';
  import { skipped, classKey } from '../../lib/state/skips';
  import { areaOn, kriCorner, session } from '../../lib/state/session.svelte';
  import { irisFrom, sheets, openMapFrom } from '../../lib/state/sheets';
  import { ui, toTickets } from '../../lib/state/ui.svelte';
  import { t, money, subjectOf, friendsLine } from '../../lib/i18n/index.svelte';
  import { dayNo, nowTs, parts, weekday, dayMonth, OFFSET, soon, dateInput } from '../../lib/time';
  import { classesOn, classesLeft, inTerm, myCalendar, myFinals, weekNow } from '../../lib/classes';
  import { openFinals } from '../../lib/uninet';
  import { examSeason, noClasses, whenOf } from '../../lib/academic';
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import DoorOpen from '@lucide/svelte/icons/door-open';
  import LibraryBig from '@lucide/svelte/icons/library-big';
  import MessageCircleQuestion from '@lucide/svelte/icons/message-circle-question-mark';
  import { floorOf } from '../../lib/map';
  import { haptic, inTelegram, tg } from '../../lib/tg';
  import type { OfflineTicket } from '../../lib/offlineTickets';
  import { endOf, isLive } from '../../lib/eventTime';
  import { tagName } from '../../lib/posts';
  import { nameOf, shortOf } from '../../lib/short';
  import { service } from '../../lib/clubs';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Tag from '../../ui/Tag.svelte';
  import CastingBlock from '../../ui/CastingBlock.svelte';
  import EventRow from '../../ui/EventRow.svelte';
  import { largeTitle } from '../../ui/title';
  import Button from '../../ui/Button.svelte';
  import Card from '../../ui/Card.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import ActionCard from '../../ui/ActionCard.svelte';
  import StoryRow from './StoryRow.svelte';
  import PullSearch from '../../ui/PullSearch.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import { ux } from '../../lib/ux';
  import GalleryCard from './GalleryCard.svelte';
  import Filter, { type FilterGroup } from '../../ui/Filter.svelte';
  import { afishaFilter, filterEvents, choices, pick, clearFilter } from '../../lib/state/afisha.svelte';
  import { schoolName } from '../../lib/short';

  let openPost = $state(false);

  // the clock: a minute is enough for "21 min left", so it is rounded to one and changes once a minute at most; it moves
  // on at midnight (the app can stay open overnight). Only while the Afisha is the tab: back on it, it catches up at once
  const minute = () => Math.floor(nowTs() / 60) * 60;
  let now = $state(minute());
  function step() {
    const next = minute();
    if (next === now) return;
    if (data.events.some((e) => e.my?.status === 'going' && endOf(e) > now && endOf(e) <= next)) void loadMyPast();
    now = next;
  }
  onMount(() => {
    const id = setInterval(() => { if (ui.tab === 'afisha') step(); }, 30_000);
    return () => clearInterval(id);
  });
  // (after the page has arrived: in the tap's own frame the caught-up minute recounted every list and rebuilt the day's rows)
  $effect(() => { if (ui.tab !== 'afisha') return; const id = setTimeout(step, 400); return () => clearTimeout(id); });
  // the events over and on now, as id strings: a row's tags follow these, so they re-render only when an event crosses its
  // start or end, not on every tick
  const overIds = $derived(data.events.filter((e) => endOf(e) <= now).map((e) => e.id).join());
  const liveIds = $derived(data.events.filter((e) => isLive(e, now)).map((e) => e.id).join());
  const overSet = $derived(new Set(overIds.split(',')));
  const liveSet = $derived(new Set(liveIds.split(',')));
  const today = $derived(dayNo(now));
  const dayTs = (d: number) => d * 86400 - OFFSET; // start of local day d as a UTC timestamp

  const featured = $derived(data.posts.find((p) => p.featured));
  const shown = $derived(data.events.filter((e) => e.status !== 'cancelled'));
  const timeline = createListDays(() => now);
  const showClasses = $derived(timeline.showClasses), classWeek = $derived(timeline.classWeek);
  const filtering = $derived(timeline.filtering), days = $derived(timeline.days), shownDays = $derived(timeline.shownDays);
  const galleryAt = $derived(timeline.galleryAt), castIn = $derived(timeline.castIn);
  const { toggleClasses } = timeline;
  // a day off by the academic calendar on a class day: say why the classes are gone
  const offToday = $derived(inTerm(dateInput(now)) && noClasses(dateInput(now)) && data.schedule.some((c) => c.weekday === (parts(now).wd || 7)));

  // "Your events": only the events I'm going to this week (a class card there showed the class twice)
  const going = $derived(shown.filter((e) => e.my?.status === 'going' && endOf(e) > now && e.startsAt - now < 7 * 86400).sort((a, b) => a.startsAt - b.startsAt));
  // the class on now comes alive in its own row (what's left, a thin progress line); the next one within the hour says
  // how soon. Read once for all rows: the row only compares its key.
  const left = $derived(classesLeft(data.schedule, now).filter((x) => !skipped.has(classKey(today, x.c))));
  const live = $derived(left[0] && left[0].b <= now ? { key: classKey(today, left[0].c), ...left[0] } : null);
  const next = $derived.by(() => { const x = left.find((y) => y.b > now); return x && x.b - now <= 3600 ? { key: classKey(today, x.c), ...x } : null; });

  // the exam season (lib/academic.ts): the student's day leads the tab, events are few. My next class within a week
  // (past the last class, the session's dates), my finals in their days, free rooms, the library, the assistant
  const exam = $derived(examSeason(dateInput(now), ...myCalendar()));
  const nextClass = $derived.by(() => {
    if (!exam) return null;
    for (let d = today; d < today + 7; d++) { const x = classesOn(data.schedule, d).find((y) => y.e > now); if (x) return x; }
    return null;
  });

  // Opal's one hero: my next event, else the nearest coming one (a real cover first: the hero carries the screen's colour)
  const coming = $derived(shown.filter((e) => endOf(e) > now).sort((a, b) => a.startsAt - b.startsAt));
  // the filters (a school, a type) narrow the days below only, on the list held: the chips are what it has
  const chips = $derived(choices(coming, afishaFilter));
  const matched = $derived(filtering ? filterEvents(coming, afishaFilter).length : coming.length);
  // Event filters only: classes have their own switch beside the heading.
  const fGroups = $derived.by(() => {
    const g: FilterGroup[] = [];
    if (!filtering && coming.length < 2) return g;
    if (chips.types.length) g.push({ label: t('list.f.type'), options: chips.types.map((k) => ({ key: k, label: t(`list.f.${k}`), on: afishaFilter.type === k })),
      pick: (k) => { count('do.filter'); pick('type', k as (typeof chips.types)[number]); } });
    if (chips.schools.length) g.push({ label: t('list.f.school'), options: chips.schools.map((x) => ({ key: x, label: schoolName(x), on: afishaFilter.school === x })),
      pick: (x) => { count('do.filter'); pick('school', x); } });
    return g;
  });
  const fPicked = $derived([afishaFilter.type && t(`list.f.${afishaFilter.type}`), afishaFilter.school && schoolName(afishaFilter.school)].filter((x): x is string => !!x));
  const hero = createListHero({
    get now() { return now; }, get today() { return today; }, get going() { return going; },
    get coming() { return coming; }, get shown() { return shown; }, get left() { return left; },
    get searching() { return searching; },
  });
  const cards = $derived(hero.cards), rest = $derived(hero.rest), leadEv = $derived(hero.leadEv);
  const ticketItems = $derived(rest.map((e) => ({ key: 'e' + e.id, at: e.startsAt, e })));
  const { look, backOf, canGo, tap } = hero;
  // no timetable: the one card that asks for it, always, whatever the classes' switch says (owner, Dec 25); after the
  // first load: a returning student never sees it flash. A guest has none to add; the store reviewer's is made up.
  const askSched = $derived(data.scheduleReady && !!session.me?.student && !session.me.demo && !weekNow(data.schedule, now).length);
  // opened without the network: my kept tickets first, their QR ready for the door (lib/offlineTickets)
  // (with the clock: a ticket whose event ends while the app stays open offline leaves within 30 s)
  // (their module is a chunk of its own, with the club looks it checks against: the start never carries it online)
  let kept = $state<OfflineTicket[]>([]);
  $effect(() => {
    if (!data.offline) { kept = []; return; }
    const who = inTelegram ? tg.user?.id : session.me?.tg.id, at = now;
    let live = true;
    void import('../../lib/offlineTickets').then((m) => { if (live) kept = m.keptTickets(who, at); }).catch(() => {});
    return () => { live = false; };
  });

  const past = $derived(data.past); // "Past": the last month's Afisha events, mine marked, newest first (the server's order)
  let allPast = $state(false), pastOpen = $state(false);
  // the pull-down search: the app's global one (events, clubs, people, news, the forum, places, subjects)
  let q = $state('');
  const searching = $derived(!!q.trim());
  // Global search is not drawn on the first screen. Warm it after that paint and on focus, so a ready search renders
  // in the keystroke's frame; typing before the warm-up finishes still opens the same component once it arrives.
  let Everything = $state<typeof import('./Everything.svelte').default>();
  let searchLoad: Promise<void> | undefined;
  const loadSearch = () => searchLoad ??= import('./Everything.svelte').then((m) => { Everything = m.default; }).catch(() => { searchLoad = undefined; });
  onMount(() => {
    let timer: ReturnType<typeof setTimeout>;
    const frame = requestAnimationFrame(() => { timer = setTimeout(loadSearch); });
    return () => { cancelAnimationFrame(frame); clearTimeout(timer); };
  });
  $effect(() => { if (q.trim()) void loadSearch(); });
  // The top row (the first-day review: the search hid above the page and the map inside "More", so newcomers found
  // neither): both at rest, the field with the map and "More" round at its end.
  // Where the side pills are (ui.pills) the bar has its own search and nothing changes.
  // `fresh`: the first screen's three new looks (lib/ux.ts), drawn by First.svelte in place of the top row and the hero
  // (the Today preview, '26', also where the side pills are: the bar's search stays the search there)
  const fresh = $derived(ui.pills && ux !== '26' ? null : ux);
  // the first screen's own chunk: until it is in, the list under it is not shown either (it was drawn at the top and then
  // pushed down a screen when the block came)
  let todayReady = $state(ux !== '26');
  const today26 = ux === '26' ? import('./Today26.svelte').finally(() => { todayReady = true; }) : null;
  let ListHero = $state.raw<typeof import('./ListHero.svelte').default>();
  let ListRow = $state.raw<typeof import('../../ds/ListRow.svelte').default>();
  const needsHero = $derived(!!cards.length && !fresh);
  const needsRow = $derived(areaOn('timetable') && !!classWeek.length);
  $effect(() => { if (needsHero && !ListHero) void import('./ListHero.svelte').then((m) => { ListHero = m.default; }); });
  $effect(() => { if (needsRow && !ListRow) void import('../../ds/ListRow.svelte').then((m) => { ListRow = m.default; }); });
  const whole = $derived(todayReady && (!needsHero || !!ListHero) && (!needsRow || !!ListRow));
  let painted = $state(false);
  $effect(() => { if (whole) painted = true; });
  let stories = $state<ReturnType<typeof StoryRow>>();
  const storyAction = $derived(stories?.soloAction() ?? null);
  // a guest's corner of the tab bar is the map already; where the side pills are, the right one is (ui/StandaloneBar)
  const mapHere = $derived(kriCorner() && areaOn('map'));
  function toSearch(e: MouseEvent) {
    const page = (e.currentTarget as HTMLElement).closest('.scroll');
    if (!page) return;
    page.scrollTop = 0;
    setTimeout(() => page.querySelector<HTMLInputElement>('input[type=search]')?.focus({ preventScroll: true }), 60); // once the pull's field is live (PullSearch: inert while shut)
  }
  // KRI's "My tickets": the search goes, my next event's ticket (the hero) comes into view
  onMount(() => {
    toTickets.fn = () => { q = ''; void tick().then(() => (document.querySelector('.tab.on .tix') ?? document.querySelector('.tab.on .heroes'))?.scrollIntoView({ block: 'center', behavior: 'smooth' })); };
    return () => { toTickets.fn = null; };
  });
  // the global search's events: the upcoming ones held, then the last month's that ended (screens/afisha/Everything)
  const searchable = $derived(searching ? [...shown, ...past.filter((p) => !shown.some((e) => e.id === p.id))] : []);

  function head(d: number): [string, string] {
    const w = weekday(dayTs(d) + 12 * 3600);
    if (d === today) return [t('common.today'), w];
    if (d === today + 1) return [t('common.tomorrow'), w];
    return [w.charAt(0).toUpperCase() + w.slice(1), dayMonth(dayTs(d) + 12 * 3600)];
  }
</script>

{#snippet status(e: EventCard)}
  {@const st = e.my?.status}
  {@const cancelled = e.status === 'cancelled'}
  {@const over = !cancelled && overSet.has(String(e.id))}
  {@const live = !cancelled && !over && liveSet.has(String(e.id))}
  {@const full = e.seats != null && e.taken >= e.seats && st !== 'going' && st !== 'hold'}
  {#if e.toCheck && !cancelled}<Tag tone="warning">{t('studio.chipCheck', { n: e.toCheck })}</Tag>{/if}
  {#if cancelled}<Tag tone="danger">{t('event.cancelled')}</Tag>
  {:else if e.status === 'draft'}<Tag>{t('studio.draft')}</Tag>
  {:else if over}{#if e.my?.checkedInAt}<Tag tone="success">{t('event.attended')}</Tag>{/if}
  {:else if live}<Tag tone="success">{t(e.lateSignup && st !== 'going' ? 'event.liveOpen' : 'event.live')}</Tag>{#if st === 'going'}<Tag tone="accent">{t('event.youGo')}</Tag>{/if}<!-- a casting of ten days runs and I'm in it -->
  {:else if st === 'going'}<Tag tone="accent">{t('event.youGo')}</Tag>
  {:else if st === 'hold'}<Tag tone="warning">{t('event.pay', { price: money(e.price ?? 0) })}</Tag>
  {:else if st === 'waitlist'}<Tag tone="neutral">{t('event.notifyOn')}</Tag>
  {:else if full}<Tag tone="neutral">{t('event.full')}</Tag>
  {:else if e.guestHost}<Tag tone="neutral">{t('event.partner')}</Tag>
  {:else if e.visibility === 'members'}<Tag tone="accent">{t('event.teamOnly')}</Tag>
  {:else if e.school}<Tag tone="neutral">{t('event.schoolOnly', { school: shortOf(e.org) })}</Tag>
  {:else if e.firstYear}<Tag tone="warning">{t('event.firstYear')}</Tag>
  {:else if service(e.org)}<Tag tone="neutral">{t('clubs.office')}</Tag>{/if}
  {#if e.friends.length && !cancelled}
    <span class="fr"><span class="av">{#each e.friends.slice(0, 3) as f (f.id)}<Avatar person={f} size={18} tappable={false} />{/each}</span>
      <span class="ellipsis">{friendsLine(e.friends.map((f) => f.name), over)}</span></span>
  {/if}
{/snippet}

<!-- no headline (owner, Nov 27): the clubs' circles, then the one big card. The screen's name stays for a reader and for
     the capsule, which shows it once this has scrolled away -->
{#snippet intro()}
  <h1 class="ttl" use:largeTitle={'afisha'}>{t('common.today')}</h1>
  {#if kept.length}{#await import('../../ui/OfflineTickets.svelte') then m}<div class="offline"><m.default tickets={kept} /></div>{/await}{/if}
{/snippet}
{#snippet circles()}
  <StoryRow bind:this={stories} bar={!ui.pills || !!fresh} top={fresh === '26'} /><!-- a fresh look has its own map and "More" -->
  {#if showClasses && offToday}<p class="off t-foot">{t('list.dayOff')}</p>{/if}
{/snippet}

<div class="page scroll" class:wait={!painted && !whole} onfocusin={(e) => { if (e.target instanceof HTMLInputElement && e.target.type === 'search') void loadSearch(); }}>
  {#if ui.pills || fresh === 'b' || fresh === '26'}<PullSearch bind:value={q} placeholder={t('list.search')} />{/if}
  {#if fresh === '26'}
    {#await today26 then m}
      {#if m}<m.default {searching} {cards} {now} events={coming} tickets={rest} {askSched} {look} {backOf} {canGo} {tap}
        seen={hero.seen} head={intro} {circles} />{/if}
    {/await}
  {:else if fresh}
    {@const v = fresh}
    {#await import('./First.svelte') then m}
      <m.default {v} bind:q {searching} {cards} {now} {today} {days} {look} {backOf} {canGo} {tap} {status} head={intro} {circles} seen={hero.seen}
        map={mapHere} find={toSearch} more={storyAction} />
    {/await}
  {:else if !ui.pills}
    <div class="top">
      <span class="find"><SearchField bind:value={q} placeholder={t('list.search')} /></span>
      {#if !searching}
        <span class="tools">
          {#if mapHere}<span data-map><Button kind="gray" round label={t('map.open')} onclick={openMapFrom}>{#snippet icon()}<MapIcon size={18} />{/snippet}</Button></span>{/if}
          {#if storyAction}<span data-more><Button kind="gray" round label={storyAction.label} haspopup={storyAction.haspopup} onclick={storyAction.run}>
            {#snippet icon()}{#if storyAction.icon}<storyAction.icon size={18} />{/if}{/snippet}</Button></span>{/if}
        </span>
      {/if}
    </div>
  {/if}
  {#if !fresh}{@render intro()}{/if}
  {#if searching}
    {#if Everything}<Everything {q} events={searchable} />{/if}
  {:else}
  <div class="home-layout">
  <div class="overview stagger">
  {#if !fresh}{@render circles()}{/if}

  {#if exam && !fresh}
    <div class="exam"><Group caption={t('acad.exams')} note={whenOf(exam)}>
      {#if nextClass}{@const c = nextClass}{@const room = areaOn('map') && floorOf(c.c.room) != null ? c.c.room : null}
        <Row title={subjectOf(c.c)} subtitle={[dayNo(c.b) === today ? (c.b <= now ? t('list.nowLeft', { n: Math.max(1, Math.ceil((c.e - now) / 60)) }) : soon(c.b, now)) : weekday(c.b) + ', ' + c.c.begins, c.c.room].filter(Boolean).join(' · ')}
          icon={GraduationCap} onclick={() => sheets.week()}>
          {#snippet trailing()}{#if room}<Button kind="gray" size="s" onclick={(ev: MouseEvent) => { ev.stopPropagation(); sheets.map(room); }}>{#snippet icon()}<MapIcon size={15} />{/snippet}{room}</Button>{/if}{/snippet}
        </Row>
      {/if}
      {#if myFinals(now)}<Row icon={GraduationCap} title={t('uni.finals')} accessory="external" onclick={openFinals} />{/if}
      {#if areaOn('map')}<Row icon={DoorOpen} title={t('list.freeRooms')} accessory="disclosure" onclick={() => { count('do.rooms'); sheets.map(undefined, false, true); }} />{/if}
      <Row icon={LibraryBig} title={t('lib.title')} accessory="disclosure" onclick={() => sheets.library()} />
      <Row icon={MessageCircleQuestion} title={t('as.title')} accessory="disclosure" onclick={(e) => { irisFrom(e, true); sheets.assistant(); }} />
    </Group></div>
  {/if}

  {#if needsHero && ListHero}
    <ListHero {cards} {now} atCard={hero.atCard} {look} {backOf} {canGo} {tap} seen={hero.seen} {status} />
  {/if}

  <ListRating {now} />
  {#if rest.length && fresh !== '26'}
    <!-- the rest of my week (all of it when another card leads): one grouped card, a ticket pill at each row's end -->
    <h2 class="sec">{t('list.yours')}</h2>
    <ListRows items={ticketItems} {now} {status} tickets tix={leadEv == null} />
  {/if}
  {#if askSched && fresh !== '26'}
    <!-- no timetable yet: one card at the top, under my events (an empty "Your events" over this card in
         today's list read as two empty states); no plans at all: no section, the events below are the way on -->
    <div class="ask"><ActionCard icon={CalendarPlus} title={t('sched.cardTitle')} action={t('sched.cardAdd')} onclick={() => sheets.schedHowTo()} /></div>
  {/if}

  </div>
  <div class="agenda stagger">
  <!-- Classes are a direct choice beside the heading; event filters keep their own button. -->
  <div class="fwrap"><Filter groups={fGroups} picked={fPicked} clear={clearFilter}>
    <div class="event-heading"><h2 class="sec events">{t('list.title')}</h2>
      {#if needsRow && ListRow}<span class="ds"><ListRow inline title={t('list.classes')} bind:toggle={() => showClasses, toggleClasses} /></span>{/if}
    </div>
  </Filter></div>
  {#if filtering && !matched}
    <div class="none"><EmptyState title={t('list.f.none')} action={{ label: t('list.f.all'), onclick: () => { haptic.select(); clearFilter(); } }} /></div>
  {/if}

  {#if featured}
    <div class="pin"><Card onclick={() => (openPost = !openPost)}>
      <span class="pin-top">{#if !featured.casting}<Tag tone="warning">{tagName(featured.tag) ?? t('common.more')}</Tag>{/if}<span class="ellipsis">{nameOf(featured.org)}</span></span>
      {#if featured.casting}<CastingBlock casting={featured.casting} />{/if}
      <b>{featured.title}</b>
      <span class="pin-b" class:clamp-2={!openPost}>{featured.body}</span>
    </Card></div>
  {/if}

  {#each shownDays as day (day.d)}
    <!-- an empty day isn't shown (owner Dec 10: why show Today with nothing in it) -->
    {#if day.items.length}
      {@const [a, b] = head(day.d)}
      <div class="day" data-d={day.d}>
      <h3 class="dh">{a}<span>&nbsp;/ {b}</span></h3>
      <!-- one timeline: an event's full row, a class's thin one between them -->
      <ListRows items={day.items} {now} {live} {next} {castIn} {status} />
      </div>
    {/if}
    {#if day.d === galleryAt}<GalleryCard />{/if}
  {/each}
  {#if galleryAt === undefined}<GalleryCard />{/if}

  {#if past.length}
    <!-- what happened on campus: the last month's events, newest first, the ones I was at marked (their albums, my
         rating); folded into one row until tapped (owner, Nov 15: the main tab is what is ahead) -->
    <div class="pastrow"><Group><Row title={t('list.past')} value={String(past.length)} accessory="disclosure" open={pastOpen} onclick={() => { haptic.select(); pastOpen = !pastOpen; if (pastOpen) count('do.past'); }} /></Group></div>
    {#if pastOpen}
    <div class="past">
      {#each allPast ? past : past.slice(0, 5) as e (e.id)}<EventRow {e} showDate dateLine={dayMonth(e.startsAt)} wasThere />{/each}
      {#if past.length > 5 && !allPast}<span class="lnk"><Button kind="plain" size="s" onclick={() => (allPast = true)}>{t('common.more')}</Button></span>{/if}
    </div>
    {/if}
  {/if}

  {#if data.eventsReady && data.error && !shown.length}
    <!-- the list failed and nothing is kept: say so, not "more is coming" -->
    <EmptyState onretry={() => { haptic.select(); void loadAfisha(); }} />
  {:else if data.eventsReady && shown.length < 6}
    <!-- the first weeks of the pilot: a short list should read as "more is coming", not as an empty app -->
    <EmptyState icon={Sparkles} text={t('list.moreSoonText')} action={{ label: t('list.toClubs'), onclick: () => { ui.tab = 'club'; } }} />
  {/if}
  </div>
  </div>
  {/if}
</div>

<style>
  .exam { margin: 0 0 var(--s-4, 16px); }
  .page { position: absolute; inset: 0; padding: var(--page-top) var(--gutter) 0; background: var(--bg); color: var(--text); }
  .page.wait > :global(*) { visibility: hidden; }
  .ttl { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .offline { margin-bottom: var(--s-6); }
  .off { margin: var(--s-3) var(--s-1) 0; color: var(--text-2); }
  .pastrow { margin-top: var(--s-4); }
  .pastrow + .past { margin-top: 8px; }
  .past { display: flex; flex-direction: column; gap: 8px; }
  .lnk { align-self: center; }

  .sec { margin: var(--s-7) var(--s-1) var(--s-3); font: 700 var(--fs-sec)/1.15 var(--font-display); letter-spacing: -0.03em; } /* the hero title's own voice, a step smaller */
  .fwrap { margin: var(--s-5) 0 var(--s-3); padding-top: var(--s-5); box-shadow: inset 0 0.5px 0 var(--separator); } /* a hairline, then the section's title and its filter */
  .sec.events { margin-block: 0; }
  .event-heading { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--s-2); }
  .event-heading > .ds { display: flex; flex: none; }
  .none { margin-top: var(--s-4); }
  /* a day: skipped while off screen (its size remembered once seen); a paint box, so it spans the gutters too (a row's
     press and shadow are never clipped) and takes the heading's top margin itself (inside, it would no longer collapse
     with the one above) */
  .day { margin: var(--s-6) calc(-1 * var(--gutter)) 0; padding: 0 var(--gutter); scroll-margin-top: var(--page-top); content-visibility: auto; contain-intrinsic-size: auto 360px; }
  .dh { margin: 0 var(--s-1) 10px; font: 600 var(--fs-row)/1.2 var(--font-display); letter-spacing: -0.025em; }
  .dh span { color: var(--text-3); font-weight: var(--fw-light); }
  .dh span::first-letter { text-transform: none; }

  .top { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: var(--s-2); margin-bottom: var(--s-5); } /* clear of the deck: the cards behind the hero stand 8px above it */
  .find { flex: 1; min-width: 0; }
  .tools { display: flex; align-items: center; gap: var(--s-2); }
  .tools > span { display: flex; }
  /* the featured post: its own card, the body folded to two lines */
  .pin { margin: var(--s-3) 0 0; }
  .pin :global(.card) { display: flex; flex-direction: column; gap: 6px; }
  .pin-top { display: flex; align-items: center; gap: 8px; min-width: 0; font: 500 var(--fs-sub)/1.2 var(--font-text); color: var(--text-2); }
  .pin b { font: 700 var(--fs-card)/1.25 var(--font-text); }
  .pin-b { font: 450 var(--fs-body)/1.4 var(--font-text); color: var(--text-2); }

  .fr { display: flex; align-items: center; gap: 6px; min-width: 0; font: 500 var(--fs-cap)/1.2 var(--font-text); color: var(--text-3); }
  .av { flex: none; display: flex; }
  .av :global(.av + .av) { margin-left: -5px; }
  .av :global(.av) { box-shadow: 0 0 0 1.5px var(--surface); }

  :global(.hsub) .fr { padding: var(--s-1) 10px var(--s-1) var(--s-1); border-radius: var(--r-full); background: var(--media-pill); color: var(--on-accent); }
  .ask { margin-top: var(--s-4); }
  .home-layout, .overview, .agenda { display: contents; }
  @media (min-width: 800px) {
    .page { --gutter: var(--s-6); }
    .home-layout { display: block; width: min(100%, 1120px); margin-inline: auto; }
    .overview, .agenda { display: block; min-width: 0; }
    .agenda .day { margin-inline: 0; padding-inline: 0; }
  }
</style>
