import { createHash, randomBytes } from 'node:crypto';
import type { BrowserContext } from '@playwright/test';
import type { Qa } from './fixtures';

export const GAME = 'https://gpaquest.web.app';
export const STATE = 'game-test-state-0001';
export const VERIFIER = 'v'.repeat(43);
const challenge = createHash('sha256').update(VERIFIER).digest('base64url');
export const door = (qa: Qa) => `${qa.url}/gpaquest?${new URLSearchParams({
  state: STATE, code_challenge: challenge, code_challenge_method: 'S256',
})}`;

export async function browserSession(qa: Qa, context: BrowserContext, tgId = 1002): Promise<void> {
  const token = randomBytes(32).toString('hex');
  const digest = createHash('sha256').update(Buffer.from(token, 'hex')).digest('hex');
  qa.sql(`INSERT INTO web_sessions (digest, user_id, created_at, last_used_at)
    SELECT X'${digest}', id, seen_at, seen_at FROM users WHERE tg_id = ${tgId};`);
  await context.addCookies([{ name: '__Host-kb-session', value: token, domain: new URL(qa.url).hostname, path: '/', secure: true, httpOnly: true, sameSite: 'Lax' }]);
  // qa's DOMAIN is the production host: a browser write from 127.0.0.1 carries its origin to pass the server's check.
  // continue() cannot change Origin in Chromium, so the write is sent from Node and its answer handed back.
  await context.route(`${qa.url}/api/**`, async (r) => {
    if (r.request().method() === 'GET') return r.fallback();
    const response = await r.fetch({ headers: { ...await r.request().allHeaders(), origin: 'https://kbtu.sow.kz' } });
    await r.fulfill({ response });
  });
}
