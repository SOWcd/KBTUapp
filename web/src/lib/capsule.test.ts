import { globSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { parse } from 'svelte/compiler';
import { expect, it } from 'vitest';
import reviewed from './capsule-titles.json';

// A reviewed mapping, not a length-only allowlist: "My CV" on About is short but wrong.
// New screens and changed title expressions must be reviewed here; there is no auto-update mode.
// The manifest also pins the tables feeding dynamic titles so a short, wrong table entry fails.
const ROOT = fileURLToPath(new URL('../', import.meta.url));
const read = (file: string) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');
const compact = (s: string) => s.replace(/\s+/g, ' ').trim();
type Capsule = { title: string; icon: string };
// Svelte's public AST includes both ESTree and template nodes.
type Node = { type?: string; [key: string]: any };
function walk(value: unknown, visit: (node: Node) => void): void {
  if (!value || typeof value !== 'object') return;
  if (Array.isArray(value)) { value.forEach((x) => walk(x, visit)); return; }
  const node = value as Node;
  if (node.type) visit(node);
  for (const [key, child] of Object.entries(node)) if (key !== 'loc') walk(child, visit);
}
// each file is parsed once for all the tests: parsing the whole app is what makes this suite slow
const parsed = new Map<string, { tree: ReturnType<typeof parse>; code: string }>();
function ast(file: string, source: string) {
  const code = file.endsWith('.svelte') ? source : `<script lang="ts">${source}</script>`;
  const id = `${file}\0${code}`;
  if (!parsed.has(id)) parsed.set(id, { tree: parse(code, { modern: true }), code });
  return parsed.get(id)!;
}
function capsules(file: string, source: string): Capsule[] {
  const { tree, code } = ast(file, source), found: Capsule[] = [], titles: string[] = [], icons: string[] = [];
  const wrappers = new Set<string>();
  walk(tree, (n) => {
    if (n.type === 'ImportDeclaration' && /(?:^|\/)ui\/(?:Sheet|Pane)\.svelte$|^\.\/(?:Sheet|Pane)\.svelte$/.test(n.source.value))
      for (const spec of n.specifiers) wrappers.add(spec.local.name);
  });
  const text = (n: Node) => compact(code.slice(n.start, n.end));
  walk(tree, (n) => {
    if (n.type === 'Component' && wrappers.has(n.name)) {
      const prop = (name: string) => {
        const a = n.attributes.find((a: Node) => a.type === 'Attribute' && a.name === name);
        if (!a || a.value === true) return '';
        const v = Array.isArray(a.value) ? a.value[0] : a.value;
        return v?.expression ? text(v.expression) : v?.type === 'Text' ? JSON.stringify(v.data) : '';
      };
      found.push({ title: prop('capsuleTitle') || prop('title'), icon: prop('icon') });
    }
    if (n.type === 'AssignmentExpression' && n.left.type === 'MemberExpression' &&
      (n.left.object.name === 'overlay' || n.left.object.property?.name === 'overlay')) {
      const property = n.left.property.name ?? n.left.property.value;
      if (property === 'title') titles.push(text(n.right));
      if (property === 'icon') icons.push(text(n.right));
    }
  });
  titles.forEach((title, i) => found.push({ title, icon: icons[i] ?? '' }));
  return [...new Map(found.map((c) => [JSON.stringify(c), c])).values()];
}
const BINDINGS = {
  'screens/profile/SettingsSheet.svelte': ['TITLE'],
  'screens/club/editorState.svelte.ts': ['pageTitle'],
  'screens/club/editorForm.ts': ['PAGE'],
  'screens/club/eventMedia.svelte.ts': ['FMT_NAME'],
  'AppTabs.svelte': ['TAB_LABEL'],
  'ui/icons.ts': ['TAB_ICON'],
} as const;
function bindings(file: string, names: readonly string[]): Record<string, string> {
  const { tree, code } = ast(file, read(file)), found: Record<string, string> = {};
  walk(tree, (n) => {
    const name = n.type === 'VariableDeclarator' ? n.id.name : n.type === 'PropertyDefinition' ? n.key.name : undefined;
    const value = n.type === 'VariableDeclarator' ? n.init : n.value;
    if (names.includes(name) && value) found[`${file}#${name}`] = compact(code.slice(value.start, value.end));
  });
  return found;
}
const expression = (code: string) => parse(`<script lang="ts">const value = ${code};</script>`, { modern: true });
function strings(code: string): string[] {
  const out: string[] = [];
  walk(expression(code), (n) => { if (n.type === 'Literal' && typeof n.value === 'string') out.push(n.value); });
  return out;
}
const cache = new Map<string, string[]>();
function translations(module: string, key: string): string[] {
  const id = `${module}:${key}`;
  if (cache.has(id)) return cache.get(id)!;
  const result: string[] = [];
  // Split dictionaries and the compact game dictionaries both resolve without importing reactive app state.
  const files = ['index.svelte', 'staff', 'club', 'ako'].includes(module)
    ? ['ru', 'kk', 'en'].map((lang) => `lib/i18n/${module === 'index.svelte' ? '' : module + '.'}${lang}.ts`)
    : [`lib/i18n/${module}.ts`];
  for (const file of files) {
    const source = read(file);
    // The dictionaries keep one quoted key per line. Parse only the matched value, never execute source text.
    const escaped = key.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const property = new RegExp(`^\\s*['"]${escaped}['"]:\\s*((?:"(?:\\\\.|[^"\\\\])*"|'(?:\\\\.|[^'\\\\])*'))`, 'gm');
    for (const match of source.matchAll(property)) result.push(...strings(match[1]));
    const row = new RegExp(`^\\s*\\["${escaped}",([^\\n]+)\\],?`, 'm').exec(source);
    if (row) result.push(...strings(`[${row[1]}]`));
  }
  if (!result.length && module === 'staff') return translations('index.svelte', key);
  cache.set(id, result);
  return result;
}
function modules(file: string): Record<string, string> {
  const found: Record<string, string> = {};
  walk(ast(file, read(file)).tree, (n) => {
    if (n.type === 'ImportDeclaration' && n.source.value.includes('/i18n/'))
      for (const s of n.specifiers) found[s.local.name] = n.source.value.split('/').at(-1);
  });
  return found;
}
function shortLabel(value: string): boolean {
  return !!value.trim() && value.trim().split(/\s+/u).length <= 2 && !/[{}]/.test(value);
}

it('keeps every capsule attached to its reviewed screen name and icon', () => {
  const actual: Record<string, Capsule[]> = {};
  for (const file of globSync('**/*.{svelte,ts}', { cwd: ROOT, exclude: ['ds/**', '**/*.test.ts', 'lib/i18n/**'] })) {
    if (file === 'ui/Sheet.svelte' || file === 'ui/Pane.svelte') continue;
    const source = read(file);
    // a capsule needs a Sheet/Pane import or an overlay.title assignment: skip parsing files with neither
    if (!/(?:Sheet|Pane)\.svelte|overlay/.test(source)) continue;
    const found = capsules(file, source);
    if (found.length) actual[file] = found;
  }
  expect(actual).toEqual(reviewed.screens);
  for (const [file, entries] of Object.entries(actual)) for (const c of entries) {
    expect(c.title, `${file}: name the screen explicitly`).not.toBe('');
    expect(c.icon, `${file}: keep a concept icon`).not.toMatch(/^(?:|null|undefined)$/);
  }
  const actualBindings = Object.assign({}, ...Object.entries(BINDINGS).map(([file, names]) => bindings(file, names)));
  expect(actualBindings).toEqual(reviewed.bindings);
});

it('uses one or two words in every language, including dynamic title tables', () => {
  const bad: string[] = [];
  function check(file: string, title: string) {
    const imports = modules(file);
    if (/^"/.test(title)) {
      for (const value of strings(title)) if (!shortLabel(value)) bad.push(`${file}: ${value}`);
      return;
    }
    walk(expression(title), (n) => {
      if (n.type !== 'CallExpression' || !imports[n.callee.name]) return;
      const module = imports[n.callee.name];
      if (!['t', 'sw', 'cw', 'aw', 'mw', 'gw'].includes(n.callee.name)) return;
      // All inline keys are literals, including both arms of conditionals. TITLE is checked below.
      const keyValues = (arg: Node): string[] => arg.type === 'Literal' && typeof arg.value === 'string' ? [arg.value]
        : arg.type === 'ConditionalExpression' ? [...keyValues(arg.consequent), ...keyValues(arg.alternate)] : [];
      const keys = keyValues(n.arguments[0]);
      // Conditions can contain ordinary enum values; only dotted keys or compact game keys are translations.
      for (const key of keys.filter((k) => k.includes('.') || !['index.svelte', 'staff', 'club', 'ako'].includes(module))) {
        const values = translations(module, key);
        if (values.length !== 3 || values.some((v) => !shortLabel(v))) bad.push(`${file}: ${module}:${key} (${values.join(' / ')})`);
      }
    });
  }
  for (const [file, entries] of Object.entries(reviewed.screens)) for (const c of entries) check(file, c.title);
  // Tables are pinned above; every selectable key, not just the initial screen, is length-checked.
  for (const [id, code] of Object.entries(reviewed.bindings)) {
    const [file, name] = id.split('#');
    if (name === 'TAB_ICON') continue;
    if (name === 'pageTitle' || name === 'TAB_LABEL') check(file, code);
    else for (const key of strings(code).filter((k) => k.includes('.'))) {
      const module = name === 'TITLE' ? 'index.svelte' : 'staff';
      const values = translations(module, key);
      if (values.length !== 3 || values.some((v) => !shortLabel(v))) bad.push(`${id}: ${key} (${values.join(' / ')})`);
    }
  }
  expect(bad).toEqual([]);
});

it('detects new, wrong, long, interpolated and iconless capsules', () => {
  const source = (title: string, icon = 'Info') => `<script>import Sheet from '../../ui/Sheet.svelte';</script><Sheet title={${title}} icon={${icon}} />`;
  expect(capsules('new.svelte', source("t('cap.about')"))).toEqual([{ title: "t('cap.about')", icon: 'Info' }]);
  expect(capsules('new.svelte', source("t('cv.title')"))).not.toEqual(capsules('new.svelte', source("t('cap.about')")));
  expect(capsules('new.svelte', source("t('cap.about')", 'null'))[0].icon).toBe('null');
  expect(translations('index.svelte', 'cap.about').at(-1)).toBe('About');
  expect(shortLabel('About')).toBe(true);
  expect(shortLabel('About the app')).toBe(false);
  expect(shortLabel('Invite {name}')).toBe(false);
  expect(shortLabel('')).toBe(false);
});

it('keeps the screen label and icon visible independently of body headings and fitting', () => {
  expect(read('ui/Sheet.svelte')).toContain('overlay.title = title; overlay.icon = icon;');
  expect(read('ui/Pane.svelte')).toContain('overlay.title = capsuleTitle; overlay.icon = icon;');
  expect(read('ui/Capsule.svelte')).toContain('{#if icon && title}');
  expect(read('ui/Capsule.svelte')).not.toMatch(/icon\.style\.display|mode === 'mark'/);
  expect(read('App.svelte')).not.toContain('capOf.mark');
});
