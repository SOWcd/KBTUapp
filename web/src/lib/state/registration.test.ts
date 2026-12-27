import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { EventCard } from '../api';

const { register, unregister, decline, event, actions } = vi.hoisted(() => ({
  register: vi.fn(), unregister: vi.fn(), decline: vi.fn(), event: vi.fn(), actions: [] as Promise<void>[],
}));
vi.mock('../api', async () => ({ ApiErr: (await import('../api/errors')).ApiErr, api: { register, unregister, decline, event } }));
vi.mock('./session.svelte', () => ({
  session: { me: { student: {}, memberships: [], canDm: true } }, loadMe: vi.fn(), areaOn: () => true,
  asStudent: (action: () => Promise<void>) => { actions.push(action()); },
}));
vi.mock('./ui.svelte', () => ({ close: vi.fn(), overlays: [], say: vi.fn() }));
vi.mock('../i18n/index.svelte', () => ({ t: (k: string) => k, tn: (k: string) => k, i18n: { lang: 'en' } }));
vi.mock('../tg', () => ({ tg: { initData: '' }, haptic: { tap: vi.fn(), ok: vi.fn(), warn: vi.fn(), error: vi.fn(), soft: vi.fn() } }));
vi.mock('../stats', () => ({ count: vi.fn(), timed: vi.fn() }));
vi.mock('../../ui/burst', () => ({ burst: vi.fn() }));
vi.mock('./sheets', () => ({ sheets: {} }));
vi.mock('../teamConsent', () => ({ TEAM_CONSENT: 'test', teamConsentOk: vi.fn() }));
vi.mock('./staffAccess.svelte', () => ({ onStaffLoss: vi.fn(), staffStill: vi.fn() }));

import { cancelGoing, toggleGoing, declineInvite, paidMeanwhile, refreshHold, rejoinGoing } from './going';
import { data, eventById, eventDetails, goingBusy, goingPending, confirmationPending, retryRegistrationReads, put } from './data.svelte';
import { ApiErr } from '../api/errors';
import { keptTickets, keepTickets, TICKETS } from '../offlineTickets';
import { cancelAccountRequests, recovery } from './recovery';
import { say } from './ui.svelte';

const card = (my: EventCard['my'] = null): EventCard => ({
  id: 1, status: 'published', title: 'Test event', org: { id: 2, slug: 'club', name: 'Club' }, taken: 0, seats: null, price: null, my,
  startsAt: Date.now() / 1000 + 3600, endsAt: null, place: 'Hall', online: false,
}) as EventCard;
const ticket = { status: 'going', ticketCode: 'K7M2', cancelReason: null, holdUntil: null, checkedInAt: null, receipt: 'none' } as const;

const values = new Map<string, string>();
beforeEach(() => {
  vi.useFakeTimers(); vi.resetAllMocks();
  vi.stubGlobal('localStorage', {
    get length() { return values.size; }, key: (i: number) => [...values.keys()][i] ?? null,
    getItem: (k: string) => values.get(k) ?? null, setItem: (k: string, v: string) => { values.set(k, v); },
    removeItem: (k: string) => { values.delete(k); },
  });
  recovery.verify(100, 1); recovery.clear(recovery.scope(), TICKETS);
  data.events = [card()]; data.opened = []; data.offline = false; actions.length = 0;
});
afterEach(async () => {
  cancelAccountRequests(); await Promise.all(actions);
  vi.clearAllTimers(); vi.useRealTimers(); await vi.dynamicImportSettled(); vi.unstubAllGlobals();
});

it('opens an optimistic free registration immediately and keeps it pending until the code arrives', async () => {
  let answer!: (e: EventCard) => void;
  register.mockImplementationOnce(() => new Promise<EventCard>((resolve) => { answer = resolve; }));
  toggleGoing(1);
  await Promise.resolve();
  expect(eventById(1)?.my).toMatchObject({ status: 'going', ticketCode: null });
  expect(goingPending.has(1)).toBe(true);
  expect(goingBusy.has(1)).toBe(false); // the immediate Ticket action stays available
  toggleGoing(1); await Promise.resolve();
  expect(register).toHaveBeenCalledTimes(1);
  expect(unregister).not.toHaveBeenCalled();
  answer(card(ticket));
  await Promise.all(actions);
  expect(goingPending.has(1)).toBe(false);
  expect(eventById(1)?.my?.ticketCode).toBe('K7M2');
});

