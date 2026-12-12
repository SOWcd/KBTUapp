<script lang="ts">
  import { onMount, tick } from 'svelte';
  import Trophy from '@lucide/svelte/icons/trophy';
  import { api, ApiErr, type FoundStudent, type PersonRef } from '../../lib/api';
  import { chess, chessTournaments, DEFAULT_CHESS_CONTROL, type ChessTournament, type TournamentDraft, type TournamentMatch } from '../../lib/api/chess';
  import { chessError, clockLabel, confirmChessConsent, openChessGame, openChessTournaments } from '../../lib/games/chess';
  import { cw } from '../../lib/i18n/chess';
  import { t } from '../../lib/i18n/index.svelte';
  import { telegramAppLink } from '../../lib/links';
  import { sheets } from '../../lib/state/sheets';
  import { overlays, say, type Overlay } from '../../lib/state/ui.svelte';
  import { shareCard } from '../../lib/tg';
  import { dayMonth } from '../../lib/time';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import { copyText } from '../../ui/copy';
  import Field from '../../ui/Field.svelte';
  import Pane from '../../ui/Pane.svelte';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import ChessClockPicker from './ChessClockPicker.svelte';

  let { overlay, code, create = false }: { overlay: Overlay; code?: string; create?: boolean } = $props();
  let tournament = $state.raw<ChessTournament>();
  let listing = $state.raw<Awaited<ReturnType<typeof chessTournaments.list>>>();
  let busy = $state(false);
  let error = $state('');
  let copyFallback = $state('');
  let title = $state('');
  let format = $state<TournamentDraft['format']>('round_robin');
  let capacity = $state('8');
  let control = $state(DEFAULT_CHESS_CONTROL);
  let legs = $state(1);
  const legOptions = $derived(Array.from({ length: format === 'knockout' ? 10 : 2 }, (_, i) => i + 1));
  let controls = $state<string[]>([]);
  let selected = $state<{ person: PersonRef; username: string }[]>([]);
  let query = $state('');
  let found = $state<{ result: FoundStudent; username: string }>();
  let searching = $state(false);
  let stopped = false, loading = false;
  let generation = 0;
  const roundRobin = $derived(tournament?.format === 'round_robin');
  const players = $derived(new Map(tournament?.players.map((p) => [p.id, p])));
  const main = $derived(tournament?.matches.filter((m) => m.tie === null) ?? []);
  const byRound = $derived([...new Set(main.map((m) => m.round))]);
  let allowWatch = $state(false);
  let selectedRound = $state<number>();
  const shownRound = $derived(selectedRound ?? main.find((m) => m.games.some((g) => g.canReady || g.active && g.game))?.round ?? byRound[0]);
  const stateKeys = { open: 'tournamentOpen', running: 'tournamentRunning', finished: 'tournamentFinished', cancelled: 'tournamentCancelled' } as const;
  const entryKeys = { invited: 'tournamentInvited', pending: 'tournamentPending', confirmed: 'tournamentConfirmed', declined: 'tournamentDeclined' } as const;
  const proposal = $derived(tournament?.tieRequests ?? []);
  const titleText = $derived(tournament?.name ?? cw(create ? 'createTournament' : 'tournaments'));

  function name(id: number | null) { return id ? players.get(id)?.name ?? cw('unavailable') : cw('tournamentTBD'); }

  function failure(err: unknown) {
    if (!(err instanceof ApiErr)) return t('common.error');
    switch (err.message) {
      case 'chess_tournament_full': return cw('tournamentFull');
      case 'chess_tournament_players': return cw('tournamentNeedPlayers');
      case 'chess_tournament_pair': return cw('tournamentPair');
      default: return chessError(err);
    }
  }

  async function refresh() {
    if (stopped || loading || busy || tournament?.state === 'cancelled' || document.hidden || overlays.filter((o) => !o.closing).at(-1)?.id !== overlay.id) return;
    loading = true;
    const current = generation;
    try {
      const key = tournament?.code ?? code;
      if (key) {
        const result = await chessTournaments.detail(key);
        if (!stopped && current === generation) tournament = result;
      } else {
        const result = await chessTournaments.list();
        if (!stopped && current === generation) listing = result;
      }
      if (current === generation) error = '';
    } catch (err) { if (!stopped && current === generation) error = failure(err); }
    finally { loading = false; }
  }

  onMount(() => {
    void refresh();
    if (create) void chess.lobby().then((next) => { if (!stopped) controls = next.controls; }).catch(() => {});
    const poll = setInterval(() => void refresh(), 3500);
    return () => { stopped = true; clearInterval(poll); };
  });

  async function change(action: () => Promise<ChessTournament>) {
    if (busy) return;
    generation++;
    busy = true;
    error = '';
    try {
      const next = await action();
      if (!stopped) tournament = next;
    } catch (err) { if (!stopped) error = failure(err); }
    finally { busy = false; }
  }

  async function search(e?: Event) {
    e?.preventDefault();
    if (!query.trim() || searching) return;
    searching = true;
    error = '';
    found = undefined;
    const username = query.trim();
    try { found = { result: await api.findFriend(username), username }; }
    catch (err) { error = err instanceof ApiErr && err.code === 'not_found' ? t('fr.notFound') : failure(err); }
    finally { searching = false; }
  }

  function addPerson(person: PersonRef, username: string) {
    if (selected.length < 32 && !selected.some((p) => p.person.id === person.id)) selected = [...selected, { person, username }];
    query = '';
    found = undefined;
  }

  function submit() {
    if (!listing?.canCreate) return;
    void change(() => chessTournaments.create({ name: title, format, capacity: Number(capacity), control, legs: format === 'round_robin' ? Math.min(2, legs) : legs, invited: selected.map(({ person, username }) => ({ id: person.id, username })) }));
  }

  async function join() {
    const current = tournament;
    if (!current || busy) return;
    if (!await sheets.ask({ title: cw('tournamentJoin'), text: cw('tournamentConsent'), ok: cw('tournamentJoin'), cancel: t('common.cancel') })) return;
    await change(async () => {
      if (!current.enrolled) {
        const lobby = await chess.lobby();
        if (!await confirmChessConsent(lobby.consent, () => !stopped)) return current;
      }
      return chessTournaments.apply(current.code, current.consent);
    });
  }

  async function start() {
    const key = tournament?.code;
    if (!key || !await sheets.ask({ title: cw('tournamentCloseAsk'), ok: cw('tournamentStart'), cancel: t('common.cancel') })) return;
    await change(() => chessTournaments.start(key));
  }

  async function share() {
    if (!tournament) return;
    try { await shareCard({ kind: 'cht', id: tournament.id }); }
    catch (err) { error = failure(err); }
  }

  async function copy() {
    if (!tournament) return;
    const link = telegramAppLink(`chess_t_${tournament.code}`);
    copyFallback = await copyText(link, cw('tournamentCopied')) ? '' : link;
  }

  async function ready(id: number) {
    const key = tournament?.code;
    if (!key) return;
    await change(async () => {
      const result = await chessTournaments.ready(key, id, allowWatch);
      if (result.game && !stopped) openChessGame(result.game);
      return chessTournaments.detail(key);
    });
  }

  async function clearArchive() {
    const current = tournament;
    if (!current?.manage || !current.recordings || busy) return;
    const label = cw(current.archiveExpiresAt ? 'tournamentArchiveDelete' : 'tournamentArchiveClear');
    const ok = await sheets.ask({ title: label, text: cw('tournamentArchiveConfirm'), ok: label,
      cancel: t('common.cancel'), danger: true });
    if (ok && !stopped) void change(() => chessTournaments.clearArchive(current.code));
  }

  async function makeTie(need: ChessTournament['tieRequests'][number]) {
    const key = tournament?.code;
    if (!key) return;
    let tie: number | undefined;
    await change(async () => {
      const result = await chessTournaments.tie(key, need);
      tie = result.tie;
      return result.tournament;
    });
    await tick();
    if (tie) document.getElementById(`chess-tie-${tie}`)?.scrollIntoView({ block: 'start' });
  }
