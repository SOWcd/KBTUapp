// The event editor's state (EventEditor and its pages): who is editing and what they may set, the form, what follows
// from it (the rows' values, the errors, the check), what goes to the server, the pages' stack and the text kept
// against a lost app. Made once per editor, while its component starts (its effects and draft live with it).
import { untrack } from 'svelte';
import CalendarPlus from '@lucide/svelte/icons/calendar-plus';
import PencilLine from '@lucide/svelte/icons/pencil-line';
import { check } from '../../lib/eventCheck';
import { eventDescription, eventLinks } from '../../lib/eventLinks';
import { formLink, takeover, type Takeover, type Why } from '../../lib/formTakeover';
import { api, ApiErr, original, staffEvents, staffOrg, type ClubTag, type CoverFormat, type EventFull, type EventInput, type Id, type OrgRef, type OwnTr } from '../../lib/api';
import { nameOf } from '../../lib/short';
import { close, say, type Overlay } from '../../lib/state/ui.svelte';
import { data, phrase } from '../../lib/state/data.svelte';
import { session } from '../../lib/state/session.svelte';
import { useDraft } from '../../lib/draft';
import { placeOf, t, money } from '../../lib/i18n/index.svelte';
import { sw, swn } from '../../lib/i18n/staff';
import { placeTextOf, splitGis, type PlaceChoice } from '../../lib/placeForm';
import { clubHit as hit } from '../../lib/search';
import { nowTs, relDay, dateInput, fromInputs, weekdayShort, dayMonthShort } from '../../lib/time';
import { haptic } from '../../lib/tg';
import { fmtPhone } from '../../lib/phone';
import { shade } from '../../lib/color';
import { may, RANK } from '../../lib/perms';
import { FORMATS, FMT_NAME, createEventMedia, type EventMedia } from './eventMedia.svelte';
import { blankForm, formErrors, formOf, opts, PAGE, SERIOUS, type EventForm, type Page } from './editorForm';
import { Kri } from './editorKri.svelte';

// the text that must not be lost: the name, the description, the place and what was being written to KRI
const textFields = ['title', 'description', 'place', 'placeUrl'] as const;
type TextField = typeof textFields[number];
type TextDraft = { fields: Partial<Record<TextField, { before: string; value: string }>>; announcement: string };

// a form's link is in a text (any way typed)
const has = (text: string, url: string) => eventLinks(text, [url]).length < eventLinks(text).length;
const WHY: Record<Why, 'ed.formUnread' | 'ed.formSignin' | 'ed.formFile' | 'ed.formMisfit' | 'ed.formMany'> = { unread: 'ed.formUnread', signin: 'ed.formSignin',
  file: 'ed.formFile', misfit: 'ed.formMisfit', many: 'ed.formMany' };

// a co-host on a row's value (a third of 375 px): a long name by its abbreviation
const coShort = (o: OrgRef) => (o.name.length > 12 && o.abbr) || nameOf(o);

export class Editor {
  overlay: Overlay;
  org: Id;
  id: Id | undefined;
  // staff: Admin's "an event for a club" (a new one only): the app's admin makes the club's draft with no role in it, the
  // save and the cover going as staff (api staffOrg), then runs it as any event opened from Admin (staffEvents); never
  // its money, its videos or its memo, which stay the club's own. The creator (lent) has its President's editor
  staff: boolean;
  // the name Kaspi prints for the recipient ("Alikhan S.", my short name): mine, as the one setting it up usually takes the money
  myKaspiName: string;
  blank: EventForm;
  media: EventMedia;
  kri: Kri;
  textDraft: ReturnType<typeof useDraft<TextDraft>>;
  pendingCreate?: { key: string; input: string; changed: boolean };
  panel: HTMLDivElement | undefined; // the editor's own element (focus, pickers)
  gone = false; // leaving: a late answer is dropped

