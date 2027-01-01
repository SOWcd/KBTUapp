// A Google or Microsoft form linked in a new event, its questions taken over as the event's own sign-up (the server's
// formimport.py reads the form; evfields.clean_questions is the sign-up's rule). All of it fits, or nothing is taken and
// the link stays with the reason: no question is cut or dropped silently. Only what the app knows by itself goes (the
// name, "will you come?"), and a phone question turns on the sign-up's own phone switch.
import type { ResearchImport } from './api';
import { linked } from './social';

const QUESTIONS = 5, LABEL = 80, OPTIONS = 8, OPTION = 40; // evfields QUESTIONS_MAX, QUESTION_MAX, 2-8 options, OPTION_MAX

const FORM = /^https:\/\/(?:docs\.google\.com\/forms\/|forms\.gle\/|forms\.office\.com\/|forms\.microsoft\.com\/|forms\.cloud\.microsoft\/)/i;
/** The first form's link in a text (addresses as `linked` reads them); null: none. */
export const formLink = (text: string): string | null => linked(text).find((p) => p.url && FORM.test(p.url))?.url ?? null;

export type Asked = { label: string; kind: 'text' | 'choice'; opts: string; required: boolean }; // EventForm's `form` row
export type Why = 'unread' | 'signin' | 'file' | 'misfit' | 'many';
export type Takeover = { form: Asked[]; phone: boolean } | { why: Why; label?: string };

const words = (s: string) => s.toLowerCase().replace(/\(.*?\)/g, ' ').replace(/[*:?.!]+/g, ' ').replace(/\s+/g, ' ').trim();
// the name in ru, kk and en, alone or together ("full name", "name and surname"), "your" before it
const NAME_W = '(?:\u0444\u0438\u043e|\u0444 \u0438 \u043e|\u0438\u043c\u044f|\u0444\u0430\u043c\u0438\u043b\u0438\u044f|\u043e\u0442\u0447\u0435\u0441\u0442\u0432\u043e|\u0430\u0442\u044b|\u0436\u04e9\u043d\u0456|\u0442\u0435\u0433\u0456|\u0435\u0441\u0456\u043c\u0456?|name|full name|first name|last name|surname)';
const NAME = new RegExp(`^(?:\u0432\u0430\u0448[\u0430\u0435\u0438]?|\u0442\u0432\u043e[\u0435\u0451]|\u0442\u0432\u043e\u0438|your|\u0441\u0456\u0437\u0434\u0456\u04a3|\u0441\u0435\u043d\u0456\u04a3)? ?${NAME_W}(?: ?(?:,|\u0438|and|-|/|\u0436\u04d9\u043d\u0435)? ?${NAME_W})*$`);
const PHONE = /\u0442\u0435\u043b\u0435\u0444\u043e\u043d|phone|whats ?app|\u0432\u0430\u0442\u0441\u0430\u043f/;
// "will you come?" to this event alone, answered yes, no or maybe: "have you taken part before?", "will you need a bus?" and "will you come with a friend?" stay
const ATTEND = new RegExp('^(?:'
  + '(?:(?:\u0442\u044b|\u0432\u044b) )?(?:(?:\u043f\u0440\u0438\u0434[\u0435\u0451]|\u0441\u043c\u043e\u0436\u0435\u0448\u044c \u043f\u0440\u0438\u0439|\u0441\u043c\u043e\u0436\u0435\u0442\u0435 \u043f\u0440\u0438\u0439)(?:\u0448\u044c|\u0442\u0435|\u0442\u0438)|\u0431\u0443\u0434\u0435\u0448\u044c|\u0431\u0443\u0434\u0435\u0442\u0435)(?: \u043b\u0438)?(?: (?:\u0442\u044b|\u0432\u044b))?(?: \u043d\u0430 (?:\u0441\u043e\u0431\u044b\u0442\u0438[\u0438\u0435]|\u043c\u0435\u0440\u043e\u043f\u0440\u0438\u044f\u0442\u0438[\u0438\u0435]|\u0432\u0441\u0442\u0440\u0435\u0447[\u0435\u0443]|\u0438\u0432\u0435\u043d\u0442[\u0435]?))?'
  + '|(?:will|can|are) you (?:come|coming|be there|attend|attending|join|joining)(?: us)?(?: (?:to )?(?:the|this) (?:event|meeting))?'
  + '|(?:(?:\u0441\u0435\u043d|\u0441\u0456\u0437) )?(?:\\S+[\u049b\u043a\u0493\u0433][\u0430\u0435] )?(?:\u043a\u0435\u043b\u0435|\u049b\u0430\u0442\u044b\u0441\u0430)(?:\u0441[\u0456\u044b]\u04a3|\u0441[\u0456\u044b]\u0437|\u043c[\u0456\u044b]\u043d)(?: [\u0431\u043c][\u0430\u0435])?'
  + ')$');
const YES_NO = /^(?:\u0434\u0430|\u043d\u0435\u0442|yes|no|\u0438\u04d9|\u0438\u044f|\u0436\u043e\u049b|maybe|\u0432\u043e\u0437\u043c\u043e\u0436\u043d\u043e|\u043c\u043e\u0436\u0435\u0442 \u0431\u044b\u0442\u044c|\u043d\u0435 \u0437\u043d\u0430\u044e|\u043c\u04af\u043c\u043a\u0456\u043d)(?:[ ,]|$)/;

/** The form's questions after the ones already asked (`have`), or why the form can't be taken over. */
export function takeover(d: ResearchImport, have: Asked[]): Takeover {
  const skip = d.skipped[0];
  if (skip) return skip.why === 'file' ? { why: 'file' } : skip.why === 'limit' ? { why: 'many' } : { why: 'misfit', label: skip.label };
  const form = [...have];
  let phone = false;
  for (const q of d.questions) {
    const w = words(q.label), text = q.type === 'text' || q.type === 'long', label = q.label.trim();
    if (text && NAME.test(w)) continue;
    if (text && PHONE.test(w)) { phone = true; continue; }
    if (q.type === 'choice' && ATTEND.test(w) && (q.options ?? []).every((o) => YES_NO.test(words(o)))) continue;
    if (form.some((x) => x.label.trim().toLowerCase() === label.toLowerCase())) continue; // asked already
    const choice = q.type === 'scale' ? ['1', '2', '3', '4', '5'] : q.type === 'choice' ? q.options ?? [] : null; // formimport keeps 1 to 5 scales only
    if (!text && !choice || q.other || label.length < 2 || label.length > LABEL
      || choice && (choice.length < 2 || choice.length > OPTIONS || choice.some((o) => o.length > OPTION || o.includes(',')))) // the editor parts options by commas
      return { why: 'misfit', label };
    form.push({ label, kind: choice ? 'choice' : 'text', opts: choice ? choice.join(', ') : '', required: !!q.required });
  }
  return form.length > QUESTIONS ? { why: 'many' } : { form, phone };
}