it.each([false, true])('rolls back a rejected registration without a reconciliation read (card replaced: %s)', async (replaced) => {
  let reject!: (error: Error) => void;
  register.mockImplementationOnce(() => new Promise((_resolve, no) => { reject = no; }));
  toggleGoing(1);
  await Promise.resolve();
  if (replaced) data.events = [{ ...data.events[0] }];
  reject(new ApiErr('conflict'));
  await Promise.all(actions);
  expect(goingPending.has(1)).toBe(false);
  expect(eventById(1)).toMatchObject({ my: null, taken: 0 });
  expect(event).not.toHaveBeenCalled();
});

it.each([false, true])('reconciles a committed write with a lost reply (cancellation: %s)', async (leaving) => {
  let server = card(leaving ? ticket : null);
  data.events = [card(server.my)];
  const write = leaving ? unregister : register;
  write.mockImplementationOnce(async () => {
    server = card(leaving ? { ...ticket, status: 'cancelled' } : ticket);
    throw new ApiErr('unavailable', 'network');
  });
  event.mockImplementationOnce(async () => ({ ...server, description: 'Private event details' }));
  toggleGoing(1);
  await Promise.all(actions);
  expect(event).toHaveBeenCalledWith(1);
  expect(write).toHaveBeenCalledTimes(1);
  expect(eventById(1)?.my).toEqual(server.my);
  expect(eventById(1)).not.toHaveProperty('description');
  expect(goingPending.has(1)).toBe(false);
  expect(confirmationPending(1)).toBe(false);
});

it.each([false, true])('keeps confirmation pending offline and only retries the read (cancellation: %s)', async (leaving) => {
  data.events = [card(leaving ? ticket : null)];
  const confirmed = card(leaving ? { ...ticket, status: 'cancelled' } : ticket);
  const write = leaving ? unregister : register;
  write.mockRejectedValueOnce(new ApiErr('unavailable', 'network'));
  event.mockRejectedValueOnce(new ApiErr('unavailable', 'network')).mockResolvedValueOnce(confirmed);
  toggleGoing(1);
  await vi.waitFor(() => expect(confirmationPending(1)).toBe(true));
  expect(goingPending.has(1)).toBe(true);
  expect(say).toHaveBeenCalledWith('tk.confirmPending', 'pleading_face_3d');
  toggleGoing(1); await Promise.resolve();
  expect(write).toHaveBeenCalledTimes(1);
  retryRegistrationReads(); retryRegistrationReads();
  await Promise.all(actions);
  expect(event).toHaveBeenCalledTimes(2);
  expect(write).toHaveBeenCalledTimes(1);
  expect(eventById(1)?.my).toEqual(confirmed.my);
  expect(goingPending.has(1)).toBe(false);
  expect(confirmationPending(1)).toBe(false);
});

it('applies an authoritative read when the failed request did not commit', async () => {
  register.mockRejectedValueOnce(new ApiErr('unavailable', 'network'));
  event.mockResolvedValueOnce(card());
  toggleGoing(1);
  await Promise.all(actions);
  expect(eventById(1)).toMatchObject({ my: null, taken: 0 });
  expect(goingPending.has(1)).toBe(false);
});

it('stops deferred confirmation when the account ends', async () => {
  register.mockRejectedValueOnce(new ApiErr('unavailable', 'network'));
  event.mockRejectedValueOnce(new ApiErr('unavailable', 'network'));
  toggleGoing(1);
  await vi.waitFor(() => expect(confirmationPending(1)).toBe(true));
  cancelAccountRequests();
  await Promise.all(actions);
  retryRegistrationReads();
  expect(event).toHaveBeenCalledTimes(1);
  expect(goingPending.has(1)).toBe(false);
  expect(confirmationPending(1)).toBe(false);
});

it('keeps a ticket issued through a link immediately offline, and removes it after cancellation', async () => {
  data.events = [{ ...card({ ...ticket, ticketCode: 'ABCD' }), id: 2 }];
  await keepTickets(data.events, false);
  event.mockResolvedValueOnce(card());
  await eventDetails(1); // a shared link before the main event list includes it
  register.mockResolvedValueOnce(card(ticket));
  toggleGoing(1);
  await Promise.all(actions);
  data.offline = true;
  vi.clearAllTimers(); vi.useRealTimers();
  await vi.dynamicImportSettled();
  expect(data.events.map((e) => e.id)).toEqual([2]);
  expect(keptTickets().map((t) => t.code)).toEqual(['ABCD', 'K7M2']);
  await keepTickets([...data.events, ...data.opened], false); // the next idle/background save
  expect(keptTickets().map((t) => t.code)).toEqual(['ABCD', 'K7M2']);
  unregister.mockResolvedValueOnce(card({ ...ticket, status: 'cancelled' }));
  toggleGoing(1);
  await Promise.all(actions); await vi.dynamicImportSettled();
  expect(keptTickets().map((t) => t.code)).toEqual(['ABCD']);
});

