// The event editor's form (EventEditor): its shape, a new one, an event read into it, and what stops a save.
import type { EventFull, Media, MemoAsks, Id, CoverFormat } from '../../lib/api';
import { PICK_EMOJI } from '../../lib/emoji';
import { placeOf, t } from '../../lib/i18n/index.svelte';
import { sw } from '../../lib/i18n/staff';
import { campusPlace } from '../../lib/campusPlace';
import { fmtPhone } from '../../lib/phone';
import { placeError, type PlaceChoice } from '../../lib/placeForm';
import { nowTs, time, dateInput, multiDay, endTime } from '../../lib/time';
import { BRAND, COLORS } from './eventMedia.svelte';

// a new event starts on a random emoji and colour: fewer look alike when nobody picks
const any = <T>(xs: T[]) => xs[Math.floor(Math.random() * xs.length)];

// payTo: the name Kaspi prints for the recipient, prefilled
export const blankForm = (payTo: string) => ({ emoji: any(PICK_EMOJI), color: any(COLORS), cover: null as Media | null, formats: {} as NonNullable<Media['formats']>, slides: [] as Media[], videoId: null as Id | null, wideVideoId: null as Id | null, title: '', date: dateInput(nowTs() + 7 * 86400), start: '18:00',
  end: '', endDate: '', place: '', placeUrl: '', online: false, onlineUrl: '', description: '', cap: '' as '' | 'limited' | 'unlimited', seats: '', firstYear: false, needsPhone: false, santa: false, vol: false, volN: '5', volSenior: false, teams: false, teamMin: '2', teamMax: '5', teamCap: '', teamOnly: false, leaders: false, leadersFrom: 'president' as 'president' | 'vice' | 'head',
  meeting: false, meetingTag: null as Id | null, forBoard: false,
  partner: false, host: '', link: '',
  form: [] as { label: string; kind: 'text' | 'choice'; opts: string; required: boolean }[], // the questions at sign-up
  paid: false, price: '', payTo, payPhone: '', freeFirst: '', deadline: false, late: false, regDate: '', regTime: '18:00',
  tba: false, memo: { room: { any: true, projector: false, capacity: null } } as MemoAsks });
export type EventForm = ReturnType<typeof blankForm>;

// an event read into the form, its text as typed (api original)
export function formOf(e: EventFull, payTo: string): EventForm {
  const f: EventForm = { emoji: e.emoji ?? PICK_EMOJI[0], color: e.color ?? BRAND, cover: e.cover, formats: e.cover?.formats ?? {}, slides: e.slides ?? [], videoId: e.video?.id ?? null, wideVideoId: e.wideVideo?.id ?? null, title: e.title, date: dateInput(e.startsAt), start: time(e.startsAt),
    end: endTime(e.startsAt, e.endsAt), endDate: multiDay(e.startsAt, e.endsAt) ? dateInput(e.endsAt) : '', place: e.place, placeUrl: e.placeUrl ?? '', online: !!e.online, onlineUrl: e.onlineUrl ?? '', description: e.description,
    cap: e.seats ? 'limited' : 'unlimited', seats: e.seats ? String(e.seats) : '', firstYear: e.firstYear, needsPhone: !!e.needsPhone, santa: !!e.santa, vol: !!e.volunteers, volN: String(e.volunteers?.need ?? 5), volSenior: !!e.volunteers?.senior,
    teams: !!e.teamMax, teamMin: String(e.teamMin ?? 2), teamMax: String(e.teamMax ?? 5), teamCap: e.teamCap ? String(e.teamCap) : '', teamOnly: e.visibility === 'members', leaders: e.visibility === 'leaders', leadersFrom: e.leadersFrom ?? 'president',
    meeting: !!e.meeting, meetingTag: e.meetingTag ?? null, forBoard: !!e.forBoard,
    partner: !!e.guestHost, host: e.guestHost ?? '', link: e.guestHost ? e.externalUrl ?? '' : '',
    form: (e.form ?? []).map((q) => ({ label: q.label, kind: q.kind, opts: (q.options ?? []).join(', '), required: q.required })),
    paid: !!e.price, price: e.price ? String(e.price) : '', payTo: e.payToName ?? payTo, payPhone: fmtPhone(e.payPhone ?? ''), freeFirst: e.freeFirst ? String(e.freeFirst) : '',
    deadline: !!e.regUntil, late: !!e.lateSignup, regDate: e.regUntil ? dateInput(e.regUntil) : '', regTime: e.regUntil ? time(e.regUntil) : '18:00',
    tba: !e.place && !e.placeUrl && !e.online, memo: e.memo ?? {} };
  if (campusPlace(e.place)) { f.place = placeOf(e.place); f.placeUrl = ''; }
  return f;
}

// a choice question's options, typed with commas: "S, M, L"
export const opts = (s: string) => [...new Set(s.split(',').map((o) => o.trim()).filter(Boolean))];
const GUEST_BANNED = /kbtu|\u043a\u0431\u0442\u0443|dmp|\u0434\u043c\u043f|council|\u0441\u043e\u0432\u0435\u0442|school/i; // the server's own rule

