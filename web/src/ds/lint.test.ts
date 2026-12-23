import { globSync, readFileSync } from 'node:fs';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

// The design system's lint (DESIGN.md, lint rules): every file under ds/ uses only tokens.css's values and the system's
// own components, so the new system can't drift. The numbers are the spec's rule numbers. Widen SCOPE per screen as
// screens move onto ds/.
// ponytail: regex checks on the source, not a CSS parser; the runtime rules (one primary per view, no glass on glass,
// one ParticleField per route, 44 px targets) and the TypeScript-only ones are left to review and the /kit e2e

const DS = dirname(fileURLToPath(import.meta.url));
/** the 16 components: the only files that may draw native controls, fixed layers and roles (rule 20, 33) */
const COMPONENTS = ['Button', 'IconButton', 'Chip', 'SegmentedControl', 'TabIsland', 'TopBar', 'SearchBar', 'MediaCard', 'HeroCard', 'ListRow',
  'PostCard', 'GlassPill', 'Sheet', 'Menu', 'Avatar', 'TextField', 'Badge', 'Toast', 'Skeleton', 'EmptyState'].map((c) => `${c}.svelte`);
const GLASS_USERS = ['TabIsland', 'SearchBar', 'TopBar', 'GlassPill', 'IconButton', 'Sheet', 'Menu'].map((c) => `${c}.svelte`);
const SHADOWS = /var\(--(?:shadow-float(?:-pill)?|shadow-thumb|focus-ring|glass-highlight|glass-inner)\)/g;
const base = (f: string) => f.split('/').pop()!;

