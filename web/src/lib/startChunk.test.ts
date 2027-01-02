// The start's JS stays light (issue 339): the entry script and every chunk index.html preloads with it, gzipped, under
// one limit. A new static import on the start path fails here; make it a lazy import or an idle warm-up (App.svelte),
// or raise the limit on purpose in the same PR. CI runs the tests before the build, so this builds in memory itself.
import { build, type Rollup } from 'vite';
import { afterEach, describe, expect, it, vi } from 'vitest';

/** Bytes of gzip (CompressionStream's level): 220,076 after issue 339 (227,870 before it), plus ~1.3% room; +600 on
 *  purpose for the usage counters' funnels, error classes and screen times (PR 431: they must count from the start);
 *  +100 for the layout numbers' lazy import (the measuring itself is its own chunk, layoutStats.ts); +250 for the
 *  Android tester offer (lib/androidTest.ts, the TWA check, Profile's row): a lazy import of it came out 500 B bigger; +200 for
 *  Studio's news-from-a-group-topic strings (PR 441: the ru dictionary ships with the start); +2,150 for library seats'
 *  strings (PR 449, the ru dictionary again; the screens themselves are lazy chunks); +300 for KBTU's official service
 *  mark on Afisha's cards and rows (PR 452: OfficeMark, its icon and string, shown from the first frame); +200 for the
 *  tab switch's crossfade and the lens's stretch on one spring (PR 456: the shell and Nav are the start); +100 for the
 *  receipt fixes' strings (PR 465: Match with Kaspi, a resent receipt, the unchecked cap; the ru dictionary again). Then down to 219,500 (PR 479: the staff and organizer screens' words,
 *  ~500 entries, left ru.ts for their own chunk, lib/i18n/staff: 226,871 -> 218,711, the rest is room); +1,000 for
 *  admissions (/ako: its page, words and desk calls are lazy chunks, but a new lazy entry makes Rollup split modules the
 *  start shares with it into chunks of their own, each preloaded: 20 -> 23 files); +200 when main's Spy game and Afisha
 *  rework met admissions on one branch (220,572: 72 B over, nothing of the start itself added); +200 for the side pills
 *  on a computer's Telegram (the switch and the bar's lazy import in main.ts; the bar itself is its own chunk); +100 for the
 *  policy gate on launch (PR 568: 220,917, its check in App.svelte); +200 for the failed calls' routes (PR 573: 221,113,
 *  stats.ts CALLS and api/client.ts routeOf, counted by App's onFail from the first call on). Then down to 213,000 (221,105 -> 212,282: the award catalog with
 *  its club looks (awards.ts), the offline tickets that check against it and the ⋯ menu left the start for chunks of
 *  their own; Rollup splits the shared modules finer for them, 23 -> 31 files, all preloaded at once). +200 for the
 *  app-wide chess invite and its Profile notification dot. The invite UI and the chess engine load separately. +800 for
 *  the web audit's fixes (PRs 702-709): a released seat stays a cancellation, a lost reply re-read, class skips kept per
 *  account, the ban told apart; all in data.svelte.ts, session and App.svelte, which are the start. +100 for the web's
 *  platform split and the window's numbers read as the script starts and on its first resize (PR 715: 214,084; they
 *  must be taken before the first paint, so stats.ts, the start, reads them; the counting is in layoutStats.ts). +100 for its
 *  review's fixes (PR 717: 214,130): today's uniq flags given back when the server turns a batch down, #app's launch gap
 *  read only on the screen. +200 for the Dec 2 audit fixes (PRs 702, 709: ban handling and the kept-on-phone fixes ship with the start).
 *  +500 for Android's Web Push (PR 710): its Settings words in the ru dictionary, and main.ts's listener for a
 *  notification tapped before sign-in (it must be there before the app mounts); the switch is lazy. +50 for chess
 *  (PR 719: +12 measured): the friend-challenge deep link; the chess notice and lobby load separately. +200 for
 *  birthdays (PR 716: 215,118): the date's Settings words in the ru dictionary and Avatar's birthday mark. +50 for the
 *  new-club name message (PR 731: 215,166): the no-KBTU words in the ru dictionary. +200 for Patron levels and the
 *  medal ranking (PR 734): their words in the ru dictionary; the ranking screen is lazy. Then down to 210,978 (215,333 ->
 *  210,928): the club screens' recruitment and memo words (cast.*, memo.*: 255 entries) left ru.ts for lib/i18n/club, their screens' chunk.
 *  +300 for a deployment's switched-off areas (211,318): session's areaOn and its checks in the shell, the bar, the Afisha's
 *  rows and the launch (they decide what the first screen draws), and the closed sign-in's word in the ru dictionary. +100 when the
 *  map's Liquid Glass redesign (PR 762) met main on one branch (66 B over before the +300).
 *  +210 for the roll call (measured +208): its screen is lazy, but the capsule opens it, so its chunk and that chunk's
 *  imports are in the start's import map. +100 for a TypeError's shape (PR 777: +79 measured): stats.ts reads it where
 *  the crash is counted, from the first error on. +50 for the Games picker (measured +33): Profile's one Games row
 *  opens it, so its lazy chunk is in the start's import map; the separate Chess row and its words left the start.
 *  +104 when the picker met main's Afisha story cards and campus map on one branch (211,875 measured: nothing of the
 *  start itself added, Rollup splits the shared modules differently).
 *  +100 for Alias (211,936 measured): its lazy chunk and opener, in the start's import map the same way.
 *  +150 for Mafia (measured +146), likewise.
 *  +800 for the first-day fixes (212,895 measured with main's /smp entry beside them): the Afisha's top row (the search and the map at rest), the tab
 *  bar's labels and the launch's budget, all the first screen (its variants are gone since: the Afisha's new looks, lib/ux.ts,
 *  are a lazy chunk, so this can come down by what they gave back).
 *  Then down to 153,900 (152,000 measured): the Russian dictionary (~61 KB) left the start for a chunk of its own, as
 *  kk and en had; a Kazakh or English student no longer loads it beside theirs. The one language the app opens in is
 *  preloaded by index.html's script with the entry (vite.config.ts preloads()), not counted here.
 *  The accessibility pass (+100, toast live region, pickers' pressed states and names) fits inside it.
 *  App.svelte's split into lib/state modules (+169: module boundaries minify a little longer) fits inside it.
 *  A deployment's own bot and public origin (lib/links.ts, +161) fits inside it. +200 for the phone's Back outside Telegram
 *  (153,994: lib/tg.ts backButton keeps a history entry while our Back shows; it must work from the first sheet).
 *  +400 for KRI's long press and the in-place search (154,426 measured): Nav's press handling and the search opener are
 *  the start; the places menu (ui/places.ts) and the search sheet are lazy chunks, in the start's import map.
 *  +400 for the frozen scroll's sweep (ui.svelte.ts close) and the lazy lib/unstick.ts in the start's import map.
 *  +3,400 for Svelte 5.57.1 -> 5.60.1 (PR 963: +3,354 measured): its client runtime grew (runtime.js, batch.js), nothing
 *  of ours did; lower it when a later Svelte gives some back.
 *  +100 for the Today card's three looks (158,323 measured): lib/ux.ts, the start, reads which one this device shows.
 *  +200 for the iPhone's own back swipe (+200 measured): lib/tg.ts ends what our Back animates after it.
 *  +500 for the assistant button's flight (+448 measured, when its path and the looks switch were the start; its path
 *  now lives in the assistant's chunk, ui/drop.ts: lower this by what the next measure gives back).
 *  +400 for @lucide/svelte 1.51 -> 1.87 (PR 982: +386 measured): its icons' shared code grew, nothing of ours did.
 *  +200 for the launch without a seam (159,619): the splash's wait for a whole first screen (lib/boot.ts firstScreen) and the
 *  hero's set kept in view (listHero), both the start's own.
 *  +100 for Write on a friend's profile (PR 1487: 159,709 measured, +90): the bot's link to the question (fc_) and its
 *  lazy chunk, in the start's import map; the names' hashes alone move this by ~20 B.
 *  +700 for the Home Screen app's status strip dimming with the page (PR 1530: 160,456 measured): lib/statusColor.ts, which
 *  the shell and every sheet call as they open, so it is the start's own.
 *  +100 for the status bar's dimming (PR 1530) meeting main (160,510 measured: 10 B over).
 *  +300 for five PRs that met on main on one day (160,525 measured before the last of them): nothing new of the start's own.
 *  +900 for the channel offer after sign-up (PR 1542: 161,151 measured): it opens from the start's own sign-up flow.
 *  +100 for GPA Quest's notice button (PR 1568: 161,815 measured): its startapp opener lives in the start's openers.ts.
 *  +100 for GPA Quest's sign-in from a browser (PR 1581: 161,917): its two calls and three strings; the screen is lazy.
 *  +200 for Sign in with KBTU App (PR 1598: 162,065): the second door's resume after the bot; the screen is lazy.
 *  +100 for the club and block fixes (PR 1608: 162,206 measured): lazy chunks only, their names' hashes in the start's import map.
 *  (the same 100 hold the Forum's place and live reviews, PR 1609: 162,235 measured.)
 *  +100 for the Home Screen strip told where a change ends (PR 1622: 162,379 measured): lib/statusColor.ts follows every layer.
 *  +100 for the authors on the moderators' reply cards (PR 1624: 162,417 measured): lazy chunks only, their names' hashes in the start's import map. */
