<script lang="ts">
  // The Clubs tab (the owner's pick of three, Dec 27: "A", with my organisations' badges on top). First my clubs, each its
  // own badge on its lanyard (ClubBadges); in no club the page starts with the next part. Then "For you": search, my
  // interests as words, and a hand of three clubs I could join, each with the one reason it is for me (deal.ts), dealt
  // again on a tap. Everything else is quiet and under it: where I applied, every club by name behind one row with the
  // app's one filter (recruiting with castings, applied, followed, by interest, schools), the chats, News and a new club.
  // The tab stays mounted: nothing here waits for its data, and nothing moves when it lands.
  import List from '@lucide/svelte/icons/list';
  import MessageCircle from '@lucide/svelte/icons/message-circle';
  import Newspaper from '@lucide/svelte/icons/newspaper';
  import Plus from '@lucide/svelte/icons/plus';
  import X from '@lucide/svelte/icons/x';
  import { onMount, tick, untrack } from 'svelte';
  import { fly } from 'svelte/transition';
  import type { Org, OrgCategory, Post } from '../../lib/api';
  import { api } from '../../lib/api';
  import { clubSub, nextLines, roundDue, service, soonByOrg, waitsDmp } from '../../lib/clubs';
  import { cw } from '../../lib/i18n/club';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { castingStatus } from '../../lib/posts';
  import { clubHit } from '../../lib/search';
  import { nameOf } from '../../lib/short';
  import { prefetchClub } from '../../lib/state/cards';
  import { currentCastings, data, loadChats } from '../../lib/state/data.svelte';
  import { toggleJoin, toggleSub } from '../../lib/state/going';
  import { asStudent, session } from '../../lib/state/session.svelte';
  import { riseFrom, sheets } from '../../lib/state/sheets';
  import { ui } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import { nowTs } from '../../lib/time';
  import { touchAhead } from '../../lib/touch';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Filter, { type FilterGroup } from '../../ui/Filter.svelte';
  import GovMark from '../../ui/GovMark.svelte';
  import Group from '../../ui/Group.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import OfficeMark from '../../ui/OfficeMark.svelte';
  import OfficialMark from '../../ui/OfficialMark.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import PullSearch from '../../ui/PullSearch.svelte';
  import Row from '../../ui/Row.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import Section from '../../ui/Section.svelte';
  import { calm } from '../../ui/fold';
  import { motion } from '../../ui/motion';
  import ClubBadges from './ClubBadges.svelte';
  import { hand, rank, type Dealt } from './deal';

  const INTERESTS: OrgCategory[] = ['it', 'art', 'sport', 'business', 'science', 'volunteer'];
  const kept = <T,>(key: string): T[] => { try { const v: unknown = JSON.parse(localStorage.getItem(key) ?? '[]'); return Array.isArray(v) ? v : []; } catch { return []; } };
  const keep = (key: string, v: unknown[]) => { try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* blocked: this visit only */ } };

  $effect(() => {
    if (!session.boardKnown || ui.tab !== 'club') return;
    let gone = false, timer: ReturnType<typeof setTimeout>;
    void loadChats(true).then((c) => {
      if (!c && !gone) timer = setTimeout(() => { void loadChats(true); }, 1500);
    });
    return () => { gone = true; clearTimeout(timer); };
  });

  // the clubs come with the Afisha; the tab built before them asks once itself
  let asked = $state(false), broke = $state(false);
  function ask(): void {
    broke = false; asked = false;
    api.orgs().then((orgs) => { if (!data.orgs.length) data.orgs = orgs; }, () => { broke = true; })
      .finally(() => { asked = true; });
  }
  onMount(() => { if (!data.orgs.length) ask(); });

  const memberships = $derived(session.me?.memberships ?? []);
  const memberOf = $derived(new Set(memberships.map((m) => m.org.id)));
  const candidates = $derived([...data.events, ...Object.values(data.studio).flat()]);
  let now = $state(nowTs());
  const soon = $derived(soonByOrg(candidates, now));
  const next = $derived(nextLines(soon));
  // the clock moves on when the tab is looked at and at the first start ahead, even if the events are the same
  $effect.pre(() => {
    if (ui.tab !== 'club') return;
    void candidates;
    let timer: ReturnType<typeof setTimeout>;
    function refresh() {
      clearTimeout(timer);
      now = nowTs();
      const start = untrack(() => soon.values().next().value?.startsAt);
      if (start !== undefined) timer = setTimeout(refresh, Math.min(2_147_483_647, start * 1000 - Date.now()));
    }
    function resume() { if (!document.hidden) refresh(); }
    refresh();
    document.addEventListener('visibilitychange', resume);
    return () => { clearTimeout(timer); document.removeEventListener('visibilitychange', resume); };
  });

  // the hand
  // shortcut: my interests and the clubs I passed on live on this phone; on the server once the hand proves useful
  let likes = $state(kept<OrgCategory>('kbtu.cla.likes')), no = $state(kept<number>('kbtu.cla.no')), turn = $state(0);
  const castings = $derived(currentCastings().filter((p) => !memberOf.has(p.org.id)));
  const castAt = $derived(new Map(castings.map((p) => [p.org.id, p])));
  const ranked = $derived(rank(data.orgs, new Set(likes), new Set(no), data.events, now, new Set(castAt.keys())));
  const dealt = $derived(hand(ranked, turn));
  // the cards that stay go to their new places (Svelte's animate: does the same, but its code lands in the start bundle)
  let deck = $state<HTMLElement>();
  async function glide() {
    const was = new Map([...(deck?.children ?? [])].map((c) => [c, (c as HTMLElement).offsetTop]));
    await tick();
    if (!still) for (const [c, top] of was) {
      const dy = top - (c as HTMLElement).offsetTop;
      if (c.isConnected && dy) c.animate([{ translate: `0 ${dy}px` }, { translate: '0 0' }], { duration: 320, easing: motion().easeSpring });
    }
  }
  const like = (c: OrgCategory) => { likes = likes.includes(c) ? likes.filter((x) => x !== c) : [...likes, c]; keep('kbtu.cla.likes', likes); turn = 0; haptic.select(); void glide(); };
  const pass = (o: Org) => { no = [...no, o.id]; keep('kbtu.cla.no', no); void glide(); };
  const again = () => { no = []; keep('kbtu.cla.no', no); turn = 0; };
  const story = (p: Post) => sheets.stories([{ org: p.org, items: [{ post: p }], unread: false, cast: false }], 0);
  const casting = (p: Post) => [t('casting.offline'), castingStatus(p.casting!), p.casting!.place].filter(Boolean).join(' · ');
  function why({ o, why: w }: Dealt): string {
    const p = castAt.get(o.id);
    return w === 'friends' && o.friends[0] ? (o.friendsN > 1 ? cw('cla.friends', { name: o.friends[0].name, n: o.friendsN - 1 }) : cw('cla.friend', { name: o.friends[0].name }))
      : w === 'like' ? t(`clubs.cat.${o.category!}`) : w === 'going' ? cw('cla.going') : w === 'cast' && p ? casting(p)
      : w === 'due' ? `${t('clubs.recruitingNow')} · ${roundDue(o.round!.closesAt)}` : w === 'open' ? t('clubs.recruitingNow')
      : w === 'event' ? next.get(o.id) ?? t('club.upcoming') : o.members ? tn('club.members', o.members) : t('clubs.popular');
  }
  const still = calm();
  const arrive = (i: number) => ({ y: 20, duration: still ? 0 : 320, delay: still ? 0 : i * 60 });

  // where I applied and nobody has answered yet
  const sent = $derived(data.orgs.filter((o) => !memberOf.has(o.id) && !o.myRole && (o.myRequest === 'pending' || (o.round?.applied && !o.round.told))));

  // every club by name, then the schools and offices; the filter opens the list on its choice
  const SCHOOLISH = new Set(['school', 'office']);
  const byName = (a: Org, b: Org) => nameOf(a).localeCompare(nameOf(b), 'ru');
  const clubs = $derived(data.orgs.filter((o) => !SCHOOLISH.has(o.kind)).sort(byName));
  const schools = $derived(data.orgs.filter((o) => SCHOOLISH.has(o.kind)).sort((a, b) => a.kind.localeCompare(b.kind) || byName(a, b)));
  const outside = (o: Org) => !memberOf.has(o.id) && !o.myRole;
  const taking = (o: Org) => outside(o) && (o.round ? !o.round.closed : o.recruiting);
  const doorOpen = (o: Org) => taking(o) && !waitsDmp(o);
  const recruiting = $derived([...clubs, ...schools].filter(taking).sort((a, b) => (a.round?.closesAt ?? Infinity) - (b.round?.closesAt ?? Infinity) || byName(a, b)));
  const followed = $derived(clubs.filter((o) => o.subscribed && !memberOf.has(o.id)));
  type Pick = 'all' | 'recruit' | 'follow' | 'schools' | OrgCategory;
  let picked = $state<Pick>('all'), all = $state(false);
  const opt = (key: Pick, label: string, n: number) => ({ key, label, n });
  const states = $derived([opt('recruit', t('clubs.recruitingNow'), recruiting.length + castings.length), opt('follow', t('clubs.following'), followed.length)].filter((o) => o.n));
  const kinds = $derived([...INTERESTS.map((k) => opt(k, t(`clubs.cat.${k}`), clubs.filter((o) => o.category === k).length)), opt('schools', t('clubs.schoolsOffices'), schools.length)].filter((o) => o.n));
  const labels = $derived(new Map([...states, ...kinds].map((o) => [o.key, o.label])));
  const filter = $derived(labels.has(picked) ? picked : 'all'); // a choice that went (the last followed club) falls back
  const pick = (key: string) => { picked = picked === key ? 'all' : key as Pick; };
  const groups = $derived.by(() => {
    const on = (o: ReturnType<typeof opt>) => ({ ...o, on: filter === o.key }), g: FilterGroup[] = [];
    if (states.length) g.push({ options: states.map(on), pick });
    if (kinds.length) g.push({ label: t('clubs.interests'), options: kinds.map(on), pick });
    return g;
  });
  const rows = $derived(filter === 'recruit' ? recruiting : filter === 'follow' ? followed : filter === 'schools' ? schools : clubs.filter((o) => o.category === filter));

  // search answers in place, under its field; the field goes to the top as it is tapped, clear of the keyboard
  let q = $state(''), typing = $state(false);
  const seeking = $derived(!!q.trim());
  const found = $derived(seeking ? data.orgs.filter((o) => clubHit(o, q.trim())).sort(byName) : []);
  function seek(e: FocusEvent): void {
    const field = e.currentTarget as HTMLElement, page = field.closest('.scroll');
    typing = true;
    requestAnimationFrame(() => { if (page) page.scrollTo({ top: page.scrollTop + field.getBoundingClientRect().top - page.getBoundingClientRect().top - parseFloat(getComputedStyle(page).paddingTop), behavior: still ? 'instant' : 'smooth' }); });
  }

  const status = (o: Org) => (o.myRequest === 'pending' || o.round?.applied && !o.round.told ? t('join.sent') : ''); // answered: no more "sent"
  function line(o: Org): string {
    if (SCHOOLISH.has(o.kind)) return o.abbr && o.abbr !== nameOf(o) ? o.name : '';
    return outside(o) && status(o) || (doorOpen(o) && o.round ? roundDue(o.round.closesAt) : clubSub(o, next));
  }
  // the Recruiting row's button, named by what it does: Apply, else the application sent there to take back (or change), or
  // the round's answer. A pending always-open request beside a round is taken back here as "Withdraw"; the round is the club page's button
  const rowAct = (o: Org): [string, () => void] => o.myRequest === 'pending' ? [t(o.round ? 'join.withdraw' : 'join.sent'), () => toggleJoin(o.id)]
    : o.round ? [o.round.told ? cw('cast.stepResults') : o.round.applied ? t('join.sent') : t('join.apply'), () => sheets.roundApply(o.id, 'join')]
    : [t('join.apply'), () => toggleJoin(o.id)];
  const newClub = () => asStudent(() => sheets.createClub(), 'newclub');
