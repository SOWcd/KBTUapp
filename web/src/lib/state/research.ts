// Research operations share the app's data owner; generations and pending writes stay together.
import { api, ApiErr, type ResearchAnswers, type ResearchSurvey, type ResearchRequest } from '../api';
import { session } from './session.svelte';
import { staffStill } from './staffAccess.svelte';

type ResearchData = {
  research: ResearchSurvey[] | null;
  researchFailed: boolean;
  researchRequests: ResearchRequest[] | null;
  researchRequestsFailed: boolean;
};

export function researchActions(data: ResearchData) {
  // Specs and my participation arrive with the app, kept only in this account's memory.
  let researchFlight: Promise<void> | null = null, researchSeq = 0, researchSends = 0;
  function resetResearch(): void {
    researchSeq++; researchFlight = null;
    researchRequestsSeq++;
    data.research = null; data.researchFailed = false;
    data.researchRequests = null; data.researchRequestsFailed = false;
  }
  function loadResearch(): Promise<void> {
    const uid = session.me?.id;
    if (!uid || session.banned || session.revoked || researchSends) return Promise.resolve();
    if (researchFlight) return researchFlight;
    const seq = ++researchSeq;
    const current = () => session.me?.id === uid && !session.banned && !session.revoked && seq === researchSeq;
    data.researchFailed = false;
    const flight = api.research().then((r) => { if (current()) data.research = r; })
      .catch(() => { if (current()) data.researchFailed = true; })
      .finally(() => { if (researchFlight === flight) researchFlight = null; });
    researchFlight = flight;
    return flight;
  }

  async function answerResearch(survey: ResearchSurvey, answers: ResearchAnswers, anonymous: boolean, consent: string): Promise<void> {
    const uid = session.me?.id;
    researchSeq++; researchSends++; researchFlight = null;
    survey.answered = true; survey.answers++;
    try { await api.answerResearch(survey.slug, answers, anonymous, consent); }
    catch (e) {
      // A lost response may have committed already. A repeated send confirms that it was received.
      if (!(e instanceof ApiErr && e.code === 'conflict' && e.message === 'answered')) {
        if (session.me?.id === uid) { survey.answered = false; survey.answers--; }
        throw e;
      }
    } finally { researchSends--; void loadResearch(); }
  }

  let researchRequestsSeq = 0, researchDecisions = 0;
  /** Invalidate reads before a decision; refresh only when all pending decisions have settled. */
  function researchDecision(sending: boolean): void {
    researchRequestsSeq++;
    researchDecisions += sending ? 1 : -1;
    if (!researchDecisions) void loadResearchRequests();
  }
  async function loadResearchRequests(): Promise<void> {
    const uid = session.me?.id, still = staffStill('staff');
    if (!uid || session.banned || session.revoked || !still()) { data.researchRequests = null; return; }
    if (researchDecisions) return;
    const seq = ++researchRequestsSeq;
    const current = () => session.me?.id === uid && !session.banned && !session.revoked && still() && seq === researchRequestsSeq;
    data.researchRequestsFailed = false;
    try { const r = await api.researchRequests(); if (current()) data.researchRequests = r; }
    catch (e) {
      if (!current()) return;
      if (e instanceof ApiErr && e.code === 'forbidden') data.researchRequests = null;
      data.researchRequestsFailed = true;
    }
  }

  return { resetResearch, loadResearch, answerResearch, researchDecision, loadResearchRequests };
}
