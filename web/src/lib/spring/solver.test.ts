import { describe, expect, it } from 'vitest';
import { MAX_NODES, search } from './solver';
import type { Group, Meeting, Subject } from './solver';

const meeting = (begins = '09:00', ends = '10:00', weekday = 1): Meeting => ({ weekday, begins, ends });
const group = (id: number, ...meetings: Meeting[]): Group => ({ id, meetings });
const subject = (code: string, ...options: Group[]): Subject => ({ code, options });

describe('spring whole-group search', () => {
  it('names the pair that makes a set impossible', () => {
    const r = search([subject('MATH', group(1, meeting())), subject('CS', group(2, meeting('09:30', '10:30')))]);
    expect(r).toMatchObject({ status: 'no_set', sets: [], complete: true,
      conflicts: [{ subjects: ['MATH', 'CS'], unavoidable: true }] });
  });
  it('finds the only set and permits touching endpoints', () => {
    const r = search([subject('MATH', group(1, meeting())), subject('CS', group(2, meeting()), group(3, meeting('10:00', '11:00')))]);
    expect(r).toMatchObject({ status: 'ok', sets: [[1, 3]], complete: true });
  });
  it('keeps every meeting in a group when deciding clashes', () => {
    const a = group(1, meeting(), meeting('11:00', '12:00', 3));
    const b = group(2, meeting('14:00', '15:00'), meeting('11:30', '12:30', 3));
    const c = group(3, meeting('14:00', '15:00'), meeting('12:00', '13:00', 3));
    expect(search([subject('MATH', a), subject('CS', b, c)]).sets).toEqual([[1, 3]]);
  });
  it('bounds 8 x 12 without enumerating 12 to the eighth', () => {
    const input = Array.from({ length: 8 }, (_, i) => subject(`S${i}`, ...Array.from({ length: 12 }, (_, j) =>
      group(i * 12 + j + 1, meeting(`${String(i + 8).padStart(2, '0')}:00`, `${String(i + 9).padStart(2, '0')}:00`)))));
    const r = search(input);
    expect(r.status).toBe('ok');
    expect(r.sets).toHaveLength(20);
    expect(r.complete).toBe(false);
    expect(r.visited).toBeLessThanOrEqual(MAX_NODES);
    expect(r.sets.every(set => set.length === 8)).toBe(true);
  });
  it('detects joint impossibility without falsely blaming an unavoidable pair', () => {
    // Three subjects, two shared slots: every pair can fit, all three cannot.
    const input = [0, 1, 2].map(i => subject(`S${i}`, group(i * 2 + 1, meeting()), group(i * 2 + 2, meeting('10:00', '11:00'))));
    const r = search(input);
    expect(r.status).toBe('no_set');
    expect(r.complete).toBe(true);
    expect(r.conflicts).toHaveLength(3);
    expect(r.conflicts.every(c => !c.unavoidable)).toBe(true);
  });
  it('bounds a hard unsatisfiable 8 x 12 case', () => {
    // Eight subjects fight over seven slots, duplicated choices remain distinct group IDs.
    const input = Array.from({ length: 8 }, (_, i) => subject(`S${i}`, ...Array.from({ length: 12 }, (_, j) => {
      const hour = 8 + j % 7;
      return group(i * 12 + j + 1, meeting(`${hour < 10 ? '0' : ''}${hour}:00`, `${hour + 1 < 10 ? '0' : ''}${hour + 1}:00`));
    })));
    const r = search(input);
    expect(['limit', 'no_set']).toContain(r.status);
    expect(r.visited).toBeLessThanOrEqual(MAX_NODES);
    if (r.status === 'limit') expect(r.complete).toBe(false);
  });
  it('reports missing options and rejects malformed or oversized input', () => {
    expect(search([subject('MATH')])).toMatchObject({ status: 'no_set', missing: ['MATH'] });
    expect(() => search(Array(9).fill(subject('MATH')))).toThrow(RangeError);
    expect(() => search([subject('MATH', ...Array.from({ length: 13 }, (_, i) => group(i + 1, meeting())))])).toThrow(RangeError);
    expect(() => search([subject('MATH', group(1, meeting('25:00', '26:00')))])).toThrow(RangeError);
    expect(() => search([subject('MATH', group(1, meeting(), meeting()))])).toThrow(RangeError);
    expect(() => search([subject('MATH', group(1, meeting())), subject('CS', group(1, meeting()))])).toThrow(RangeError);
  });
  it('does not mutate the input and returns IDs in subject order', () => {
    const input = [subject('MATH', group(1, meeting()), group(2, meeting('10:00', '11:00'))), subject('CS', group(3, meeting('12:00', '13:00')))];
    const before = JSON.stringify(input);
    expect(search(input).sets).toEqual([[1, 3], [2, 3]]);
    expect(JSON.stringify(input)).toBe(before);
  });
});