</script>

{#snippet club(o: Org, act = false)}
  <!-- the club's page grows out of its row and goes back into it (ui/rise.ts) -->
  <div class="row">
    <button class="rt" onpointerdown={(ev) => touchAhead(ev, () => prefetchClub(o.id))} onclick={(ev) => { riseFrom(ev.currentTarget.parentElement); void sheets.club(o.id); }}>
      <OrgLogo org={o} size={44} />
      <span class="tx">
        <b><span class="ellipsis">{nameOf(o)}</span>{#if o.official && o.kind === 'club'}<OfficialMark size={15} />{/if}{#if o.gov}<GovMark size={14} />{/if}{#if service(o)}<OfficeMark size={14} />{/if}</b>
        {#if line(o)}<small class="ellipsis">{line(o)}</small>{/if}
      </span>
      {#if doorOpen(o) && !status(o) && !act}<span class="door">{t('tag.recruiting')}</span>{/if}
    </button>
    {#if act}{@const [label, go] = rowAct(o)}<Button kind={o.myRequest === 'pending' || o.round?.applied ? 'neutral' : 'primary'} size="s" onclick={go}>{label}</Button>{/if}
  </div>
{/snippet}

<div class="page scroll stagger">
  {#if ui.pills}<PullSearch bind:value={q} placeholder={t('clubs.search')} />{/if}
  {#if memberships.length && !(ui.pills && seeking)}<ClubBadges {memberships} {soon} />{/if}

  <div class={['below', { tall: typing || seeking }]}>
    <Section title={seeking ? t('clubs.allClubs') : cw('cla.forYou')}>
      <!-- a computer's top bar has the field (ui/StandaloneBar) -->
      {#if !ui.pills}<div class="find" onfocusin={seek} onfocusout={() => (typing = false)}><SearchField bind:value={q} placeholder={t('clubs.search')} /></div>{/if}

      {#if seeking}
        {#if found.length}<div class="card">{#each found as o (o.id)}{@render club(o)}{/each}</div>{:else}<EmptyState title={t('clubs.nothing')} />{/if}
      {:else}
        <div class="words" role="group" aria-label={cw('cla.likes')}>
          {#each INTERESTS as c (c)}<button class={{ on: likes.includes(c) }} aria-pressed={likes.includes(c)} onclick={() => like(c)}>{t(`clubs.cat.${c}`)}</button>{/each}
        </div>

        {#if !data.orgs.length && broke}
          <EmptyState onretry={ask} />
        {:else if !data.orgs.length && !asked}
          <div class="hand" aria-busy="true" aria-label={t('page.clubs')}>
            {#each [0, 1, 2] as i (i)}<div class="deal wait"><span class="who"><i class="ph disc"></i><span class="nm"><i class="ph"></i><i class="ph short"></i></span></span><i class="ph"></i><i class="ph pill"></i></div>{/each}
          </div>
        {:else if !data.orgs.length}
          <EmptyState title={cw('cla.none')} action={{ label: t('create.button'), onclick: newClub }} />
        {:else if dealt.length}
          <ol class="hand" bind:this={deck}>
            {#each dealt as d, i (d.o.id)}
              {@const o = d.o}
              {@const cast = d.why === 'cast' ? castAt.get(o.id) : undefined}
              {@const kind = i ? 'neutral' : 'primary'}
              <li class="deal" in:fly={arrive(i)}>
                <button class="open" onpointerdown={(ev) => touchAhead(ev, () => prefetchClub(o.id))} onclick={(ev) => { riseFrom(ev.currentTarget.parentElement); void sheets.club(o.id); }}>
                  <span class="who">
                    <OrgLogo org={o} size={52} />
                    <span class="nm">
                      <b class="clamp-2">{nameOf(o)}</b>
                      <small>{#if d.why === 'friends'}<span class="faces" aria-hidden="true">{#each o.friends as p (p.id)}<Avatar person={p} size={18} tappable={false} />{/each}</span>{/if}<span class="ellipsis">{why(d)}</span></small>
                    </span>
                  </span>
                  {#if o.description}<span class="says">{o.description}</span>{/if}
                </button>
                <div class="acts">
                  {#if cast}<Button {kind} onclick={() => story(cast)}>{t('casting.come')}</Button>
                  {:else if o.round && !o.round.closed}
                    <Button {kind} onclick={() => sheets.roundApply(o.id, 'join')}>{t('join.apply')}</Button>
                    {#if d.why !== 'due'}<span class="due">{roundDue(o.round.closesAt)}</span>{/if}
                  {:else if o.recruiting}<Button {kind} onclick={() => toggleJoin(o.id)}>{t('join.apply')}</Button>
                  {:else}<Button {kind} onclick={() => toggleSub(o.id)}>{t('club.follow')}</Button>{/if}
                  <span class="pass"><IconButton icon={X} kind="plain" label={cw('cla.no')} onclick={() => pass(o)} /></span>
                </div>
              </li>
            {/each}
          </ol>
          {#if ranked.length > dealt.length}<Button kind="gray" size="l" full onclick={() => turn++}>{cw('cla.more')}</Button>{/if}
        {:else}
          <EmptyState title={cw('cla.over')} action={no.length ? { label: cw('cla.again'), onclick: again } : undefined} />
        {/if}
      {/if}
    </Section>

    {#if !seeking && data.orgs.length}
      {#if sent.length}
        <Section title={t('join.sent')} count={sent.length}><div class="card sent">{#each sent as o (o.id)}{@render club(o)}{/each}</div></Section>
      {/if}

      <section class="all">
        <Filter {groups} picked={filter === 'all' ? [] : [labels.get(filter) ?? '']} clear={() => (picked = 'all')}>
          <h2>{t('clubs.allClubs')}</h2>
        </Filter>
        {#if filter !== 'all'}
          <div class="card">
            {#if filter === 'recruit'}
              {#each castings as p (p.id)}
                <div class="row"><button class="rt" onclick={() => story(p)}><OrgLogo org={p.org} size={44} /><span class="tx"><b><span class="ellipsis">{nameOf(p.org)}</span></b><small class="ellipsis">{casting(p)}</small></span></button></div>
              {/each}
            {/if}
            {#each rows as o (o.id)}{@render club(o, filter === 'recruit')}{/each}
          </div>
        {:else if all}
          <div class="card">{#each clubs as o (o.id)}{@render club(o)}{/each}</div>
          {#if schools.length}<h3>{t('clubs.schoolsOffices')}</h3><div class="card">{#each schools as o (o.id)}{@render club(o)}{/each}</div>{/if}
        {/if}
      </section>
    {/if}

    {#if !seeking}
      <Group>
        {#if data.orgs.length && filter === 'all' && !all}<Row icon={List} title={t('clubs.allN', { n: data.orgs.length })} accessory="disclosure" onclick={() => { haptic.tap(); all = true; }} />{/if}
        {#if data.chats?.all.length}<Row icon={MessageCircle} title={t('chats.sheet')} accessory="chevron" onclick={() => sheets.chats(data.chats!.all)} />{/if}
        <Row icon={Newspaper} title={t('page.news')} accessory="chevron" onclick={() => void sheets.news()} />
        <Row icon={Plus} title={t('create.button')} onclick={newClub} />
      </Group>
    {/if}
  </div>
</div>

<style>
  .page { position: absolute; inset: 0; padding: var(--page-top) var(--gutter) 0; }
  .below { display: flex; flex-direction: column; gap: var(--s-7); padding-bottom: calc(var(--bottom) + var(--s-3)); }
  .tall { min-height: 100%; } /* room for the field to reach the top while it is typed in */

  /* my interests: words I light, no chips */
  .words { display: flex; flex-wrap: wrap; column-gap: var(--s-5); padding: 0 var(--s-1); }
  .words button { position: relative; min-height: var(--ctl-s); padding: 0; font: 600 var(--fs-body)/1.2 var(--font-text); color: var(--text-3); transition: color var(--t-fast); -webkit-tap-highlight-color: transparent; }
  .words button::before { content: ''; position: absolute; inset: -4px -10px; }
  .words button.on { color: var(--text); }

  /* the hand */
  .hand { display: grid; gap: var(--s-3); margin: 0; padding: 0; list-style: none; }
  .deal, .card { border-radius: var(--r-l); background: var(--surface); box-shadow: var(--card-rim, var(--shadow-card)); }
  .deal { display: flex; flex-direction: column; gap: var(--s-4); padding: var(--s-4); }
  .open { display: flex; flex-direction: column; gap: var(--s-3); width: 100%; text-align: left; color: var(--text); }
  .who { display: flex; align-items: center; gap: var(--s-3); min-width: 0; }
  .nm { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
  .nm b { font: 700 var(--fs-t3)/1.15 var(--font-display); letter-spacing: -0.02em; overflow-wrap: break-word; }
  .nm small { display: flex; align-items: center; gap: 6px; font: 500 var(--fs-sub)/1.35 var(--font-text); color: var(--text-2); }
  small > .ellipsis { min-width: 0; }
  .faces { flex: none; display: flex; }
  .faces > :global(* + *) { margin-left: -6px; }
  .says { font: var(--type-body); color: var(--text-2); display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
  .acts { display: flex; align-items: center; gap: var(--s-3); }
  .due { min-width: 0; font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); font-variant-numeric: tabular-nums; }
  .pass { flex: none; margin: 0 calc(-1 * var(--s-2)) 0 auto; --plain-ink: var(--text-3); }

  /* loading: a card's own shapes, still */
  .ph { display: block; width: 100%; height: 14px; border-radius: var(--r-full); background: var(--fill); }
  .ph.short { width: 55%; }
  .ph.disc { flex: none; width: 52px; height: 52px; border-radius: var(--r-m); }
  .ph.pill { width: 132px; height: var(--ctl-m); }
  .wait .nm { gap: var(--s-2); }

  /* the list by name */
  h2 { font: var(--type-heading); letter-spacing: var(--track-heading); padding-left: var(--s-1); }
  h3 { margin: var(--s-6) var(--s-1) 0; font: var(--type-heading); letter-spacing: var(--track-heading); }
  .all { margin-bottom: calc(-1 * var(--s-4)); } /* its closed list is the first row of the group under it */
  .all .card { margin-top: var(--s-3); }
  .all:has(.card) { margin-bottom: 0; }
  .card { overflow: hidden; }
  .row { position: relative; display: flex; align-items: center; }
  .row > :global(.rt + *) { flex: none; margin-right: var(--s-4); }
  .row + .row::before { content: ''; position: absolute; top: 0; left: 72px; right: 0; height: 0.5px; background: var(--separator); }
  .rt { flex: 1; min-width: 0; min-height: 64px; display: flex; align-items: center; gap: var(--s-3); padding: 10px var(--s-4); text-align: left; color: var(--text); }
  .rt:active { background: var(--fill); transform: none; }
  .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .tx b { display: flex; align-items: center; gap: var(--s-1); font: 600 var(--fs-body)/1.25 var(--font-text); letter-spacing: -0.01em; }
  .tx small { font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .door { flex: none; display: flex; align-items: center; gap: 6px; font: 600 var(--fs-cap)/1 var(--font-text); color: var(--text-2); }
  .door::before { content: ''; width: 6px; height: 6px; border-radius: var(--r-full); background: var(--success); }
</style>