  constructor(p: { overlay: Overlay; org: Id; id?: Id; staff: boolean }) {
    this.overlay = p.overlay; this.org = p.org; this.id = p.id; this.staff = p.staff;
    this.myKaspiName = session.me?.student && !untrack(() => this.asStaff) ? session.me.name : ''; // staff from Admin type the club's own
    this.blank = blankForm(this.myKaspiName);
    this.f = { ...this.blank };
    this.base = JSON.stringify(this.blank);
    this.loading = !!p.id;
    this.media = createEventMedia(() => this.f, () => this.gone);
    this.kri = new Kri(this);
    this.textDraft = useDraft<TextDraft>(`kb-editor-${p.org}-${p.id ?? 'new'}`);
    // his covers and videos go as the club's too (X-Staff-Org); on leaving, whatever was there before (a lent Studio's own)
    $effect(() => { if (!this.staff && !this.lent) return; const was = staffOrg.id; staffOrg.id = this.org; return () => { if (staffOrg.id === this.org) staffOrg.id = was; }; });
    $effect(() => { if (this.f.teamOnly && !this.tagsRead) this.readTags(); });
    // A pasted 2GIS share can include both the address and the URL.
    $effect(() => { if (splitGis(this.f)) { this.placeChoice = 'elsewhere'; haptic.ok(); say(phrase('say.gisLink'), 'globe_with_meridians_3d'); } });
    // the Kaspi number written as the phone shows it, as it's typed
    $effect(() => { const v = fmtPhone(this.f.payPhone); if (v !== this.f.payPhone) this.f.payPhone = v; });
    $effect(() => {
      if (!this.textBase || !this.mayKeepText) return;
      const fields: TextDraft['fields'] = {};
      for (const k of textFields) if (this.f[k] !== this.textBase[k]) fields[k] = { before: this.textBase[k], value: this.f[k] };
      this.textDraft.track(this.said.trim() || Object.keys(fields).length ? { fields, announcement: this.said } : null);
    });
    $effect(() => this.formScan());
    // the capsule's title, between Telegram's Back and ⋯: the event, or the page that is open
    $effect(() => { this.overlay.title = this.pageTitle || (this.live ? sw('ed.edit') : sw('ed.new')); this.overlay.icon = this.live ? PencilLine : CalendarPlus; });
  }

  // ---- who is editing, and what they may set
  // an event opened from Admin and edited here is staff's too: the club's DMP memo is neither shown nor sent (but to the creator)
  asStaff = $derived.by(() => this.staff || (!!this.id && staffEvents.has(this.id)));
  club = $derived(data.orgs.find((o) => o.id === this.org));
  oversee = $derived(!!this.club?.canOversee);
  mine = $derived(session.me?.memberships.find((m) => m.org.id === this.org));
  official = $derived(!!(this.club ?? this.mine?.org)?.official);
  full = $derived(this.official || !!this.club?.top); // the Ascent's top: an official club's tools
  // a student initiative: no @KBTUevents (KBTU's own offices are as official)
  initiative = $derived(!this.official && (this.club ?? this.mine?.org)?.kind === 'club');
  saved = $state<EventFull | null>(null); // the server's copy when editing
  // the creator alone gets its President's editor here (server core.can, lent_full): a new event, or any club's he opens
  // from Admin; `plain` is every other admin's, a plain public free event
  lent = $derived.by(() => this.asStaff && !!session.me?.founder && (this.staff || !!this.saved?.lentFull));
  plain = $derived.by(() => this.staff && !this.lent);
  // a member without the "events" right: the draft is theirs, the publishing the club's President's or a Vice's
  member = $derived(!this.asStaff && !!this.mine && !may(this.mine, 'events'));
  review = $derived(this.saved?.review ?? null);
  // a member's draft waiting for my answer (the club's President or a Vice): Publish here is the approval
  judge = $derived(!!this.review?.askedAt && !this.review.mine && (this.mine?.role === 'president' || this.mine?.role === 'vice'));
  // a club that lost the ✓ still sees its paid or partner event's rows, to switch them off (the server allows only that)
  canPrice = $derived.by(() => (this.lent || !this.staff && may(this.mine, 'money')) && (this.full || !!this.saved?.price));
  // a partner's event: an outside host's, posted by an official club or DMP; the link out instead of tickets
  canPartner = $derived(!this.member && (this.full || !this.plain && this.oversee) || !!this.saved?.guestHost);
  // "Only for <school>" (server organizing._school_only): a school's own org alone; sent once touched, else kept
  school = $derived([this.club ?? this.mine?.org].find((o) => o?.kind === 'school'));
  schoolOnly = $state<boolean>();

