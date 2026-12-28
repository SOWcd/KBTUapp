// The copy for the next launch (lib/state/cache.ts), and coming back to the app: what to load again after 30 s away or
// once the network is back. App calls keepLaunchCopy as it starts; its handlers go on the window and the document.
import { onMount } from 'svelte';
import { may } from '../perms';
import { on } from '../tg';
import { nowTs } from '../time';
import { savedGallery, writeCache } from './cache';
import { canAskRating, data, loadAfisha, loadNews, loadResearch, loadResearchRequests, retryRegistrationReads } from './data.svelte';
import { loadMc } from './mc.svelte';
import { loadAppeals, loadAsks, loadCredits, loadFriends, loadHelpq, loadLibrary, loadMeetups, loadMeetupSetup, loadMyCard, loadRegistry, loadStudio, loadTeam, loadVol } from './lists';
import { loadInbox } from './staffData';
import { loadMe, session } from './session.svelte';
import { ui } from './ui.svelte';

/** My own pages' data (Profile's, the club tab's, staff's), ahead of a tap. */
export function loadMine() {
  if (!session.boardKnown || !session.me?.student || session.banned || session.revoked) return;
  if (session.me?.bigScreen || session.me?.memberships.some((m) => ['president', 'vice', 'head'].includes(m.role))) void loadMeetups();
  for (const m of session.me?.memberships ?? []) if (may(m, 'events') || m.role === 'head') void loadMeetupSetup(m.org.id);
  void loadFriends(); void loadMyCard(true); void loadNews(); // the launch's one read, never a join: one begun before /me may have lost its broadcasts (StoryRow asks again only on a return to the Afisha)
  void import('./medalRanking.svelte').then((m) => m.loadMedalRanking(true)).catch(() => {});
  const club = session.me?.memberships.find((m) => m.org.id === ui.club) ?? session.me?.memberships[0];
  if (club) { void loadStudio(club.org.id); void loadTeam(club.org.id); }
  if (session.me?.oversee) void loadRegistry();
  if (session.me?.vol?.ledger) void loadVol();
  if (session.me?.appeals) void loadAppeals();
  if (session.me?.library) void loadLibrary();
  if (session.mcOrg) void loadMc(session.me.memberships.some((m) => m.org.id === session.mcOrg && may(m, 'casting')));
  if (session.me?.ask) void loadAsks();
  if (session.me?.ask?.staff) void loadHelpq();
}

// booted: the launch has settled (App's own flag)
export function keepLaunchCopy(booted: () => boolean) {
  // the copy for the next launch follows what the screens show, a second after it settles (only once the server answered).
  // The effect reads only the lists' references and data.kept (a tap's change inside a list): no deep read before the
  // paint; the JSON is made when the app is idle, and again as it goes to the background.
  // ponytail: a change deep inside a list that bumps no data.kept waits for the next reload or the background; bump it there if one matters
  const snap = () => ({ me: session.me, policy: session.policy, events: data.events, orgs: data.orgs, schedule: data.schedule, scheduleReady: data.scheduleReady, posts: data.posts, castings: data.castings, gallery: savedGallery(data.gallery), galleryAlbums: data.galleryAlbums.slice(0, 4), friends: data.friends, myCard: data.myCard, news: data.news, studio: data.studio, team: data.team });
  const keepable = () => booted() && !session.me?.demo && session.verified && !data.error && !session.failed && !session.banned;
  let keepTimer: ReturnType<typeof setTimeout> | undefined;
  // no $state.snapshot: a clone through the proxies cost more. A part whose list is the same object as last time (and no
  // data.kept since) reuses its JSON: a tab's own refresh (friends, my card) re-wrote all 400 events, 60 ms through the
  // proxies on each visit. Going to the background writes everything afresh (`all`): it catches the ponytail case above.
  const jsonOf = new Map<string, { ref: unknown; kept: number; json: string }>();
  const keep = (all = false) => {
    if (!keepable()) return;
    const out: string[] = [];
    const now = nowTs();
    // Keep just the prompt's fields for still-rateable events. The attended list also carries ticket and registration details.
    const ratings = session.me?.student ? (data.myPast ?? data.cachedRatings).flatMap((e) => {
      if (!canAskRating(e, now)) return [];
      const { id, status, title, startsAt, endsAt, i18n, orig } = e;
      return [{ id, status, title, startsAt, endsAt, i18n, orig: orig && { title: orig.title }, my: { checkedInAt: true } }];
    }) : [];
    for (const [k, v] of Object.entries({ ...snap(), ratings })) {
      const m = jsonOf.get(k);
      // (studio and team are records of lists that gain a key in place: always written; they are small)
      const json = !all && m && m.ref === v && m.kept === data.kept && k !== 'studio' && k !== 'team' ? m.json : JSON.stringify(v);
      if (json === undefined) continue; // as JSON.stringify of the whole drops an undefined field
      jsonOf.set(k, { ref: v, kept: data.kept, json });
      out.push(`${JSON.stringify(k)}:${json}`);
    }
    writeCache(`{${out.join(',')}}`);
    // the door's copy, from a list the server gave this launch (a held one is no "no tickets"): outlives the snapshot's week (lib/offlineTickets: its own chunk, with the club looks it needs)
    void import('../offlineTickets').then((m) => {
      if (keepable() && data.eventsLive) return m.keepTickets([...data.events, ...data.opened], !data.offline);
    }).catch(() => {});
  };
  $effect(() => {
    void [data.kept, data.myPast, ...Object.values(snap()), ...Object.values(data.studio), ...Object.values(data.team)]; // a club's list loaded: a new key
    if (!keepable()) return;
    clearTimeout(keepTimer);
    keepTimer = setTimeout(() => ('requestIdleCallback' in window ? requestIdleCallback(() => keep(), { timeout: 3000 }) : keep()), 1000);
  });
  // back after 30 s or more: the app's data again, quietly (every loader keeps its last copy if it fails). Telegram's
  // events and the page's both land here; the first one back clears leftAt, so one return is one refresh. Not the Gallery:
  // its first page would cut the list of a viewer left open, and it reloads as it opens.
  let leftAt = 0;
  const left = () => { leftAt ||= Date.now(); };
  const back = () => {
    if (session.banned || session.revoked) { leftAt = 0; return; }
    if (leftAt && Date.now() - leftAt >= 30_000) {
      // A club's membership or a staff role may have changed while the app was away.
      void loadMe(true).then((fresh) => {
        if (!fresh || session.banned || session.revoked) return;
        loadMine(); void loadInbox(); void loadCredits();
        if (session.channel || data.research) void loadResearch();
        void loadResearchRequests();
      });
      void loadAfisha();
    }
    leftAt = 0;
  };
  onMount(() => { const offs = [on('deactivated', left), on('activated', back)]; return () => offs.forEach((f) => f()); });
  return {
    // to the background: the copy written afresh, and the time away starts
    visibility: () => { if (!document.hidden) return back(); clearTimeout(keepTimer); keep(true); left(); },
    // the network back: the lists and the account again (gone: the kept tickets at once; the offline note goes with the answer)
    online: () => { if (session.banned || session.revoked) return; retryRegistrationReads(); void loadMe(true).then((fresh) => { if (fresh && !session.banned && !session.revoked) void loadNews(true); }); void loadAfisha(); },
  };
}
