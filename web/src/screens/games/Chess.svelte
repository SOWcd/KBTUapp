<script lang="ts">
  import { onMount } from 'svelte';
  import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
  import Bell from '@lucide/svelte/icons/bell';
  import BellOff from '@lucide/svelte/icons/bell-off';
  import Hourglass from '@lucide/svelte/icons/hourglass';
  import ChessPawn from '@lucide/svelte/icons/chess-pawn';
  import Trophy from '@lucide/svelte/icons/trophy';
  import Users from '@lucide/svelte/icons/users';
  import { ApiErr } from '../../lib/api';
  import { cachedChess, chess, chessAlerts, CHESS_MODES, DEFAULT_CHESS_CONTROL, warmChess, type ChessHistory, type ChessLobby, type ChessMode, type ChessTable, type ChessTheme } from '../../lib/api/chess';
  import { chessError, chessResultLabel, clockLabel, confirmChessConsent, matchView, openChessGame, openChessTournaments } from '../../lib/games/chess';
  import { chessSound } from '../../lib/games/chessSound';
  import { cw } from '../../lib/i18n/chess';
  import { t } from '../../lib/i18n/index.svelte';
  import { data } from '../../lib/state/data.svelte';
  import { loadFriends } from '../../lib/state/lists';
  import { warm } from '../../lib/state/openers';
  import { areaOn, session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { dayMonthShort } from '../../lib/time';
  import { overlays, say, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Row from '../../ui/Row.svelte';
  import Pane from '../../ui/Pane.svelte';
  import ChessPiece from './ChessPiece.svelte';
  import ChessClockPicker from './ChessClockPicker.svelte';
  import ChessSwatch from './ChessSwatch.svelte';

  let { overlay, friendsFirst = false }: { overlay: Overlay; friendsFirst?: boolean } = $props();
  let lobby = $state.raw<ChessLobby>();
  let rankMode = $state<ChessMode>('blitz');
  let tables = $state.raw<Partial<Record<ChessMode, ChessTable & { offset: number }>>>({});
  let rankStatus = $state<Partial<Record<ChessMode, 'loading' | 'error'>>>({});
  const table = $derived(tables[rankMode]);
  let view = $state<'play' | 'friends' | 'rank'>();
  const tab = $derived(view ?? (friendsFirst ? 'friends' : 'play'));
  let top = $derived(overlays.filter((o) => !o.closing).at(-1)?.id === overlay.id);
  let busy = $state(false);
  let looking = $state<boolean>();
  let quickControl = $state(DEFAULT_CHESS_CONTROL);
  let friendControl = $state(DEFAULT_CHESS_CONTROL);
  let friendRanked = $state(false);
  let selectedFriend = $state<number>();
  let selectedTheme = $state<ChessTheme>();
  let history = $state.raw<ChessHistory>();
  let historyOpen = $state(false);
  let historyCursor: number | undefined;
  let historyStatus = $state<'loading' | 'error'>();
  let offline = $state(false);
  let restricted = $state(false);
  let stopped = false;
  let inFlight = false;
  let revision = 0;
  let rankRevision = 0;

  const theme = $derived(selectedTheme ?? lobby?.theme ?? 'sage');
  const searching = $derived(looking ?? !!lobby?.searchUntil);
  const invitations = $derived(lobby?.invites.filter((i) => i.incoming) ?? []);
  const sent = $derived(lobby?.invites.filter((i) => !i.incoming) ?? []);
  const friends = $derived(data.friends?.friends ?? []);

  function apply(next: ChessLobby, auto = true) {
    const prior = lobby;
    lobby = next;
    offline = false;
    if (session.me) session.me.chessInvites = chessAlerts(next).length;
    if (auto && top && prior && next.active && next.active !== prior.active) openChessGame(next.active);
  }

  async function refresh() {
    if (inFlight || busy || !session.me || !top || document.hidden) return;
    inFlight = true;
    const seen = revision;
    try {
      const result = await warmChess(session.me.id);
      if (!stopped && !busy && seen === revision) apply(result);
    } catch (err) {
      if (!stopped) showError(err, false);
    } finally { inFlight = false; }
  }

  async function ranks(mode = rankMode, more = false) {
    const page = tables[mode];
    if (rankStatus[mode] === 'loading' || (more && !page?.more)) return;
    const seen = rankRevision;
    rankStatus[mode] = 'loading';
    try {
      const offset = more && page ? page.offset : 0;
      const next = await chess.standings(mode, offset);
      if (stopped || seen !== rankRevision) return;
      const existing = more && page ? page.rows : [];
      const ids = new Set(existing.map((row) => row.person.id));
      const rows = [...existing, ...next.rows.filter((row) => !ids.has(row.person.id))];
      tables = { ...tables, [mode]: { ...next, rows, offset: offset + next.rows.length } };
      delete rankStatus[mode];
    } catch { if (!stopped && seen === rankRevision) rankStatus[mode] = 'error'; }
  }

  async function loadHistory(before?: number) {
    if (historyStatus === 'loading') return;
    historyCursor = before;
    historyStatus = 'loading';
    try {
      const next = await chess.history(before);
      if (stopped) return;
      history = { games: before ? [...(history?.games ?? []), ...next.games] : next.games, next: next.next };
      historyStatus = undefined;
    } catch { if (!stopped) historyStatus = 'error'; }
  }

  function openRank(mode = rankMode) {
    rankMode = mode;
    view = 'rank';
    void ranks(mode);
  }

  onMount(() => {
    warm(matchView);
    if (session.me) lobby = cachedChess(session.me.id);
    if (!data.friends) void loadFriends();
    void refresh();
    void ranks();
    // every second only while an opponent may come any moment (the search, my own challenge out); else every five
    let timer: ReturnType<typeof setTimeout>;
    const tick = () => { timer = setTimeout(() => { void refresh(); tick(); }, lobby?.searchUntil || lobby?.invites.some((i) => !i.incoming) ? 1000 : 5000); };
    tick();
    const visible = () => { if (!document.hidden) void refresh(); };
    document.addEventListener('visibilitychange', visible);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', visible);
    };
  });

  function showError(err: unknown, action = true) {
    if (err instanceof ApiErr && err.code === 'need_student') { restricted = true; return; }
    if (action) { say(chessError(err), 'warning_3d'); haptic.error(); }
    else offline = true;
  }

  async function perform(work: () => Promise<ChessLobby>, enroll = true) {
    if (busy || stopped || restricted) return;
    busy = true;
    revision++;
    chessSound.unlock();
    try {
      const before = lobby ?? await chess.lobby();
      if (enroll && !before.enrolled) {
        if (!(await confirmChessConsent(before.consent, () => !stopped && !overlay.closing))) return;
        lobby = { ...before, enrolled: true };
      }
      const next = await work();
      if (!stopped && !overlay.closing) apply(next);
    } catch (err) { if (!stopped) showError(err); }
    finally { busy = false; looking = undefined; }
  }

  function queue(on: boolean) {
    if (busy) return;
    if (lobby?.enrolled || !on) looking = on;
    void perform(() => {
      looking = on;
      return chess.queue(on, quickControl);
    }, on);
  }

  function toggleMute(uid: number, muted: boolean) {
    const before = lobby;
    if (!before || busy) return;
    const previous = before.muted ?? [];
    lobby = { ...before, muted: muted ? [...previous, uid] : previous.filter((id) => id !== uid) };
    void perform(async () => {
      try { return await chess.mute(uid, muted); }
      catch (error) { lobby = before; throw error; }
    }, false);
  }

  function chooseTheme(choice: ChessTheme) {
    if (busy || choice === theme) return;
    selectedTheme = choice;
    haptic.tap();
    void perform(() => chess.theme(choice)).finally(() => { selectedTheme = undefined; });
  }

  async function leave() {
    if (busy || !lobby?.enrolled) return;
    busy = true;
    revision++;
    try {
      const ok = await sheets.ask({ title: cw('leave'), text: cw('leaveText'), ok: cw('leave'), cancel: t('common.cancel'), danger: true });
      if (ok && !stopped) {
        await chess.withdraw();
        rankRevision++;
        tables = {};
        rankStatus = {};
        apply(await chess.lobby(), false);
        void ranks();
      }
    } catch (err) { if (!stopped) showError(err); }
    finally { busy = false; }
  }
</script>

<Pane {overlay} title={cw('title')} icon={ChessPawn} bare>
  <div class="hall">
    <header class="cover" data-chess-theme={theme}>
      <div class="pattern"></div>
      <div class="pawn"><ChessPiece type="p" color="w" /></div>
      <div class="coverText">
        <h1>{cw('title')}</h1>
        <p>{cw('players')}</p>
      </div>
    </header>
    {#if !restricted && areaOn('chessTournaments')}
      <Button full kind="secondary" size="m" onclick={() => void openChessTournaments()}>
        {#snippet icon()}<Trophy size={18} />{/snippet}{cw('tournaments')}
      </Button>
    {/if}
    {#if restricted}
      <p class="note">{cw('students')}</p>
    {:else}
      <nav aria-label={cw('title')} class="views">
        <Button full kind="plain" size="m" on={tab === 'play'} onclick={() => (view = 'play')}>
          {#snippet icon()}<ChessPawn size={17} />{/snippet}{cw('play')}
        </Button>
        <Button full kind="plain" size="m" on={tab === 'friends'} onclick={() => (view = 'friends')}>
          {#snippet icon()}<Users size={17} />{/snippet}{t('page.friends')}{#if invitations.length} <span class="count">{invitations.length}</span>{/if}
        </Button>
        <Button full kind="plain" size="m" on={tab === 'rank'} onclick={() => openRank()}>
          {#snippet icon()}<Trophy size={17} />{/snippet}{cw('rank')}
        </Button>
      </nav>
      {#if offline}<p class="note" role="status">{cw('reconnect')}</p>{/if}
      {#if tab === 'play'}
        <section class="playCard surface">
          <div class="lead">
            <div>
              <h2>{cw(searching ? 'searching' : 'rated')}</h2>
              <p>{clockLabel(searching ? lobby?.searchControl ?? quickControl : quickControl)}</p>
            </div>
            <span class="pace" aria-hidden="true">{#if searching}<Hourglass size={29} strokeWidth={1.55} />{:else}{quickControl}{/if}</span>
          </div>
          {#if lobby?.active}
            <Button full kind="primary" size="l" onclick={() => lobby?.active && openChessGame(lobby.active)}>{cw('resume')}</Button>
          {:else if searching}
            <Button full kind="secondary" size="l" disabled={busy} onclick={() => queue(false)}>{cw('stop')}</Button>
          {:else}
            {#if lobby?.controls?.length}<ChessClockPicker controls={lobby.controls} bind:control={quickControl} disabled={busy} />{/if}
            <Button full kind="primary" size="l" loading={busy} onclick={() => queue(true)}>
              {#snippet icon()}<ChessPawn size={18} />{/snippet}{cw('quick')}
            </Button>
          {/if}
        </section>

        {#if invitations.length}
          <button class="shortcut surface" type="button" onclick={() => (view = 'friends')}>
            <Users size={20} /><span>{cw('invites')}</span><b>{invitations.length}</b><ArrowUpRight size={18} />
          </button>
        {/if}
        <section class="score surface">
          <h2>{cw('elo')}</h2>
          <div class="scoreList">
            {#each CHESS_MODES as mode (mode)}
              <button type="button" onclick={() => openRank(mode)}>
                <span>{cw(mode)}</span>
                <strong>{lobby?.ratings[mode].rating ?? 800}</strong>
                <small>{cw('played', { n: lobby?.ratings[mode].played ?? 0 })}</small>
              </button>
            {/each}
          </div>
        </section>
        {#if lobby?.themes?.length}
          <section class="themes surface">
            <h2>{cw('boardTheme')}</h2>
            <p>{cw('shareTheme')}</p>
            <div class="themeList">
              {#each lobby.themes as choice (choice)}
                <button type="button" aria-pressed={choice === theme} disabled={busy}
                  onclick={() => chooseTheme(choice)}>
                  <ChessSwatch theme={choice} />
                  <span>{cw(choice)}</span>
                </button>
              {/each}
            </div>
          </section>
        {/if}
        {#if lobby?.latest}
          <button class="shortcut surface" type="button" onclick={() => lobby?.latest && openChessGame(lobby.latest)}>
            <ChessPawn size={19} /><span>{cw('last')}</span><ArrowUpRight size={18} />
          </button>
        {/if}
        {#if lobby?.enrolled}
          <button class="shortcut surface" type="button" aria-expanded={historyOpen} onclick={() => {
            historyOpen = !historyOpen;
            if (historyOpen) void loadHistory();
          }}>
            <Hourglass size={19} /><span>{cw('gameHistory')}</span><ArrowUpRight size={18} />
          </button>
          {#if historyOpen}
            <section class="group surface" aria-label={cw('gameHistory')}>
              {#each history?.games ?? [] as game (game.id)}
                <button class="shortcut historyRow" type="button" onclick={() => openChessGame(game.id)}>
                  <Avatar person={game.opponent} size={32} tappable={false} />
                  <span><strong>{game.opponent.name}</strong><small>{dayMonthShort(game.endedAt)} · {clockLabel(game.control)}</small></span>
                  <small>{chessResultLabel(game)}</small>
                </button>
              {/each}
              {#if historyStatus === 'error'}
                <Button full kind="secondary" size="m" onclick={() => void loadHistory(historyCursor)}>{t('common.retry')}</Button>
              {:else if history?.next}
                <Button full kind="secondary" size="m" loading={historyStatus === 'loading'}
                  onclick={() => void loadHistory(history?.next ?? undefined)}>{cw('more')}</Button>
              {:else if historyStatus === 'loading'}
                <p role="status">{t('web.loading')}</p>
              {:else if history && !history.games.length}
                <p>{cw('noHistory')}</p>
              {/if}
            </section>
          {/if}
        {/if}
        {#if lobby?.enrolled}
          <Button full kind="plain" size="m" on={lobby.gameAlerts} disabled={busy}
            onclick={() => void perform(async () => { await chess.setGameAlerts(!lobby?.gameAlerts); return chess.lobby(); }, false)}>
            {#snippet icon()}<Bell size={17} />{/snippet}{cw(lobby.gameAlerts ? 'gameAlertsOn' : 'gameAlertsOff')}
          </Button>
          <div class="leave"><Button kind="plain" size="m" disabled={busy} onclick={() => void leave()}>{cw('leave')}</Button></div>
        {/if}
      {:else if tab === 'friends'}
        {#if lobby?.active}<Button full kind="primary" size="l" onclick={() => lobby?.active && openChessGame(lobby.active)}>{cw('resume')}</Button>{/if}
        {#if lobby?.invites.length}
          <section class="group surface">
            <h2>{cw('invites')}</h2>
            {#each lobby.invites as i (i.id)}
              <div class="invite">
                <div class="person">
                  <Avatar person={i.person} size={38} tappable={false} />
                  <span><strong>{i.person.name}</strong><small>{cw(i.ranked ? 'ratedGame' : 'casual')} · {clockLabel(i.control)}</small></span>
                </div>
                <div class="answer">
                  {#if i.incoming}
                    <Button size="m" kind="plain" disabled={busy} onclick={() => void perform(() => chess.answer(i.id, 'decline'), false)}>{cw('decline')}</Button>
                    <Button size="m" kind="primary" disabled={busy || !!lobby?.active} onclick={() => void perform(() => chess.answer(i.id, 'accept'))}>{cw('accept')}</Button>
                  {:else}
                    <Button size="m" kind="plain" disabled={busy} onclick={() => void perform(() => chess.answer(i.id, 'cancel'), false)}>{cw('cancel')}</Button>
                  {/if}
                </div>
              </div>
            {/each}
          </section>
        {/if}
        <section class="group surface">
          <h2>{cw('friends')}</h2>
          {#each friends as { person } (person.id)}
            {@const invited = sent.some((i) => i.person.id === person.id)}
            {@const incoming = invitations.some((i) => i.person.id === person.id)}
            {@const muted = lobby?.muted?.includes(person.id) ?? false}
            <div class="row">
              <div class="person"><Avatar {person} size={36} tappable={false} /><strong>{person.name}</strong></div>
              <IconButton icon={muted ? BellOff : Bell} kind="plain" size="s" on={muted} disabled={busy || !lobby}
                label={cw(muted ? 'unmuteInvites' : 'muteInvites', { name: person.name })}
                onclick={() => toggleMute(person.id, !muted)} />
              <Button kind="plain" size="m" disabled={busy || invited || incoming || !!lobby?.active}
                onclick={() => {
                  selectedFriend = selectedFriend === person.id ? undefined : person.id;
                  friendControl = quickControl;
                  friendRanked = false;
                }}>{cw(invited ? 'sent' : incoming ? 'invited' : 'challenge')}</Button>
            </div>
            {#if selectedFriend === person.id && lobby?.controls?.length && !invited && !incoming && !lobby.active}
              <div class="challengeClock">
                <ChessClockPicker controls={lobby.controls} custom bind:control={friendControl} disabled={busy} />
                <Row title={cw('ratedGame')} accessory="switch" checked={friendRanked} disabled={busy}
                  onchange={(value) => (friendRanked = value)} />
                <Button full kind="primary" size="l" disabled={busy || !friendControl} onclick={() => void perform(async () => {
                  const next = await chess.invite(person.id, friendControl, friendRanked);
                  selectedFriend = undefined;
                  return next;
                })}>{cw('sendChallenge')}</Button>
              </div>
            {/if}
          {:else}
            <p class="note">{data.friends ? cw('noFriends') : t('web.loading')}</p>
          {/each}
        </section>
      {:else}
        <section class="group surface">
          <h2>{cw('leaderboard')}{#if table?.place}<small>{cw('place', { n: table.place })}</small>{/if}</h2>
          <div class="rankModes views" role="group" aria-label={cw('leaderboard')}>
            {#each CHESS_MODES as mode (mode)}
              <Button full kind="plain" size="m" on={rankMode === mode} onclick={() => openRank(mode)}>{cw(mode)}</Button>
            {/each}
          </div>
          {#if table}
            {#each table.rows as rank (rank.person.id)}
              <div class={['row rank', { mine: rank.person.id === session.me?.id }]}>
                <span class="place">{rank.place}</span>
                <div class="person">
                  <Avatar person={rank.person} size={38} tappable={false} />
                  <span><strong>{rank.person.name}</strong><small>{cw('played', { n: rank.played })}</small></span>
                </div>
                <b class="rating">{rank.rating}</b>
              </div>
            {:else}
              <p class="note">{cw('empty')}</p>
            {/each}
            {#if table.more}
              <div class="more"><Button kind="secondary" full size="m" loading={rankStatus[rankMode] === 'loading'} onclick={() => void ranks(rankMode, true)}>{cw('more')}</Button></div>
            {/if}
          {:else if rankStatus[rankMode] === 'error'}
            <div class="more"><Button kind="secondary" full size="m" onclick={() => void ranks()}>{t('me.retry')}</Button></div>
          {:else}<p class="note" role="status">{t('web.loading')}</p>{/if}
        </section>
      {/if}
    {/if}
  </div>
</Pane>

<style>
  .hall { width: min(100%, 490px); margin-inline: auto; display: grid; gap: var(--s-3); }
  .cover { height: 142px; padding: var(--s-5); border-radius: var(--r-group); overflow: hidden;
    background: var(--chess-cover); color: var(--chess-cover-text); display: flex; align-items: end; position: relative; isolation: isolate; }
  .pattern { position: absolute; width: 220px; height: 220px; right: -24px; top: -23px; transform: rotate(-13deg);
    background: repeating-conic-gradient(var(--chess-dark) 0 25%, transparent 0 50%) 50% / 64px 64px; opacity: .32;
    mask-image: linear-gradient(to right, transparent, black 65%); }
  .pawn { width: 137px; height: 137px; position: absolute; right: var(--s-3); bottom: var(--s-1);
    filter: drop-shadow(0 8px 12px var(--chess-black-edge)); }
  .coverText { position: relative; max-width: 59%; }
  .cover h1 { margin: 0; font: var(--type-title); letter-spacing: var(--track-title); }
  .cover p { color: var(--chess-cover-muted); margin-top: var(--s-1); }
  .views { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); border-radius: var(--r-l); background: var(--surface); box-shadow: var(--elev-1); padding: 2px; }
  .views :global(button) { min-width: 0; line-height: 1.12; text-wrap: balance; color: var(--text-2); }
  .views :global(button[aria-pressed=true]) { color: var(--text); }
  .count { font-variant-numeric: tabular-nums; }
  .playCard, .score, .group, .shortcut, .themes { border-radius: var(--r-group); }
  .playCard, .score, .themes { padding: var(--s-4); }
  .playCard :global(.btn.k-primary), .challengeClock :global(.btn.k-primary) {
    background: var(--chess-action); color: var(--chess-cover-text);
  }
  .playCard { display: grid; gap: var(--s-4); }
  .lead { display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); }
  h2 { margin: 0; font: var(--type-heading); letter-spacing: var(--track-heading); }
  p { margin: 0; font: var(--type-sub); color: var(--text-2); }
  .lead p { margin-top: var(--s-1); }
  .pace, .score strong { font: var(--type-title); font-variant-numeric: tabular-nums; white-space: nowrap; }
  .pace { color: var(--text-2); }
  .score h2 { font: var(--type-body); font-weight: 700; }
  .scoreList { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--s-2); margin-top: var(--s-3); }
  .scoreList button { display: grid; justify-items: center; gap: var(--s-1); min-height: var(--tap);
    padding: var(--s-2) var(--s-1); border: 1px solid var(--line); border-radius: var(--r-s);
    background: var(--surface-2); color: var(--text); font: var(--type-sub); text-align: center; }
  .scoreList small { font: var(--type-cap); color: var(--text-2); }
  .themes h2 { font: var(--type-body); font-weight: 700; }
  .themes p { margin-top: var(--s-1); }
  .themeList { display: flex; gap: var(--s-2); margin-top: var(--s-3); }
  .themeList button {
    min-height: var(--tap); flex: 1; min-width: 0; display: grid; justify-items: center; align-content: center; gap: var(--s-1);
    padding: var(--s-2) var(--s-1); border: 1px solid var(--line); border-radius: var(--r-s);
    background: var(--surface-2); color: var(--text-2); font: var(--type-cap); overflow-wrap: anywhere;
  }
  .themeList button[aria-pressed=true] { border-color: var(--text-2); color: var(--text); }
  .shortcut { width: 100%; color: var(--text); display: flex; align-items: center; gap: var(--s-3);
    min-height: var(--ctl-l); padding: var(--s-2) var(--s-4); border: 0; text-align: left; font: var(--type-body); }
  .shortcut span { flex: 1; }
  .historyRow { padding-inline: 0; background: none; border-radius: 0; }
  .historyRow + .historyRow { border-top: 1px solid var(--line); }
  .historyRow span { display: grid; min-width: 0; }
  .historyRow strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .shortcut :global(svg), .group small { color: var(--text-2); }
  .group { padding: var(--s-4) var(--s-4) var(--s-2); }
  .group h2 { display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: var(--s-2); padding-bottom: var(--s-2); }
  .group h2 small { font: var(--type-cap); }
  .rankModes { margin-bottom: var(--s-2); background: var(--surface-2); box-shadow: none; }
  .row, .person, .answer { display: flex; align-items: center; gap: var(--s-2); }
  .row, .invite { min-height: var(--row-h2); padding: var(--s-2) 0; border-top: 1px solid var(--line); }
  .person { flex: 1; min-width: 0; }
  .person > span { display: grid; min-width: 0; }
  .person strong { font: var(--type-body); font-weight: 700; white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }
  .person small, .place { font: var(--type-cap); }
  .challengeClock { display: grid; gap: var(--s-3); padding-block: var(--s-2) var(--s-3); }
  .answer { justify-content: flex-end; flex-wrap: wrap; }
  .place { min-width: 3ch; text-align: center; color: var(--text-2); }
  .rating { font: var(--type-heading); font-variant-numeric: tabular-nums; }
  .mine .rating { color: var(--success-text); }
  .more { padding: var(--s-2) 0; }
  .leave { display: flex; justify-content: center; }
  .note { padding: var(--s-2) 0; }
  @media (max-width: 375px) { .views :global(.ic) { display: none; } }
</style>
