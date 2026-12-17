import { beforeEach, expect, it, vi } from 'vitest';
import type { ResearchRequest, ResearchSurvey } from '../api';
import { ApiErr } from '../api/errors';

const { api, session } = vi.hoisted(() => ({
  api: { research: vi.fn(), answerResearch: vi.fn(), researchRequests: vi.fn() },
  session: { me: { id: 1, role: 'admin' }, banned: null as object | null, revoked: false },
}));
vi.mock('../api', async () => ({ api, ApiErr: (await import('../api/errors')).ApiErr }));
vi.mock('./session.svelte', () => ({ session }));
import { researchActions } from './research';
import { staffStill } from './staffAccess.svelte';

const survey = (slug = 'sample'): ResearchSurvey => ({ slug, title: 'Sample', about: '', answers: 4, answered: false, spec: { title: 'Sample', intro: '', thanks: '', lang: 'en', sections: [] } });
const request = (id = 1) => ({ id, approved: false }) as ResearchRequest;
function setup() {
  const data = { research: null as ResearchSurvey[] | null, researchFailed: false,
    researchRequests: null as ResearchRequest[] | null, researchRequestsFailed: false };
  return { data, ...researchActions(data) };
}
function deferred<T>() {
  let resolve!: (value: T) => void, reject!: (reason: Error) => void;
  const promise = new Promise<T>((ok, fail) => { resolve = ok; reject = fail; });
  return { promise, resolve, reject };
}
beforeEach(() => {
  vi.resetAllMocks();
  session.me = { id: 1, role: 'admin' }; session.banned = null; session.revoked = false;
  api.research.mockResolvedValue([]); api.researchRequests.mockResolvedValue([]);
});

it.each(['account', 'reset', 'banned', 'revoked'])('discards late research reads and errors after %s changes', async (change) => {
  const s = setup(), surveys = deferred<ResearchSurvey[]>(), requests = deferred<ResearchRequest[]>();
  api.research.mockReturnValueOnce(surveys.promise);
  api.researchRequests.mockReturnValueOnce(requests.promise);
  const reading = s.loadResearch(), readingRequests = s.loadResearchRequests();
  if (change === 'account') session.me.id = 2;
  if (change === 'reset') s.resetResearch();
  if (change === 'banned') session.banned = {};
  if (change === 'revoked') session.revoked = true;
  surveys.resolve([survey()]); requests.reject(new Error('late failure'));
  await Promise.all([reading, readingRequests]);
  expect(s.data.research).toBeNull();
  expect(s.data.researchRequests).toBeNull();
  expect(s.data.researchRequestsFailed).toBe(false);
});

it('keeps the new account results when old reads settle last, including after returning to the same account', async () => {
  const s = setup(), old = deferred<ResearchSurvey[]>(), oldRequests = deferred<ResearchRequest[]>();
  api.research.mockReturnValueOnce(old.promise);
  api.researchRequests.mockReturnValueOnce(oldRequests.promise);
  const reading = s.loadResearch(), readingRequests = s.loadResearchRequests();
  expect(s.loadResearch()).toBe(reading);
  session.me.id = 2; s.resetResearch();
  session.me.id = 1; s.resetResearch();
  api.research.mockResolvedValueOnce([survey('fresh')]);
  api.researchRequests.mockResolvedValueOnce([request(2)]);
  await Promise.all([s.loadResearch(), s.loadResearchRequests()]);
  old.resolve([survey('old')]); oldRequests.resolve([request(1)]);
  await Promise.all([reading, readingRequests]);
  expect(s.data.research?.[0].slug).toBe('fresh');
  expect(s.data.researchRequests?.[0].id).toBe(2);
});

it('does not release a newer survey flight when an invalidated flight fails', async () => {
  const s = setup(), old = deferred<ResearchSurvey[]>(), fresh = deferred<ResearchSurvey[]>();
  api.research.mockReturnValueOnce(old.promise).mockReturnValueOnce(fresh.promise);
  const reading = s.loadResearch();
  s.resetResearch();
  const latest = s.loadResearch();
  old.reject(new Error('old failure')); await reading;
  expect(s.data.researchFailed).toBe(false);
  expect(s.loadResearch()).toBe(latest);
  fresh.resolve([survey('fresh')]); await latest;
  expect(api.research).toHaveBeenCalledTimes(2);
});

it('does not restore private requests after staff access is lost and regained', async () => {
  const s = setup(), pending = deferred<ResearchRequest[]>();
  api.researchRequests.mockReturnValueOnce(pending.promise);
  const reading = s.loadResearchRequests();
  session.me.role = 'user'; staffStill('staff');
  session.me.role = 'admin';
  pending.resolve([request()]); await reading;
  expect(s.data.researchRequests).toBeNull();
});

