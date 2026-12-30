// KRI in the event editor (with the forum's switch: its policy section names the AI host). One line, one flow: the
// first message is the announcement or a few words, the server fills what it says; then KRI's line asks the next thing
// the card still lacks (lib/eventFill nextQuestion over the form as it stands, so a row filled by hand is never asked)
// and the answer goes into the same field. The form is the conversation's memory and its preview; never a publish unseen.
import { api, ApiErr } from '../../lib/api';
import { say } from '../../lib/state/ui.svelte';
import { data } from '../../lib/state/data.svelte';
import { session } from '../../lib/state/session.svelte';
import { SANTA_ON } from '../../lib/santa';
import { sw } from '../../lib/i18n/staff';
import { haptic } from '../../lib/tg';
import { marked, missing, nextQuestion, updateDraft, type ChatFill, type Differs, type Marked } from '../../lib/eventFill';
import type { Editor } from './editorState.svelte';

const str = (v: string) => v.trim() || undefined;
const num = (v?: number) => (v ? String(v) : '');
const FILL_FACTS = ['title', 'date', 'endDate', 'start', 'end', 'place', 'description', 'paid', 'price', 'seats', 'registration', 'regDate', 'regTime', 'teams',
  'teamMin', 'teamMax', 'teamCap', 'online', 'tba', 'visibility', 'meeting', 'partner'] as const;
export type Differ = { k: Differs | 'onlineUrl'; v: string };

// the fill refused: a limit, a busy AI, too little to go on
export function fillSay(e: unknown, emoji: string) {
  const c = e instanceof ApiErr ? e.code : '';
  say(sw(c === 'rate_limited' ? 'as.limit' : c === 'unavailable' ? 'as.busy' : c === 'bad_input' ? 'ed.fillShort' : 'common.error'), emoji);
}

export class Kri {
  ed: Editor;
  constructor(ed: Editor) { this.ed = ed; }

  on = $derived.by(() => !this.ed.id && !!session.board);
  known = $state<ChatFill>({}); // what KRI was told that the form can't say by itself (free on purpose, no limit on purpose, a department's name)
  turns = $state(0);
  filling = $state(false);
  ai = $state<Marked[]>([]); // the rows KRI filled, marked until touched
  fromAi = $state(false);
  fromChat = $state(false);
  differs = $state<Differ[]>([]);
  next: ReturnType<typeof nextQuestion> | 'event' = $derived.by(() => this.turns ? nextQuestion(this.facts(), this.ed.canPrice) : 'event'); // typed: a mutable field widens the literals to string
  lacks = $derived.by(() => this.fromAi ? missing({ ...this.ed.f, place: this.ed.placeText, tba: this.ed.f.tba || this.ed.f.online }) : []);
  unmark = (k: Marked) => { if (this.ai.includes(k)) this.ai = this.ai.filter((x) => x !== k); };

  // the form as facts (lib/eventFill ChatFill): only what is set; a default nobody chose is no fact
  facts(): ChatFill {
    const { f, blank, placeText } = this.ed, known = this.known;
    return {
      ...known, title: str(f.title), description: str(f.description),
      date: f.date && (f.date !== blank.date || known.date) ? f.date : undefined, start: f.start && (f.start !== blank.start || known.start) ? f.start : undefined,
      end: f.end || undefined, endDate: f.endDate || undefined,
      place: f.online || f.tba ? undefined : str(placeText), placeUrl: f.online || f.tba ? undefined : str(f.placeUrl),
      online: f.online || undefined, onlineUrl: f.online ? str(f.onlineUrl) : undefined, tba: f.tba && !f.online || undefined,
      paid: f.paid ? true : known.paid === false ? false : undefined, price: f.paid && +f.price > 0 ? +f.price : undefined,
      payTo: f.paid ? str(f.payTo) : undefined, payPhone: f.paid ? str(f.payPhone) : undefined, freeFirst: f.paid && +f.freeFirst > 0 ? +f.freeFirst : undefined,
      seats: f.cap === 'limited' && +f.seats > 0 ? +f.seats : f.cap === 'unlimited' ? 0 : undefined,
      registration: f.late ? 'end' : f.deadline ? 'date' : known.registration === 'start' ? 'start' : undefined,
      regDate: f.deadline ? f.regDate || undefined : undefined, regTime: f.deadline ? f.regTime || undefined : undefined,
      teams: f.teams ? true : known.teams === false ? false : undefined, teamMin: f.teams ? +f.teamMin || undefined : undefined, teamMax: f.teams ? +f.teamMax || undefined : undefined,
      teamCap: !f.teams ? undefined : +f.teamCap > 0 ? +f.teamCap : known.teamCap === 0 ? 0 : undefined,
      visibility: f.leaders ? 'leaders' : f.teamOnly ? 'members' : known.visibility === 'public' ? 'public' : undefined,
      meeting: f.teamOnly && f.meeting || undefined, partner: f.partner ? true : known.partner === false ? false : undefined,
      guestHost: f.partner ? str(f.host) : undefined, externalUrl: f.partner ? str(f.link) : undefined,
    };
  }

