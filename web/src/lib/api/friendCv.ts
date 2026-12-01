import { call } from './client';
import type { Friendship, Id, PersonRef, SharedCv } from './types';

export const askFriendWithCv = (userId: Id, cv: SharedCv, cvConsent: string): Promise<{ person: PersonRef; friendship: Friendship }> =>
  call('POST', '/friends/requests', { userId, cv, cvConsent });
export const requestCv = (sender: Id): Promise<SharedCv> => call('GET', `/friends/requests/${sender}/cv`);
export const hideRequestCv = (recipient: Id): Promise<void> => call('DELETE', `/friends/requests/${recipient}/cv`);
