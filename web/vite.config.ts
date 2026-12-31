import { cpSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { brotliCompressSync, constants, gzipSync } from 'node:zlib';
/// <reference types="vitest/config" />
import { defineConfig, loadEnv, type Plugin } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import { shellOf } from './src/lib/shell';
import { deploymentLinks, type Brand } from './src/lib/brand';
import { lateWords } from './tools/late-words';
import { publicLinks } from './tools/public-links';

// What the first screen needs is asked for with the HTML, not after the bundle runs: Inter's latin and cyrillic files
// (the CSS names them only once it is parsed) and the student's language chunk (main.ts waits for it before the first
// render). The URLs carry the build's hashes, so they are written in at build time.
function preloads(): Plugin {
  return {
    name: 'kb-preloads',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler(_html, ctx) {
        const files = Object.keys(ctx.bundle ?? {});
        const find = (re: RegExp) => files.find((f) => re.test(f));
        const fonts = [/inter-latin-opsz-normal.*\.woff2$/, /inter-cyrillic-opsz-normal.*\.woff2$/].map(find);
        const langs = { ru: find(/^assets\/ru-[\w-]+\.js$/), kk: find(/^assets\/kk-[\w-]+\.js$/), en: find(/^assets\/en-[\w-]+\.js$/) };
        const entrance = find(/^assets\/WebEntrance-[\w-]+\.js$/);
        const app = find(/^assets\/App-[\w-]+\.js$/), bar = find(/^assets\/StandaloneBar-[\w-]+\.js$/);
        if (fonts.includes(undefined) || !langs.ru || !langs.kk || !langs.en || !entrance || !app || !bar) throw new Error('kb-preloads: a font, language or launch chunk was not found');
        // A lazy entry still starts with the HTML when needed, including its static JS and CSS dependencies.
        // Otherwise splitting App adds a request waterfall before a returning student's first render.
        const graph = (...roots: string[]) => {
          const seen = new Set<string>();
          const add = (name: string) => {
            if (seen.has(name)) return;
            seen.add(name);
            const c = ctx.bundle?.[name];
            if (c?.type === 'chunk') for (const dep of [...c.imports, ...(c.viteMetadata?.importedCss ?? [])]) add(dep);
          };
          roots.forEach(add);
          return [...seen];
        };
        // the language as i18n's detect() picks it: the kept choice, else Telegram's (from the launch URL: the SDK
        // isn't loaded yet), else the phone's, else Russian
        const pick = `(function () {
  var urls = ${JSON.stringify(langs)}, l = null;
  try { l = localStorage.getItem('kb-lang'); } catch (e) {}
  if (!l) try { l = JSON.parse(new URLSearchParams(new URLSearchParams(location.hash.slice(1)).get('tgWebAppData') || '').get('user') || '{}').language_code; } catch (e) {}
  if (!l) l = navigator.language;
  l = (l || '').slice(0, 2);
  if (!urls[l]) l = 'ru';
  var k = document.createElement('link'); k.rel = 'modulepreload'; k.crossOrigin = ''; k.href = './' + urls[l]; document.head.appendChild(k);
  function preload(files) {
    files.forEach(function (file) {
      var css = file.slice(-4) === '.css', link = document.createElement('link');
      link.rel = css ? 'preload' : 'modulepreload'; if (css) link.as = 'style'; link.crossOrigin = ''; link.href = './' + file;
      if (!document.querySelector('link[href="' + link.getAttribute('href') + '"]')) document.head.appendChild(link);
    });
  }
  var tgLaunch = /tgWebAppData=./.test(location.hash);
  try { tgLaunch = tgLaunch || /"tgWebAppData":"./.test(sessionStorage.getItem('__telegram__initParams') || ''); } catch (e) {}
  if (/^\\/ako(\\/|$)/.test(location.pathname) || /^\\/(show|screen|kit)\\/?$/.test(location.pathname)) return;
  if (!tgLaunch) preload(${JSON.stringify(graph(entrance))});
  var session = false;
  try { session = !!localStorage.getItem('kb-open'); } catch (e) {}
  if (tgLaunch || session) preload(${JSON.stringify(graph(app))});
  if (!tgLaunch && session) preload(${JSON.stringify(graph(bar))});
})();`;
        return [
          ...fonts.map((f) => ({ tag: 'link', attrs: { rel: 'preload', as: 'font', type: 'font/woff2', href: './' + f, crossorigin: '' }, injectTo: 'head' as const })),
          // first in the head: an inline script below a stylesheet waits for it (the chunk started only after index.css)
          { tag: 'script', children: pick, injectTo: 'head-prepend' as const },
        ];
      },
    },
  };
}

// The sheets a tap opens anywhere and the map are chunks. V8 compiles a function only on its first call,
// so the first open of each paid for compiling the whole sheet inside the tap (~40 ms at 4x CPU of a ~140 ms task).
// Chrome's explicit compile hint has them compiled as the chunk loads, ahead of the tap; other engines ignore the line.
function compileHints(names: RegExp): Plugin {
  return {
    name: 'kb-compile-hints',
    apply: 'build',
    generateBundle(_o, bundle) {
      for (const c of Object.values(bundle)) if (c.type === 'chunk' && names.test(c.name)) c.code = '//# allFunctionsCalledOnLoad\n' + c.code;
    },
  };
}