const MAX_START_GZIP = 162_500;

const gzipped = async (code: string) => (await new Response(new Blob([code]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer()).byteLength;

describe('the start chunk', () => {
  afterEach(() => { vi.unstubAllEnvs(); });

  it(`is at most ${MAX_START_GZIP} bytes of gzipped JS`, async () => {
    vi.stubEnv('NODE_ENV', 'production'); // as `npm run build` makes it: vitest's NODE_ENV=test compiles Svelte's dev build
    const config = decodeURIComponent(new URL('../../vite.config.ts', import.meta.url).pathname);
    const out = await build({ configFile: config, mode: 'production', logLevel: 'silent', build: { write: false } });
    const files = new Map(([out].flat() as { output: (Rollup.OutputChunk | Rollup.OutputAsset)[] }[]).flatMap((o) => o.output).map((f) => [f.fileName, f]));
    const page = files.get('index.html');
    if (page?.type !== 'asset') throw new Error('no index.html in the build');
    // Browser sign-in must not pull the offline ticket reader or award catalog into its eager graph.
    const entrance = [...files.values()].find((f) => f.type === 'chunk' && f.name === 'WebEntrance');
    if (entrance?.type !== 'chunk') throw new Error('no WebEntrance in the build');
    const seen = new Set<string>();
    const walk = (name: string) => {
      if (seen.has(name)) return;
      seen.add(name);
      const chunk = files.get(name);
      if (chunk?.type !== 'chunk') throw new Error(`${name} is not a chunk`);
      expect(Object.keys(chunk.modules).filter((id) => /\/lib\/(?:offlineTickets|awards)\.ts$/.test(id))).toEqual([]);
      chunk.imports.forEach(walk);
    };
    walk(entrance.fileName);
    // what the page loads before the app runs: the entry and its modulepreloads (never a lazy chunk)
    const start = [...String(page.source).matchAll(/<(?:script type="module"[^>]*\ssrc|link rel="modulepreload"[^>]*\shref)="\.\/([^"]+\.js)"/g)].map((m) => m[1]);
    expect(start.length).toBeGreaterThan(1);
    let gz = 0;
    for (const name of start) {
      const f = files.get(name);
      if (f?.type !== 'chunk') throw new Error(`${name} is not in the build`);
      expect(Object.keys(f.modules).filter((id) => /\/screens\/afisha\/Today26\.svelte$/.test(id))).toEqual([]);
      expect(Object.keys(f.modules).filter((id) => /\/(?:screens\/map\/routeGraph\.ts|server\/kbtu\/map_graph_kbtu\.json)$/.test(id))).toEqual([]);
      gz += await gzipped(f.code);
    }
    console.log(`start JS: ${start.length} files, ${gz} B gzip (limit ${MAX_START_GZIP})`);
    expect(gz).toBeLessThanOrEqual(MAX_START_GZIP);
  }, 180_000);
});
