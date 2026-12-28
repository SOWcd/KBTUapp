// The start loads the app's language whole, and most of its words belong to screens a tap opens. In the production build
// the families below leave ru.ts, kk.ts and en.ts, and every module that names one ('evr.title', `rep.${k}`) imports that
// family's words in all three languages: they are in memory before the module runs, offline and on a language switch
// too, as with staff.ts. Nothing to do in the source: t() reads them as before. A family named by a module of the start
// comes back into the start (three languages of it: npm run size shows it), so list only families of lazy screens.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { parseSync, type Plugin } from 'vite';

export const FAMILIES = ['evr', 'gl', 'ts', 'ct', 'ex', 'op', 'nc', 'rc', 'scan', 'sp', 'fo', 'oc', 'pp', 'psy', 'mc', 'kri', 'fcr', 'rep'];
const LANGS = ['ru', 'kk', 'en'];
const file = (name: string) => fileURLToPath(new URL(`../src/lib/i18n/${name}.ts`, import.meta.url)).replaceAll('\\', '/');

/** A dictionary file without the families, and each family's entries as they are written there. */
export function split(code: string): { rest: string; late: Record<string, string> } {
  const { program, errors } = parseSync('words.ts', code);
  const decl = program.body.find((n) => n.type === 'VariableDeclaration');
  let dict = decl?.declarations[0].init;
  if (dict?.type === 'TSAsExpression') dict = dict.expression; // ru.ts: `as const`
  if (errors.length || dict?.type !== 'ObjectExpression') throw new Error('kb-late-words: a dictionary is not one object');
  const late: Record<string, string> = Object.fromEntries(FAMILIES.map((f) => [f, '']));
  const props = dict.properties, end = dict.end - 1;
  let rest = '', at = 0;
  props.forEach((p, i) => {
    const family = p.type === 'Property' && p.key.type === 'Literal' ? String(p.key.value).split('.')[0] : '';
    if (!(family in late)) return;
    const next = props[i + 1]?.start ?? end;
    late[family] += code.slice(p.start, p.end) + ',\n';
    rest += code.slice(at, p.start);
    at = next;
  });
  return { rest: rest + code.slice(at), late };
}

export function lateWords(): Plugin {
  const named = new RegExp(`['"\`](${FAMILIES.join('|')})\\.`, 'g'), id = 'kb-words-';
  const dicts = LANGS.map(file);
  return {
    name: 'kb-late-words',
    apply: 'build',
    enforce: 'post', // after Svelte: a component is a script by now
    resolveId: (source) => (source.startsWith(id) ? '\0' + source : undefined),
    load(source) {
      if (!source.startsWith('\0' + id)) return;
      const family = source.slice(id.length + 1);
      return `import { LATE } from ${JSON.stringify(file('late'))};\n`
        + LANGS.map((l, i) => `Object.assign(LATE.${l}, {${split(readFileSync(dicts[i], 'utf8')).late[family]}});`).join('\n');
    },
    transform(code, module) {
      if (dicts.includes(module)) return { code: split(code).rest, map: null };
      if (!/\/src\/(?!lib\/i18n\/).+\.(ts|svelte)$/.test(module)) return; // (the other dictionaries have keys of these families, never a t())
      const families = new Set([...code.matchAll(named)].map((m) => m[1]));
      if (families.size) return { code: [...families].map((f) => `import '${id}${f}';`).join('') + code, map: null };
    },
  };
}
