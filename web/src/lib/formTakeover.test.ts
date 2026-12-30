import { describe, expect, it } from 'vitest';
import type { ResearchImport } from './api';
import { formLink, takeover } from './formTakeover';

type Q = ResearchImport['questions'][number];
const form = (questions: Q[], skipped: ResearchImport['skipped'] = []): ResearchImport => ({ title: 'T', goal: '', questions, skipped });
const text = (label: string, required = false): Q => ({ type: 'long', label, required });
const choice = (label: string, options: string[], other = false): Q => ({ type: 'choice', label, required: true, options, other });

describe('formLink', () => {
  it('finds a Google or Microsoft form in a text, its link however placed in the text', () => {
    expect(formLink('\u0417\u0430\u043f\u0438\u0441\u044c: https://forms.gle/AbC123, \u0436\u0434\u0451\u043c!')).toBe('https://forms.gle/AbC123');
    expect(formLink('Sign up https://docs.google.com/forms/d/e/1FAIpQ/viewform')).toBe('https://docs.google.com/forms/d/e/1FAIpQ/viewform');
    expect(formLink('https://forms.office.com/r/EhSx')).toBe('https://forms.office.com/r/EhSx');
    expect(formLink('Slides https://docs.google.com/presentation/d/1 and https://example.org/forms/')).toBeNull();
  });
});

