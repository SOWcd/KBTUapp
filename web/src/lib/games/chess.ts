import { ApiErr } from '../api';
import { chess, DEFAULT_CHESS_CONTROL } from '../api/chess';
import { cw } from '../i18n/chess';
import { i18n, t } from '../i18n/index.svelte';
import { lazy } from '../state/openers';
import { sheets } from '../state/sheets';
import { chessSound } from './chessSound';

export const lobbyView = () => import('../../screens/games/Chess.svelte');
export const openChessLobby = (friendsFirst = false) => lazy(lobbyView, { friendsFirst });
export const matchView = () => import('../../screens/games/ChessGame.svelte');

export function openChessGame(id: number): void {
  chessSound.unlock();
  void lazy(matchView, { id }, undefined, id);
}

export async function confirmChessConsent(version: string, active: () => boolean, challenge = false): Promise<boolean> {
  const text = challenge ? `${cw('challengeConsent')} ${cw('consent')}` : cw('consent');
  const ok = await sheets.ask({ title: cw('join'), text, ok: cw('agree'), cancel: t('common.cancel'),
    link: { label: cw('privacy'), url: `${location.origin}/privacy?lang=${i18n.lang}` } });
  if (!ok || !active()) return false;
  await chess.enroll(version);
  return active();
}

export function chessError(error: unknown): string {
  if (error instanceof ApiErr) {
    switch (error.message) {
      case 'chess_playing': return cw('playing');
      case 'chess_incoming': return cw('incoming');
      case 'chess_target': return cw('challengeUnavailable');
    }
    if (error.code === 'need_student') return cw('students');
    if (error.code === 'not_found') return cw('unavailable');
    if (error.code === 'rate_limited') return cw('limit');
  }
  return t('common.error');
}


export function chessClock(control = DEFAULT_CHESS_CONTROL) {
  const [minutes, seconds] = control.split('+').map(Number);
  return { minutes, seconds };
}

export function clockGroup(control?: string) {
  const { minutes, seconds } = chessClock(control);
  const total = minutes * 60 + seconds * 40;
  return total < 180 ? 'bullet' : total < 600 ? 'blitz' : 'rapid';
}

export function clockLabel(control?: string) {
  const { minutes, seconds } = chessClock(control);
  return seconds ? cw('clockIncrement', { n: minutes, s: seconds }) : cw('clockMinutes', { n: minutes });
}
