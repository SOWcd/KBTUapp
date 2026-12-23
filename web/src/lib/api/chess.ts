import { call } from './client';
import type { Id, PersonRef } from './types';

export const DEFAULT_CHESS_CONTROL = '5+3';
export const CHESS_MODES = ['bullet', 'blitz', 'rapid'] as const;
export type ChessMode = (typeof CHESS_MODES)[number];
export type ChessSide = 'w' | 'b';
export type ChessTheme = 'sage' | 'slate' | 'larpers';
type ChessPerson = Pick<PersonRef, 'id' | 'name' | 'avatar'>;
type ChessInvite = { id: Id; person: ChessPerson; incoming: boolean; control: string; ranked: boolean; viaSearch: boolean };
export type ChessChallenges = { invites: ChessInvite[]; consent: string; enrolled: boolean };
export type ChessLobby = {
  consent: string; enrolled: boolean; ratings: Record<ChessMode, { rating: number; played: number }>; searchUntil: number | null;
  gameAlerts: boolean; active: Id | null; latest: Id | null; invites: ChessInvite[]; muted: Id[];
  theme: ChessTheme; themes: ChessTheme[]; controls: string[]; searchControl: string | null;
};
type ChessRank = { person: ChessPerson; rating: number; played: number; place: number };
export type ChessTable = { rows: ChessRank[]; more: boolean; place: number | null };
type ChessReason = 'mate' | 'flag' | 'resign' | 'stalemate' | 'material' | 'repetition' | 'fifty' |
  'agreement' | 'flag_draw' | 'no_start' | 'unavailable';
export type ChessGame = {
  id: Id; version: number; fen: string; side: ChessSide; white: ChessPerson; black: ChessPerson;
  whiteRating: number | null; blackRating: number | null; ranked: boolean; whiteMs: number; blackMs: number;
  startedAt: number; control: string; theme: ChessTheme; opponentTheme: ChessTheme;
  now: number; deadline: number; drawBy: ChessSide | null; result: ChessSide | 'draw' | 'aborted' | null;
  spectator?: boolean; tournament?: boolean; reason: ChessReason | null; delta: number | null; moves: string[];
};
export type ChessHistory = {
  games: { id: Id; opponent: ChessPerson; result: NonNullable<ChessGame['result']>; side: ChessSide;
    endedAt: number; control: string }[]; next: Id | null;
};
export type ChessAction = 'move' | 'resign' | 'draw' | 'decline';

export const chess = {
  lobby: () => call<ChessLobby>('GET', '/chess'),
  history: (before?: Id) => call<ChessHistory>('GET', `/chess/history${before ? `?before=${before}` : ''}`),
  challenges: () => call<ChessChallenges>('GET', '/chess/challenges'),
  standings: (mode: ChessMode, offset = 0) => call<ChessTable>('GET', `/chess/standings?mode=${mode}&offset=${offset}`),
  enroll: (consent: string) => call<void>('PUT', '/chess/player', { consent }),
  theme: (theme: ChessTheme) => call<ChessLobby>('PUT', '/chess/player/theme', { theme }),
  withdraw: () => call<void>('DELETE', '/chess/player'),
  setGameAlerts: (enabled: boolean) => call<void>('PUT', '/chess/player/game-alerts', { enabled }),
  queue: (search: boolean, control = DEFAULT_CHESS_CONTROL) => call<ChessLobby>('PUT', '/chess/queue', { search, control }),
  invite: (uid: Id, control = DEFAULT_CHESS_CONTROL, ranked = false, username?: string) =>
    call<ChessLobby>('POST', `/chess/invites/${uid}`, { control, ranked, username }),
  mute: (uid: Id, muted: boolean) => call<ChessLobby>('PUT', `/chess/invites/${uid}/mute`, { muted }),
  answer: (id: Id, action: 'accept' | 'decline' | 'cancel') => call<ChessLobby>('POST', `/chess/invites/${id}/${action}`),
  game: (id: Id, version?: number) => call<ChessGame | undefined>('GET', `/chess/games/${id}${version === undefined ? '' : `?v=${version}`}`),
  play: (id: Id, action: ChessAction, version: number, ply: number, move?: string) =>
    call<ChessGame>('POST', `/chess/games/${id}/${action}`, { version, ply, move }),
};