  // ---- the form
  f = $state<EventForm>(null!);
  // the place page (PlaceFields; its rules in lib/placeForm): the kind tapped, null while it is read from the place
  placeChoice = $state<PlaceChoice | null>(null);
  placeText = $derived(placeTextOf(this.f));
  // a new event named like a casting, by someone who may open the club's recruitment: say that's the better tool
  // ponytail: a word list; the AI event check can tell it from the description once it runs on every event
  castLike = $derived.by(() => !this.id && /\u043a\u0430\u0441\u0442\u0438\u043d\u0433|\u043d\u0430\u0431\u043e\u0440 \u0432|recruit|casting|\u0456\u0440\u0456\u043a\u0442\u0435\u0443/i.test(this.f.title) && may(this.mine, 'casting'));
  base = $state(''); // the form with nothing to lose
  // only after a touch of mine (an untouched new event asked "Leave without saving?"; iOS rewrites a
  // date or time input's value as it renders, so the form differed from its blank by itself): the first touch takes the
  // form as it stands then (capture: before the change lands) as the base
  touched = $state(false);
  touch = () => { if (!this.touched) { this.base = JSON.stringify(this.f); this.touched = true; } };
  said = $state(''); // what is being written to KRI: kept with the text draft, so a failed try or a closed app loses nothing
  loading = $state(false); // an edit until the server's copy is in: the blank form is inert (Publish made a second event)
  live = $derived(!!this.saved && this.saved.status !== 'draft');
  tint = $derived(shade(this.f.color)); // the cover's own ground under its picture, nowhere else
  tried = $state(false); // errors show after the first submit
  busy = $state('');
  // the school switch and a new event's co-host live beside the form
  dirty = $derived.by(() => this.media.uploads || !!this.said.trim() || !this.saved && !!this.coWant || (this.schoolOnly ?? !!this.saved?.school) !== !!this.saved?.school || this.touched && JSON.stringify(this.f) !== this.base);
  // the fill found the announcement in all three languages: sent with the save while its title and description stand
  ownTr: { tr: OwnTr; title: string; description: string } | undefined;
  // the rules (a PDF) uploading: its title meanwhile (the row's own words would wrap); the AI's description to take or leave
  docUp = $state(false);
  docName = $state('');
  writing = $state(false);
  suggestion = $state('');

  // a club meeting: team-only, the whole club or one tag expected; no seats, deadline, price or 1st-year tag
  isMeeting = $derived(this.f.teamOnly && this.f.meeting);
  tags = $state<ClubTag[]>([]);
  // a Head with departments calls only those: the first is picked, the rest of the club's aren't offered
  ownDepts = $state<Id[]>([]);
  inDept = $state(false); // in a department only the chat sync gave: none to call
  deptOnly = $derived(this.inDept && RANK[session.me?.memberships.find((x) => x.org.id === this.org)?.role ?? 'member'] < RANK.vice);
  // "For whom": any team-only event, required or not; picking a department doesn't make it required
  tagsRead = $state(false);
  loadingTags: Promise<void> | undefined;
  tagNamed = (name?: string) => { const n = name?.toLowerCase(); return n ? this.tags.find((g) => g.name.toLowerCase() === n && (!this.deptOnly || this.ownDepts.includes(g.id))) : undefined; };
  readTags = () => this.loadingTags ??= api.teamSetup(this.org).then((s) => {
    const first = !this.tagsRead;
    this.tags = s.tags;
    this.ownDepts = s.myDepts ?? [];
    this.inDept = !!s.inDept;
    this.tagsRead = true;
    if (first && !this.saved) {
      this.f.meetingTag = this.tagNamed(this.kri.known.department)?.id ?? (this.deptOnly ? this.ownDepts[0] ?? null : null);
      if (this.deptOnly) this.f.forBoard = false;
    }
  }).catch(() => {}).finally(() => { this.loadingTags = undefined; });

