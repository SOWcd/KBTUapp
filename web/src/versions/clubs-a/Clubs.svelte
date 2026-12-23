<script lang="ts">
  // The Clubs tab, version A (?clubs=a, kept for the session): a hand of three. The tab never lists ninety clubs: it
  // deals me three I could join, each with the one reason it is for me (a friend in it, my interest, a round closing,
  // an event I am going to), and deals again on a tap. Mine stand above, each with its newest thing; every club by
  // name is behind the field at the top. Built from deal.ts.
  // shortcut: a link switch for the owner to compare; the version he picks moves into screens/afisha and this goes
  import { onMount } from 'svelte';
  import { flip } from 'svelte/animate';
  import { fly } from 'svelte/transition';
  import type { Org, OrgCategory, OrgRef, Post } from '../../lib/api';
  import { api } from '../../lib/api';
  import { data, loadAfisha, loadChats, prefetchClub, toggleJoin, toggleSub } from '../../lib/state/data.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { friendsIn, hit, nextLines, roundDue, soonByOrg } from '../../lib/clubs';
  import { initials } from '../../lib/initials';
  import { roleLabel } from '../../lib/perms';
  import { nameOf } from '../../lib/short';
  import { t } from '../../lib/i18n/index.svelte';
  import { nowTs } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { calm } from '../../ui/fold';
  import Avatar from '../../ds/Avatar.svelte';
  import Button from '../../ds/Button.svelte';
  import Icon from '../../ds/Icon.svelte';
  import IconButton from '../../ds/IconButton.svelte';
  import SearchBar from '../../ds/SearchBar.svelte';
  import { hand, rank, type Dealt } from './deal';

  const CATS: OrgCategory[] = ['it', 'art', 'sport', 'business', 'science', 'volunteer'];
  const kept = <T,>(key: string): T[] => { try { return JSON.parse(localStorage.getItem(key) ?? '[]') as T[]; } catch { return []; } };
  const keep = (key: string, v: unknown[]) => { try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* blocked: this visit only */ } };

  // shortcut: my interests and the clubs I passed on live on this phone; the server keeps them once this version is picked
  let likes = $state(kept<OrgCategory>('kbtu.cla.likes'));
  let no = $state(kept<number>('kbtu.cla.no'));
  let turn = $state(0);
  let q = $state('');
  let all = $state(false);
  let landed = $state(false), broke = $state(false);
  const still = calm();
  onMount(() => {
    try { sessionStorage.setItem('kbtu.clubs', 'a'); } catch { /* blocked: the link alone */ }
    if (!data.chats) loadChats();
    // shortcut: the store has no "the clubs landed" mark (they come with the Afisha): built before them, the tab asks once itself
    if (data.orgs.length) { landed = true; return; }
    api.orgs().then((orgs) => { if (!data.orgs.length) { data.orgs = orgs.filter((o) => !o.small); data.small = orgs.filter((o) => o.small); } }, () => { broke = true; })
      .finally(() => { landed = true; });
  });

  const now = nowTs();
  const next = $derived(nextLines(soonByOrg(data.events, now)));
  const ranked = $derived(rank(data.orgs, new Set(likes), new Set(no), data.events, now));
  const dealt = $derived(hand(ranked, turn));
  const loading = $derived(!data.orgs.length && !landed);
  const failed = $derived(!data.orgs.length && broke);

  // mine, each once: my clubs, where I applied, the ones I follow, my school
  type Mine = { o: OrgRef; line: string; fresh: boolean; go: () => void };
  const mine = $derived.by((): Mine[] => {
    const me = session.me, posts = [...(data.news?.casts ?? []), ...(data.news?.posts ?? [])];
    const said = (id: number): Post | undefined => posts.find((p) => p.org.id === id && !p.read);
    const row = (o: OrgRef, rest: string, go: () => void): Mine => { const p = said(o.id); return { o, line: p ? p.title || p.body : next.get(o.id) ?? rest, fresh: !!p, go }; };
    const club = (o: OrgRef) => () => void sheets.club(o.id);
    const rows = (me?.memberships ?? []).map((m) => row(m.org, roleLabel(m), () => void sheets.studio(m.org.id)));
    const has = () => new Set(rows.map((r) => r.o.id));
    for (const o of data.orgs) if (!o.myRole && !has().has(o.id) && (o.myRequest === 'pending' || o.round?.applied)) rows.push({ o, line: t('join.sent'), fresh: false, go: club(o) });
    for (const o of data.orgs) if (o.subscribed && !has().has(o.id)) rows.push(row(o, t('clubs.following'), club(o)));
    const school = data.orgs.find((o) => o.kind === 'school' && o.slug === me?.student?.school);
    if (school && !has().has(school.id)) rows.push(row(school, t('clubs.schools'), club(school)));
    return rows;
  });

  // every club by name: the field's answer, or the whole index once asked for
  const byName = (a: Org, b: Org) => nameOf(a).localeCompare(nameOf(b));
  const found = $derived(q.trim() ? [...data.orgs, ...data.small].filter((o) => hit(o, q.trim())).sort(byName) : []);
  const index = $derived([...data.orgs].sort((a, b) => +(a.kind !== 'club') - +(b.kind !== 'club') || byName(a, b)));
  const firstOther = $derived(index.find((o) => o.kind !== 'club')?.id);

  function like(c: OrgCategory): void {
    likes = likes.includes(c) ? likes.filter((x) => x !== c) : [...likes, c];
    keep('kbtu.cla.likes', likes); turn = 0; haptic.tap();
  }
  function pass(o: Org): void { no = [...no, o.id]; keep('kbtu.cla.no', no); haptic.tap(); }
  function again(): void { no = []; keep('kbtu.cla.no', no); turn = 0; }
  const why = (d: Dealt): string => {
    const o = d.o;
    return d.why === 'friends' ? friendsIn(o) : d.why === 'like' ? t(`clubs.cat.${o.category!}`) : d.why === 'going' ? t('cla.going')
      : d.why === 'due' ? `${t('clubs.recruitingNow')} · ${roundDue(o.round!.closesAt)}` : d.why === 'open' ? t('clubs.recruitingNow')
      : d.why === 'event' ? next.get(o.id) ?? t('club.upcoming') : t('clubs.popular');
  };
  const rise = (i: number) => ({ y: 20, duration: still ? 0 : 320, delay: still ? 0 : i * 70 });
