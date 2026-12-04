import { call } from './client';
import type { Id, PersonRef } from './types';

export const DEFAULT_CHESS_CONTROL = '5+3';
export const CHESS_MODES = ['bullet', 'blitz', 'rapid'] as const;
export type ChessMode = (typeof CHESS_MODES)[number];
export type ChessSide = 'w' | 'b';
export type ChessTheme = 'sage' | 'slate' | 'larpers';
export type ChessPerson = Pick<PersonRef, 'id' | 'name' | 'avatar'>;
export type ChessInvite = { id: Id; person: ChessPerson; incoming: boolean; control: string; ranked: boolean; viaSearch: boolean };
export type ChessChallenges = { invites: ChessInvite[]; consent: string; enrolled: boolean };
export type ChessLobby = {
  consent: string; enrolled: boolean; ratings: Record<ChessMode, { rating: number; played: number }>; searchUntil: number | null;
  active: Id | null; latest: Id | null; invites: ChessInvite[]; muted: Id[];
  theme: ChessTheme; themes: ChessTheme[]; controls: string[]; searchControl: string | null;
};
export type ChessRank = { person: ChessPerson; rating: number; played: number; place: number };
export type ChessTable = { rows: ChessRank[]; more: boolean; place: number | null };
export type ChessReason = 'mate' | 'flag' | 'resign' | 'stalemate' | 'material' | 'repetition' | 'fifty' |
  'agreement' | 'flag_draw' | 'no_start' | 'unavailable';
export type ChessGame = {
  id: Id; version: number; fen: string; side: ChessSide; white: ChessPerson; black: ChessPerson;
  whiteRating: number; blackRating: number; ranked: boolean; whiteMs: number; blackMs: number;
  startedAt: number; control: string; theme: ChessTheme; opponentTheme: ChessTheme;
  now: number; deadline: number; drawBy: ChessSide | null; result: ChessSide | 'draw' | 'aborted' | null;
  reason: ChessReason | null; delta: number | null; moves: string[];
};
export type ChessAction = 'move' | 'resign' | 'draw' | 'decline';

export const chess = {
  lobby: () => call<ChessLobby>('GET', '/chess'),
  challenges: () => call<ChessChallenges>('GET', '/chess/challenges'),
  standings: (mode: ChessMode, offset = 0) => call<ChessTable>('GET', `/chess/standings?mode=${mode}&offset=${offset}`),
  enroll: (consent: string) => call<void>('PUT', '/chess/player', { consent }),
  theme: (theme: ChessTheme) => call<ChessLobby>('PUT', '/chess/player/theme', { theme }),
  withdraw: () => call<void>('DELETE', '/chess/player'),
  queue: (search: boolean, control = DEFAULT_CHESS_CONTROL) => call<ChessLobby>('PUT', '/chess/queue', { search, control }),
  invite: (uid: Id, control = DEFAULT_CHESS_CONTROL, ranked = false, username?: string) =>
    call<ChessLobby>('POST', `/chess/invites/${uid}`, { control, ranked, username }),
  mute: (uid: Id, muted: boolean) => call<ChessLobby>('PUT', `/chess/invites/${uid}/mute`, { muted }),
  answer: (id: Id, action: 'accept' | 'decline' | 'cancel') => call<ChessLobby>('POST', `/chess/invites/${id}/${action}`),
  game: (id: Id, version?: number) => call<ChessGame | undefined>('GET', `/chess/games/${id}${version === undefined ? '' : `?v=${version}`}`),
  play: (id: Id, action: ChessAction, version: number, ply: number, move?: string) =>
    call<ChessGame>('POST', `/chess/games/${id}/${action}`, { version, ply, move }),
};

export const chessAlerts = (lobby: ChessLobby) => lobby.invites.filter((i) => i.incoming && !lobby.muted?.includes(i.person.id));

let warmed: { owner: Id; at: number; data?: ChessLobby; request?: Promise<ChessLobby> } | undefined;
export const cachedChess = (owner: Id) => warmed?.owner === owner && Date.now() - warmed.at < 15_000 ? warmed.data : undefined;

export function warmChess(owner: Id): Promise<ChessLobby> {
  if (warmed?.owner === owner && warmed.request) return warmed.request;
  const entry = { owner, at: Date.now() } as NonNullable<typeof warmed>;
  warmed = entry;
  return entry.request = chess.lobby().then((data) => { entry.data = data; return data; }).finally(() => { entry.request = undefined; });
}