it('waits for a new code when rejoining instead of showing the cancelled ticket', async () => {
  const cancelled = { ...ticket, status: 'cancelled' as const, ticketCode: 'OLD1' };
  data.events = [card(cancelled)];
  let answer!: (e: EventCard) => void;
  register.mockImplementationOnce(() => new Promise<EventCard>((resolve) => { answer = resolve; }));
  toggleGoing(1);
  await Promise.resolve();
  expect(goingPending.has(1)).toBe(true);
  expect(eventById(1)?.my).toMatchObject({ status: 'going', ticketCode: null });
  answer(card(ticket));
  await Promise.all(actions);
  expect(eventById(1)?.my?.ticketCode).toBe('K7M2');
  expect(goingPending.has(1)).toBe(false);
});

it('keeps the issued ticket during cancellation and after a failed cancellation', async () => {
  data.events = [card(ticket)];
  let reject!: (error: Error) => void;
  unregister.mockImplementationOnce(() => new Promise((_resolve, no) => { reject = no; }));
  toggleGoing(1);
  await Promise.resolve();
  expect(goingPending.has(1)).toBe(true);
  expect(eventById(1)?.my).toEqual(ticket);
  reject(new ApiErr('conflict'));
  await Promise.all(actions);
  expect(goingPending.has(1)).toBe(false);
  expect(eventById(1)?.my).toEqual(ticket);
  unregister.mockResolvedValueOnce(card({ ...ticket, status: 'cancelled' }));
  toggleGoing(1);
  await Promise.all(actions);
  expect(eventById(1)?.my?.status).toBe('cancelled');
});

it('keeps a meeting ticket when declining fails', async () => {
  data.events = [{ ...card(ticket), meeting: true }];
  decline.mockRejectedValueOnce(new Error('offline'));
  declineInvite(1, 'Cannot attend');
  expect(goingPending.has(1)).toBe(true);
  await Promise.all(actions);
  expect(goingPending.has(1)).toBe(false);
  expect(eventById(1)?.my).toEqual(ticket);
});

it.each(['hold', 'cancelled', 'waitlist', null] as const)('releases a paid seat without registering again when its current status is %s', async (status) => {
  data.events = [{ ...card(status && { ...ticket, status }), price: 1000 }];
  const cancelled = { ...data.events[0], my: { ...ticket, status: 'cancelled' as const } };
  let answer!: (e: EventCard) => void;
  unregister.mockImplementationOnce(() => new Promise<EventCard>((resolve) => { answer = resolve; }));
  cancelGoing(1);
  await Promise.resolve();
  expect(goingPending.has(1)).toBe(true);
  expect(goingBusy.has(1)).toBe(true);
  cancelGoing(1);
  await Promise.resolve();
  expect(unregister).toHaveBeenCalledExactlyOnceWith(1, status ?? undefined);
  expect(register).not.toHaveBeenCalled();
  answer(cancelled);
  await Promise.all(actions);
  expect(eventById(1)?.my?.status).toBe('cancelled');
  expect(goingPending.has(1)).toBe(false);
  expect(goingBusy.has(1)).toBe(false);
});

it('a receipt whose reply was lost, or its resend refused as closed, finds the ticket it made', async () => {
  event.mockResolvedValue(card({ ...ticket, receipt: 'accepted' }));
  expect(await paidMeanwhile(1, new ApiErr('unavailable', 'network'))).toMatchObject({ my: { status: 'going' } });
  expect(await paidMeanwhile(1, new ApiErr('closed'))).toMatchObject({ my: { status: 'going' } });
  expect(event).toHaveBeenCalledTimes(2);
  // a real refusal is not re-read; a seat still on hold (or the read failing too) is no ticket
  expect(await paidMeanwhile(1, new ApiErr('bad_input', 'not_receipt'))).toBeNull();
  expect(event).toHaveBeenCalledTimes(2);
  event.mockResolvedValueOnce(card({ ...ticket, status: 'hold' }));
  expect(await paidMeanwhile(1, new ApiErr('closed'))).toBeNull();
  event.mockResolvedValueOnce({ ...card({ ...ticket, receipt: 'none' }), guestList: true });
  expect(await paidMeanwhile(1, new ApiErr('closed'))).toBeNull();
  event.mockRejectedValueOnce(new ApiErr('unavailable', 'network'));
  expect(await paidMeanwhile(1, new ApiErr('unavailable', 'network'))).toBeNull();
});