  // a fact into the form, each by its own row's rules (what this person may not set stays as it is)
  put(): { [K in keyof ChatFill]-?: (v: ChatFill[K] | undefined) => void } {
    const ed = this.ed, f = ed.f;
    return {
      title: (v) => { f.title = v ?? ''; }, description: (v) => { f.description = v ?? ''; },
      date: (v) => { f.date = v ?? ''; }, start: (v) => { f.start = v ?? ''; }, end: (v) => { f.end = v ?? ''; }, endDate: (v) => { f.endDate = v ?? ''; },
      emoji: (v) => { if (v && !f.cover) f.emoji = v; }, color: (v) => { if (v && !f.cover) f.color = v; }, // the look it picked, where no photo is
      tr: () => {}, // after the name and the description are in (tell)
      place: (v) => { ed.placeChoice = null; f.place = v ?? ''; if (v) f.tba = false; }, placeUrl: (v) => { f.placeUrl = v ?? ''; },
      online: (v) => { f.online = !!v; if (v) f.tba = false; }, onlineUrl: (v) => { f.onlineUrl = v ?? ''; }, tba: (v) => { f.tba = !!v; },
      paid: (v) => { f.paid = ed.canPrice && !!v; }, price: (v) => { if (ed.canPrice) f.price = num(v); },
      payTo: (v) => { if (ed.canPrice && v) f.payTo = v; }, payPhone: (v) => { if (ed.canPrice && v) f.payPhone = v; }, freeFirst: (v) => { if (ed.canPrice) f.freeFirst = num(v); },
      seats: (v) => { f.cap = v ? 'limited' : v === 0 ? 'unlimited' : ''; f.seats = num(v); },
      registration: (v) => { f.late = v === 'end'; ed.deadlineOn(v === 'date'); }, regDate: (v) => { if (v) f.regDate = v; }, regTime: (v) => { if (v) f.regTime = v; },
      teams: (v) => { f.teams = !!v; }, teamMin: (v) => { f.teamMin = String(v ?? 2); }, teamMax: (v) => { f.teamMax = String(v ?? 5); }, teamCap: (v) => { f.teamCap = num(v); },
      needsPhone: (v) => { f.needsPhone = !!v; }, santa: (v) => { f.santa = SANTA_ON && !!v; },
      volunteers: (v) => { f.vol = !ed.plain && !!v; f.volN = String(v ?? 5); }, volSenior: (v) => { f.volSenior = !ed.plain && !!v; },
      form: (v) => { f.form = (v ?? []).map((q) => ({ label: q.label, kind: q.kind, opts: (q.options ?? []).join(', '), required: q.required })); },
      visibility: (v) => { f.teamOnly = !ed.plain && v === 'members'; f.leaders = !ed.plain && ed.oversee && v === 'leaders'; },
      leadersFrom: (v) => { f.leadersFrom = v ?? 'president'; }, meeting: (v) => { f.meeting = !ed.plain && !!v; }, forBoard: (v) => { f.forBoard = !ed.plain && !!v; },
      schoolOnly: (v) => { if (ed.school) ed.schoolOnly = v; },
      cohost: (v) => {
        const name = v?.toLowerCase(), clubs = name && ed.coOk ? data.orgs.filter((o) => o.kind === 'club' && o.id !== ed.org && [o.name, o.short, o.abbr].some((x) => x?.toLowerCase() === name)) : [];
        if (clubs.length === 1) ed.coWant = clubs[0];
      },
      department: (v) => { const g = ed.tagNamed(v); if (g) { f.meetingTag = g.id; f.forBoard = false; } }, // not read yet: readTags takes it from `known`
      memo: (v) => { if (v && ed.full && !ed.member && (!ed.asStaff || ed.lent)) f.memo = v; },
      partner: (v) => { f.partner = ed.canPartner && !!v; }, guestHost: (v) => { if (ed.canPartner) f.host = v ?? ''; }, externalUrl: (v) => { if (ed.canPartner) f.link = v ?? ''; },
    };
  }

