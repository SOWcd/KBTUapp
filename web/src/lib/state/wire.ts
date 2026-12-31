// The app kept live while it is open: one request waits at the server (GET /api/live, server live.py) until something
// changes, brings it, and the next one goes out. Not a socket: it passes Telegram's webview, proxies and a deploy like
// any other request, and an idle phone asks once in 25 s. Coming back to the app or to the network asks at once with the
// last number seen, so what was missed comes in one answer. App starts it after the first screen; the screens hear().
import type { ChannelFeedPost, LiveNews } from '../api';
import { authHeaders } from '../api/client';
import { on } from '../tg';
import { channel, feedKeys, latestChannelMsg, loadChannel, pages } from './channel.svelte';
import { applyLive } from './channelActions.svelte';
import { loadCastings, loadEvents, loadNews, loadPublicPosts } from './data.svelte';
import { accountClosed, accountRequest } from './recovery';

const GAP = 1000;      // between two asks: a busy minute's changes come together
const DEAD = 40_000;   // the server answers in 25 s: past this the line is gone without a word (iOS)
const SPREAD = 8000;   // a list everyone reads again after one change: not all phones in the same second

const ears = new Set<(news: LiveNews) => void>();
/** An open screen's own part of the news; returns its end. */
export function hear(f: (news: LiveNews) => void): () => void {
  ears.add(f);
  return () => { ears.delete(f); };
}

// the lists that come whole: read again a little later, and not under a reader (a row put in above would push the text)
const LISTS = {
  ev: () => { void loadEvents().catch(() => {}); },
  po: () => { void loadPublicPosts(); void loadNews(true); void loadCastings(); },
  // the feeds' older pages after a gap: dropped, their first page read again (no list says what changed on them)
  fe: () => { for (const key of feedKeys()) if (pages[key]) pages[key].paging = false; reload(); },
};
const due = new Map<string, ReturnType<typeof setTimeout>>();
function later(topic: keyof typeof LISTS): void {
  if (due.has(topic)) return;
  const go = () => {
    if ((document.querySelector('.tab.on .scroll')?.scrollTop ?? 0) > 160) { due.set(topic, setTimeout(go, 3000)); return; }
    due.delete(topic);
    LISTS[topic]();
  };
  due.set(topic, setTimeout(go, Math.random() * SPREAD));
}

// the feeds again from the server; a failed read tries on, or what was missed would stay missed
function reload(): void {
  clearTimeout(due.get('fp'));
  due.delete('fp');
  void Promise.all(feedKeys().filter((key) => pages[key]?.posts).map((key) => loadChannel(key))).then((ok) => {
    if (live && ok.includes(false)) due.set('fp', setTimeout(reload, 10_000));
  });
}
let live = false; // between wire() and its end
let looked = 0;
function tell(news: LiveNews, recovery: boolean): void {
  const newest = latestChannelMsg(pages.new.posts ?? []);
  const published = news.posts?.some((p) => p.topic !== 'mc' && p.status === 'live' && (p.msg ?? 0) > newest);
  if (news.reset) reload();
  else if (news.posts?.length || news.gone?.length) {
    applyLive(news.posts ?? [], news.gone ?? []);
    // A new publication's place comes from the server: team posts and voted polls must not jump over unanswered ones.
    // Counts and edits on cards already held stay in place, without a new feed request.
    if (published) reload();
  }
  if (channel.visit && news.latest !== undefined) channel.visit.latest = news.latest;
  // what happens to my own post out of everyone's sight moves nothing public, so the server can't tell of it: asked while
  // one waits for a moderator, and in a post's first minutes while it isn't in the channel yet or its reason hasn't come
  const now = Date.now(), young = (p: ChannelFeedPost) => now - p.at * 1000 < 600_000;
  if (!news.reset && !published && now - looked > 20_000 && pages.new.posts?.some((p) => p.mine && p.id > 0 && (p.status === 'held' || p.edit === 'held'
    || (young(p) && (p.status === 'live' ? !p.msg : !p.review?.explain))))) { looked = Date.now(); void loadChannel(channel.order); }
  if (news.reset && recovery && feedKeys().some((key) => pages[key]?.paging)) later('fe');
  if (news.topics?.ev || news.reset && recovery) later('ev');
  if (news.topics?.po || news.reset && recovery) later('po');
  for (const f of [...ears]) f(news);
}

/** Starts asking; returns the end of it. */
export function wire(): () => void {
  live = true;
  let since: number | undefined, over = false, away = false, fails = 0, asking: AbortController | undefined, wake = () => {};
  const nap = (ms?: number) => new Promise<void>((done) => {
    const timer = ms === undefined ? undefined : setTimeout(done, ms);
    wake = () => { clearTimeout(timer); done(); };
  });
  const again = () => { asking?.abort(); fails = 0; wake(); }; // the line from before is likely dead
  async function ask(): Promise<LiveNews> {
    asking = new AbortController();
    const mine = asking, account = accountRequest(), cancel = () => mine.abort(), dead = setTimeout(cancel, DEAD);
    account.addEventListener('abort', cancel, { once: true });
    try {
      const r = await fetch('/api/live' + (since === undefined ? '' : `?since=${since}`), { headers: authHeaders(), signal: mine.signal });
      if (!r.ok) throw new Error(String(r.status)); // the session's own calls say what is wrong with it
      return await r.json() as LiveNews;
    } finally { clearTimeout(dead); account.removeEventListener('abort', cancel); }
  }
  void (async () => {
    while (!over && !accountClosed()) {
      if (document.hidden || away) { await nap(); continue; }
      const at = Date.now();
      try {
        const news = await ask();
        if (over || accountClosed()) return;
        const recovery = since !== undefined;
        since = news.seq; fails = 0;
        tell(news, recovery);
        await nap(Math.max(0, GAP - (Date.now() - at)));
      } catch {
        // cut by us (hidden, back again): asked anew at once; else further apart each time, no two phones in step
        if (!asking?.signal.aborted) await nap(Math.min(30_000, 1000 * 2 ** fails++) * (0.5 + Math.random() / 2));
      }
    }
  })();
  // Telegram minimized, which may never hide the page: nobody reads what would come (an open post read again counts as
  // read, and its notice goes no more: server fchannel_bot.read)
  const left = on('deactivated', () => { away = true; again(); }), back = () => { away = false; again(); };
  document.addEventListener('visibilitychange', back);
  addEventListener('online', again);
  const off = on('activated', back); // Telegram's own "back", when the page never went hidden
  return () => {
    over = true; live = false; again(); off(); left();
    document.removeEventListener('visibilitychange', back); removeEventListener('online', again);
    for (const timer of due.values()) clearTimeout(timer);
    due.clear();
  };
}