</script>

{#snippet rules()}
  <details class="card surface">
    <summary>{cw('tournamentRules')}</summary>
    <p>{cw('tournamentRuleText')}</p>
  </details>
{/snippet}

{#snippet pairing(m: TournamentMatch)}
  <article class="card surface">
    {#each [m.a, m.b] as uid, index (index)}
      {@const person = uid === null ? undefined : players.get(uid)}
      <div class="line">
        <div class="person">
          {#if person}<Avatar {person} size={32} tappable={false} />{/if}
          <strong>{name(uid)}</strong>
        </div>
        <b class="matchScore">{m.games.length ? m.score[index].toFixed(1) : '—'}</b>
      </div>
    {/each}
    {#if m.done && !m.games.length}<p>{cw('tournamentBye')}</p>{/if}
    {#each m.games as g (g.id)}
      <div class="gameLine">
        <div>
          <p>{cw('tournamentLeg', { n: g.leg })} · {g.result === 'draw' ? '½–½' : g.result === 'w' ? '1–0' : g.result === 'b' ? '0–1' : '—'}</p>
          <p>{cw('white')} · {name(g.white)}<br />{cw('black')} · {name(g.black)}</p>
        </div>
        {#if g.game}
          <Button kind="secondary" size="m" onclick={() => g.game && openChessGame(g.game)}>{cw(g.active ? g.watch ? 'watchGame' : 'play' : 'viewBoard')}</Button>
        {:else if g.canReady}
          <Button kind="secondary" size="m" disabled={busy || g.ready} onclick={() => void ready(g.id)}>{cw(g.ready ? 'tournamentWaiting' : 'tournamentReady')}</Button>
        {/if}
      </div>
    {/each}
  </article>
{/snippet}

<Pane {overlay} title={titleText} icon={Trophy} bare>
  <div class="tournament">
    <h1>{titleText}</h1>
    {#if error}<p role="status">{error}</p>{/if}
    {#if tournament}
      <div class="head">
        <strong>{cw(tournament.format)} · {clockLabel(tournament.control)}</strong>
        <p>{cw('tournamentGamesPerMatch', { n: tournament.legs })}</p>
        <p>{cw(stateKeys[tournament.state])} · {cw('tournamentSeats', { n: tournament.confirmed, max: tournament.capacity })}</p>
        {#if tournament.winner}<b>{cw('tournamentWinner', { name: name(tournament.winner) })}</b>{/if}
      </div>
      {#if tournament.manage}
        <div class="actions">
          <Button kind="secondary" size="m" onclick={share}>{#snippet icon()}<TelegramMark size={18} />{/snippet}{cw('tournamentShare')}</Button>
          <Button kind="gray" size="m" onclick={copy}>{cw('tournamentCopy')}</Button>
        </div>
        {#if copyFallback}
          <input class="link" aria-label={cw('tournamentCopy')} readonly value={copyFallback} onfocus={(e) => e.currentTarget.select()} />
        {/if}
      {/if}
      {#if tournament.state === 'open' && (!tournament.mine || tournament.mine === 'invited')}
        <Button full kind="primary" size="l" disabled={busy} onclick={join}>{cw('tournamentJoin')}</Button>
      {:else if tournament.mine}<p>{cw(entryKeys[tournament.mine])}</p>{/if}
      {#if tournament.manage && tournament.state === 'open'}
        <Button full kind="secondary" size="l" disabled={busy || tournament.confirmed < 2} onclick={start}>{cw('tournamentStart')}</Button>
      {/if}
      {#if tournament.recordings && (tournament.archiveExpiresAt || tournament.manage)}
        <section class="card surface">
          <h2>{cw('tournamentArchive')}</h2>
          {#if tournament.archiveExpiresAt}
            <p>{cw('tournamentArchiveExpiry', { date: dayMonth(tournament.archiveExpiresAt) })}</p>
          {/if}
          {#if tournament.manage}
            <Button full kind="secondary" size="m" disabled={busy} onclick={clearArchive}>
              {cw(tournament.archiveExpiresAt ? 'tournamentArchiveDelete' : 'tournamentArchiveClear')}
            </Button>
          {/if}
        </section>
      {/if}
      {@render rules()}
      {#if tournament.state === 'running' && tournament.mine === 'confirmed'}
        <label class="card surface">
          <span><input type="checkbox" bind:checked={allowWatch} disabled={busy} /> {cw('allowWatch')}</span>
          <p>{cw('watchConsent')}</p>
        </label>
      {/if}
      {#if tournament.entries.length}
        <h2>{cw('tournamentApplications')}</h2>
        {#each tournament.entries as entry (entry.person.id)}
          <div class="card surface">
            <div class="person"><Avatar person={entry.person} size={36} tappable={false} /><div><strong>{entry.person.name}</strong><p>{cw(entryKeys[entry.status])}</p></div></div>
            {#if tournament.manage && entry.status === 'pending' && tournament.state === 'open'}
              <div class="actions">
                <Button kind="primary" size="m" disabled={busy || tournament.confirmed >= tournament.capacity}
                  onclick={() => void change(() => chessTournaments.decide(tournament!.code, entry.person.id, true))}>{cw('accept')}</Button>
                <Button kind="plain" size="m" disabled={busy}
                  onclick={() => void change(() => chessTournaments.decide(tournament!.code, entry.person.id, false))}>{cw('decline')}</Button>
              </div>
            {/if}
          </div>
        {/each}
      {/if}
      {#if tournament.standings.length}
        <h2>{cw('tournamentStandings')}</h2>
        <div class="card surface standings">
          {#each tournament.standings as row (row.person.id)}
            <div class="line"><strong>{row.place ? `${row.place}. ` : ''}{row.person.name}</strong>
              <div><p>{cw(row.accuracy === null ? 'tournamentWait' : 'tournamentAvg', { n: row.analyzed, accuracy: Math.round(row.accuracy ?? 0) })}</p>
                {#if roundRobin}<p>{cw('tournamentPoints', { n: row.points })}</p>{/if}</div>
            </div>
          {/each}
        </div>
      {/if}
      {#each proposal as need (need.target)}
        <Button full kind="primary" size="l" disabled={busy} onclick={() => void makeTie(need)}>
          {cw('tournamentMakeTie')}{#if need.players.length} · {need.players.map(name).join(', ')}{/if}
        </Button>
      {/each}
      {#if main.length}
        <h2>{cw(roundRobin ? 'tournamentSchedule' : 'tournamentBracket')}</h2>
        {#if byRound.length > 1}
          <select aria-label={cw('tournamentSchedule')} value={shownRound}
            onchange={(e) => (selectedRound = Number(e.currentTarget.value))}>
            {#each byRound as round (round)}<option value={round}>{cw('tournamentRound', { n: round })}</option>{/each}
          </select>
        {/if}
        {#each main.filter((m) => m.round === shownRound) as match (match.id)}{@render pairing(match)}{/each}
      {/if}
      {#each tournament.ties as tie (tie.id)}
        <section class="tie" id={`chess-tie-${tie.id}`}>
          <h2>{cw('tournamentTie')} · {clockLabel(tie.control)}</h2>
          {#each tournament.matches.filter((m) => m.tie === tie.id) as match (match.id)}{@render pairing(match)}{/each}
        </section>
      {/each}
    {:else if create && listing?.canCreate}
      <form class="setup" onsubmit={(e) => e.preventDefault()}>
        <Field label={cw('tournamentName')} bind:value={title} maxlength={80} />
        <label>{cw('tournamentFormat')}<select bind:value={format}>
          <option value="round_robin">{cw('round_robin')}</option><option value="knockout">{cw('knockout')}</option>
        </select></label>
        <Field label={cw('tournamentCapacity')} bind:value={capacity} inputmode="numeric" maxlength={2} />
        <label>{cw('tournamentLegs')}<select bind:value={() => format === 'round_robin' ? Math.min(2, legs) : legs, (value) => (legs = value)}>
          {#each legOptions as n (n)}<option value={n}>{n}</option>{/each}
        </select></label>
        {#if format === 'knockout'}<p>{cw('tournamentKnockoutRule')}</p>{/if}
        <ChessClockPicker {controls} bind:control custom disabled={busy} />
        {@render rules()}
      </form>
      <h2>{cw('tournamentInvites')}</h2>
      <form class="setup" onsubmit={search}>
        <Field label={t('fr.orUsername')} placeholder="@username" bind:value={query} maxlength={33} enterkeyhint="search" />
        <Button kind="secondary" size="m" onclick={search} disabled={searching || !query.trim()}>{t('fr.find')}</Button>
      </form>
      {#if found && !found.result.me && !found.result.closed}
        <Button kind="gray" size="m" onclick={() => found && addPerson(found.result.person, found.username)}>{cw('tournamentAdd')} · {found.result.person.name}</Button>
      {/if}
      {#each selected as { person } (person.id)}
        <div class="line card surface"><div><strong>{person.name}</strong><p>{cw('tournamentInvited')}</p></div>
          <Button kind="plain" size="m" onclick={() => (selected = selected.filter((p) => p.person.id !== person.id))}>{t('common.cancel')}</Button>
        </div>
      {/each}
      <Button full kind="primary" size="l" onclick={submit} disabled={busy || !title.trim() || !control || !/^([2-9]|[12]\d|3[0-2])$/.test(capacity)}>{cw('createTournament')}</Button>
    {:else if listing && !create}
      {#if listing.canCreate}<Button full kind="primary" size="l" onclick={() => void openChessTournaments(undefined, true)}>{cw('createTournament')}</Button>{/if}
      {#each listing.items as item (item.code)}
        <Button full kind="gray" size="l" onclick={() => void openChessTournaments(item.code)}>{item.name} · {cw(stateKeys[item.state])}</Button>
      {:else}<p>{cw('tournamentEmpty')}</p>{/each}
    {:else if !error}
      <p role="status">{t(listing ? 'common.error' : 'web.loading')}</p>
    {/if}
  </div>
</Pane>

<style>
  .tournament { width: min(100%, 490px); margin-inline: auto; display: grid; gap: var(--s-3); }
  .head, .setup, .card, .tie { display: grid; gap: var(--s-2); }
  .card { padding: var(--s-3); border-radius: var(--r-m); }
  .tie { scroll-margin-top: var(--s-4); }
  .actions, .line, .person, .gameLine { display: flex; align-items: center; gap: var(--s-2); }
  .actions { flex-wrap: wrap; }
  .line, .gameLine { justify-content: space-between; }
  .gameLine + .gameLine, .standings .line + .line { border-top: 1px solid var(--line); padding-top: var(--s-2); }
  .line strong { overflow-wrap: anywhere; }
  .matchScore { font: var(--type-heading); font-variant-numeric: tabular-nums; }
  .standings p { text-align: end; }
  summary { min-height: var(--tap); align-content: center; cursor: pointer; }
  details p { margin-top: var(--s-2); }
  h1 { font: var(--type-title); margin: 0; overflow-wrap: anywhere; }
  h2 { font: var(--type-heading); margin: var(--s-2) 0 0; }
  p { margin: 0; font: var(--type-sub); color: var(--text-2); }
  label { display: grid; gap: var(--s-1); font: var(--type-sub); color: var(--text-2); }
  .link, select { min-height: var(--tap); padding: var(--s-2); border: 1px solid var(--line); border-radius: var(--r-s);
    background: var(--surface-2); color: var(--text); font: var(--type-body); }
</style>
