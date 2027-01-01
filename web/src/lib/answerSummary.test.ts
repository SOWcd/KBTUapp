import { describe, expect, it } from 'vitest';
import type { Attendee, Question } from './api';
import { answerSummary } from './answerSummary';

const building: Question = { label: 'Building', kind: 'choice', options: ['A', 'B', 'C'], required: false };
const note: Question = { label: 'Note', kind: 'text', required: false };
const person = (status: Attendee['status'], answers?: Attendee['answers']) => ({ status, answers });
const answer = (a: string, q = 'Building') => ({ q, a });

describe('sign-up answer summary', () => {
  it('counts going only, including people without answers, and keeps zero choices', () => {
    const result = answerSummary([
      person('going', [answer('A')]), person('going', [answer('A')]), person('going', [answer('B')]), person('going'),
      person('hold', [answer('C')]), person('waitlist', [answer('C')]), person('cancelled', [answer('C')]),
    ], [building]);
    expect(result).toEqual({ going: 4, questions: [{ label: 'Building', answered: 3, earlier: false,
      bars: [{ label: 'A', count: 2 }, { label: 'B', count: 1 }, { label: 'C', count: 0 }] }] });
  });

  it('shows current questions before anyone answers without inventing responses', () => {
    const empty = answerSummary([], [building, note]);
    expect(empty.going).toBe(0);
    expect(empty.questions.map((q) => q.answered)).toEqual([0, 0]);
    expect(empty.questions[0].bars.map((b) => b.count)).toEqual([0, 0, 0]);
    expect(empty.questions[1].bars).toEqual([]);
    expect(answerSummary([person('going', null), person('going', [answer('   ')])], [building]).questions[0].answered).toBe(0);
    expect(answerSummary([])).toEqual({ going: 0, questions: [] });
  });

  it('does not attach earlier answers to a renamed or reordered question', () => {
    const result = answerSummary([person('going', [answer('A'), answer('Quiet room', 'Note')])], [
      { ...note, label: 'Dietary needs' }, { ...building, label: 'Dorm building' },
    ]);
    expect(result.questions.map(({ label, answered, earlier }) => ({ label, answered, earlier }))).toEqual([
      { label: 'Dietary needs', answered: 0, earlier: false }, { label: 'Dorm building', answered: 0, earlier: false },
      { label: 'Building', answered: 1, earlier: true }, { label: 'Note', answered: 1, earlier: true },
    ]);
    expect(result.questions[2].bars).toEqual([]); // the old kind was never stored
  });

  it('keeps an option removed after signup and gives a newly added option zero', () => {
    const result = answerSummary([person('going', [answer('A')]), person('going', [answer('B')])], [
      { ...building, options: ['C', 'B', 'D'] },
    ]);
    expect(result.questions[0]).toEqual({ label: 'Building', answered: 2, earlier: true, bars: [
      { label: 'C', count: 0 }, { label: 'B', count: 1 }, { label: 'D', count: 0 }, { label: 'A', count: 1 },
    ] });
  });

  it('summarizes a small repeated vocabulary, but only counts unique or long prose', () => {
    const summarize = (values: string[]) => answerSummary(values.map((a) => person('going', [answer(a, 'Note')])), [note]).questions[0];
    expect(summarize(['A', 'A', 'B', 'B']).bars).toEqual([{ label: 'A', count: 2 }, { label: 'B', count: 2 }]);
    for (const values of [['A', 'B'], ['A', 'A', 'one-off'], ['x'.repeat(41), 'x'.repeat(41)],
      Array.from({ length: 14 }, (_, i) => String(i % 7))]) {
      expect(summarize(values)).toMatchObject({ answered: values.length, bars: [] });
    }
  });

  it('retains removed questions and counts under their saved wording', () => {
    const result = answerSummary([person('going', [answer('A')]), person('going', [answer('A')])]);
    expect(result.questions).toEqual([{ label: 'Building', answered: 2, earlier: true, bars: [{ label: 'A', count: 2 }] }]);
  });

  it('does not manufacture answer totals from a co-host roster with redacted answers', () => {
    expect(answerSummary([person('going', null), person('going', null)])).toEqual({ going: 2, questions: [] });
  });
});
