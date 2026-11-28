import { localize } from './lib/api';
import { keepTickets } from './lib/offlineTickets';
import { readCache, writeCache } from './lib/state/cache';
import { data, loadAfisha, loadCredits, loadInbox, loadResearch, loadResearchRequests } from './lib/state/data.svelte';
import { loadMe, session } from './lib/state/session.svelte';
import { inTelegram, on, tg } from './lib/tg';

export function restoreAppCache(): boolean {
  // the last copy first (the instant re-open), the server's answer replaces it
  const snap = readCache(inTelegram ? tg.user?.id : session.me?.tg.id);
  if (snap) {
    localize(snap); // translate the plain cache before assigning it to reactive state
    if (inTelegram) {
      session.me = snap.me; session.ready = true; session.board = !!snap.me?.board; session.channel = !!snap.me?.forumChannel; // the last launch's word until the server's
    }
    data.events = snap.events; data.orgs = snap.orgs; data.schedule = snap.schedule; data.posts = snap.posts; data.castings = snap.castings ?? []; data.friends = snap.friends ?? null; data.myCard = snap.myCard ?? null; data.news = snap.news ?? null; data.studio = snap.studio ?? {}; data.team = snap.team ?? {}; data.eventsReady = true;
    data.scheduleReady = !!snap.schedule.length; data.postsReady = !!snap.posts.length;
    data.gallery = snap.gallery ?? [];
    data.galleryAlbums = snap.galleryAlbums ?? [];
    data.galleryPost = snap.galleryPost ?? null; // the Gallery's Add from the start (its grid takes it as it opens)
  }
  return !!snap;
}

export function createAppCache(booted: () => boolean) {
  // the copy for the next launch follows what the screens show, a second after it settles (only once the server answered).
  // The effect reads only the lists' references and data.kept (a tap's change inside a list): no deep read before the
  // paint; the JSON is made when the app is idle, and again as it goes to the background.
  // ponytail: a change deep inside a list that bumps no data.kept waits for the next reload or the background; bump it there if one matters
  const snap = () => ({ me: session.me, events: data.events, orgs: data.orgs, schedule: data.schedule, posts: data.posts, castings: data.castings, gallery: data.gallery.filter((p) => !p.pending).slice(0, 4), galleryAlbums: data.galleryAlbums.slice(0, 4), galleryPost: data.galleryPost, friends: data.friends, myCard: data.myCard, news: data.news, studio: data.studio, team: data.team });
  const keepable = () => booted() && session.verified && !data.error && !session.failed && !session.banned;
  let keepTimer: ReturnType<typeof setTimeout> | undefined;
  // no $state.snapshot: a clone through the proxies cost more. A part whose list is the same object as last time (and no
  // data.kept since) reuses its JSON: a tab's own refresh (friends, my card) re-wrote all 400 events, 60 ms through the
  // proxies on each visit. Going to the background writes everything afresh (`all`): it catches the ponytail case above.
  const jsonOf = new Map<string, { ref: unknown; kept: number; json: string }>();
  const keep = (all = false) => {
    if (!keepable()) return;
    const out: string[] = [];
    for (const [k, v] of Object.entries(snap())) {
      const m = jsonOf.get(k);
      // (studio and team are records of lists that gain a key in place: always written; they are small)
      const json = !all && m && m.ref === v && m.kept === data.kept && k !== 'studio' && k !== 'team' ? m.json : JSON.stringify(v);
      if (json === undefined) continue; // as JSON.stringify of the whole drops an undefined field
      jsonOf.set(k, { ref: v, kept: data.kept, json });
      out.push(`${JSON.stringify(k)}:${json}`);
    }
    writeCache(`{${out.join(',')}}`);
    void keepTickets(data.events, !data.offline); // the door's copy: outlives the snapshot's week (lib/offlineTickets)
  };
  function scheduleSave() {
    void [data.kept, ...Object.values(snap()), ...Object.values(data.studio), ...Object.values(data.team)]; // a club's list loaded: a new key
    if (!keepable()) return;
    clearTimeout(keepTimer);
    keepTimer = setTimeout(() => ('requestIdleCallback' in window ? requestIdleCallback(() => keep(), { timeout: 3000 }) : keep()), 1000);
  }

  function saveOnHide() {
    if (document.hidden) { clearTimeout(keepTimer); keep(true); }
  }

  return { scheduleSave, saveOnHide };
}

export function watchAppResume(saveOnHide: () => void, loadMine: () => void) {
  document.addEventListener('visibilitychange', saveOnHide);
  // back after 30 s or more: the app's data again, quietly (every loader keeps its last copy if it fails). Telegram's
  // events and the page's both land here; the first one back clears leftAt, so one return is one refresh. Not the Gallery:
  // its first page would cut the list of a viewer left open, and it reloads as it opens.
  let leftAt = 0;
  const left = () => { leftAt ||= Date.now(); };
  const back = () => {
    if (leftAt && Date.now() - leftAt >= 30_000) {
      void loadMe(true); void loadAfisha(); loadMine(); void loadInbox(); void loadCredits();
      if (session.channel || data.research) void loadResearch();
      void loadResearchRequests();
    }
    leftAt = 0;
  };
  const seen = () => (document.hidden ? left() : back());
  document.addEventListener('visibilitychange', seen);
  const offs = [on('deactivated', left), on('activated', back)];
  // the network gone: the kept tickets at once; back: the lists and the account again (the offline note goes with the answer)
  const offline = () => { data.offline = true; };
  const online = () => { if (data.offline) { void loadMe(true); void loadAfisha(); } };
  addEventListener('offline', offline);
  addEventListener('online', online);
  return () => { document.removeEventListener('visibilitychange', saveOnHide); document.removeEventListener('visibilitychange', seen); removeEventListener('offline', offline); removeEventListener('online', online); offs.forEach((f) => f()); };
}
