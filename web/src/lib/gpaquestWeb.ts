// The only continuation we keep is this game's request, never a destination from the link.
export const GQ_PATH = /^\/gpaquest\/?$/;
export const GQ_ORIGIN = 'https://gpaquest.web.app';
export const BOT_LOGIN = 'kb-bot-login';
export const BOT_AGE = 120_000, BOT_RETRY = 60_000; // server web_auth.BOT_AGE / BOT_RETRY
const STATE = /^[A-Za-z0-9_-]{16,128}$/;
const CHALLENGE = /^[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]$/;

export type GameRequest = { state: string; code_challenge: string; code_challenge_method: 'S256' };

export function gameRequest(query: string): GameRequest | null {
  const p = new URLSearchParams(query);
  const [state, extraState] = p.getAll('state');
  const [code_challenge, extraChallenge] = p.getAll('code_challenge');
  const method = p.getAll('code_challenge_method');
  if (!state || extraState !== undefined || !STATE.test(state) || !code_challenge || extraChallenge !== undefined
      || !CHALLENGE.test(code_challenge) || method.length !== 1 || method[0] !== 'S256') return null;
  return { state, code_challenge, code_challenge_method: 'S256' };
}

// The legacy Telegram callback can open a new tab at /. Resume only the game request of that exact login.
export function resumeBotGame(): boolean {
  if (location.pathname !== '/') return false;
  const nonce = new URLSearchParams(location.hash.slice(1)).get('bot_login');
  if (!nonce || !/^[0-9a-f]{32}$/.test(nonce)) return false;
  try {
    const kept = JSON.parse(localStorage.getItem(BOT_LOGIN) ?? 'null');
    const now = Date.now();
    if (kept?.nonce !== nonce || typeof kept.until !== 'number' || kept.until + BOT_RETRY <= now
        || kept.until > now + BOT_AGE || typeof kept.game !== 'string') return false;
    const game = gameRequest(kept.game);
    if (!game) return false;
    location.replace(`/gpaquest?${new URLSearchParams(game)}#bot_login=${nonce}`);
    return true;
  } catch { return false; }
}

export function rejectedGame(query: string): void {
  const states = new URLSearchParams(query).getAll('state');
  gameReturn(states.length === 1 ? states[0] : '', { error: 'unavailable' });
}

export function gameReturn(state: string, result: { code: string } | { error: 'denied' | 'unavailable' }): void {
  const p = new URLSearchParams('code' in result ? { kbtu_code: result.code } : { kbtu_error: result.error });
  if (STATE.test(state)) p.set('kbtu_state', state);
  location.replace(`${GQ_ORIGIN}/?${p}`);
}
