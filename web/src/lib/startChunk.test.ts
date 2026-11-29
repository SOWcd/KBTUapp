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
 *  stats.ts CALLS and api/client.ts routeOf, counted by App's onFail from the first call on). */
const MAX_START_GZIP = 221_200;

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
    // what the page loads before the app runs: the entry and its modulepreloads (never a lazy chunk)
    const start = [...String(page.source).matchAll(/<(?:script type="module"[^>]*\ssrc|link rel="modulepreload"[^>]*\shref)="\.\/([^"]+\.js)"/g)].map((m) => m[1]);
    expect(start.length).toBeGreaterThan(1);
    let gz = 0;
    for (const name of start) {
      const f = files.get(name);
      if (f?.type !== 'chunk') throw new Error(`${name} is not in the build`);
      gz += await gzipped(f.code);
    }
    // TEMP diagnostic: every module in the start, by its minified size
    const mods = start.flatMap((n) => { const f = files.get(n) as Rollup.OutputChunk; return Object.entries(f.modules).map(([id, m]) => [m.renderedLength, n, id.replace(/^.*?\/web\//, '')] as const); });
    mods.sort((a, b) => b[0] - a[0]);
    console.log('START MODULES\n' + mods.slice(0, 250).map(([l, n, id]) => `${l}\t${n}\t${id}`).join('\n'));
    console.log(`start JS: ${start.length} files, ${gz} B gzip (limit ${MAX_START_GZIP})`);
    expect(gz).toBeLessThanOrEqual(MAX_START_GZIP);
  }, 180_000);
});