/** the CSS a file states: its <style> blocks (a .css file whole), comments dropped */
const cssOf = (src: string, file: string) =>
  (file.endsWith('.css') ? src : [...src.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/g)].map((m) => m[1]).join('\n')).replace(/\/\*[\s\S]*?\*\//g, '');
const markupOf = (src: string) => src.replace(/<style[^>]*>[\s\S]*?<\/style>/g, '').replace(/<!--[\s\S]*?-->/g, '');

export function lint(src: string, file: string): string[] {
  const out: string[] = [];
  const bad = (rule: string, hit: unknown) => { if (hit) out.push(`${file}: ${rule}`); };
  const name = base(file);
  const css = cssOf(src, file);
  const bare = css.replace(/var\(--[\w-]+\)/g, 'V'); // values with the tokens taken out: what's left is raw
  const mark = markupOf(src);
  const isComp = COMPONENTS.includes(name) || name === 'Glass.svelte';

  bad('1 raw colour (use var(--color-*))', /#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|lab|lch|hwb|color-mix)\(|:[^;{}]*\b(?:white|black|red|green|blue|gr[ae]y|yellow|orange|purple|pink|silver)\b/i.test(bare));
  bad('2 raw length (use var(--space-*|--radius-*|--size-*...))', /(?<![\w-])-?\d*\.?\d+(?:px|rem|em|vh|vw|dvh|svh|lvh|ch|pt)\b/.test(bare));
  bad('3 font-size/weight/line-height/family (use font: var(--type-*))', /(?<![\w-])(?:font-size|font-weight|line-height|font-family)\s*:|(?<![\w-])font\s*:(?!\s*var\(--type-)/.test(css));
  bad('3 letter-spacing outside var(--tracking-*)', /letter-spacing\s*:(?!\s*var\(--tracking-)/.test(css));
  bad('4 uppercase', /text-transform\s*:\s*uppercase/.test(css));
  bad('5 raw shadow or drop-shadow', [...css.matchAll(/(?:box-shadow|text-shadow)\s*:\s*([^;}]+)/g)].some((m) => m[1].replace(SHADOWS, '').replace(/none|[\s,]/g, '')) || /drop-shadow\(/.test(css));
  bad('6 gradient outside the scrim/shimmer tokens', /(?:linear|radial|conic)-gradient\(/.test(css));
  bad('7 raw z-index (use var(--z-*))', /z-index\s*:(?!\s*(?:calc\()?var\(--z-)/.test(css));
  bad('8 raw duration or easing (use var(--dur-*|--ease-*))', /(?<![\w-])\d*\.?\d+m?s\b|cubic-bezier\(|steps\(|(?<![\w-])ease(?:-in|-out|-in-out)?\b/.test(bare));
  bad('8 transition: all', /transition(?:-property)?\s*:\s*all\b/.test(css));
  bad('9 !important', /!important/.test(css));
  bad('12 danger/success/warning as a container background', css.split('}').some((b) => /background(?:-color)?\s*:\s*var\(--color-(?:danger|success|warning)\)/.test(b) && !/var\(--dot-/.test(b)));
  bad('13 Telegram theme colours', /--tg-theme-|themeParams/.test(src));
  bad('14 prefers-color-scheme in a component', /prefers-color-scheme/.test(src));
  bad('15 backdrop-filter outside Glass.svelte', name !== 'Glass.svelte' && /backdrop-filter|backdropFilter/.test(src));
  bad('15 Glass imported outside the glass layers', !GLASS_USERS.includes(name) && /import\s+Glass\b/.test(src));
  bad('17 canvas outside ParticleField', name !== 'ParticleField.svelte' && /<canvas|from\s+'three'/.test(src));
  bad('18 shimmer outside Skeleton/Cover', !['Skeleton.svelte', 'Cover.svelte'].includes(name) && /--shimmer-gradient/.test(css));
  bad('20 native control or role outside the components (use the ds components)', !isComp && /<(?:button|input|textarea|select|dialog)\b|role="(?:button|tab|dialog|menu)"/.test(mark));
  bad('23 icon outside Icon.svelte', !['Icon.svelte', 'Spinner.svelte'].includes(name) && (/@lucide\//.test(src) || /<svg\b/.test(mark)));
  bad('25 raw <img> outside Cover/Avatar', !['Cover.svelte', 'Avatar.svelte'].includes(name) && /<img\b/.test(mark));
  bad('28 inline style (only style:--custom-prop)', /\sstyle="|\sstyle:(?!--)/.test(mark));
  bad('30/31 viewport units, env() or --tg-* outside tokens.css', /env\(safe-area|--tg-|\b100[ds]?vh\b/.test(src));
  bad('33 position: fixed outside the components', !isComp && /position\s*:\s*fixed/.test(css));
  bad('35 outline removed without the focus ring (a text field: its caret)', /outline\s*:\s*(?:none|0)\b/.test(css) && !/--focus-ring|caret-color/.test(css));
  bad('39 JS animation that ignores reduced motion (use calm())', /requestAnimationFrame|\bspring\(|\btweened\(|new Spring\(|new Tween\(/.test(src) && !/\bcalm\(/.test(src));
  bad('42 lint disabled', /stylelint-disable|eslint-disable/.test(src));
  return out;
}

/** rule 11: no blue. Every colour in tokens.css with a visible hue lies outside 180°–280° */
export function blues(css: string): string[] {
  const hue = (r: number, g: number, b: number) => {
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
    if (d < 0.08 * 255) return null; // grey
    const h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return (h * 60 + 360) % 360;
  };
  const out: string[] = [];
  for (const m of css.matchAll(/#([0-9a-f]{6})\b|rgba?\((\d+),\s*(\d+),\s*(\d+)/gi)) {
    const [r, g, b] = m[1] ? [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)) : [m[2], m[3], m[4]].map(Number);
    const h = hue(r, g, b);
    if (h !== null && h >= 180 && h <= 280) out.push(m[0]);
  }
  return out;
}

describe('ds lint', () => {
  it('catches what the rules mean', () => {
    const style = (s: string) => `<div></div><style>${s}</style>`;
    expect(lint(style('.a { color: var(--color-text-1); padding: var(--space-4); font: var(--type-body); transition: transform var(--dur-fast) var(--ease-out); }'), 'X.svelte')).toEqual([]);
    expect(lint(style('.a { color: #fff; }'), 'X.svelte')).toHaveLength(1);
    expect(lint(style('.a { background: rgba(0,0,0,.5); }'), 'X.svelte')).toHaveLength(1);
    expect(lint(style('.a { color: white; }'), 'X.svelte')).toHaveLength(1);
    expect(lint(style('.a { padding: 12px; }'), 'X.svelte')).toHaveLength(1);
    expect(lint(style('.a { width: calc(100% - var(--space-8)); }'), 'X.svelte')).toEqual([]);
    expect(lint(style('.a { font-weight: 600; }'), 'X.svelte')).toHaveLength(1);
    expect(lint(style('.a { box-shadow: var(--glass-highlight), var(--shadow-float); }'), 'X.svelte')).toEqual([]);
    expect(lint(style('.a { box-shadow: var(--glass-highlight), var(--glass-inner), var(--shadow-float); }'), 'X.svelte')).toEqual([]);
    expect(lint(style('.a { box-shadow: var(--shadow-float-pill); }'), 'X.svelte')).toEqual([]);
    expect(lint(style('.a { box-shadow: 0 0 0 1px var(--color-separator); }'), 'X.svelte').length).toBeGreaterThan(0);
    expect(lint(style('.a { transition: opacity 200ms ease; }'), 'X.svelte')).toHaveLength(1);
    expect(lint(style('.a { z-index: 3; }'), 'X.svelte')).toHaveLength(1);
    expect(lint(style('.dot { width: var(--dot-live); background: var(--color-danger); } .b { background: var(--color-danger); }'), 'X.svelte')).toHaveLength(1);
    expect(lint(style('.a { backdrop-filter: var(--glass-filter); }'), 'X.svelte')).toHaveLength(1);
    expect(lint(style('.a { backdrop-filter: var(--glass-filter); }'), 'Glass.svelte')).toEqual([]);
    expect(lint('<button>x</button>', 'kit/Kit.svelte')).toHaveLength(1);
    expect(lint('<button>x</button>', 'Button.svelte')).toEqual([]);
    expect(lint('<div style="color: red"></div>', 'X.svelte')).toHaveLength(1);
    expect(lint('<div style:--w={w}></div>', 'X.svelte')).toEqual([]);
    expect(lint('requestAnimationFrame(f)', 'X.svelte')).toHaveLength(1);
    expect(blues('--a: #0a84ff; --b: #ff453a; --c: rgba(255, 255, 255, 0.1); --d: #1c1c1c;')).toEqual(['#0a84ff']);
  });

  it('every file under ds/ follows the rules', () => {
    const files = globSync('**/*.{svelte,ts,css}', { cwd: DS, exclude: ['**/*.test.ts', 'tokens.css'] });
    expect(files.flatMap((f) => lint(readFileSync(`${DS}/${f}`, 'utf8'), f))).toEqual([]);
  });

  it('ds class names never meet the old global ones (ui/base.css styles .glass, .field, .switch... app-wide)', () => {
    const names = (css: string) => [...css.matchAll(/\.(-?[a-z_][\w-]*)/gi)].map((m) => m[1]);
    const old = new Set(names(cssOf(readFileSync(`${DS}/../ui/base.css`, 'utf8'), 'base.css')));
    const files = globSync('**/*.svelte', { cwd: DS });
    expect(files.flatMap((f) => names(cssOf(readFileSync(`${DS}/${f}`, 'utf8'), f)).filter((c) => old.has(c)).map((c) => `${f}: .${c}`))).toEqual([]);
  });

  it('tokens.css has no blue (rule 11)', () => {
    expect(blues(readFileSync(`${DS}/tokens.css`, 'utf8'))).toEqual([]);
  });
});
