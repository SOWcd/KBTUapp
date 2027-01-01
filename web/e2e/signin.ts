import { createHash } from 'node:crypto';
import type { Qa } from './fixtures';

export const VERIFIER = 'w'.repeat(43);
// the made-up public site (qa.py --signin) with PKCE; GPA Quest with its secret, a nonce and no PKCE (as Firebase asks)
export const signinDoor = (qa: Qa, app: 'notes' | 'gpaquest', extra: Record<string, string> = {}) => `${qa.url}/oauth/authorize?${new URLSearchParams({
  response_type: 'code', scope: 'openid profile', state: 'site state/1+=', ...(app === 'notes'
    ? { client_id: 'notes', redirect_uri: 'https://notes.example/back', code_challenge: createHash('sha256').update(VERIFIER).digest('base64url'), code_challenge_method: 'S256' }
    : { client_id: 'gpaquest', redirect_uri: 'https://gpaquest.firebaseapp.com/__/auth/handler', nonce: 'n-0S6_WzA2Mj' }),
  ...extra,
})}`;
