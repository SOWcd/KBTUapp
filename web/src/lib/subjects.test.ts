import { describe, expect, it } from 'vitest';
import { answerOf, byName, fold, freeWords, subjectOf, withAnswer, withWords } from './subjects';
import { reviewParts } from './reviewParts';

const CALC = '\u0418\u0441\u0447\u0438\u0441\u043b\u0435\u043d\u0438\u0435 2';
describe('subjects', () => {
  it('folds spacing, case and look-alikes as the server tool does', () => {
    expect(fold(' \u0418\u0441\u0447\u0438\u0441\u043b\u0435\u043d\u0438\u0435  2 ')).toBe(fold(CALC));
    expect(fold('\u0410\u043d\u0433\u043b\u0438\u0439\u0441\u043a\u0438\u0439 (B1)')).toBe(fold('\u0410\u043d\u0433\u043b\u0438\u0439\u0441\u043a\u0438\u0439(\u04121)')); // Latin B, Cyrillic V
  });
  it("finds a class's card by any of its names", () => {
    const idx = byName([{ id: 'a1', names: { ru: CALC, kk: CALC, en: 'Calculus 2' }, alt: ['Calculus II'], codes: ['MAT1246'], credits: 3, school: null }]);
    const c = { weekday: 1, begins: '09:00', ends: '10:00', subject: 'Linear Algebra', kind: null, room: null, teacher: null };
    expect(subjectOf(c, idx)).toBeUndefined();
    expect(subjectOf({ ...c, names: { ru: CALC + ' ' } }, idx)?.id).toBe('a1');
    expect(subjectOf({ ...c, subject: 'calculus  ii' }, idx)?.id).toBe('a1'); // English, another spelling
  });
  it("keeps a review's answers as lines on top, in the questions' order, the free words under them", () => {
    const Q = ['T', 'G', 'A'];
    let s = withAnswer('', Q, 'G', 'fair');
    expect(s).toBe('G: fair\n');
    s = withAnswer(s + 'easy to pass', Q, 'T', 'Smith');
    expect(s).toBe('T: Smith\nG: fair\neasy to pass');
    expect(answerOf(s, 'G')).toBe('fair');
    expect(answerOf(s, 'A')).toBe('');
    s = withAnswer(s, Q, 'G', 'strict');
    expect(s).toBe('T: Smith\nG: strict\neasy to pass');
    expect(withAnswer(s, Q, 'T', ' ')).toBe('G: strict\neasy to pass');
    expect(withAnswer(withAnswer(s, Q, 'T', ''), Q, 'G', '')).toBe('easy to pass');
  });
  it("shows the free words alone in the field, and a review's answers apart on its card", () => {
    const Q = ['T', 'G'], s = withWords('T: Smith\nG: fair\n', '', 'easy\nto pass');
    expect(s).toBe('T: Smith\nG: fair\neasy\nto pass');
    expect(freeWords(s, Q)).toBe('easy\nto pass');
    expect(withWords(s, freeWords(s, Q), 'hard')).toBe('T: Smith\nG: fair\nhard');
    expect(withWords('T: Smith', freeWords('T: Smith', Q), 'h')).toBe('T: Smith\nh');
    expect(withWords('old', 'old', 'new')).toBe('new');
    expect(reviewParts('\u{1F4DA} Physics\n\nTeacher: Smith\nGrading: Fair\nTip: no')).toEqual({ answers: [['Teacher', 'Smith'], ['Grading', 'Fair'], ['Tip', 'no']], words: '' });
    expect(reviewParts('Clear lectures.\nGrading: Fair')).toEqual({ answers: [], words: 'Clear lectures.\nGrading: Fair' });
  });
});