it.each([true, false])('answers immediately, preserves anonymous=%s and consent, and rolls back on failure', async (anonymous) => {
  const s = setup(), pending = deferred<void>(), stale = deferred<ResearchSurvey[]>();
  s.data.research = [survey()];
  const item = s.data.research[0], answers = { choice: 'yes' };
  api.research.mockReturnValueOnce(stale.promise);
  const reading = s.loadResearch();
  api.answerResearch.mockReturnValueOnce(pending.promise);
  const sending = s.answerResearch(item, answers, anonymous, 'research-consent');
  const failed = expect(sending).rejects.toThrow('offline');
  expect(item).toMatchObject({ answered: true, answers: 5 });
  expect(api.answerResearch).toHaveBeenCalledWith(item.slug, answers, anonymous, 'research-consent');
  await s.loadResearch();
  stale.resolve([survey('stale')]); await reading;
  expect(s.data.research[0]).toBe(item);
  expect(api.research).toHaveBeenCalledTimes(1);
  pending.reject(new Error('offline')); await failed;
  expect(item).toMatchObject({ answered: false, answers: 4 });
  expect(api.research).toHaveBeenCalledTimes(2);
});

it('treats a repeated committed answer as success', async () => {
  const s = setup(), item = survey();
  api.answerResearch.mockRejectedValueOnce(new ApiErr('conflict', 'answered'));
  await s.answerResearch(item, {}, true, 'research-consent');
  expect(item).toMatchObject({ answered: true, answers: 5 });
});

it('does not roll an old answer back into the next account', async () => {
  const s = setup(), pending = deferred<void>(), old = survey();
  api.answerResearch.mockReturnValueOnce(pending.promise);
  const sending = s.answerResearch(old, {}, true, 'research-consent');
  const failed = expect(sending).rejects.toThrow('offline');
  session.me.id = 2; s.resetResearch();
  const fresh = survey('next');
  s.data.research = [fresh];
  api.research.mockResolvedValueOnce([fresh]);
  pending.reject(new Error('offline')); await failed;
  expect(old.answered).toBe(true);
  expect(s.data.research).toEqual([fresh]);
  expect(fresh).toMatchObject({ answered: false, answers: 4 });
});

it('keeps optimistic decisions and rollback visible until every pending decision settles', async () => {
  const s = setup(), stale = deferred<ResearchRequest[]>(), refreshed = deferred<ResearchRequest[]>();
  const first = request(1), second = request(2);
  s.data.researchRequests = [first, second];
  api.researchRequests.mockReturnValueOnce(stale.promise).mockReturnValueOnce(refreshed.promise);
  const reading = s.loadResearchRequests();
  s.researchDecision(true); first.approved = true;
  s.researchDecision(true); second.approved = true;
  stale.resolve([request(1), request(2)]); await reading;
  await s.loadResearchRequests();
  expect(s.data.researchRequests).toEqual([first, second]);
  expect(s.data.researchRequests.every((r) => r.approved)).toBe(true);
  first.approved = false; // AdminResearch rolls back the failed decision before releasing its guard.
  s.researchDecision(false);
  await s.loadResearchRequests();
  expect(api.researchRequests).toHaveBeenCalledTimes(1);
  expect(s.data.researchRequests[0].approved).toBe(false);
  s.researchDecision(false);
  expect(api.researchRequests).toHaveBeenCalledTimes(2);
  const confirmed = [request(1), { ...request(2), approved: true }];
  refreshed.resolve(confirmed);
  await refreshed.promise;
  expect(s.data.researchRequests).toBe(confirmed);
  expect(s.data.researchRequests.map((r) => r.approved)).toEqual([false, true]);
});

it('keeps pending decisions balanced across an account reset', async () => {
  const s = setup();
  s.researchDecision(true);
  session.me.id = 2; s.resetResearch();
  await s.loadResearchRequests();
  expect(api.researchRequests).not.toHaveBeenCalled();
  s.researchDecision(false);
  expect(api.researchRequests).toHaveBeenCalledOnce();
  await s.loadResearchRequests();
  expect(s.data.researchRequests).toEqual([]);
});

it('clears forbidden private requests and allows a subsequent retry', async () => {
  const s = setup();
  s.data.researchRequests = [request()];
  api.researchRequests.mockRejectedValueOnce(new ApiErr('forbidden'));
  await s.loadResearchRequests();
  expect(s.data.researchRequests).toBeNull();
  expect(s.data.researchRequestsFailed).toBe(true);
  await s.loadResearchRequests();
  expect(s.data.researchRequests).toEqual([]);
  expect(s.data.researchRequestsFailed).toBe(false);
});
