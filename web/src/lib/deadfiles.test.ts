import { globSync, readFileSync } from 'node:fs';
import { basename, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, it } from 'vitest';

// A component nobody imports is dead weight to read and keep (CvDatePicker and its CvWheel outlived their last caller by weeks)
const SRC = join(dirname(fileURLToPath(import.meta.url)), '..');

it('every component is imported somewhere', () => {
  const files = globSync('**/*.{svelte,ts}', { cwd: SRC });
  const text = [...files, '../vite.config.ts'].map((f) => [f, readFileSync(join(SRC, f), 'utf8')] as const); // vite swaps some in
  const dead = files.filter((f) => f.endsWith('.svelte'))
    .filter((f) => !text.some(([g, src]) => g !== f && src.includes(`/${basename(f)}`)));
  expect(dead).toEqual([]);
});