it('refreshes an expired hold and rejoins through registration without cancelling again', async () => {
  const held = { ...card({ ...ticket, status: 'hold', holdUntil: Date.now() / 1000 - 1 }), price: 1000 };
  data.events = [held];
  event.mockResolvedValueOnce({ ...held, my: { ...ticket, status: 'cancelled', cancelReason: 'hold_expired' } });
  await refreshHold(1);
  expect(event).toHaveBeenCalledExactlyOnceWith(1);
  expect(eventById(1)?.my?.status).toBe('cancelled');
  const next = { ...held, my: { ...held.my!, holdUntil: Date.now() / 1000 + 1800 } };
  register.mockResolvedValueOnce(next);
  const pay = vi.fn();
  rejoinGoing(1, pay);
  await Promise.all(actions);
  expect(unregister).not.toHaveBeenCalled();
  expect(register).toHaveBeenCalledTimes(1);
  expect(pay).toHaveBeenCalledExactlyOnceWith(next);
  expect(eventById(1)?.my?.holdUntil).toBe(next.my.holdUntil);
});

it('keeps uploading available when the phone deadline passed but the server still holds the seat', async () => {
  const held = { ...card({ ...ticket, status: 'hold', holdUntil: Date.now() / 1000 - 1 }), price: 1000 };
  data.events = [held];
  event.mockResolvedValueOnce(held);
  await refreshHold(1);
  expect(eventById(1)?.my?.status).toBe('hold');
  rejoinGoing(1);
  await Promise.all(actions);
  expect(unregister).not.toHaveBeenCalled();
  expect(register).not.toHaveBeenCalled();
});

it.each(['receipt', 'account', 'upload'] as const)('discards a deadline read overtaken by %s', async (change) => {
  data.events = [card({ ...ticket, status: 'hold' })];
  let answer!: (card: EventCard) => void, current = true;
  event.mockImplementationOnce(() => new Promise<EventCard>((resolve) => { answer = resolve; }));
  const pending = refreshHold(1, () => current);
  if (change === 'receipt') put(card(ticket));
  else if (change === 'account') cancelAccountRequests();
  else current = false;
  answer(card({ ...ticket, status: 'cancelled' }));
  expect(await pending).toBeNull();
  expect(eventById(1)?.my?.status).toBe(change === 'receipt' ? 'going' : 'hold');
});

it.each(['going', 'hold'] as const)('takes the ticket the bot accepted though the list landed first saying %s', async (status) => {
  data.events = [card({ ...ticket, status: 'hold' })];
  let answer!: (card: EventCard) => void;
  event.mockImplementationOnce(() => new Promise<EventCard>((resolve) => { answer = resolve; }));
  const pending = refreshHold(1);
  data.events = [card({ ...ticket, status })]; // a list refresh: every card new
  answer(card({ ...ticket, receipt: 'accepted' }));
  expect((await pending)?.my?.status).toBe('going');
  expect(eventById(1)?.my?.status).toBe('going');
});

it('keeps a seat released while the read was on its way', async () => {
  data.events = [card({ ...ticket, status: 'hold' })];
  let answer!: (card: EventCard) => void;
  event.mockImplementationOnce(() => new Promise<EventCard>((resolve) => { answer = resolve; }));
  const pending = refreshHold(1);
  data.events = [card({ ...ticket, status: 'cancelled' })];
  answer(card(ticket));
  expect(await pending).toBeNull();
  expect(eventById(1)?.my?.status).toBe('cancelled');
});

it('does not cancel a paid ticket that replaced the expired hold before rejoining', async () => {
  data.events = [card({ ...ticket, status: 'cancelled' })];
  rejoinGoing(1);
  put(card(ticket));
  await Promise.all(actions);
  expect(unregister).not.toHaveBeenCalled();
  expect(register).not.toHaveBeenCalled();
  expect(eventById(1)?.my?.status).toBe('going');
});