describe('takeover', () => {
  it('takes a whole form: text, choice and a 1 to 5 scale, required kept', () => {
    const got = takeover(form([text('\u041f\u043e\u0447\u0435\u043c\u0443 \u0445\u043e\u0447\u0435\u0448\u044c \u0443\u0447\u0430\u0441\u0442\u0432\u043e\u0432\u0430\u0442\u044c?', true), choice('\u041a\u0443\u0440\u0441', ['1', '2', '3', '4']),
      { type: 'scale', label: '\u041e\u043f\u044b\u0442 \u0432 \u0434\u0435\u0431\u0430\u0442\u0430\u0445', required: false }]), []);
    expect(got).toEqual({ phone: false, form: [
      { label: '\u041f\u043e\u0447\u0435\u043c\u0443 \u0445\u043e\u0447\u0435\u0448\u044c \u0443\u0447\u0430\u0441\u0442\u0432\u043e\u0432\u0430\u0442\u044c?', kind: 'text', opts: '', required: true },
      { label: '\u041a\u0443\u0440\u0441', kind: 'choice', opts: '1, 2, 3, 4', required: true },
      { label: '\u041e\u043f\u044b\u0442 \u0432 \u0434\u0435\u0431\u0430\u0442\u0430\u0445', kind: 'choice', opts: '1, 2, 3, 4, 5', required: false }] });
  });

  it('drops what the app knows (the name, "will you come?") and turns a phone question into the phone switch', () => {
    const got = takeover(form([text('\u0424\u0418\u041e', true), text('\u0410\u0442\u044b-\u0436\u04e9\u043d\u0456'), text('Full name *'), text('\u0418\u043c\u044f \u0438 \u0444\u0430\u043c\u0438\u043b\u0438\u044f (\u043f\u043e\u043b\u043d\u043e\u0441\u0442\u044c\u044e)'),
      choice('\u041f\u0440\u0438\u0434\u0451\u0448\u044c?', ['\u0414\u0430', '\u041d\u0435\u0442', '\u041c\u043e\u0436\u0435\u0442 \u0431\u044b\u0442\u044c']), text('\u041d\u043e\u043c\u0435\u0440 \u0442\u0435\u043b\u0435\u0444\u043e\u043d\u0430 (WhatsApp)', true), text('\u041d\u0430\u0437\u0432\u0430\u043d\u0438\u0435 \u043a\u043e\u043c\u0430\u043d\u0434\u044b')]), []);
    expect(got).toEqual({ phone: true, form: [{ label: '\u041d\u0430\u0437\u0432\u0430\u043d\u0438\u0435 \u043a\u043e\u043c\u0430\u043d\u0434\u044b', kind: 'text', opts: '', required: false }] });
  });

  it('keeps a yes-or-no question that is not "will you come?"', () => {
    const yn = (label: string) => takeover(form([choice(label, ['\u0414\u0430', '\u041d\u0435\u0442'])]), []);
    for (const q of ['\u0423\u0447\u0430\u0441\u0442\u0432\u043e\u0432\u0430\u043b \u043b\u0438 \u0442\u044b \u0440\u0430\u043d\u044c\u0448\u0435?', '\u0411\u0443\u0434\u0435\u0448\u044c \u043b\u0438 \u0442\u044b \u043d\u043e\u0447\u0435\u0432\u0430\u0442\u044c?', '\u041f\u0440\u0438\u0434\u0451\u0448\u044c \u0441 \u0434\u0440\u0443\u0433\u043e\u043c?', 'Will you come with a friend?', '\u0414\u043e\u0441\u0442\u0430\u0440\u044b\u04a3\u043c\u0435\u043d \u043a\u0435\u043b\u0435\u0441\u0456\u04a3 \u0431\u0435?']) expect(yn(q)).toMatchObject({ form: [{ label: q }] });
    for (const q of ['\u041f\u0440\u0438\u0434\u0451\u0448\u044c?', '\u0412\u044b \u043f\u0440\u0438\u0434\u0451\u0442\u0435 \u043d\u0430 \u043c\u0435\u0440\u043e\u043f\u0440\u0438\u044f\u0442\u0438\u0435?', '\u0421\u043c\u043e\u0436\u0435\u0448\u044c \u043f\u0440\u0438\u0439\u0442\u0438?', '\u0411\u0443\u0434\u0435\u0448\u044c \u043d\u0430 \u0432\u0441\u0442\u0440\u0435\u0447\u0435?', 'Will you come?', 'Are you coming to the event?', '\u041a\u0435\u043b\u0435\u0441\u0456\u04a3 \u0431\u0435?', '\u0406\u0441-\u0448\u0430\u0440\u0430\u0493\u0430 \u049b\u0430\u0442\u044b\u0441\u0430\u0441\u044b\u04a3 \u0431\u0430?']) expect(yn(q)).toEqual({ phone: false, form: [] });
  });

  it('adds to the questions already written, a question asked twice once', () => {
    const have = [{ label: '\u041a\u0443\u0440\u0441', kind: 'text' as const, opts: '', required: false }];
    expect(takeover(form([text('\u043a\u0443\u0440\u0441'), text('\u0424\u0430\u043a\u0443\u043b\u044c\u0442\u0435\u0442')]), have)).toMatchObject({ form: [have[0], { label: '\u0424\u0430\u043a\u0443\u043b\u044c\u0442\u0435\u0442' }] });
  });

  it('keeps the link, with the reason, for anything the sign-up cannot hold', () => {
    const long = 'x'.repeat(81);
    expect(takeover(form([text('A?')], [{ label: 'CV', why: 'file' }]), [])).toEqual({ why: 'file' });
    expect(takeover(form([], [{ label: 'Grid', why: 'type' }]), [])).toEqual({ why: 'misfit', label: 'Grid' });
    expect(takeover(form([], [{ label: '0 to 10', why: 'scale' }]), [])).toEqual({ why: 'misfit', label: '0 to 10' });
    expect(takeover(form([], [{ label: 'Q21', why: 'limit' }]), [])).toEqual({ why: 'many' });
    expect(takeover(form([text(long)]), [])).toEqual({ why: 'misfit', label: long });
    expect(takeover(form([{ type: 'multi', label: 'Gadgets', options: ['A', 'B'] }]), [])).toEqual({ why: 'misfit', label: 'Gadgets' });
    expect(takeover(form([choice('Size', ['S', 'M'], true)]), [])).toEqual({ why: 'misfit', label: 'Size' }); // "Other" is free text
    expect(takeover(form([choice('Day', 'abcdefghi'.split(''))]), [])).toEqual({ why: 'misfit', label: 'Day' });
    expect(takeover(form([choice('Day', ['Monday, morning', 'Friday'])]), [])).toEqual({ why: 'misfit', label: 'Day' });
    expect(takeover(form([choice('Day', ['Mon', 'x'.repeat(41)])]), [])).toEqual({ why: 'misfit', label: 'Day' });
    expect(takeover(form(['A', 'B', 'C', 'D', 'E', 'F'].map((l) => text(`Q ${l}`))), [])).toEqual({ why: 'many' });
    // the name and the phone don't count towards the five
    expect(takeover(form([text('Name'), text('Phone'), ...['A', 'B', 'C', 'D', 'E'].map((l) => text(`Q ${l}`))]), [])).toMatchObject({ phone: true });
  });
});
