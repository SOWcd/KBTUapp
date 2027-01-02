import { globSync, readFileSync, writeFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import ceilings from './design-ratchet.json';

// The design system's ratchet (Oct 30): raw font sizes, raw px radii and raw hex colours in .svelte files may only go
// down, and so may color-mix() (iOS before 16.2 drops the whole declaration: Telegram still runs there). Each file's
// count today is its ceiling (design-ratchet.json); a screen moved onto the tokens lowers its own.
// After lowering on purpose: UPDATE_RATCHET=1 npx vitest run src/lib/design.test.ts, then review the JSON's diff.
// Two more since Nov 3: `weight`, font weights off the scale 450 / 500 (--fw-row's) / 600 /
// 700 / 800; `legacy`, uses of old classes (.set-cap / .set-foot, .field, .switch,
// .seg) that ui/Row, Group, Field and Segmented replace: both may only go down as the screens move.
// Outside src/ui/, backdrop-filter declarations and raw rgba()/hsla() colours may only go down in web source too.
// ponytail: regex counts, not a CSS parser; a false hit only makes a ceiling one higher than it needs to be

type Count = { font: number; radius: number; hex: number; mix: number; weight: number; legacy: number; backdrop: number; rawColor: number };
const KEYS = ['font', 'radius', 'hex', 'mix', 'weight', 'legacy', 'backdrop', 'rawColor'] as const;
const SCALE = new Set(['450', '500', '600', '700', '800']);
const WEB = fileURLToPath(new URL('../../', import.meta.url));
const SOURCE_PATTERNS = ['{src,public,brands}/**/*.{svelte,css,html,js,mjs,cjs,ts,jsx,tsx,svg}', 'index.html', 'vite.config.ts'];

function countGlass(src: string, file: string): Pick<Count, 'backdrop' | 'rawColor'> {
  // ui/ and ds/ own the glass and the colours (ds/ holds itself to its own lint, ds/lint.test.ts)
  if (file.startsWith('ui/') || file.startsWith('ds/')) return { backdrop: 0, rawColor: 0 };
  const backdrop = (src.match(/(?<![\w-])(?:(?:-webkit-)?backdrop-filter|(?:webkit)?backdropFilter)['"]?\s*[:=]|\bstyle:(?:-webkit-)?backdrop-filter(?:\|important)?\s*=|\bsetProperty\(\s*['"](?:-webkit-)?backdrop-filter['"]/gi) ?? []).length;
  const rawColor = (src.match(/(?<![\w-])(?:(?:rgba|hsla)\(|(?:rgb|hsl)\([^)]*\/)/gi) ?? []).length;
  return { backdrop, rawColor };
}

export function count(src: string, file = ''): Count {
  const font = (src.match(/font(?:-size)?:[^;"'}\n]*?\d(?:\.\d+)?px/g) ?? []).length;
  const radius = (src.match(/border-radius:[^;"'}\n]+/g) ?? [])
    .filter((d) => /(^|[^\d.])[1-9][\d.]*px/.test(d.replace(/var\([^)]*\)/g, ''))).length;
  const hex = (src.match(/#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-zA-Z_-])/g) ?? []).length;
  const mix = (src.match(/color-mix\(/g) ?? []).length;
  const weight = [...src.matchAll(/font(?:-weight)?:\s*(\d{3})\b/g)].filter((m) => !SCALE.has(m[1])).length;
  const legacy = (src.match(/(?<![\w-])set-(?:cap|foot)(?![\w-])/g) ?? []).length
    + [...src.matchAll(/class="([^"]*)"/g)].filter((m) => /(?<![\w-])(?:field|switch|seg)(?![\w-])/.test(m[1])).length;
  return { font, radius, hex, mix, weight, legacy, ...countGlass(src, file) };
}

// The glass has one centre (DESIGN.md §6): ui/base.css .glass is the only recipe and ui/tokens.css --glass-* its only
// settings. A surface that brings a glass of its own (a blur, a body, a setting) fails here.
describe('one glass', () => {
  const SRC = join(WEB, 'src');
  const files = globSync('**/*.{svelte,css,ts}', { cwd: SRC, exclude: ['**/*.{test,spec}.*'] }).map((f) => f.split(sep).join('/'));
  const read = (f: string) => readFileSync(join(SRC, f), 'utf8');
  /** a file's backdrop filters that are not the centre's: any value but `none` (a fallback) or a centre token */
  const ownFilters = (src: string) => [...src.matchAll(/backdrop-filter\s*:\s*([^;}"']+)/g)].map((m) => m[1].trim().replace(/\s*!important$/, ''))
    .filter((v) => v !== 'none' && !/^var\(--(?:glass-filter(?:-thick)?|veil-filter|refract)\b[^;]*\)$/.test(v));

  it('knows a copy from the centre', () => {
    expect(ownFilters('.a { backdrop-filter: blur(8px); -webkit-backdrop-filter: none; backdrop-filter: var(--glass-filter); }')).toEqual(['blur(8px)']);
    expect(ownFilters('.a { backdrop-filter: var(--refract, var(--glass-filter)); backdrop-filter: none !important; backdrop-filter: var(--mine); }')).toEqual(['var(--mine)']);
  });
  it('no surface blurs what is behind it with settings of its own', () => {
    const own = files.filter((f) => f !== 'ui/base.css').flatMap((f) => {
      const src = read(f);
      const script = /(?:backdropFilter\s*=|style:(?:-webkit-)?backdrop-filter)/.test(src) ? ['set from script or markup'] : [];
      return [...ownFilters(src), ...script].map((v) => `${f}: ${v} (use class="glass" or "glass glass-pill", ui/base.css)`);
    });
    expect(own).toEqual([]);
  });
  it('the glass is set in ui/tokens.css alone, once per theme', () => {
    const set = files.filter((f) => f !== 'ui/tokens.css').flatMap((f) => [...read(f).matchAll(/(?<![\w-])(--glass-[\w-]+)\s*:/g)].map((m) => `${f}: ${m[1]}`));
    expect(set, 'a --glass-* setting outside ui/tokens.css').toEqual([]);
    // dark and light, nothing per component: a third definition is a surface with its own strength
    const tokens = read('ui/tokens.css');
    for (const name of ['--glass-regular', '--glass-thick', '--glass-calm', '--glass-filter', '--glass-filter-thick', '--glass-filter-calm'])
      expect([...tokens.matchAll(new RegExp(`(?<![\\w-])${name}\\s*:`, 'g'))].length, `${name} is defined for dark and for light only`).toBe(2);
  });
});

describe('design ratchet', () => {
  it('counts raw values the way the ratchet means', () => {
    expect(count('.a { font: 650 14px/1 var(--font-text); font-size: 12.5px; }')).toEqual({ font: 2, radius: 0, hex: 0, mix: 0, weight: 1, legacy: 0, backdrop: 0, rawColor: 0 });
    expect(count('.a { font: 600 var(--fs-body)/1.3 var(--font-text); border-radius: var(--r-l); }')).toEqual({ font: 0, radius: 0, hex: 0, mix: 0, weight: 0, legacy: 0, backdrop: 0, rawColor: 0 });
    expect(count('<div class="set-cap x">a</div><label class="switch">').legacy).toBe(2);
    expect(count('<p class="field-x">').legacy + count('font-weight: 500; font: 620 13px/1 x').weight).toBe(1);
    expect(count('background: color-mix(in srgb, var(--danger) 16%, transparent)').mix).toBe(1);
    expect(count('.a { border-radius: 12px; } .b { border-radius: 50%; } .c { border-radius: 0; } .d { border-radius: var(--r-s, 10px); }').radius).toBe(1);
    expect(count('color: #fff; background: #3B6BFF; id="#app"').hex).toBe(2);
  });

  it('counts local glass and raw rgba()/hsla() colours only outside ui/', () => {
    const src = '.a { backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); color: rgba(0, 0, 0, .5); background: HSLA(0, 0%, 0%, .5); font-size: 13px; }';
    expect(count(src, 'screens/Example.svelte')).toMatchObject({ backdrop: 2, rawColor: 2, font: 1 });
    expect(count(src, 'ui/glass/Example.svelte')).toMatchObject({ backdrop: 0, rawColor: 0, font: 1 });
    expect(count(src, 'screens/ui/Example.svelte')).toMatchObject({ backdrop: 2, rawColor: 2 });
    const directives = '<div style:backdrop-filter="blur(8px)" style:-webkit-backdrop-filter|important={blur}>';
    expect(count(directives, 'screens/Example.svelte').backdrop).toBe(2);
    expect(count(directives, 'ui/Example.svelte').backdrop).toBe(0);
    expect(count('transition: backdrop-filter 1s; --backdrop-filter: none; color: var(--ink);')).toMatchObject({ backdrop: 0, rawColor: 0 });
    // the slash syntax is the same see-through colour; an opaque rgb() is not
    expect(count('background: rgb(0 0 0 / .5); color: hsl(0 0% 0% / 50%); border-color: rgb(0, 0, 0);', 'screens/Example.svelte').rawColor).toBe(2);
  });

  it('counts backdrop filters and raw colours in script styles', () => {
    const src = `const style = { 'backdrop-filter': 'blur(8px)', background: 'rgba(0, 0, 0, .5)' };
      element.style.backdropFilter = 'blur(8px)';
      element.style.setProperty('-webkit-backdrop-filter', 'blur(8px)');`;
    expect(countGlass(src, 'screens/example.ts')).toEqual({ backdrop: 3, rawColor: 1 });
    expect(countGlass(src, 'ui/example.ts')).toEqual({ backdrop: 0, rawColor: 0 });
  });

  it('no file has more design violations than its ceiling', () => {
    const now: Record<string, Partial<Count>> = {};
    const files = globSync(SOURCE_PATTERNS, { cwd: WEB, exclude: ['**/*.{test,spec}.*'] });
    const sourceDir = join(WEB, 'src');
    for (const file of files) {
      const path = join(WEB, file);
      const f = relative(sourceDir, path).split(sep).join('/');
      const src = readFileSync(path, 'utf8');
      const c = f.endsWith('.svelte') ? count(src, f) : countGlass(src, f);
      if (Object.values(c).some(Boolean)) now[f] = c;
    }
    if (process.env.UPDATE_RATCHET) {
      writeFileSync(new URL('./design-ratchet.json', import.meta.url), JSON.stringify(Object.fromEntries(Object.entries(now).sort()), null, 1) + '\n');
      return;
    }
    const ceil = ceilings as Record<string, Partial<Count>>;
    const over = Object.entries(now).flatMap(([f, c]) => KEYS.flatMap((k) => {
      const current = c[k] ?? 0, limit = ceil[f]?.[k] ?? 0;
      return current > limit ? [`${f}: ${k} ${current} > ${limit} (use the tokens in ui/tokens.css and the ui/ components)`] : [];
    }));
    expect(over).toEqual([]);
  });
});

describe('older WebKit fallbacks', () => {
  it('every hidden scrollbar has a WebKit rule for that selector', () => {
    const missing: string[] = [];
    for (const file of globSync('src/**/*.svelte', { cwd: WEB })) {
      const css = (readFileSync(join(WEB, file), 'utf8').match(/<style[^>]*>([\s\S]*?)<\/style>/)?.[1] ?? '').replace(/\/\*[\s\S]*?\*\//g, '');
      const hidden = new Set([...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
        .filter((m) => /display:\s*none\s*;?/.test(m[2]))
        .flatMap((m) => m[1].split(',').map((s) => s.trim())));
      for (const [, selectors, body] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
        if (!/scrollbar-width:\s*none\b/.test(body)) continue;
        for (const selector of selectors.split(',').map((s) => s.trim()))
          if (!hidden.has(`${selector}::-webkit-scrollbar`)) missing.push(`${file}: ${selector}`);
      }
    }
    expect(missing).toEqual([]);
  });

  it('award levels center without safe alignment; waiting already shares the banned fallback', () => {
    const award = readFileSync(join(WEB, 'src/screens/sheets/AwardSheet.svelte'), 'utf8');
    expect(award).toMatch(/\.steps\s*\{[^}]*justify-content: center;\s*justify-content: safe center;/);
    const app = readFileSync(join(WEB, 'src/App.svelte'), 'utf8');
    expect(app).toMatch(/\.banned\s*\{[^}]*justify-content: center;/);
    expect(app).toMatch(/class="banned waiting"/);
  });
});
