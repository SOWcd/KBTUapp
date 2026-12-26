<script lang="ts">
  // Search organizations, people, events and awards; otherwise show the queue, recent organizations and tools.
  // Organization actions live in AdminOrg. Moderators see the queue and tools without search.
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import ShieldCheck from '@lucide/svelte/icons/shield-check';
  import Building from '@lucide/svelte/icons/building-2';
  import Globe from '@lucide/svelte/icons/globe';
  import MedalIcon from '@lucide/svelte/icons/medal';
  import MessagesSquare from '@lucide/svelte/icons/messages-square';
  import ScrollText from '@lucide/svelte/icons/scroll-text';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import Users from '@lucide/svelte/icons/users';
  import ListChecks from '@lucide/svelte/icons/list-checks';
  import Bell from '@lucide/svelte/icons/bell';
  import BellRing from '@lucide/svelte/icons/bell-ring';
  import CircleCheck from '@lucide/svelte/icons/circle-check';
  import HandHeart from '@lucide/svelte/icons/hand-heart';
  import Gift from '@lucide/svelte/icons/gift';
  import Mail from '@lucide/svelte/icons/mail';
  import MapPinned from '@lucide/svelte/icons/map-pinned';
  import Armchair from '@lucide/svelte/icons/armchair';
  import ChartNoAxesColumn from '@lucide/svelte/icons/chart-no-axes-column';
  import MessageSquareHeart from '@lucide/svelte/icons/message-square-heart';
  import { untrack, type Component, type Snippet } from 'svelte';
  import { api, staffEvents, type AdminOrg, type EventCard, type OrgRef, type StaffRow } from '../../lib/api';
  import { hit } from '../../lib/clubs';
  import { hit as match } from '../../lib/search';
  import { CATALOG, manualMedal, manualTitle, type Manual } from '../../lib/awards';
  import { adminOrgs, byRecent, loadAdminOrgs, orgLine } from '../../lib/state/adminOrgs.svelte';
  import { data, eventById } from '../../lib/state/data.svelte';
  import { loadInbox } from '../../lib/state/staffData';
  import { relDay } from '../../lib/time';
  import Poster from '../../ui/Poster.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { inApp } from '../../lib/native';
  import { session } from '../../lib/state/session.svelte';
  import { open, type Overlay } from '../../lib/state/ui.svelte';
  import { fmtNum, i18n, t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { notificationSettings } from '../profile/notificationSettings';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import Group from '../../ui/Group.svelte';
  import Section from '../../ui/Section.svelte';
  import Row from '../../ui/Row.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Medal from '../../ui/Medal.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import AdminInbox from './AdminInbox.svelte';
  import AdminQueue from './AdminQueue.svelte';
  import AdminStats from './AdminStats.svelte';
  import AdminAwards from './AdminAwards.svelte';
  import AdminOutside from './AdminOutside.svelte';
  import AdminPeople from './AdminPeople.svelte';
  import AdminNotify from './AdminNotify.svelte';
  import AdminOrgPane from './AdminOrg.svelte';
  import AwardPane from './AwardPane.svelte';
  import PersonPane from './PersonPane.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay, 'staff');
  const admin = $derived(session.me?.role === 'admin');
  const owner = $derived(admin && !!session.me?.founder);
  const percent = $derived(new Intl.NumberFormat(i18n.lang, { style: 'percent', maximumFractionDigits: 1 }));
  const rate = (count: number, sent: number) => sent ? percent.format(count / sent) : '—';
  untrack(() => { if (admin) { void loadAdminOrgs(); void loadInbox(true); } }); // fresh on every opening; what the app holds shows meanwhile

  // ---- the search: organizations and awards on the first key (held already), people and events a beat after the last
  let q = $state('');
  // Losing the admin role clears the query and results, revealing the queue.
  const s = $derived(admin ? q.trim().toLowerCase().replace(/^@/, '') : '');
  $effect(() => { if (!admin) q = ''; });
  let people = $state<StaffRow[] | null>(null);
  let found = $state<{ events: EventCard[]; clubs: OrgRef[] } | null>(null);
  $effect(() => {
    const k = s;
    people = null; found = null;
    if (k.length < 2 && !/^\d+$/.test(k)) return;
    const id = setTimeout(() => {
      api.staffSearch(k).then((l) => { if (s === k) people = l; }).catch(() => { if (s === k) people = []; });
      if (admin && k.length >= 2) api.search(k).then((l) => { if (s === k) found = l; }).catch(() => { if (s === k) found = { events: [], clubs: [] }; });
    }, 300);
    return () => clearTimeout(id);
  });
  /** An event from the search, run as its organizers do: its routes go as staff (api staffEvents) while it's open. */
  function manage(e: EventCard) {
    if (!eventById(e.id)) data.opened.push(e);
    staffEvents.add(e.id);
    sheets.manage(e.id, true);
  }
  const status = (e: EventCard) => (e.status === 'draft' ? t('studio.draft') : e.status === 'cancelled' ? t('event.cancelled') : '');
  // Prefer the admin's full organization list, falling back to the clubs already loaded.
  const all = $derived<OrgRef[]>((admin ? adminOrgs.list : null) ?? data.orgs);
  // what the server found too (a club approved a moment ago, a name the list doesn't hold): after the ones held
  const clubs = $derived.by(() => {
    if (!s) return [];
    const held = all.filter((o) => hit(o, s) || o.slug.includes(s)).sort(byRecent);
    return [...held, ...(found?.clubs ?? []).filter((o) => !held.some((h) => h.id === o.id))].slice(0, 8);
  });
  const recent = $derived(!admin ? [] : adminOrgs.recent.map((id) => all.find((o) => o.id === id)).filter((o) => !!o).slice(0, 3));
  const awards = $derived(s ? CATALOG.filter((a) => (!a.creator || owner) && match(s, [manualTitle(a)])) : []);
  const line = (o: OrgRef) => ('team' in o ? [(o as AdminOrg).hidden ? sw('adm.hiddenTag') : '', o.kind === 'school' ? sw('adm.kindSchool') : '', orgLine(o as AdminOrg)].filter(Boolean).join(' · ') : undefined);
  const go = (f: () => unknown) => { haptic.tap(); f(); };

  // Places with a count join the queue; the rest stay among the tools, in a fixed order.
  type Place = { icon: Component<any>; title: string; to: () => unknown; count?: number; value?: string; on?: boolean };
  const places = $derived<Place[]>([
    { icon: Users, title: sw('adm.team'), to: () => open(AdminPeople, {}), on: admin },
    // a client's deployment: the organiser's member list people confirm themselves against (lazy: KBTU never loads it)
    { icon: ListChecks, title: sw('adm.memberList'), to: () => void import('./AdminMembers.svelte').then((m) => open(m.default, {})), on: admin && !!session.me?.memberList },
    { icon: Building, title: sw('adm.clubs'), to: () => sheets.adminClubs(), on: admin },
    { icon: Globe, title: sw('out.title'), to: () => open(AdminOutside, {}), on: admin },
    { icon: MedalIcon, title: sw('adm.awards'), to: () => open(AdminAwards, {}), on: admin },
    { icon: Bell, title: sw('adm.notify'), to: () => open(AdminNotify, {}) },
    { icon: TelegramMark, title: sw('adm.chats'), to: () => sheets.adminChats() },
    { icon: MessagesSquare, title: sw('adm.forumChannel'), to: () => sheets.adminForum() },
    { icon: ChartNoAxesColumn, title: t('research.requests'), to: () => sheets.adminResearch(), count: data.researchRequests?.filter((r) => !r.approved).length ?? 0 },
    { icon: HandHeart, title: t('sp.queue'), to: () => sheets.adminDonations(), count: data.donations?.filter((d) => d.status === 'pending').length ?? 0, on: owner && !inApp }, // no donations in the iPhone app
    { icon: Gift, title: sw('santa.repTitle'), to: () => sheets.santaReports(), count: data.inbox?.santa ?? 0, on: !!data.inbox?.santa },
    { icon: Mail, title: sw('ppa.repTitle'), to: () => sheets.penpalReports(), count: data.inbox?.penpal ?? 0, on: !!data.inbox?.penpal },
    // what people told the creator from the app: anonymous lines and offers to help, the unread on the row
    { icon: MessageSquareHeart, title: t('vo.title'), to: () => sheets.adminVoices(), count: data.inbox?.voices ?? 0, on: admin },
    { icon: ScrollText, title: t('audit.title'), to: () => sheets.adminAudit(), on: owner },
    { icon: Armchair, title: t('lib.title'), to: () => sheets.libraryAdmin(), on: admin && !!session.me?.library },
    // the map's flaws: quiet and last (a card on top pulled from moderation)
    { icon: MapPinned, title: t('mf.title'), to: () => sheets.mapFlaws(), value: data.inbox?.flaws ? String(data.inbox.flaws) : undefined, on: !!data.inbox?.flaws },
  ].filter((x) => x.on !== false));
  const waiting = $derived(places.filter((x) => (x.count ?? 0) > 0));
  const tools = $derived(places.filter((x) => !((x.count ?? 0) > 0)));
  const queued = $derived((data.inbox?.items ?? []).some((x) => x.kind !== 'autoev'));
  let notesOpen = $state(false); // the notifications' numbers: folded, a look now and then
</script>

{#snippet results<T>(list: T[] | null | undefined, caption: string, row: Snippet<[T]>, key: (item: T) => string | number)}
  {#if list?.length}
    <Group {caption}>{#each list as item (key(item))}{@render row(item)}{/each}</Group>
  {/if}
{/snippet}
{#snippet place(x: Place)}
  <Row title={x.title} count={x.count ?? 0} value={x.value} accessory="chevron" onclick={() => go(x.to)}>{#snippet lead()}<span class="gi"><x.icon size={22} strokeWidth={1.9} /></span>{/snippet}</Row>
{/snippet}
{#snippet orgRow(o: OrgRef)}
  <Row dense title={o.name} subtitle={line(o)} accessory="chevron" onclick={() => go(() => open(AdminOrgPane, { org: o }))}>
    {#snippet lead()}<OrgLogo org={o} size={36} />{/snippet}
  </Row>
{/snippet}
{#snippet personRow(p: StaffRow)}
  <Row dense title={p.person.name} subtitle={p.username ? '@' + p.username : undefined} value={p.owner ? t('staff.owner') : p.role !== 'user' ? t(`staff.role.${p.role}`) : undefined}
    accessory="chevron" onclick={() => go(() => open(PersonPane, { row: p }))}>
    {#snippet lead()}<Avatar person={p.person} size={36} tappable={false} />{/snippet}
  </Row>
{/snippet}
{#snippet eventRow(e: EventCard)}
  <Row dense title={e.title} subtitle={[e.org.name, relDay(e.startsAt), status(e)].filter(Boolean).join(' · ')} accessory="chevron" onclick={() => go(() => manage(e))}>
    {#snippet lead()}<Poster item={e} size={36} radius={10} dim={e.status !== 'published'} />{/snippet}
  </Row>
{/snippet}
{#snippet awardRow(a: Manual)}
  <Row dense title={manualTitle(a)} accessory="chevron" onclick={() => go(() => open(AwardPane, { award: a }))}>
    {#snippet lead()}<Medal a={manualMedal(a.code, a.emoji)} size={36} />{/snippet}
  </Row>
{/snippet}

<Sheet {overlay} full title={t('me.admin')} icon={ShieldCheck}>
  {#if admin}<div class="find"><SearchField bind:value={q} placeholder={sw('adm.findAll')} /></div>{/if}

  {#if s}
    <div class="page">
      {@render results(clubs, sw('adm.clubs'), orgRow, (o) => o.id)}
      {@render results(people, sw('adm.people'), personRow, (p) => p.person.id)}
      {@render results(found?.events, sw('adm.events'), eventRow, (e) => e.id)}
      {@render results(awards, sw('adm.awards'), awardRow, (a) => a.code)}
      {#if people && !people.length && !found?.events?.length && !clubs.length && !awards.length}<EmptyState inline text={sw('adm.nothingFound')} />{/if}
    </div>
  {/if}

  <!-- hidden, not gone, while a search is typed: a moderator's queue keeps its decided lines and their Undo -->
  <div class="page stagger" hidden={!!s}>
    {#if admin}
      <AdminInbox limit={3} more={() => open(AdminQueue, {})} />
    {:else}
      <AdminInbox />
    {/if}
    {#if waiting.length}
      <Group caption={queued ? undefined : sw('adm.queue')}>{#each waiting as x (x.title)}{@render place(x)}{/each}</Group>
    {:else if admin && data.inbox && !queued}
      <Group><Row title={sw('adm.nothing')}>{#snippet lead()}<span class="gi ok"><CircleCheck size={22} strokeWidth={1.9} /></span>{/snippet}</Row></Group>
    {/if}

    {@render results(recent, sw('adm.recent'), orgRow, (o) => o.id)}

    <Section title={sw('adm.tools')}>
      {#if admin}<AdminStats />{/if}
      <Group>{#each tools as x (x.title)}{@render place(x)}{/each}</Group>
      {#if admin && data.adminStats?.notificationCounts}
        <Group footnote={notesOpen ? sw('adm.notificationStats.period') : undefined}>
          <Row title={sw('adm.notificationStats')} accessory="disclosure" open={notesOpen} onclick={() => { haptic.select(); notesOpen = !notesOpen; }}>
            {#snippet lead()}<span class="gi"><BellRing size={22} strokeWidth={1.9} /></span>{/snippet}
          </Row>
          {#if notesOpen}
            {#each data.adminStats.notificationCounts as { category, sent, turnedOff } (category)}
              {@const label = notificationSettings.find(([key]) => key === category)?.[1]}
              {#if label}
                <Row dense title={t(label)} subtitle={sw('adm.notificationStats.counts', {
                  sent: fmtNum(sent), off: fmtNum(turnedOff), offRate: rate(turnedOff, sent),
                })} />
              {/if}
            {/each}
          {/if}
        </Group>
      {/if}
    </Section>
  </div>
</Sheet>

<style>
  .find { margin-bottom: var(--s-5); }
  .page { display: flex; flex-direction: column; gap: var(--s-6); }
  .page[hidden] { display: none; }
  .gi { display: inline-flex; width: 26px; justify-content: center; color: var(--text-2); }
  .ok { color: var(--success); }
</style>