  startTs = $derived(fromInputs(this.f.date, this.f.start));
  // the end: a time on the start's day, earlier than the start meaning the next day (a night hackathon); an end date
  // of its own for an event of several days (a casting, 2-12 Nov), taken as it is
  endTs = $derived.by(() => {
    const f = this.f;
    if (f.endDate && !f.end) return fromInputs(f.endDate, '23:59'); // a last day with no time: the end is optional
    const e = fromInputs(f.endDate || f.date, f.end);
    if (!Number.isFinite(e) || !Number.isFinite(this.startTs)) return null;
    return f.endDate || e > this.startTs ? e : e + 86400;
  });
  regTs = $derived(fromInputs(this.f.regDate, this.f.regTime));
  // "Until the end" (late sign-up): free, uncapped, public, ours only (the server checks the same)
  lateOk = $derived(!this.f.paid && this.f.cap !== 'limited' && !this.f.teamOnly && !this.f.leaders && !this.f.partner && !this.f.teams);
  regMode = $derived<'start' | 'date' | 'end'>(this.f.late && this.lateOk ? 'end' : this.f.deadline ? 'date' : 'start');
  // a team event (server evteams.py): ours, not open until the end; paid too (each player pays their own ticket)
  teamsOk = $derived(!this.isMeeting && !this.f.partner && this.regMode !== 'end');
  // a paid one with a cap on teams holds at most cap x max seats: nobody pays for a place no team can take
  capSeats = $derived(this.f.paid && this.f.teams && this.teamsOk && +this.f.teamCap > 0 ? +this.f.teamCap * +this.f.teamMax : null);
  own = $derived(this.f.cap === 'limited' && +this.f.seats > 0 ? +this.f.seats : null);
  seatsN = $derived(this.capSeats ? Math.min(this.own ?? this.capSeats, this.capSeats) : this.own);
  // switched on: the day before the event, or its own day when that's already gone
  deadlineOn(on: boolean) {
    this.f.deadline = on;
    if (!on || this.f.regDate) return;
    const d = Number.isFinite(this.startTs) ? this.startTs : nowTs() + 7 * 86400;
    this.f.regDate = dateInput(d - 86400 > nowTs() ? d - 86400 : d);
  }
  err = $derived(formErrors(this.f, { startTs: this.startTs, endTs: this.endTs, regTs: this.regTs, live: this.live, placeChoice: this.placeChoice, isMeeting: this.isMeeting,
    canPrice: this.canPrice, capSeats: this.capSeats, teamsOk: this.teamsOk, regMode: this.regMode, santaDrawn: !!this.saved?.santa?.drawn }));
  ready = $derived(!Object.values(this.err).some(Boolean));

  // an edit: the server's copy into the form
  load() {
    api.event(this.id!).then(async (got) => {
      const e = original(got); // the text as typed, never a translation
      this.saved = e;
      this.media.vids = { tall: e.video ?? null, wide: e.wideVideo ?? null };
      this.f = formOf(e, this.myKaspiName);
      this.base = JSON.stringify(this.f);
      this.loading = false;
      this.restoreText();
      // a cover's tint used to be the photo's average colour: such an event starts on the photo's dot (unless changed meanwhile)
      if (!e.cover) return;
      const c = await this.media.readColor(e.cover);
      if (c && e.tint !== shade(this.f.color)) { const same = this.base === JSON.stringify(this.f); this.f.color = c; if (same) this.base = JSON.stringify(this.f); }
    }).catch(() => { say(t('common.error'), 'warning_3d'); this.base = JSON.stringify(this.f); close(this.overlay.id); });
  }