  tell = async () => {
    const ed = this.ed, text = ed.said.trim();
    if (!text || this.filling) return;
    haptic.tap(); ed.touch(); this.filling = true;
    const asked = this.next, was = this.facts();
    try {
      // only the message and the event's own facts: never the payment contacts
      const have = Object.fromEntries(FILL_FACTS.map((k) => [k, was[k]])) as ChatFill;
      const patch = await api.eventFill(ed.org, text, have, asked);
      if (ed.gone) return;
      const next = updateDraft(was, patch);
      // what the form already says is never overwritten in passing: the new value waits for a tap ("differs"); the
      // answer to the question asked does overwrite it
      const wait: Differ[] = [];
      for (const k of ['date', 'start', 'end', 'place', 'price'] as const) {
        if (was[k] === undefined || next[k] === undefined || String(next[k]) === String(was[k]) || asked === k) continue;
        wait.push({ k, v: String(next[k]) });
        Object.assign(next, { [k]: was[k] });
      }
      if (was.place && next.online && asked !== 'place') { // a meeting link over a place already set: the same
        if (next.onlineUrl) wait.push({ k: 'onlineUrl', v: next.onlineUrl });
        Object.assign(next, { online: was.online, onlineUrl: was.onlineUrl, tba: was.tba, place: was.place, placeUrl: was.placeUrl });
      }
      const keys = [...new Set([...Object.keys(was), ...Object.keys(next)])] as (keyof ChatFill)[];
      const changed = keys.filter((k) => JSON.stringify(was[k]) !== JSON.stringify(next[k]));
      const put = this.put();
      for (const k of changed) (put[k] as ((v: unknown) => void) | undefined)?.(next[k]);
      // the announcement came in all three languages: sent with the save while its name and description stand
      if (changed.includes('tr')) ed.ownTr = next.tr && { tr: next.tr, title: ed.f.title.trim(), description: ed.f.description.trim() };
      this.known = next;
      this.differs = [...this.differs.filter((d) => !wait.some((w) => w.k === d.k)), ...wait.filter((w) => w.k !== 'price' || ed.canPrice)];
      const got = (k: keyof ChatFill) => (changed.includes(k) ? next[k] : undefined);
      this.ai = [...new Set([...this.ai, ...marked({ title: got('title') as string, date: got('date') as string, endDate: got('endDate') as string, start: got('start') as string,
        end: got('end') as string, place: got('place') as string, description: got('description') as string, price: got('price') as number }, ed.canPrice)])];
      if (changed.length || wait.length) { haptic.ok(); ed.said = ''; this.turns++; this.fromAi = true; this.fromChat = true; }
      else { haptic.error(); say(sw('ed.fillNone'), 'thinking_face_3d'); }
    } catch (e) {
      if (ed.gone) return;
      haptic.error(); fillSay(e, 'pleading_face_3d');
    } finally { this.filling = false; }
  };

  // a differing value tapped: the form takes it
  take(d: Differ) {
    const f = this.ed.f;
    haptic.tap();
    if (d.k === 'price') { f.paid = true; f.price = d.v; } else if (d.k === 'onlineUrl') { f.online = true; f.onlineUrl = d.v; f.tba = false; }
    else if (d.k === 'place') { this.put().place(d.v); f.placeUrl = ''; } else f[d.k] = d.v;
    this.differs = this.differs.filter((x) => x !== d);
  }
}
