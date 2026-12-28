/** Pure, bounded whole-group search. Import dynamically from the builder screen; never from app startup. */
export type Meeting = { weekday: number; begins: string; ends: string };
export type Group = { id: number; meetings: readonly Meeting[] };
export type Subject = { code: string; options: readonly Group[] };
export type SearchResult = {
  status: 'ok' | 'no_set' | 'limit';
  sets: number[][];
  complete: boolean;
  visited: number;
  /** Actual conflicting subject pairs; unavoidable means every pair of their groups overlaps.
   * Several pairs can jointly make a problem impossible even if none is unavoidable alone. */
  conflicts: { subjects: [string, string]; unavoidable: boolean }[];
  missing: string[];
};
export const MAX_NODES = 20_000;
const MAX_RESULTS = 20;
const clock = /^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/;
// Array.isArray narrows a readonly array to any[] and loses its item type; a plain boolean keeps it.
const isList = (v: unknown): boolean => Array.isArray(v);
const overlaps = (a: Meeting, b: Meeting) => a.weekday === b.weekday && a.begins < b.ends && b.begins < a.ends;

export function search(subjects: readonly Subject[], maxResults = MAX_RESULTS): SearchResult {
  if (!isList(subjects) || subjects.length > 8 || !Number.isInteger(maxResults) || maxResults < 1 || maxResults > MAX_RESULTS)
    throw new RangeError('Expected at most 8 subjects and 1..20 results');
  const codes = new Set<string>(), ids = new Set<number>();
  for (const s of subjects) {
    if (!s || typeof s.code !== 'string' || !/^[A-Z0-9][A-Z0-9 ._-]{0,23}$/.test(s.code) || codes.has(s.code)
      || !isList(s.options) || s.options.length > 12) throw new RangeError('Invalid subject');
    codes.add(s.code);
    for (const o of s.options) {
      if (!o || !Number.isSafeInteger(o.id) || o.id < 1 || ids.has(o.id) || !isList(o.meetings)
        || o.meetings.length < 1 || o.meetings.length > 6) throw new RangeError('Invalid group');
      ids.add(o.id);
      for (const m of o.meetings) {
        if (!m || !Number.isInteger(m.weekday) || m.weekday < 1 || m.weekday > 6
          || typeof m.begins !== 'string' || typeof m.ends !== 'string' || m.begins.length !== 5 || m.ends.length !== 5
          || !clock.test(m.begins) || !clock.test(m.ends) || m.begins >= m.ends) throw new RangeError('Invalid meeting');
      }
      if (o.meetings.some((m, i) => o.meetings.slice(i + 1).some(n => overlaps(m, n)))) throw new RangeError('Group clashes with itself');
    }
  }
  const n = subjects.length;
  const result: SearchResult = { status: 'no_set', sets: [], complete: true, visited: 0, conflicts: [],
    missing: subjects.filter(s => !s.options.length).map(s => s.code) };
  if (result.missing.length) return result;
  // compatibility[a][option][b] is a 12-bit domain. Every meeting pair is read once here, never during search.
  const compatibility = subjects.map(s => s.options.map(() => Array<number>(n).fill(0)));
  const edges: SearchResult['conflicts'] = [];
  for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) {
    let bad = 0;
    subjects[a].options.forEach((oa, i) => subjects[b].options.forEach((ob, j) => {
      if (oa.meetings.some(ma => ob.meetings.some(mb => overlaps(ma, mb)))) bad++;
      else { compatibility[a][i][b] |= 1 << j; compatibility[b][j][a] |= 1 << i; }
    }));
    if (bad) edges.push({ subjects: [subjects[a].code, subjects[b].code],
      unavoidable: bad === subjects[a].options.length * subjects[b].options.length });
  }
  // A pair with no compatible groups is already a proof; no enumeration is needed.
  if (edges.some(e => e.unavoidable)) { result.conflicts = edges; return result; }
  const count = (bits: number) => { let n = 0; for (; bits; bits &= bits - 1) n++; return n; };
  const chosen = Array<number>(n).fill(-1);
  let limited = false;
  const visit = (domains: number[], left: number): void => {
    if (limited) return;
    if (result.visited >= MAX_NODES || result.sets.length >= maxResults) { limited = true; return; }
    result.visited++;
    if (!left) { result.sets.push(chosen.map((o, s) => subjects[s].options[o].id)); return; }
    let at = -1, fewest = 13;
    for (let s = 0; s < n; s++) if (chosen[s] < 0) {
      const size = count(domains[s]);
      if (!size) return;
      if (size < fewest) { fewest = size; at = s; }
    }
    for (let bits = domains[at]; bits && !limited; bits &= bits - 1) {
      const bit = bits & -bits, o = 31 - Math.clz32(bit), next = domains.slice();
      chosen[at] = o;
      let viable = true;
      for (let s = 0; s < n; s++) if (chosen[s] < 0) {
        next[s] &= compatibility[at][o][s];
        if (!next[s]) { viable = false; break; }
      }
      if (viable) visit(next, left - 1);
      chosen[at] = -1;
    }
  };
  visit(subjects.map(s => (1 << s.options.length) - 1), n);
  result.complete = !limited;
  result.status = result.sets.length ? 'ok' : limited ? 'limit' : 'no_set';
  if (result.status === 'no_set') result.conflicts = edges;
  return result;
}
