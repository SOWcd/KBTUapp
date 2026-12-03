import { api, type Id, type MedalRank } from '../api';
import { joinable, warm } from './data.svelte';
import { session } from './session.svelte';

export const medalRanking = $state({ owner: null as Id | null, rows: null as MedalRank[] | null, failed: false });

export const loadMedalRanking = joinable(async (latest) => {
  const me = session.me;
  if (!me?.student) return;
  if (medalRanking.owner !== me.id) {
    medalRanking.owner = me.id;
    medalRanking.rows = null;
    medalRanking.failed = false;
  }
  const current = () => latest() && session.me?.student && session.me.id === me.id && !session.banned && !session.revoked;
  try {
    const ranking = await api.medalRanking();
    if (!current()) return;
    medalRanking.rows = ranking;
    medalRanking.failed = false;
    warm(ranking.slice(0, 12).map((r) => r.person.avatar));
  } catch { if (current()) medalRanking.failed = true; }
});