// The hashed text files under assets/ written once more as .br and .gz, at the strongest levels: the server sends the
// ready one (server/kbtu/routes/pages.py file()) instead of gzipping the same bundle on its event loop for every new client, and brotli is
// smaller still. Only text, and only what compression pays for.
function precompress(): Plugin {
  return {
    name: 'kb-precompress',
    apply: 'build',
    writeBundle(opts, bundle) {
      for (const [name, out] of Object.entries(bundle)) {
        // .wasm too: the QR scanner's zxing reader (QrCam.svelte) is 1.09 MB and went out as it is (or gzipped by
        // GZipMiddleware on every request); ready, it is about 0.4 MB in brotli
        if (!/^assets\/.+\.(js|css|svg|json|wasm)$/.test(name)) continue;
        const raw = Buffer.from(out.type === 'chunk' ? out.code : out.source);
        if (raw.length < 1024) continue;
        const file = join(opts.dir!, name);
        writeFileSync(file + '.br', brotliCompressSync(raw, { params: { [constants.BROTLI_PARAM_QUALITY]: 11, [constants.BROTLI_PARAM_SIZE_HINT]: raw.length } }));
        writeFileSync(file + '.gz', gzipSync(raw, { level: 9 }));
      }
    },
  };
}

// The service worker (src/sw.ts) as dist/sw.js, unhashed (its URL is what the browser checks for a new build), with
// this build's shell written in: lib/shell.ts picks it from the finished page and the chunk graph.
function serviceWorker(): Plugin {
  const src = fileURLToPath(new URL('./src/sw.ts', import.meta.url));
  return {
    name: 'kb-sw',
    apply: 'build',
    enforce: 'post',
    buildStart() {
      this.emitFile({ type: 'chunk', id: src, fileName: 'sw.js' });
    },
    generateBundle(_o, bundle) {
      const page = bundle['index.html'], sw = bundle['sw.js'];
      if (page?.type !== 'asset' || sw?.type !== 'chunk') throw new Error('kb-sw: index.html or sw.js is missing');
      if (sw.imports.length) throw new Error('kb-sw: sw.js must not share chunks with the app (a worker script has no imports)');
      const chunks = Object.values(bundle).flatMap((c) => c.type !== 'chunk' || c === sw ? [] : [{ fileName: c.fileName, name: c.name,
        imports: c.imports, css: [...(c.viteMetadata?.importedCss ?? [])] }]);
      const shell = shellOf(String(page.source), chunks, Object.keys(bundle));
      // Public build identity for the local entrance readout. Add it after hashing to avoid hashing the ID itself.
      page.source = String(page.source).replace('</head>', `<meta name="kb-shell" content="${shell.cache}">\n</head>`);
      const at = /(["'`])__KB_SHELL__\1/; // (the minifier writes strings in backticks)
      if (!at.test(sw.code)) throw new Error('kb-sw: the shell placeholder is missing from sw.js');
      sw.code = sw.code.replace(at, () => JSON.stringify(shell));
    },
  };
}

// every lucide icon renders through our ui/LucideIcon.svelte: the same SVG, a third of a tab's build time less
function lucideIcon(): Plugin {
  const to = fileURLToPath(new URL('./src/ui/LucideIcon.svelte', import.meta.url));
  return {
    name: 'kb-lucide-icon',
    enforce: 'pre',
    resolveId(source, importer) {
      if (source === '../Icon.svelte' && importer && /[\\/]@lucide[\\/]svelte[\\/]dist[\\/]icons[\\/]/.test(importer)) return to;
    },
  };
}

// Emit the builder's solver as a detached, on-demand chunk before its screen exists. No startup import or preload.
function springSolver(): Plugin {
  return {
    name: 'kb-spring-solver',
    apply: 'build',
    buildStart() {
      this.emitFile({ type: 'chunk', id: fileURLToPath(new URL('./src/lib/spring/solver.ts', import.meta.url)),
        name: 'spring-solver', preserveSignature: 'strict' });
    },
  };
}

// A client's build: `BRAND=<id> npm run build` takes brands/<id>/brand.json (src/lib/brand.ts says what is in it). The
// app reads it as __BRAND__ (its name in every string, its mark in KbtuMark's place); here the page gets the name, the mark on the boot
// screen and the accent over the tokens, and the manifest the name. The folder's other files replace public/'s
// (favicon.svg). Without BRAND nothing here runs: KBTU's build is what it always was.
// shortcut: a brand has no PNG icons or launch pictures of its own (the page and the manifest name only its SVG);
// draw them into brands/<id>/ and list them here when a client goes on home screens.
const brandId = process.env.BRAND ?? '';
if (!/^[a-z0-9-]*$/.test(brandId)) throw new Error('BRAND is a folder name under web/brands');
const brandDir = fileURLToPath(new URL(`./brands/${brandId}/`, import.meta.url));
const brand: Brand | null = brandId ? JSON.parse(readFileSync(join(brandDir, 'brand.json'), 'utf8')) : null;
function branded(b: Brand): Plugin {
  const hex = /^#[0-9a-f]{6}$/i;
  if (![b.accent, b.accent2, b.accentText.dark, b.accentText.light].every((c) => hex.test(c)) || !/^[\w .,-]+$/.test(b.mark) || /[<>&"]/.test(b.name + b.short))
    throw new Error('brand.json: colours are #RRGGBB, the mark is one path, the names are plain text');
  const rgb = [1, 3, 5].map((i) => parseInt(b.accent.slice(i, i + 2), 16)).join(', ');
  // after the app's stylesheet and one step more specific than tokens.css, which stays KBTU's
  const css = `html:root{--accent:${b.accent};--accent-2:${b.accent2};--grad-accent:linear-gradient(135deg,${b.accent},${b.accent2})}
html.theme-dark,html .theme-dark{--accent-text:${b.accentText.dark};--accent-soft:rgba(${rgb}, 0.18);--map-spot:var(--accent-soft)}
html.theme-light,html .theme-light{--accent-text:${b.accentText.light};--accent-soft:rgba(${rgb}, 0.12);--map-spot:var(--accent-soft)}
#boot b:nth-child(1){--c:${b.accent}}#boot b:nth-child(2){--c:${b.accent2}}
[data-boot=light] #boot b:nth-child(1){--o:.3}[data-boot=light] #boot b:nth-child(2){--o:.26}`;
  const swap = (html: string, re: RegExp, to: string) => { if (!re.test(html)) throw new Error(`kb-brand: index.html has no ${re}`); return html.replace(re, to); };
  const mark = fileURLToPath(new URL('./src/ui/BrandMark.svelte', import.meta.url));
  return {
    name: 'kb-brand',
    enforce: 'pre',
    // the app's mark, wherever it is drawn (ui/KbtuMark.svelte's importers): the brand's
    resolveId(source) {
      if (/(^|\/)KbtuMark\.svelte$/.test(source)) return mark;
    },
    transformIndexHtml: {
      order: 'pre',
      handler(html) {
        html = swap(html, /KBTU App/g, b.name);
        html = swap(html, /KBTU APP · /, b.name.toUpperCase() + ' · '); // the boot screen's legend
        html = swap(html, /<div class="mk">.*?<\/div>/, `<svg class="mk" viewBox="0 0 28 24"><path fill="currentColor" d="${b.mark}"/></svg>`);
        html = swap(html, /<!-- splash:start -->[\s\S]*<!-- splash:end -->\n?/, '');
        html = swap(html, /<link rel="apple-touch-icon"[^>]*>\n?/, '');
        return { html, tags: [{ tag: 'style', attrs: { id: 'brand-css' }, children: css, injectTo: 'head' }] };
      },
    },
    writeBundle(opts) {
      cpSync(brandDir, opts.dir!, { recursive: true, filter: (f) => !f.endsWith('brand.json') });
      const file = join(opts.dir!, 'manifest.json'), m = JSON.parse(readFileSync(file, 'utf8'));
      writeFileSync(file, JSON.stringify({ ...m, name: b.name, short_name: b.name, icons: [{ src: '/favicon.svg', sizes: 'any', type: 'image/svg+xml' }] }, null, 2));
    },
  };
}

export default defineConfig(({ mode }) => {
  const links = deploymentLinks(brand, loadEnv(mode, process.cwd(), 'VITE_'));
  return {
    // relative URLs: the same build works at kbtu.sow.kz/ and under a sub-path like /next/
    base: './',
    define: { __BRAND__: JSON.stringify(brand), __APP_NAME__: JSON.stringify(brand?.name ?? 'KBTU App'),
      __BOT_USERNAME__: JSON.stringify(links.botUsername), __PUBLIC_BASE_URL__: JSON.stringify(links.publicBaseUrl) },
    plugins: [...(brand ? [branded(brand)] : []), publicLinks(links), lucideIcon(), svelte(), lateWords(), preloads(), compileHints(/^(EventSheet|PersonSheet|ClubSheet|CampusMap)$/), precompress(), serviceWorker(), springSolver()],
    server: { host: true, port: 5180 },
    // not prebundled in dev, so the dev server's icons go through ui/LucideIcon.svelte too (plugins don't run in a prebundle)
    optimizeDeps: { exclude: ['@lucide/svelte'] },
    build: {
      outDir: 'dist',
      emptyOutDir: true,
      // iOS 15 still runs Telegram; syntax is lowered for it, the app stays modern otherwise
      target: ['es2020', 'safari15', 'chrome100'],
      assetsInlineLimit: 0,
      manifest: true, // dist/.vite/manifest.json: the chunk graph tools/size.mjs measures the first screen by
    },
    // unit tests live beside the code; web/e2e is Playwright's (npm run e2e)
    // 5 s (the default) is too tight on a loaded CI runner for the suites that parse the whole app (capsule, routeGraph)
    test: { include: ['src/**/*.test.ts'], testTimeout: 20_000 },
  };
});
