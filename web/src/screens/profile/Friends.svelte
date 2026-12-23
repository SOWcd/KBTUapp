<script lang="ts">
  import { withNick } from '../../lib/perms';
  // Profile → Friends, a sheet from the row under my badge: requests first, then everyone with Add at
  // the list's end (a friend's next event on their row; where friends go shows on the events' own rows), then my own requests
  // still waiting. Adding is the AddFriend
  // sheet: a one-time QR or link (friends at once) or a request by @username. Guests get the sign-in card. The data is
  // already there (loaded with the app, kept for the next launch); coming into view only refreshes it quietly.
  import X from '@lucide/svelte/icons/x';
  import EyeOff from '@lucide/svelte/icons/eye-off';
  import QrCode from '@lucide/svelte/icons/qr-code';
  import UserPlus from '@lucide/svelte/icons/user-plus';
  import { variant } from '../../lib/variant';
  import { frLook as look } from '../../lib/ux';
  import SearchField from '../../ui/SearchField.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import Poster from '../../ui/Poster.svelte';
  import { api, ApiErr, type EventCard, type FriendRow, type Suggestion } from '../../lib/api';
  import { hideRequestCv } from '../../lib/api/friendCv';
  import { asked, offerDue, offerLater, restored, without } from '../../lib/pymk';
  import Sheet from '../../ui/Sheet.svelte';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import { session, loadMe, saveSwitch } from '../../lib/state/session.svelte';
  import { data, loadFriends, prefetchPerson, prefetchEvent, forgetPeople, friendsChanged, phrase, askDm } from '../../lib/state/data.svelte';
  import { touchAhead } from '../../lib/touch';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { onMount, type Snippet } from 'svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, tn, friendsLine, placeOf } from '../../lib/i18n/index.svelte';
  import { cw } from '../../lib/i18n/cv';
  import { dayNo, nowTs, relDay, time } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { burst } from '../../ui/burst';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Section from '../../ui/Section.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import KbtuMark from '../../ui/KbtuMark.svelte';
  import { schoolShort } from '../../lib/short';
  import SortChip from '../../ui/SortChip.svelte';
  import { sorted, byName, newest, usual, type Order } from '../../lib/sort.svelte';
  import { screenful } from '../../lib/screenful.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  // faces: the friends as faces in a grid under the sheet's own heading, Add beside it; rows: the list as it was
  const faces = variant('friends') === 'faces';
  const me = $derived(session.me);
  const f = $derived(data.friends);
  onMount(() => { if (me?.student) void loadFriends(); });

  const line = (r: Pick<FriendRow, 'course' | 'school'>) => [r.course ? t('person.course', { n: r.course }) : '', schoolShort(r.school)].filter(Boolean).join(' · ');
  /** The next event this friend goes to, if any (the cards are sorted by start). */
  const nextBy = $derived.by(() => { // read once for all rows, not card by card per row (2000 friends stalled the sheet)
    const by = new Map<number, EventCard>();
    for (const e of [...(f?.going ?? [])].reverse()) for (const p of e.friends) by.set(p.id, e);
    return by;
  });
  const nextOf = (r: FriendRow): EventCard | undefined => nextBy.get(r.person.id);
  const today = $derived(dayNo(nowTs()));
  // the server's order is the closest first (events and clubs we share)
  const ORDERS: Order<FriendRow>[] = [usual('sort.close'), newest((r) => r.at), byName((r) => r.fullName), { id: 'course', label: 'sort.course', by: (r) => r.course }];
  const list = $derived(sorted('friends', ORDERS, f?.friends ?? []));
  const draw = screenful(() => list.length); // hundreds of friends: a screenful with the sheet, the rest after it paints

  // the three looks to pick from (lib/ux.ts frLook): a search of my friends, the events they go to, tabs in the third
  let q = $state('');
  const hit = $derived(q.trim().toLowerCase().replace(/^@/, ''));
  const found = $derived(hit ? list.filter((r) => r.fullName.toLowerCase().includes(hit) || r.person.name.toLowerCase().includes(hit)) : []);
  let picked = $state<'friends' | 'plans' | 'requests'>();
  const tab = $derived(picked ?? (f?.incoming.length ? 'requests' : 'friends')); // a request waits: it is what opens
  /** friends' events day by day (the cards come sorted by start) */
  const days = $derived.by(() => {
    const out: { at: number; events: EventCard[] }[] = [];
    for (const e of f?.going ?? []) {
      const last = out[out.length - 1];
      if (last && dayNo(last.at) === dayNo(e.startsAt)) last.events.push(e); else out.push({ at: e.startsAt, events: [e] });
    }
    return out;
  });
  const when = (e: EventCard) => [time(e.startsAt), placeOf(e.place, e.online)].filter(Boolean).join(' · ');

  // the row moves first (the speed rule); an error puts the list back, the server's copy lands in the background
  async function answer(r: FriendRow, yes: boolean) {
    const was = data.friends; if (!was) return;
    data.friends = { ...was, incoming: was.incoming.filter((x) => x.person.id !== r.person.id), friends: yes ? [{ ...r, at: nowTs() }, ...was.friends] : was.friends };
    if (yes) { haptic.ok(); burst(); say(t('fr.accepted', { name: r.person.name }), 'partying_face_3d'); }
    else { haptic.soft(); say(t('fr.declined'), 'waving_hand_3d_default'); }
    try {
      // only this person's row from the answer: a reply to an earlier tap can land after a later one
      const s = await api.answerFriend(r.person.id, yes), c = data.friends, row = s.friends.find((x) => x.person.id === r.person.id);
      if (c) data.friends = { ...c, going: s.going, friends: row ? c.friends.map((x) => x.person.id === row.person.id ? row : x) : c.friends };
      forgetPeople(); void loadMe(); } // the dot on the Profile tab
    catch { const c = data.friends; if (c) data.friends = { ...c, incoming: was.incoming.some((x) => x.person.id === r.person.id) && !c.incoming.some((x) => x.person.id === r.person.id) ? [r, ...c.incoming] : c.incoming, friends: yes ? c.friends.filter((x) => x.person.id !== r.person.id) : c.friends }; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  // People you may know (lib/pymk.ts): the card goes first, the server follows; a no puts it back where it was
  let offer = $state(offerDue(nowTs()));
  async function suggestAdd(s: Suggestion) {
    const was = data.friends; if (!was?.suggest) return;
    const at = was.suggest.findIndex((x) => x.person.id === s.person.id);
    data.friends = asked(was, s, nowTs()); haptic.tap(); count('do.pymk');
    try {
      const r = await api.askFriend(s.person.id);
      if (r.friendship === 'friends') { haptic.ok(); burst(); say(t('fr.accepted', { name: s.person.name }), 'partying_face_3d'); friendsChanged(); }
      else { haptic.ok(); say(t('person.requestSent'), 'raising_hands_3d_default'); forgetPeople(); setTimeout(() => void askDm(undefined, false, 'friend'), 1300); }
    } catch (e) {
      const c = data.friends; if (c) data.friends = restored(c, s, at);
      haptic.error(); say(e instanceof ApiErr && e.code === 'rate_limited' ? t('fr.tooMany') : e instanceof ApiErr && e.code === 'closed' ? t('fr.closed') : t('common.error'), 'warning_3d');
    }
  }
  async function suggestHide(s: Suggestion) {
    const was = data.friends; if (!was?.suggest) return;
    const at = was.suggest.findIndex((x) => x.person.id === s.person.id);
    data.friends = without(was, s.person.id); haptic.soft(); say(t('pymk.hidden'), 'waving_hand_3d_default');
    try { await api.dismissSuggestion(s.person.id); }
    catch { const c = data.friends; if (c) data.friends = restored(c, s, at); haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  async function turnOn() {
    const was = data.friends; if (!was) return;
    data.friends = { ...was, suggest: [] }; haptic.ok(); count('do.pymkon');
    try { await saveSwitch('suggestMe', true); say(t('pymk.turnedOn'), 'sparkles_3d'); void loadFriends(); }
    catch { const c = data.friends; if (c) data.friends = { ...c, suggest: null }; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  function notNow() { haptic.soft(); offerLater(nowTs()); offer = false; }

  async function takeBack(r: FriendRow) {
    const was = data.friends; if (!was) return;
    data.friends = { ...was, outgoing: was.outgoing.filter((x) => x.person.id !== r.person.id) };
    haptic.soft(); say(phrase('say.takenBack'), 'waving_hand_3d_default');
    try { await api.takeBackRequest(r.person.id); forgetPeople(); }
    catch { const c = data.friends; if (c && !c.outgoing.some((x) => x.person.id === r.person.id)) data.friends = { ...c, outgoing: [r, ...c.outgoing] }; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }

  async function hideCv(r: FriendRow) {
    const owner = me?.id;
    const was = data.friends;
    if (!owner || !was || !was.outgoing.some((item) => item.person.id === r.person.id && item.cvShared)) return;
    data.friends = { ...was, outgoing: was.outgoing.map((item) => item.person.id === r.person.id ? { ...item, cvShared: undefined } : item) };
    try {
      await hideRequestCv(r.person.id);
      if (me?.id === owner) say(cw('hiddenCv'), 'sparkles_3d');
    } catch {
      if (me?.id === owner) { say(t('common.error'), 'warning_3d'); void loadFriends(); }
    }
  }

</script>

<!-- a row's person starts loading as the finger lands, unless it's a scroll (lib/touch.ts; the sheet then opens with them): the rows' order is the list's -->
{#snippet people(list: FriendRow[], body: Snippet)}
  <!-- engine: Row has no onpointerdown; the group's pointerdown finds the row's place -->
  <div role="presentation" onpointerdown={(e) => { const row = (e.target as Element).closest('.kb-row'); const i = row ? [...row.parentElement!.children].indexOf(row) : -1;
    if (list[i]) touchAhead(e, () => prefetchPerson(list[i].person.id)); }}>{@render body()}</div>
{/snippet}

{#snippet add()}{#if me?.student}<IconButton icon={UserPlus} label={t('fr.add')} onclick={() => sheets.addFriend()} />{/if}{/snippet}
<!-- an event friends go to: its picture, when and where, their faces; the whole card opens it -->
{#snippet goers(e: EventCard)}
  <span class="pf"><span class="stack">{#each e.friends.slice(0, 3) as p (p.id)}<Avatar person={p} size={22} tappable={false} />{/each}</span><span class="pn">{friendsLine(e.friends.map((p) => p.name))}</span></span>
{/snippet}
{#snippet opens(e: EventCard)}
  <button class="phit" type="button" aria-label={e.title} onpointerdown={(ev) => touchAhead(ev, () => prefetchEvent(e.id))} onclick={(ev) => sheets.event(e.id, ev.currentTarget.parentElement)}></button>
{/snippet}
{#snippet planCard(e: EventCard)}
  <div class="plan">
    {@render opens(e)}
    <span class="pc"><Poster item={e} big radius={0} /></span>
    <span class="pb"><span class="pt">{e.title}</span><span class="pm">{relDay(e.startsAt)} · {when(e)}</span>{@render goers(e)}</span>
  </div>
{/snippet}
{#snippet planRow(e: EventCard)}
  <div class="prow">
    {@render opens(e)}
    <Poster item={e} size={64} radius={14} />
    <span class="pb"><span class="pt">{e.title}</span><span class="pm">{when(e)}</span>{@render goers(e)}</span>
  </div>
{/snippet}

<!-- a request: who asks, and the two answers at full size under them -->
{#snippet asks()}
  <div class="asks">
    {#each f?.incoming ?? [] as r (r.person.id)}
      <div class="ask">
        <button class="askwho" type="button" onclick={() => sheets.person(r.person.id)} onpointerdown={(e) => touchAhead(e, () => prefetchPerson(r.person.id))}>
          <Avatar person={r.person} size={52} tappable={false} />
          <span class="askt"><span class="askn">{withNick(r.fullName, r.person)}</span><span class="asks2">{line(r) || t('fr.invitesYou')}</span></span>
        </button>
        <div class="askacts">
          <Button kind="primary" size="m" full onclick={() => answer(r, true)}>{t('fr.accept')}</Button>
          <Button kind="secondary" size="m" onclick={() => answer(r, false)}>{t('fr.decline')}</Button>
        </div>
      </div>
    {/each}
  </div>
{/snippet}

<Sheet {overlay} tall title={t('page.friends')} heading={faces || look ? t('page.friends') : undefined} actions={faces || look ? add : undefined} icon={UsersRound}>
<div class="friends" class:dot={!!look}>
  {#if session.ready && !me?.student}
    <section class="hello">
      <span class="mark"><KbtuMark /></span>
      <h2 class="t-h2">{t('fr.guestTitle')}</h2>
      <p class="t-callout">{t('fr.guestText')}</p>
      <Button kind="primary" size="l" full onclick={() => sheets.login()}>{t('guest.button')}</Button>
    </section>
  {:else if f}
    {#snippet requests()}
    {#if f.incoming.length}
      <!-- the one thing on the page that asks for an answer -->
      <Section title={t('fr.requests')} count={f.incoming.length}>
        <Group>
          {#each f.incoming as r (r.person.id)}
            <!-- svelte-ignore a11y_no_static_element_interactions (only warms the impending profile read) -->
            <div class="request" onpointerdown={(e) => touchAhead(e, () => prefetchPerson(r.person.id))}>
              <Row dense title={withNick(r.fullName, r.person)} subtitle={line(r)} onclick={() => sheets.person(r.person.id)}>
                {#snippet lead()}<Avatar person={r.person} size={40} ring tappable={false} />{/snippet}
              </Row>
              <div class="request-actions">
                <Button kind="primary" size="s" onclick={() => answer(r, true)}>{t('fr.accept')}</Button>
                <IconButton icon={X} label={t('fr.decline')} size="s" onclick={() => answer(r, false)} />
              </div>
            </div>
          {/each}
        </Group>
      </Section>
    {/if}
    {/snippet}

    {#snippet pymk()}
    {#if f.suggest?.length}
      <!-- both opted in: shared club and mutual friend counts; names only of friends who said yes (server logic/pymk.py) -->
      <Section title={t('pymk.title')}>
        <div class="strip">
          {#each f.suggest as s (s.person.id)}
            <div class="sg">
              <span class="hide"><IconButton icon={X} label={t('pymk.hide')} size="s" onclick={() => suggestHide(s)} /></span>
              <div class="card">
                <button class="who" onclick={() => sheets.person(s.person.id)} onpointerdown={(e) => touchAhead(e, () => prefetchPerson(s.person.id))}>
                  <span class="pic"><Avatar person={s.person} size={64} tappable={false} /></span>
                  <span class="nm">{s.person.name}</span>
                  <span class="sub">{line(s) || '\u00a0'}</span>
                  {#if s.clubs}<span class="why">{tn('pymk.clubs', s.clubs)}</span>{/if}
                  {#if s.mutualFriends && !s.mutualNamed?.length}<span class="why">{tn('pymk.mutualFriends', s.mutualFriends)}</span>{/if}
                </button>
                <!-- the server names only those who said yes (pymk.NAMES); the list is already here, the sheet opens at once -->
                {#if s.mutualFriends && s.mutualNamed?.length}<button class="why more" onclick={() => sheets.mutualFriends(s)}>{tn('pymk.mutualFriends', s.mutualFriends)}</button>{/if}
              </div>
              <Button kind="primary" size="s" full onclick={() => suggestAdd(s)}>{t('fr.add')}</Button>
            </div>
          {/each}
        </div>
      </Section>
    {:else if f.suggest === null && offer}
      <!-- the offer, inline (its own consent: the words are the switch's, Settings has it too) -->
      <section class="offer">
        <h3 class="t-h3">{t('pymk.askTitle')}</h3>
        <p class="t-callout">{t('pymk.askText')}</p>
        <div class="acts">
          <Button kind="primary" size="m" onclick={turnOn}>{t('pymk.on')}</Button>
          <Button kind="secondary" size="m" onclick={notNow}>{t('pymk.later')}</Button>
        </div>
      </section>
    {/if}
    {/snippet}

    {#snippet everyone(faces: boolean)}
    {#if f.friends.length && faces}
      <section class="faces">
        <header class="fhd"><span class="cnt">{tn('fr.count', list.length)}</span>{#if list.length > 1}<SortChip list="friends" orders={ORDERS} />{/if}</header>
        <div class="grid">
          {#each list.slice(0, draw.n) as r (r.person.id)}
            {@const next = nextOf(r)}
            <button class="face" onclick={() => sheets.person(r.person.id)} onpointerdown={(e) => touchAhead(e, () => prefetchPerson(r.person.id))}>
              <span class="fa"><Avatar person={r.person} size={60} tappable={false} />{#if next && dayNo(next.startsAt) === today}<i class="live"></i>{/if}</span>
              <span class="fn">{withNick(r.fullName, r.person)}</span>
              <span class="fs">{next ? next.title : line(r)}</span>
            </button>
          {/each}
        </div>
      </section>
    {:else if f.friends.length}
      {#snippet all()}
        <Group caption={tn('fr.count', list.length)} aside={list.length > 1 ? sort : undefined}>
          {#each list.slice(0, draw.n) as r (r.person.id)}
            {@const next = nextOf(r)}
            <Row dense title={withNick(r.fullName, r.person)} subtitle={next ? `${t('fr.goesTo', { title: next.title })} · ${relDay(next.startsAt).toLowerCase()}` : line(r)}
              accessory="chevron" onclick={() => sheets.person(r.person.id)}>
              {#snippet lead()}<span class="av" class:live={next && dayNo(next.startsAt) === today}><Avatar person={r.person} size={40} tappable={false} /></span>{/snippet}
            </Row>
          {/each}
          <!-- once all are drawn: rows added in front of it restyled the whole group each frame (~120 ms at 4x CPU) -->
          {#if draw.n >= list.length}<Row tone="add" title={t('fr.add')} onclick={() => sheets.addFriend()} />{/if}
        </Group>
      {/snippet}
      {#snippet sort()}<SortChip list="friends" orders={ORDERS} />{/snippet}
      {@render people(list, all)}
    {:else if !f.incoming.length}
      <div class="empty">
        <EmptyState icon={UsersRound} title={t('fr.emptyTitle')} text={t('fr.emptyText')} action={{ label: t('fr.invite'), onclick: () => sheets.addFriend('share') }} />
        <Button kind="secondary" size="m" onclick={() => sheets.addFriend()}>{#snippet icon()}<QrCode size={18} />{/snippet}{t('fr.showQr')}</Button>
      </div>
    {:else}
      <Group><Row tone="add" title={t('fr.add')} onclick={() => sheets.addFriend()} /></Group>
    {/if}
    {/snippet}

    {#snippet waiting()}
    {#if f.outgoing.length}
      <Section title={t('fr.waiting')}>
        <Group>
          {#each f.outgoing as r (r.person.id)}
            <Row dense title={withNick(r.fullName, r.person)} subtitle={line(r)}>
              {#snippet lead()}<Avatar person={r.person} size={40} />{/snippet}
              {#snippet trailing()}<Button kind="secondary" size="s" onclick={() => takeBack(r)}>{t('fr.takeBack')}</Button>{/snippet}
            </Row>
            {#if r.cvShared}<Row dense icon={EyeOff} title={cw('hideCv')} onclick={() => hideCv(r)} />{/if}
          {/each}
        </Group>
      </Section>
    {/if}
    {/snippet}

    {#if !look}
      {@render requests()}{@render pymk()}{@render everyone(faces)}{@render waiting()}
    {:else}
      <SearchField bind:value={q} placeholder={t('fr.search')} />
      {#if hit}
        <!-- my friends by name; whoever isn't among them is one tap from the lookup by @username -->
        <Group>
          <!-- shortcut: the first 50 matches, a longer name narrows them; draw by screenfuls if a list this long is ever read -->
          {#each found.slice(0, 50) as r (r.person.id)}
            <Row dense title={withNick(r.fullName, r.person)} subtitle={line(r)} accessory="chevron" onclick={() => sheets.person(r.person.id)}>
              {#snippet lead()}<Avatar person={r.person} size={40} tappable={false} />{/snippet}
            </Row>
          {/each}
          <Row tone="add" title={t('fr.findMore', { q: q.trim() })} onclick={() => sheets.addFriend(undefined, q.trim())} />
        </Group>
      {:else if look === 3}
        <Segmented label={t('page.friends')} value={tab} onchange={(v) => (picked = v)} items={[{ value: 'friends', label: t('page.friends') }, { value: 'plans', label: t('fr.tabPlans') },
          { value: 'requests', label: f.incoming.length ? `${t('fr.tabRequests')} · ${f.incoming.length}` : t('fr.tabRequests') }]} />
        {#if tab === 'requests'}
          {#if f.incoming.length}{@render asks()}{/if}
          {@render waiting()}
          {#if !f.incoming.length && !f.outgoing.length}<p class="none">{t('fr.noRequests')}</p>{/if}
        {:else if tab === 'plans'}
          <div class="plans">{#each f.going as e (e.id)}{@render planCard(e)}{:else}<p class="none">{t('fr.noPlans')}</p>{/each}</div>
        {:else}
          {@render everyone(false)}{@render pymk()}
        {/if}
      {:else}
        {#if f.incoming.length}<Section title={t('fr.requests')} count={f.incoming.length}>{@render asks()}</Section>{/if}
        {#if f.going.length && look === 1}
          <Section title={t('fr.plans')}><div class="strip">{#each f.going as e (e.id)}{@render planCard(e)}{/each}</div></Section>
        {:else if f.going.length}
          <Section title={t('fr.plans')}>
            <div class="days">
              {#each days as d (d.at)}
                <div class="day"><h3 class="dl">{relDay(d.at)}</h3>{#each d.events as e (e.id)}{@render planRow(e)}{/each}</div>
              {/each}
            </div>
          </Section>
        {/if}
        {@render everyone(look === 2)}{@render pymk()}{@render waiting()}
      {/if}
    {/if}
  {:else}
    <!-- the very first launch only (afterwards the stored copy shows at once) -->
    <Skeleton kind="rows" n={3} />
  {/if}
</div>
</Sheet>

<style>
  .request { display: grid; grid-template-columns: minmax(0, 1fr) auto; }
  .request + .request { border-top: 1px solid var(--separator); }
  .request-actions { display: flex; align-items: center; gap: var(--s-1); padding-right: var(--s-4); }
  .friends { display: flex; flex-direction: column; gap: var(--s-6); }
  .friends > :global(*) { flex-shrink: 0; }
  .av { position: relative; display: flex; }
  /* going somewhere today: a green ring, like a story */
  .av.live::after { content: ''; position: absolute; inset: -3px; border-radius: 50%; box-shadow: 0 0 0 2px var(--success); }
  .empty { display: flex; flex-direction: column; align-items: center; }

  /* faces: no card under them, the faces are the page; three across a phone, more on a wider sheet */
  .fhd { display: flex; align-items: baseline; margin: 0 var(--s-1) var(--s-4); }
  .cnt { font: 450 var(--fs-body)/1.3 var(--font-text); color: var(--text-3); }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(92px, 1fr)); gap: var(--s-5) var(--s-2); }
  .face { display: flex; flex-direction: column; align-items: center; gap: 2px; min-width: 0; padding: 0 2px; text-align: center; border-radius: var(--r-m); transition: opacity var(--t-fast); }
  .face:active { opacity: 0.6; }
  .fa { position: relative; display: flex; margin-bottom: var(--s-2); }
  /* going somewhere today: the one dot of colour, on the sheet's own ground */
  .live { position: absolute; right: 1px; bottom: 1px; width: 12px; height: 12px; border-radius: 50%; background: var(--success); box-shadow: 0 0 0 3px var(--sheet); }
  .fn, .fs { max-width: 100%; display: -webkit-box; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
  .fn { -webkit-line-clamp: 2; line-clamp: 2; font: 600 var(--fs-sub)/1.25 var(--font-text); letter-spacing: -0.006em; color: var(--text); }
  .fs { -webkit-line-clamp: 2; line-clamp: 2; font: 450 var(--fs-cap)/1.3 var(--font-text); color: var(--text-3); }

  /* People you may know: a row of cards the width of the page, swiped sideways */
  .strip { display: flex; gap: var(--s-3); overflow-x: auto; margin: 0 calc(-1 * var(--gutter)); padding: 0 var(--gutter);
    scroll-snap-type: x mandatory; scroll-padding: 0 var(--gutter); overscroll-behavior-x: contain; scrollbar-width: none; }
  .strip::-webkit-scrollbar { display: none; }
  .sg { position: relative; flex: none; width: 148px; scroll-snap-align: start; display: flex; flex-direction: column; gap: var(--s-3);
    padding: var(--s-4) var(--s-3) var(--s-3); border-radius: var(--r-group); background: var(--surface); box-shadow: var(--card-rim, none); }
  .hide { position: absolute; top: var(--s-1); right: var(--s-1); }
  .card { display: flex; flex: 1; flex-direction: column; align-items: center; gap: 2px; min-width: 0; }
  .more { margin: calc(-1 * var(--s-2)) 0; padding: var(--s-2); }
  .who { display: flex; align-self: stretch; flex-direction: column; align-items: center; gap: 2px; min-width: 0; text-align: center; }
  .pic { display: flex; margin-bottom: var(--s-2); }
  .nm, .sub, .why { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .nm { font: 600 var(--fs-row)/1.25 var(--font-text); color: var(--text); }
  .sub { font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--text-3); }
  .why { font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--accent-text); }
  .offer { display: flex; flex-direction: column; gap: var(--s-2); padding: var(--s-5) var(--s-4) var(--s-4); border-radius: var(--r-group);
    background: var(--surface); box-shadow: var(--card-rim, none); }
  .offer p { color: var(--text-2); }
  .acts { display: flex; gap: var(--s-2); margin-top: var(--s-2); }

  /* the looks to pick from: going somewhere today is a dot on the face, never a ring around it */
  .dot .av.live::after { inset: auto 0 0 auto; width: 10px; height: 10px; background: var(--success); box-shadow: 0 0 0 2px var(--surface-solid); }
  .none { padding: var(--s-8) var(--s-4); text-align: center; font: var(--type-body); color: var(--text-3); text-wrap: balance; }

  /* a request: a card of its own, the answers as wide as a thumb */
  .asks { display: flex; flex-direction: column; gap: var(--s-3); }
  .ask { display: flex; flex-direction: column; gap: var(--s-4); padding: var(--s-4); border-radius: var(--r-group); background: var(--surface); box-shadow: var(--card-rim, none); }
  .askwho { display: flex; align-items: center; gap: var(--s-3); min-width: 0; text-align: left; transition: opacity var(--t-fast); }
  .askwho:active { opacity: 0.6; }
  .askt { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .askn { font: 600 var(--fs-row)/1.25 var(--font-text); letter-spacing: var(--track-row); color: var(--text); overflow-wrap: anywhere; }
  .asks2 { font: var(--type-sub); color: var(--text-3); }
  .askacts { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: var(--s-2); }

  /* an event friends go to. The card: its picture on top, in the rail a fixed width, in the Plans tab the page's */
  .plan, .prow { position: relative; min-width: 0; transition: opacity var(--t-fast); }
  .plan:active, .prow:active { opacity: 0.7; }
  .phit { position: absolute; inset: 0; z-index: 1; border-radius: inherit; }
  .plan { display: flex; flex-direction: column; overflow: hidden; border-radius: var(--r-group); background: var(--surface); box-shadow: var(--card-rim, none); }
  .strip .plan { flex: none; width: 252px; scroll-snap-align: start; }
  .pc { position: relative; display: block; aspect-ratio: 16 / 9; }
  .pc > :global(.poster) { position: absolute; inset: 0; }
  .plan .pb { padding: var(--s-3) var(--s-4) var(--s-4); }
  .pb { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1; }
  .pt { font: 600 var(--fs-row)/1.25 var(--font-text); letter-spacing: var(--track-row); color: var(--text);
    display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; }
  .pm { font: var(--type-sub); color: var(--text-3); font-variant-numeric: tabular-nums; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pf { display: flex; align-items: center; gap: 6px; min-width: 0; margin-top: var(--s-2); }
  .stack { flex: none; display: flex; }
  .stack > :global(* + *) { margin-left: -6px; }
  .pn { font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .plans { display: flex; flex-direction: column; gap: var(--s-3); }
  /* day by day: the day's name, then its events as rows on the sheet itself */
  .days { display: flex; flex-direction: column; gap: var(--s-5); }
  .day { display: flex; flex-direction: column; gap: var(--s-3); }
  .dl { font: var(--type-cap); color: var(--text-3); }
  .prow { display: flex; align-items: center; gap: var(--s-3); }

  /* a guest: the sign-in card (Me's) */
  .hello { display: flex; flex-direction: column; gap: 12px; padding: 22px 18px 18px; border-radius: var(--r-xl); color: #fff;
    background: radial-gradient(90% 80% at 20% 0%, rgba(124, 77, 255, 0.55), transparent 60%), linear-gradient(160deg, #2443B8, #101633); }
  .hello p { color: rgba(255, 255, 255, 0.82); }
  .mark { color: #fff; width: 64px; height: 64px; border-radius: 20px; background: rgba(255, 255, 255, 0.14); display: flex; align-items: center; justify-content: center; box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.2); }
</style>