  // what a save sends
  input(): EventInput {
    const { f, saved, ownTr, isMeeting } = this;
    return {
      ...(ownTr && ownTr.title === f.title.trim() && ownTr.description === f.description.trim() ? { tr: ownTr.tr } : {}),
      ...(this.schoolOnly === undefined ? {} : { schoolOnly: this.schoolOnly }),
      title: f.title.trim(), description: f.description.trim(), startsAt: this.startTs, endsAt: this.endTs, place: f.tba || f.online ? '' : this.placeText,
      ...(this.asStaff && !this.lent || this.member ? {} : { memo: this.full && Object.keys(f.memo).length ? $state.snapshot(f.memo) : null }), // a memo to DMP: a recognised club's organizers' alone, never the admin's from Admin
      placeUrl: f.online || f.tba ? null : f.placeUrl.trim() || null, online: f.online, onlineUrl: f.online ? f.onlineUrl.trim() || null : null, emoji: f.emoji, color: f.color, seats: !isMeeting ? this.seatsN : null, regUntil: this.regMode === 'date' && !isMeeting && Number.isFinite(this.regTs) ? this.regTs : null, lateSignup: this.regMode === 'end',
      firstYear: f.firstYear && !isMeeting, needsPhone: f.needsPhone && !isMeeting, santa: f.santa && !isMeeting && !f.partner, volunteers: f.vol && !isMeeting && +f.volN > 0 ? Math.min(500, Math.round(+f.volN)) : null, volunteersSenior: f.volSenior, ...(f.teams && this.teamsOk ? { teamMin: +f.teamMin, teamMax: +f.teamMax, teamCap: +f.teamCap > 0 ? +f.teamCap : null } : { teamMin: null, teamMax: null, teamCap: null }), visibility: f.partner ? 'public' : f.leaders ? 'leaders' : f.teamOnly ? 'members' : 'public', ...(f.leaders ? { leadersFrom: f.leadersFrom } : {}),
      meeting: isMeeting && !f.partner, meetingTag: f.teamOnly && !f.partner && !f.forBoard ? f.meetingTag : null, forBoard: f.teamOnly && !f.partner && f.forBoard,
      form: isMeeting || f.partner ? [] : f.form.map((q) => ({ label: q.label.trim(), kind: q.kind, ...(q.kind === 'choice' ? { options: opts(q.opts) } : {}), required: q.required })),
      ...(this.canPartner ? { guestHost: f.partner ? f.host.trim() : null, externalUrl: f.partner ? f.link.trim() : null } : {}),
      // only a changed photo, crop or format is sent: left out, the server keeps what the event has
      ...(f.cover?.id !== saved?.cover?.id || !f.cover !== !saved?.cover ? { coverId: f.cover?.id ?? null } : {}),
      ...(String(f.cover?.focus ?? '') !== String(saved?.cover?.focus ?? '') ? { coverFocus: f.cover?.focus ?? null } : {}),
      ...(JSON.stringify(f.cover ? f.formats : {}) !== JSON.stringify(saved?.cover?.formats ?? {}) ? { coverFormats: Object.fromEntries(FORMATS.map((k) => { const o = f.cover ? f.formats[k] : undefined; return [k, o ? { id: o.id ?? null, focus: o.focus ?? null } : null]; })) } : {}),
      ...(f.videoId !== (saved?.video?.id ?? null) ? { videoId: f.videoId } : {}),
      ...(f.wideVideoId !== (saved?.wideVideo?.id ?? null) ? { wideVideoId: f.wideVideoId } : {}),
      ...(String(f.cover ? f.slides.map((x) => x.id) : []) !== String((saved?.slides ?? []).map((x) => x.id)) ? { slideIds: f.cover ? f.slides.map((x) => x.id!) : [] } : {}),
      // the price only from those who may set it: left out, the server keeps it
      ...(this.canPrice ? f.paid && !isMeeting && !f.partner ? { price: +f.price, payToName: f.payTo.trim(), payPhone: f.payPhone.trim(), freeFirst: +(f.freeFirst || 0) || null } : { price: null } : {}),
    };
  }

