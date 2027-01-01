// The only continuation we keep is a sign-in request for our own door, never a destination from the link.
// GPA Quest's first door: to be deleted when the game has moved over to SI_PATH.
export const GQ_PATH = /^\/gpaquest\/?$/;
export const SI_PATH = /^\/oauth\/authorize\/?$/; // Sign in with KBTU App (server logic/oidc.py): the server checks its query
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

// A sign-in request open in this tab, kept for its own bot login alone (never one entry for every tab): Telegram's
// legacy callback can open a new tab at /, which goes back to the same door with the same query.
const doorKey = (nonce: string) => `${BOT_LOGIN}:${nonce}`;

export function keepDoor(nonce: string, until: number): void {
  try {
    for (const k of Object.keys(localStorage)) {
      if (k.startsWith(`${BOT_LOGIN}:`) && !(JSON.parse(localStorage.getItem(k) ?? 'null')?.until + BOT_RETRY > Date.now())) localStorage.removeItem(k);
    }
    localStorage.setItem(doorKey(nonce), JSON.stringify({ path: location.pathname, query: location.search.slice(1), until }));
  } catch { /* no storage: this tab's own address still holds the request */ }
}

export function dropDoor(nonce: string | undefined): void {
  try { if (nonce) localStorage.removeItem(doorKey(nonce)); } catch { /* none kept */ }
}

export function resumeBotGame(): boolean {
  if (location.pathname !== '/') return false;
  const nonce = new URLSearchParams(location.hash.slice(1)).get('bot_login');
  if (!nonce || !/^[0-9a-f]{32}$/.test(nonce)) return false;
  try {
    const kept = JSON.parse(localStorage.getItem(doorKey(nonce)) ?? 'null');
    const now = Date.now();
    if (typeof kept?.until !== 'number' || kept.until + BOT_RETRY <= now || kept.until > now + BOT_AGE
        || typeof kept.query !== 'string' || kept.query.length > 8192) return false;
    if (GQ_PATH.test(kept.path)) {
      const game = gameRequest(kept.query);
      if (!game) return false;
      location.replace(`/gpaquest?${new URLSearchParams(game)}#bot_login=${nonce}`);
    } else if (SI_PATH.test(kept.path)) {
      location.replace(`/oauth/authorize?${kept.query}#bot_login=${nonce}`);
    } else return false;
    return true;
  } catch { return false; }
}

export type SigninApp = { id: string; name: string; icon: string; privacy: string; terms: string; profile: boolean; deny: string; fail: string };
export type SigninAccount = { account: number; name: string; agreed: boolean };

export function rejectedGame(query: string): void {
  const states = new URLSearchParams(query).getAll('state');
  gameReturn(states.length === 1 ? states[0] : '', { error: 'unavailable' });
}

export function gameReturn(state: string, result: { code: string } | { error: 'denied' | 'unavailable' }): void {
  const p = new URLSearchParams('code' in result ? { kbtu_code: result.code } : { kbtu_error: result.error });
  if (STATE.test(state)) p.set('kbtu_state', state);
  location.replace(`${GQ_ORIGIN}/?${p}`);
}
