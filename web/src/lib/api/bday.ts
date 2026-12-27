// The birthday card (server logic/bday.py): its own module so the start bundle doesn't carry it (only its lazy screens and
// Studio's chats import it).
import { call } from './client';
import type { BdayCard, BdayMine, BdayRun, Id } from './types';

export const bdayApi = {
  bday: (): Promise<BdayMine> => call('GET', '/bday'),
  saveBday: (date: string): Promise<BdayMine> => call('PUT', '/bday', { date, consent: true }), // MM-DD; the consent line is over the button
  forgetBday: (): Promise<void> => call('DELETE', '/bday'),
  refuseBday: (): Promise<void> => call('POST', '/bday/no'), // final: never offered again
  bdayFriends: (on: boolean): Promise<BdayMine> => call('PUT', '/bday/friends', { on }),
  bdayTelegram: (): Promise<{ date: string | null }> => call('GET', '/bday/telegram'), // what my Telegram profile shows, to offer
  bdayChat: (chat: number, on: boolean, big: boolean): Promise<BdayMine> => call('PUT', `/bday/chats/${chat}`, { on, big }), // conflict notin, changed
  bdayCards: (post: string): Promise<BdayCard[]> => call('GET', `/bday/cards/${encodeURIComponent(post)}`), // behind a greeting's button; not_found: over
  signBday: (card: Id, wish: number | null, key?: string): Promise<{ wish: number | null; offer: boolean }> => call('POST', '/bday/sign', { card, wish, key }), // null takes it off
  bdayRuns: (): Promise<BdayRun[]> => call('GET', '/bday/run'), // chats of no club that I and our bot run, asked of Telegram now
  runBday: (chat: number, on: boolean): Promise<{ on: boolean }> => call('PUT', `/bday/run/${chat}`, { on }), // conflict rights
  orgBday: (org: Id): Promise<Id[]> => call('GET', `/orgs/${org}/chats/bday`), // which of the club's chats greet
  putOrgBday: (org: Id, chat: Id, on: boolean): Promise<Id[]> => call('PUT', `/orgs/${org}/chats/${chat}/bday`, { on }), // conflict rights, taken
};