  // "Invite a club" (server cohosts.py): one club of the app hosts it with us once its Vice+ says yes. A saved event
  // invites at once; a new one after its first save. Only an open event (not the team's, a meeting, a partner's)
  coWant = $state<OrgRef | null>(null);
  coQ = $state('');
  co = $derived(this.saved ? this.saved.cohost ?? null : this.coWant ? { org: this.coWant, status: 'new' as const } : null);
  coOk = $derived(!this.isMeeting && !this.f.teamOnly && !this.f.leaders && !this.f.partner && this.saved?.status !== 'cancelled' && (!!this.co || this.lent || may(this.mine, 'events')));
  // an official co-host's yes takes an initiative's event to the afisha (server seats.on_afisha)
  onAfisha = $derived(this.co?.status === 'accepted' && (this.co.org.official || this.co.org.kind !== 'club'));
  coVal = $derived(!this.co || this.co.status === 'declined' ? t('ex.no') : this.co.status === 'pending' ? t('co.pendingShort', { club: coShort(this.co.org) }) : coShort(this.co.org));
  coFound = $derived(data.orgs.filter((o) => (o.kind === 'club' || o.kind === 'school') && o.id !== this.org && o.id !== this.co?.org.id && (!this.coQ.trim() || hit(o, this.coQ.trim()))).slice(0, 8));

  // ---- a form's link in a new event (lib/formTakeover), under the sign-up questions' policy section as KRI is
  // (session.board): its questions become the sign-up's own and the link leaves the text and the link field, or the link
  // stays with the reason. Taken back: all as it was, the link in the text again. An event already made is never touched
  formFrom = $state<{ url: string; why?: Why; label?: string; undo?: () => void } | null>(null);
  formTried = new Set<string>(); // each link read once
  formWhy = $derived(this.formFrom?.why ? sw(WHY[this.formFrom.why], { q: this.formFrom.label ?? '' }) : '');
  // the text, the KRI line and a partner's link field, as they are typed: the effect's body
  formScan() {
    if (this.id || !session.board) return;
    const f = this.f, taken = this.formFrom?.undo && this.formFrom.url;
    if (taken && has(f.description, taken)) f.description = eventDescription(f.description, [taken]); // the fill wrote it back
    if (taken && f.partner && has(f.link, taken)) { f.partner = false; f.link = ''; }
    const url = formLink(f.description) ?? formLink(this.said) ?? (f.partner ? formLink(f.link) : null);
    if (!url || this.formTried.has(url)) return;
    const wait = setTimeout(() => this.takeForm(url), 800); // a link still being typed is not read
    return () => clearTimeout(wait);
  }
  async takeForm(url: string) {
    this.formTried.add(url);
    let got: Takeover;
    try { got = takeover(await api.importResearch(url), this.f.form); } catch (e) { got = { why: e instanceof ApiErr && e.message === 'signin' ? 'signin' : 'unread' }; }
    if (this.gone) return;
    if ('why' in got) { this.formFrom = { url, ...got }; say(this.formWhy, 'globe_with_meridians_3d'); return; }
    const f = this.f, was = $state.snapshot({ form: f.form, needsPhone: f.needsPhone, partner: f.partner, link: f.link });
    this.touch();
    f.form = got.form; f.needsPhone ||= got.phone;
    const undo = () => {
      haptic.tap(); this.formFrom = null;
      const mine = this.f.form.filter((q) => !got.form.slice(was.form.length).some((x) => x.label === q.label)); // a question written since stays
      Object.assign(this.f, was, { form: mine });
      if (!has(this.f.description, url)) this.f.description = `${this.f.description.trim()}\n${url}`.trim();
    };
    this.formFrom = { url, undo };
    this.formScan(); // the link out of the text now
    haptic.ok(); say(sw('ed.formTaken'), 'sparkles_3d', undo);
  }

