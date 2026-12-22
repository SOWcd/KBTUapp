import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiErr } from './api/errors';

const h = vi.hoisted(() => ({
  session: {
    me: null as { id: number; reports?: { consent: boolean; legacy?: boolean } } | null,
    reportConsentBusy: false, reportConsentRevision: 0, reportLog: null as object | null,
  },
  reportConsent: vi.fn(), ask: vi.fn(), say: vi.fn(), ok: vi.fn(), error: vi.fn(),
}));
vi.mock('./api', async () => ({ api: { reportConsent: h.reportConsent }, ApiErr: (await import('./api/errors')).ApiErr }));
vi.mock('./state/session.svelte', () => ({ session: h.session }));
vi.mock('./state/sheets', () => ({ sheets: { ask: h.ask } }));
vi.mock('./state/ui.svelte', () => ({ say: h.say }));
vi.mock('./i18n/index.svelte', () => ({ i18n: { lang: 'en' }, t: (key: string) => key }));
vi.mock('./tg', () => ({ haptic: { ok: h.ok, error: h.error } }));
import { setReportConsent, withReportConsent } from './reports';

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail; });
  return { promise, resolve, reject };
}
beforeEach(() => {
  vi.resetAllMocks();
  Object.assign(h.session, { me: { id: 1, reports: { consent: false } }, reportConsentBusy: false, reportConsentRevision: 0, reportLog: null });
  vi.stubGlobal('location', { origin: 'https://example.org' });
  h.ask.mockResolvedValue(true); h.reportConsent.mockResolvedValue({ consent: true });
});
afterEach(() => vi.unstubAllGlobals());

it('does not submit without consent or after the account changes during confirmation', async () => {
  h.ask.mockResolvedValueOnce(false);
  await expect(setReportConsent(true)).resolves.toBe(false);
  expect(h.reportConsent).not.toHaveBeenCalled();
  const question = deferred<boolean>(); h.ask.mockReturnValueOnce(question.promise);
  const pending = setReportConsent(true);
  h.session.me = { id: 2, reports: { consent: false } };
  question.resolve(true);
  await expect(pending).resolves.toBe(false);
  expect(h.reportConsent).not.toHaveBeenCalled();
  expect(h.session.me.reports?.consent).toBe(false);
});

it('updates optimistically only after confirmation and ignores duplicate submissions', async () => {
  const request = deferred<{ consent: boolean; reportLog: [] }>();
  h.reportConsent.mockReturnValueOnce(request.promise);
  const pending = setReportConsent(true);
  await Promise.resolve();
  expect(h.session.me?.reports?.consent).toBe(true);
  expect(h.session.reportConsentBusy).toBe(true);
  expect(h.reportConsent).toHaveBeenCalledExactlyOnceWith('evr2');
  await expect(setReportConsent(false)).resolves.toBe(false);
  expect(h.ask).toHaveBeenCalledTimes(1);
  request.resolve({ consent: true, reportLog: [] });
  await expect(pending).resolves.toBe(true);
  expect(h.session.reportLog).toEqual({ owner: 1, entries: [] });
  expect(h.session.reportConsentBusy).toBe(false);
});

it('rolls back a failed change and clears its busy state', async () => {
  h.reportConsent.mockRejectedValueOnce(new Error('offline'));
  await expect(setReportConsent(true)).resolves.toBe(false);
  expect(h.session.me?.reports?.consent).toBe(false);
  expect(h.session.reportConsentBusy).toBe(false);
  expect(h.say).toHaveBeenCalledWith('common.error', 'warning_3d');
});

it('discards a successful consent response after switching accounts', async () => {
  const request = deferred<{ consent: boolean; reportLog: [] }>();
  h.reportConsent.mockReturnValueOnce(request.promise);
  const pending = setReportConsent(true); await Promise.resolve();
  h.session.me = { id: 2, reports: { consent: false } };
  request.resolve({ consent: true, reportLog: [] });
  await expect(pending).resolves.toBe(false);
  expect(h.session.me.reports).toEqual({ consent: false });
  expect(h.session.reportLog).toBeNull();
});

it('revokes legacy report consent even if the current consent flag is already false', async () => {
  h.session.me = { id: 1, reports: { consent: false, legacy: true } };
  h.session.reportLog = { owner: 1, entries: [] };
  h.reportConsent.mockResolvedValueOnce({ consent: false });
  await expect(setReportConsent(false)).resolves.toBe(true);
  expect(h.ask).toHaveBeenCalledWith(expect.objectContaining({ danger: true }));
  expect(h.reportConsent).toHaveBeenCalledExactlyOnceWith(null);
  expect(h.session.me.reports).toEqual({ consent: false });
  expect(h.session.reportLog).toBeNull();
});

it('reconfirms a server-side consent revocation and retries the action only once', async () => {
  h.session.me = { id: 1, reports: { consent: true } };
  const action = vi.fn().mockRejectedValueOnce(new ApiErr('forbidden', 'report_consent')).mockResolvedValueOnce('saved');
  await expect(withReportConsent(action)).resolves.toBe('saved');
  expect(action).toHaveBeenCalledTimes(2);
  expect(h.ask).toHaveBeenCalledTimes(1);
  expect(h.reportConsent).toHaveBeenCalledWith('evr2');
});

it('propagates unrelated errors without asking for consent again', async () => {
  h.session.me = { id: 1, reports: { consent: true } };
  const error = new Error('offline'), action = vi.fn().mockRejectedValue(error);
  await expect(withReportConsent(action)).rejects.toBe(error);
  expect(h.ask).not.toHaveBeenCalled();
  expect(action).toHaveBeenCalledTimes(1);
});

it('does not start an action if the account changes while existing consent is checked', async () => {
  h.session.me = { id: 1, reports: { consent: true } };
  const action = vi.fn().mockResolvedValue('saved'), pending = withReportConsent(action);
  h.session.me = { id: 2, reports: { consent: true } };
  await expect(pending).resolves.toBeUndefined();
  expect(action).not.toHaveBeenCalled();
});

it('never clears the new account consent or retries an old account action after a late rejection', async () => {
  h.session.me = { id: 1, reports: { consent: true } };
  const request = deferred<string>(), action = vi.fn().mockReturnValueOnce(request.promise);
  const pending = withReportConsent(action); await Promise.resolve();
  expect(action).toHaveBeenCalledTimes(1);
  h.session.me = { id: 2, reports: { consent: true } };
  const log = { owner: 2, entries: [] }; h.session.reportLog = log;
  request.reject(new ApiErr('forbidden', 'report_consent'));
  await expect(pending).resolves.toBeUndefined();
  expect(h.session.me.reports?.consent).toBe(true);
  expect(h.session.reportLog).toBe(log);
  expect(h.ask).not.toHaveBeenCalled();
  expect(h.reportConsent).not.toHaveBeenCalled();
  expect(action).toHaveBeenCalledTimes(1);
});

it('stops after one consent retry if the server still rejects it', async () => {
  h.session.me = { id: 1, reports: { consent: true } };
  const error = new ApiErr('forbidden', 'report_consent'), action = vi.fn().mockRejectedValue(error);
  await expect(withReportConsent(action)).rejects.toBe(error);
  expect(action).toHaveBeenCalledTimes(2);
  expect(h.ask).toHaveBeenCalledTimes(1);
});