export type TournamentFormat = 'round_robin' | 'knockout';
type TournamentState = 'open' | 'running' | 'finished' | 'cancelled';
type EntryStatus = 'pending' | 'confirmed' | 'declined';
export type TournamentDraft = { name: string; format: TournamentFormat; capacity: number; control: string; legs: number };
type TournamentItem = Pick<TournamentDraft, 'format' | 'name'> & { code: string; state: TournamentState };
export type TournamentGame = { id: Id; leg: number; result: ChessSide | 'draw' | 'void' | null; game: Id | null; white: Id | null;
  black: Id | null; watch: boolean; active: boolean; canReady: boolean; ready: boolean };
export type TournamentMatch = { id: Id; round: number; slot: number; tie: Id | null; a: Id | null; b: Id | null; winner: Id | null;
  done: boolean; score: [number, number]; games: TournamentGame[] };
type TournamentTie = { target: Id; after: Id; players: Id[] };
export type ChessTournament = TournamentItem & Omit<TournamentDraft, 'name' | 'format'> & {
  id: Id; confirmed: number; manage: boolean; mine: EntryStatus | null; consent: string; enrolled: boolean;
  entries: { person: ChessPerson; status: EntryStatus }[]; players: ChessPerson[]; matches: TournamentMatch[];
  ties: { id: Id; target: Id; control: string; legs: number }[]; tieRequests: TournamentTie[];
  standings: { person: ChessPerson; place: number | null; points: number; wins: number }[];
  winner: Id | null; recordings: number; expiresAt: number;
};
const tournamentsPath = '/chess/tournaments';
export const chessTournaments = {
  list: () => call<{ canCreate: boolean; items: TournamentItem[] }>('GET', tournamentsPath),
  create: (draft: TournamentDraft) => call<ChessTournament>('POST', tournamentsPath, draft),
  detail: (code: string) => call<ChessTournament>('GET', `${tournamentsPath}/${code}`),
  apply: (code: string, consent: string) => call<ChessTournament>('PUT', `${tournamentsPath}/${code}/application`, { consent }),
  withdraw: (code: string) => call<ChessTournament>('DELETE', `${tournamentsPath}/${code}/application`),
  decide: (code: string, uid: Id, accept: boolean) =>
    call<ChessTournament>('PUT', `${tournamentsPath}/${code}/applications/${uid}`, { accept }),
  clearArchive: (code: string) => call<ChessTournament>('DELETE', `${tournamentsPath}/${code}/archive`),
  start: (code: string) => call<ChessTournament>('POST', `${tournamentsPath}/${code}/start`),
  tie: (code: string, { target, after }: TournamentTie) =>
    call<{ tie: Id; tournament: ChessTournament }>('POST', `${tournamentsPath}/${code}/tie-break`, { target, after }),
  ready: (code: string, id: Id, watch: boolean) =>
    call<{ game: Id | null }>('PUT', `${tournamentsPath}/${code}/games/${id}/ready`, { watch }),
};

/** A leg I was waiting on (ready) that the other player's ready has just started: the waiting phone opens it too, or
 *  its first-move clock runs out unseen (a tournament game is not aborted, it is lost on time). */
export function startedLeg(before: ChessTournament | undefined, after: ChessTournament): Id | null {
  const waiting = new Set(before?.matches.flatMap((m) => m.games.filter((g) => g.ready && !g.game).map((g) => g.id)));
  return after.matches.flatMap((m) => m.games).find((g) => waiting.has(g.id) && g.active && !g.watch)?.game ?? null;
}

export const chessAlerts = (lobby: ChessLobby) => lobby.invites.filter((i) => i.incoming && !lobby.muted?.includes(i.person.id));

let warmed: { owner: Id; at: number; data?: ChessLobby; request?: Promise<ChessLobby> } | undefined;
export const cachedChess = (owner: Id) => warmed?.owner === owner && Date.now() - warmed.at < 15_000 ? warmed.data : undefined;

export function warmChess(owner: Id): Promise<ChessLobby> {
  if (warmed?.owner === owner && warmed.request) return warmed.request;
  const entry = { owner, at: Date.now() } as NonNullable<typeof warmed>;
  warmed = entry;
  return entry.request = chess.lobby().then((data) => { entry.data = data; return data; }).finally(() => { entry.request = undefined; });
}