  // ---- the pages pushed over the main one; Telegram's Back pops the top one
  stack = $state<Page[]>([]);
  pick = $derived<Page | ''>(this.stack.at(-1) ?? '');
  fmt = $derived(this.pick.startsWith('cover.') ? this.pick.slice(6) as CoverFormat : null);
  open = (p: Page) => { haptic.tap(); this.stack = [...this.stack, p]; if (p === 'place' || p === 'about' || p === 'price') this.kri.unmark(p); };
  back = () => { this.stack = this.stack.slice(0, -1); };
  only = (p?: Page) => { this.stack = p ? [p] : []; };
  pageTitle = $derived(!this.pick ? '' : this.fmt ? sw(FMT_NAME[this.fmt]) : sw(PAGE[this.pick as keyof typeof PAGE] as 'ed.cover'));

  // ---- the rows' values
  tickets = $derived(!this.isMeeting && !this.f.partner);
  // "Questions at sign-up": "Phone, 2 questions" / "Phone" / "No"
  askVal = $derived([this.f.needsPhone ? sw('ed.formPhone') : '', this.f.santa ? t('santa.title') : '', this.f.form.length ? swn('ed.formN', this.f.form.length) : ''].filter(Boolean).join(', ') || t('ex.no'));
  seatsVal = $derived(this.seatsN ? String(this.seatsN) : this.f.cap === 'unlimited' ? t('ex.unlimited') : sw('ed.capPick'));
  priceVal = $derived(this.f.paid && +this.f.price > 0 ? money(+this.f.price) : t('ex.free'));
  regVal = $derived(this.regMode === 'end' ? t('ex.untilEnd') : this.regMode === 'date' && Number.isFinite(this.regTs) ? relDay(this.regTs) + ', ' + this.f.regTime : t('ex.untilStart'));
  // the day shows as soon as it's set, a time or not (a fill without one left it looking empty)
  dayTs = $derived(fromInputs(this.f.date, '12:00'));
  dayText = $derived(Number.isFinite(this.dayTs) ? `${weekdayShort(this.dayTs)}, ${dayMonthShort(this.dayTs)}` : '—');
  // the end's day: its own date when set, else the day the end time falls on (dimmed: nothing chosen)
  endDay = $derived(this.f.endDate ? fromInputs(this.f.endDate, '12:00') : this.endTs != null ? this.endTs : Number.isFinite(this.dayTs) ? this.dayTs : null);
  whoVal = $derived(this.f.leaders ? sw('ed.whoLeaders') : this.f.teamOnly ? sw('ed.whoTeam') : sw('ed.whoAll'));
  audienceVal = $derived([this.whoVal, this.f.teamOnly && (this.f.forBoard ? sw('ed.meetingBoard') : this.tags.find(g => g.id === this.f.meetingTag)?.name),
    (this.schoolOnly ?? !!this.saved?.school) && this.school && sw('ed.schoolOnly', { school: nameOf(this.school) })].filter(Boolean).join(' · '));
  memoN = $derived(Object.keys(this.f.memo).length);
  priceBad = $derived(!!(this.err.price || this.err.payTo || this.err.payPhone || this.err.freeFirst));
  vidN = $derived.by(() => [this.media.vids.tall, this.media.vids.wide].filter(Boolean).length);
  // the card's own line, as the Afisha writes it: the day, the time, the place
  placeVal = $derived(this.f.online ? t('event.online') : this.f.tba ? sw('ed.tba') : this.placeText && placeOf(this.placeText));
  cardLine = $derived([this.dayText, this.f.start, this.placeVal].filter(Boolean).join(' · '));
  // what "More" holds that is switched on, so the row says it without being opened
  moreBad = $derived(!!(this.err.form || this.err.teams || this.err.teamCap || this.err.host || this.err.link));
  moreVal = $derived([this.askVal !== t('ex.no') && this.tickets ? sw('ed.form') : '', this.f.teams && this.teamsOk ? sw('ed.teams') : '', this.f.vol && this.tickets ? sw('ed.vol') : '', this.vidN ? sw('ed.video') : '',
    this.saved?.doc ? t('event.doc') : '', this.co && this.co.status !== 'declined' ? coShort(this.co.org) : '', this.f.partner ? sw('ed.partner') : ''].filter(Boolean).join(', '));
  // the description's first words on its row: the row stays one line high however long the text
  aboutLine = $derived.by(() => { const d = this.f.description.trim().replace(/\s+/g, ' '); return d.length > 90 ? d.slice(0, 88).trimEnd() + '…' : d; });

