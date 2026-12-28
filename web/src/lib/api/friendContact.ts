import { call } from './client';
import type { Id } from './types';

export type FriendContact = { state: 'ready'; username: string } | { state: 'waiting' | 'unavailable' };
export const friendContact = (id: Id): Promise<FriendContact> => call('POST', `/friends/${id}/contact`);
export const answerContact = (id: Id, yes: boolean): Promise<void> => call('POST', `/friends/contact/${id}/answer`, { yes });
export const takeBackContact = (id: Id): Promise<void> => call('DELETE', `/friends/${id}/contact`);