// The sheet's real confirmation action, with the registration store underneath it.
const footer = readFileSync(new URL('../../screens/sheets/event/EventAction.svelte', import.meta.url), 'utf8');
const leave = footer.slice(footer.indexOf('  async function leaveWaitlist()'), footer.indexOf('  // a club meeting:'));
const leaveCode = transpileModule(`${leave}\nglobalThis.leave = leaveWaitlist;`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;

it('keeps the waitlist status inert and leaves only after the separate action is confirmed', async () => {
  data.events = [card({ ...ticket, status: 'waitlist', ticketCode: null })];
  const branch = footer.slice(footer.indexOf(":else if st === 'waitlist'"), footer.indexOf(':else if regShut'));
  expect(branch).toContain(`<span class="tnote" role="status">{t('event.notifyOn')}</span>`);
  expect(branch).not.toContain('onclick={() => toggleGoing');
  expect(branch).toContain('onclick={leaveWaitlist}');
  let answer!: (yes: boolean) => void;
  const ask = vi.fn(() => new Promise<boolean>((resolve) => { answer = resolve; }));
  const context = { id: 1, get st() { return eventById(1)?.my?.status; }, goingBusy, toggleGoing,
    sheets: { ask }, t: (key: string) => key, leave: async () => {} };
  runInNewContext(leaveCode, context);
  const cancelled = context.leave();
  expect(ask).toHaveBeenCalledTimes(1);
  expect(unregister).not.toHaveBeenCalled();
  answer(false); await cancelled;
  expect(eventById(1)?.my?.status).toBe('waitlist');
  expect(unregister).not.toHaveBeenCalled();
  const confirmed = context.leave();
  expect(unregister).not.toHaveBeenCalled();
  unregister.mockResolvedValueOnce(card({ ...ticket, status: 'cancelled' }));
  answer(true); await confirmed; await Promise.all(actions);
  expect(unregister).toHaveBeenCalledExactlyOnceWith(1, 'waitlist');
  expect(register).not.toHaveBeenCalled();
  expect(eventById(1)?.my?.status).toBe('cancelled');
});

it('does not cancel a ticket promoted from the waitlist while confirmation is open', async () => {
  data.events = [card({ ...ticket, status: 'waitlist', ticketCode: null })];
  let answer!: (yes: boolean) => void;
  const context = { id: 1, get st() { return eventById(1)?.my?.status; }, goingBusy, toggleGoing,
    sheets: { ask: () => new Promise<boolean>((resolve) => { answer = resolve; }) }, t: (key: string) => key, leave: async () => {} };
  runInNewContext(leaveCode, context);
  const pending = context.leave();
  data.events = [card(ticket)];
  answer(true); await pending; await Promise.all(actions);
  expect(unregister).not.toHaveBeenCalled();
  expect(register).not.toHaveBeenCalled();
  expect(eventById(1)?.my).toEqual(ticket);
});

it('details just read bring the held card up to date, private fields left out, and never undo a write made since', async () => {
  const fresh = { ...card(ticket), startsAt: 5, place: '305', status: 'cancelled', payPhone: '+7', chat: 'https://t.me/x' };
  event.mockResolvedValueOnce(fresh);
  await eventDetails(1);
  expect(eventById(1)).toMatchObject({ startsAt: 5, place: '305', status: 'cancelled', my: ticket });
  expect(eventById(1)).not.toHaveProperty('payPhone');
  expect(eventById(1)).not.toHaveProperty('chat');
  let answer!: (e: EventCard) => void;
  event.mockImplementationOnce(() => new Promise<EventCard>((resolve) => { answer = resolve; }));
  const late = eventDetails(1);
  put(card(ticket));
  answer(card(null));
  await late;
  expect(eventById(1)?.my?.ticketCode).toBe('K7M2');
});

it('a sign-up refused over changed questions reads the new ones onto the card', async () => {
  register.mockRejectedValueOnce(new ApiErr('conflict', 'answers', {}, 409));
  const form = [{ label: 'Team?', kind: 'text', required: true }];
  event.mockResolvedValueOnce({ ...card(), form });
  toggleGoing(1);
  await Promise.all(actions);
  await vi.waitFor(() => expect(eventById(1)?.form).toEqual(form));
  expect(eventById(1)?.my).toBeNull();
});


it('refreshes a promotion the phone has not seen when leaving the waitlist conflicts', async () => {
  data.events = [card({ ...ticket, status: 'waitlist', ticketCode: null })];
  unregister.mockRejectedValueOnce(new ApiErr('conflict', 'changed', {}, 409));
  event.mockResolvedValueOnce(card(ticket));
  toggleGoing(1);
  await Promise.all(actions);
  expect(unregister).toHaveBeenCalledExactlyOnceWith(1, 'waitlist');
  expect(eventById(1)?.my).toEqual(ticket);
  expect(register).not.toHaveBeenCalled();
});
