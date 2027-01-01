import { call } from './client';
import type { Id, SharedCv } from './types';

export const requestCv = (sender: Id): Promise<SharedCv> => call('GET', `/friends/requests/${sender}/cv`);
export const hideRequestCv = (recipient: Id): Promise<void> => call('DELETE', `/friends/requests/${recipient}/cv`);