// each row's error, '' when fine; they show after the first submit
export function formErrors(f: EventForm, x: { startTs: number; endTs: number | null; regTs: number; live: boolean; placeChoice: PlaceChoice | null; isMeeting: boolean;
  canPrice: boolean; capSeats: number | null; teamsOk: boolean; regMode: 'start' | 'date' | 'end'; santaDrawn: boolean }) {
  const { startTs, endTs, regTs, live } = x;
  return {
    title: f.title.trim() ? '' : t('ed.need'),
    when: !Number.isFinite(startTs) || f.endDate && endTs == null ? t('ed.need') : !live && startTs <= nowTs() ? sw('ed.past') : endTs != null && endTs <= startTs ? sw('ed.endEarly') : '',
    place: placeError(f, x.placeChoice),
    // capacity is a choice, never a default (the server refuses an event without it): a number, or no limit
    seats: x.isMeeting || f.partner || x.capSeats ? '' : !f.cap ? sw('ed.capNeed') : f.cap === 'unlimited' || Number.isInteger(+f.seats) && +f.seats > 0 ? '' : sw('ed.seatsRange'),
    price: !x.canPrice || !f.paid || (Number.isInteger(+f.price) && +f.price >= 1 && +f.price <= 1_000_000) ? '' : sw('ed.priceRange'),
    payTo: !x.canPrice || !f.paid || f.payTo.trim().length >= 2 ? '' : sw('ed.payToShort'),
    payPhone: !x.canPrice || !f.paid || /^(\+?7|8)?7\d{9}$/.test(f.payPhone.replace(/[\s()-]/g, '')) ? '' : sw('ed.phoneBad'),
    freeFirst: !x.canPrice || !f.paid || !f.freeFirst || (Number.isInteger(+f.freeFirst) && +f.freeFirst >= 0 && +f.freeFirst <= 5000) ? '' : sw('ed.freeFirstRange'),
    host: !f.partner ? '' : !f.host.trim() || f.host.trim().length > 60 ? t('ed.need') : GUEST_BANNED.test(f.host) ? sw('ed.partnerOwn') : '',
    link: !f.partner || /^https:\/\/[^\s/?#]+\.[^\s/?#]+(?:[/?#]\S*)?$/.test(f.link.trim()) ? '' : sw('ed.partnerLinkBad'),
    // the server's own rule (evfields.clean_questions)
    form: new Set(f.form.map((q) => q.label.trim().replace(/\s+/g, ' ').toLowerCase())).size < f.form.length || f.form.some((q) => q.label.trim().length < 2
      || q.kind === 'choice' && (opts(q.opts).length < 2 || opts(q.opts).length > 8 || opts(q.opts).some((o) => o.length > 40))) ? sw('ed.formBad') : '',
    teams: !f.teams || !x.teamsOk || (Number.isInteger(+f.teamMin) && Number.isInteger(+f.teamMax) && +f.teamMin >= 2 && +f.teamMax <= 10 && +f.teamMin <= +f.teamMax) ? '' : sw('ed.teamsBad'),
    teamCap: !f.teams || !x.teamsOk || f.teamCap === '' || (Number.isInteger(+f.teamCap) && +f.teamCap >= 2 && +f.teamCap <= 500) ? '' : sw('ed.teamCapBad'),
    reg: x.regMode !== 'date' ? '' : !Number.isFinite(regTs) ? sw('ed.regInvalid') : Number.isFinite(startTs) && regTs > startTs ? sw('ed.regLate') : f.santa && !x.santaDrawn && Number.isFinite(startTs) && regTs > startTs - 3600 ? t('santa.badUntil') : !live && regTs <= nowTs() ? sw('ed.past') : '',
  };
}

// the pages: the main one, and a stack pushed over it ('more' and 'cover' push a second level); each one's title
export type Page = 'cover' | `cover.${CoverFormat}` | 'place' | 'about' | 'price' | 'seats' | 'reg' | 'who' | 'more' | 'video' | 'form' | 'vol' | 'teams' | 'partner' | 'cohost' | 'memo' | 'check';
export const PAGE: Record<Exclude<Page, `cover.${CoverFormat}`>, string> = { cover: 'ed.cover', place: 'ed.place', about: 'ed.about', price: 'ex.price', seats: 'ed.seats',
  reg: 'ex.regUntil', who: 'cap.visibility', more: 'ex.more', video: 'ed.video', form: 'cap.questions', vol: 'ed.vol', teams: 'ed.teams', partner: 'cap.partner', cohost: 'cap.cohost', memo: 'studio.memoShort', check: 'ex.checkTitle' };

// "Check my event": the notes that stop even a live event's Save
export const SERIOUS = new Set(['priceText', 'priceDiff', 'past', 'seatsText']);

// the server's refusals of a save, by its message
export const SAVE_ERR: Partial<Record<string, () => string>> = { partner: () => sw('ed.partnerBad'), taken: () => sw('ed.partnerTaken'), paid: () => t('ed.paidLocked'), paid_audience: () => sw('ed.audienceLocked'),
  price: () => sw('ed.paidOfficial'), drafts: () => sw('rv.limit'), cohost: () => t('co.bad'), needs_phone: () => sw('ed.phoneLocked'),
  santa_signed: () => sw('santa.locked'), santa_until: () => t('santa.badUntil'), santa_audience: () => sw('santa.audience') };