  // "Check my event": on the phone, at once, on every Publish/Save; a price or seats in a meeting's or a partner's
  // text aren't this event's to fix; a live event's Save stops only for a contradiction, never for a missing cover
  clubNames = $derived.by(() => { const o = this.club ?? this.mine?.org; return o ? [o.name, o.abbr ?? '', o.short] : []; });
  found = $derived(check({ title: this.f.title, description: this.f.description, paid: this.f.paid, price: this.f.paid ? +this.f.price || null : null, tba: this.f.tba || this.f.online,
    place: this.placeText, startTs: this.startTs, now: nowTs(), live: this.live, cover: !!this.f.cover, seats: this.own, club: this.clubNames })
    .filter((x) => (this.tickets || !['priceText', 'priceDiff', 'seatsText'].includes(x.id)) && (!this.live || SERIOUS.has(x.id))));
  // the one main button: what it does for this person and this event
  goKind = $derived<'save' | 'publish' | 'send'>(this.live || this.member && !!this.review?.askedAt ? 'save' : this.member ? 'send' : 'publish');
  goLabel = $derived(this.goKind === 'save' ? t('common.save') : this.goKind === 'send' ? t(this.review?.reason ? 'rv.sendAgain' : 'rv.send') : this.judge ? t('rv.approve') : sw('ed.publish'));

  // ---- the kept text: back after a failed try or a closed app
  mayKeepText = $derived(!this.asStaff && !staffOrg.full && !!this.mine);
  textBase = $state<Record<TextField, string> | null>(null);
  restoreText() {
    if (!this.mayKeepText) return;
    const f = this.f;
    this.textBase = { title: f.title, description: f.description, place: f.place, placeUrl: f.placeUrl };
    const draft = this.textDraft.read();
    if (!draft) return;
    for (const k of textFields) {
      const field = draft.fields?.[k];
      // A newer server edit of this field takes precedence. Other unsaved fields still recover.
      if (field?.before === f[k] && typeof field.value === 'string') { f[k] = field.value; this.touched = true;
        if (k.startsWith('place') && field.value.trim()) f.tba = f.online = false; // typed once these were off: else the save drops it
      }
    }
    if (typeof draft.announcement === 'string') this.said = draft.announcement;
  }
  // done here: the kept text goes, nothing is left to lose, the editor closes
  closeClean(at?: number) {
    if (this.textBase) this.textDraft.discard(at);
    this.textBase = null; this.said = '';
    this.schoolOnly = undefined; this.coWant = null;
    this.base = JSON.stringify(this.f);
    close(this.overlay.id);
  }
}