</script>

{#snippet mark(o: OrgRef, size: 's' | 'm' | 'l')}
  <span class="mark {size}">
    {#if o.logo}<img src={o.logo} alt="" loading="lazy" decoding="async" />{:else}<span aria-hidden="true">{initials(o.name)}</span>{/if}
  </span>
{/snippet}

{#snippet names(list: Org[], head?: number)}
  <ul class="names">
    {#each list as o (o.id)}
      {#if o.id === head}<li class="sub">{t('clubs.schoolsOffices')}</li>{/if}
      <li>
        <button class="tap name" onpointerdown={() => prefetchClub(o.id)} onclick={() => void sheets.club(o.id)}>
          {@render mark(o, 's')}<span class="nm">{nameOf(o)}</span>
          {#if o.myRole || o.subscribed}<span class="in"><Icon name="check" size="s" label={t('clubs.mineTitle')} /></span>{/if}
        </button>
      </li>
    {/each}
  </ul>
{/snippet}

<div class="ds page scroll cla" class:still>
  <h1 class="title">{t('page.clubs')}</h1>

  {#if loading}
    <div class="wait" aria-busy="true" aria-label={t('page.clubs')}>
      <span class="ph bar"></span>
      <span class="ph line w40"></span>
      {#each [0, 1, 2] as i (i)}
        <div class="card"><div class="top"><span class="ph disc"></span><div class="who"><span class="ph line w60"></span><span class="ph line w40"></span></div></div>
          <span class="ph line"></span><span class="ph line w60"></span><span class="ph pill"></span></div>
      {/each}
    </div>
  {:else if failed}
    <p class="quiet">{t(navigator.onLine ? 'common.error' : 'common.offline')}</p>
    <div class="row"><Button onclick={() => { broke = false; void loadAfisha(); }}>{t('common.retry')}</Button></div>
  {:else if !data.orgs.length}
    <p class="quiet">{t('cla.none')}</p>
    <div class="row"><Button icon="plus" onclick={() => void sheets.createClub()}>{t('create.button')}</Button></div>
  {:else}
    <div class="find"><SearchBar bind:value={q} placeholder={t('clubs.search')} label={t('clubs.search')} clearLabel={t('common.clear')} /></div>

    {#if q.trim()}
      {#if found.length}{@render names(found)}{:else}<p class="quiet">{t('clubs.nothing')}</p>{/if}
    {:else}
      {#if mine.length}
        <ul class="mine" aria-label={t('clubs.mineTitle')}>
          {#each mine as m (m.o.id)}
            <li>
              <button class="tap own" onpointerdown={() => prefetchClub(m.o.id)} onclick={m.go}>
                {@render mark(m.o, 'm')}
                <span class="who"><span class="nm">{nameOf(m.o)}</span>{#if m.line}<span class="line1" class:fresh={m.fresh}>{m.line}</span>{/if}</span>
                {#if m.fresh}<span class="dot" role="img" aria-label={t('page.news')}></span>{/if}
              </button>
            </li>
          {/each}
        </ul>
      {/if}

      <h2 class="head">{t('cla.forYou')}</h2>
      <div class="lens" role="group" aria-label={t('cla.likes')}>
        {#each CATS as c (c)}
          <button class="word" class:lit={likes.includes(c)} aria-pressed={likes.includes(c)} onclick={() => like(c)}>{t(`clubs.cat.${c}`)}</button>
        {/each}
      </div>

      {#if dealt.length}
        <ol class="hand">
          {#each dealt as d, i (d.o.id)}
            {@const o = d.o}
            <li class="card" animate:flip={{ duration: still ? 0 : 320 }} in:fly={rise(i)}>
              <button class="tap open" onpointerdown={() => prefetchClub(o.id)} onclick={() => void sheets.club(o.id)}>
                <span class="top">
                  {@render mark(o, 'l')}
                  <span class="who">
                    <span class="big">{nameOf(o)}</span>
                    <span class="why">
                      {#if d.why === 'friends'}<span class="pals" aria-hidden="true">{#each o.friends as f (f.id)}<Avatar size="xs" name={f.name} src={f.avatar ?? undefined} />{/each}</span>{/if}
                      <span class="cut">{why(d)}</span>
                    </span>
                  </span>
                </span>
                {#if o.description}<span class="says">{o.description}</span>{/if}
              </button>
              <div class="acts">
                {#if o.round}
                  <Button variant={i ? 'secondary' : 'primary'} onclick={() => void sheets.roundApply(o.id)}>{t('join.apply')}</Button>
                  {#if d.why !== 'due'}<span class="due">{roundDue(o.round.closesAt)}</span>{/if}
                {:else if o.recruiting && o.myRequest !== 'rejected'}
                  <Button variant={i ? 'secondary' : 'primary'} onclick={() => toggleJoin(o.id)}>{t('join.apply')}</Button>
                {:else}
                  <Button variant={i ? 'secondary' : 'primary'} onclick={() => toggleSub(o.id)}>{t('club.follow')}</Button>
                {/if}
                <span class="pass"><IconButton icon="x" size="s" label={t('cla.no')} onclick={() => pass(o)} /></span>
              </div>
            </li>
          {/each}
        </ol>
        {#if ranked.length > dealt.length}
          <div class="row"><Button size="l" full onclick={() => { turn++; haptic.tap(); }}>{t('cla.more')}</Button></div>
        {/if}
      {:else}
        <p class="quiet">{t('cla.over')}</p>
        {#if no.length}<div class="row"><Button onclick={again}>{t('cla.again')}</Button></div>{/if}
      {/if}

      {#if all}
        <h2 class="head">{t('clubs.allClubs')}</h2>
        {@render names(index, firstOther)}
      {/if}
      <footer class="more">
        {#if !all}<Button variant="ghost" size="s" onclick={() => (all = true)}>{t('clubs.allN', { n: data.orgs.length })}</Button>{/if}
        <Button variant="ghost" size="s" onclick={() => void sheets.chats(data.chats?.all ?? [])}>{t('chats.sheet')}</Button>
        <Button variant="ghost" size="s" onclick={() => void sheets.news()}>{t('page.news')}</Button>
        <Button variant="ghost" size="s" onclick={() => void sheets.createClub()}>{t('cap.newClub')}</Button>
      </footer>
    {/if}
  {/if}
</div>

<style>
  .cla { height: 100%; padding: var(--page-top) var(--gutter) 0; color: var(--color-text-1); display: flex; flex-direction: column; }
  .cla > * { width: 100%; max-width: var(--content-max); margin-inline: auto; flex: none; }
  ul, ol { list-style: none; margin: 0; padding: 0; }

  .title { margin: 0 0 var(--space-4); font: var(--type-display); letter-spacing: var(--tracking-display); }
  .head { margin: var(--space-8) 0 0; font: var(--type-title-2); letter-spacing: var(--tracking-title); }
  .quiet { margin: var(--space-8) 0 var(--space-4); font: var(--type-callout); color: var(--color-text-2); }
  .row { display: flex; margin-top: var(--space-4); }

  .tap { display: flex; width: 100%; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: start; cursor: pointer;
    -webkit-tap-highlight-color: transparent; border-radius: var(--radius-sm);
    transition: transform var(--dur-instant) var(--ease-standard), opacity var(--dur-instant) var(--ease-standard); }
  .tap:active { transform: scale(var(--press-scale-card)); opacity: var(--press-opacity); }
  .tap:focus-visible, .word:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  .still .tap:active { transform: none; }

  /* a club's own mark, whole on white; with none, its letters, never a colour */
  .mark { flex: none; display: grid; place-items: center; overflow: hidden; border-radius: var(--radius-full); background: var(--color-surface-3);
    color: var(--color-text-2); box-shadow: inset 0 0 0 var(--hairline) var(--color-separator); }
  .mark.s { width: var(--avatar-s); height: var(--avatar-s); font: var(--type-micro); }
  .mark.m { width: var(--avatar-m); height: var(--avatar-m); font: var(--type-caption-strong); }
  .mark.l { width: var(--control-l); height: var(--control-l); font: var(--type-headline); }
  .mark img { width: 100%; height: 100%; object-fit: cover; background: var(--color-on-media); }

  /* mine: a line each, its newest thing under its name */
  .mine { margin-top: var(--space-6); }
  .own { align-items: center; gap: var(--space-3); min-height: var(--row-h-lg); }
  .who { flex: 1; min-width: 0; display: grid; gap: var(--space-0-5); }
  .nm { font: var(--type-headline); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .line1 { font: var(--type-callout); color: var(--color-text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .line1.fresh { color: var(--color-text-1); }
  .dot { flex: none; width: var(--dot-tab); height: var(--dot-tab); border-radius: var(--radius-full); background: var(--color-accent); }

  /* my interests: words I light, no chips */
  .lens { display: flex; flex-wrap: wrap; column-gap: var(--space-4); margin: var(--space-2) 0 var(--space-4); }
  .word { position: relative; min-height: var(--control-s); padding: 0; border: 0; background: none; cursor: pointer; -webkit-tap-highlight-color: transparent;
    font: var(--type-callout); color: var(--color-text-3); border-radius: var(--radius-xs);
    transition: color var(--dur-fast) var(--ease-standard); }
  .word::after { content: ''; position: absolute; inset: calc(-1 * var(--space-1)) calc(-1 * var(--space-2)); } /* a finger's room around a word */
  .word.lit { font: var(--type-callout-strong); color: var(--color-text-1); }

  /* the hand */
  .hand { display: grid; gap: var(--space-3); }
  .card { display: grid; gap: var(--space-4); padding: var(--space-5); border-radius: var(--radius-lg); background: var(--color-surface-1);
    box-shadow: inset 0 0 0 var(--hairline) var(--color-separator); }
  .open { flex-direction: column; gap: var(--space-3); }
  .top { display: flex; align-items: center; gap: var(--space-3); min-width: 0; }
  .big { font: var(--type-title-2); letter-spacing: var(--tracking-title); text-wrap: balance;
    display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .why { display: flex; align-items: center; gap: var(--space-2); min-width: 0; font: var(--type-caption-strong); color: var(--color-text-2); }
  .cut { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pals { flex: none; display: flex; }
  .pals > :global(* + *) { margin-inline-start: calc(-1 * var(--space-2)); }
  .says { font: var(--type-callout); color: var(--color-text-2); display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
  .acts { display: flex; align-items: center; gap: var(--space-3); }
  .due { font: var(--type-caption); color: var(--color-text-2); font-variant-numeric: tabular-nums; }
  .pass { margin-inline-start: auto; display: grid; }
  .pass :global(button) { color: var(--color-text-3); }

  /* every club by name */
  .names { margin-top: var(--space-3); }
  .name { align-items: center; gap: var(--space-3); min-height: var(--row-h); }
  .name .nm { flex: 1; min-width: 0; font: var(--type-body); }
  .in { flex: none; display: grid; color: var(--color-text-3); }
  .sub { margin: var(--space-6) 0 var(--space-1); font: var(--type-callout-strong); color: var(--color-text-2); }

  .more { display: grid; grid-template-columns: 1fr 1fr; justify-items: start; gap: var(--space-1) var(--space-2); margin: var(--space-8) 0 var(--space-6) calc(-1 * var(--space-3)); }

  /* loading: the same shapes, still */
  .wait { display: grid; gap: var(--space-3); }
  .ph { display: block; background: var(--color-fill-1); border-radius: var(--radius-full); }
  .ph.bar { height: var(--control-m); margin-bottom: var(--space-6); }
  .ph.line { height: var(--space-4); }
  .ph.pill { width: var(--space-16); height: var(--control-m); margin-inline-start: 0; }
  .ph.disc { flex: none; width: var(--control-l); height: var(--control-l); }
  .w40 { width: 40%; }
  .w60 { width: 60%; }
  .wait .who { gap: var(--space-2); }
</style>
