// What the event editor sends (EventEditor): the save itself (publish, draft, send to the club's President and Vices),
// the check's one-tap fixes, a member's draft given back, the delete, the rules' PDF, the co-host, the AI's description.
import { api, ApiErr, staffEvents, type EventFull, type OrgRef, type ReviewReason } from '../../lib/api';
import type { Finding } from '../../lib/eventCheck';
import { nameOf } from '../../lib/short';
import { say } from '../../lib/state/ui.svelte';
import { data, eventById, studioChanged, phrase } from '../../lib/state/data.svelte';
import { sheets } from '../../lib/state/sheets';
import { t } from '../../lib/i18n/index.svelte';
import { sw } from '../../lib/i18n/staff';
import { nowTs } from '../../lib/time';
import { haptic } from '../../lib/tg';
import { shade } from '../../lib/color';
import { burst } from '../../ui/burst';
import { menu } from '../../ui/menu';
import { picked } from './eventMedia.svelte';
import { withoutGps } from '../../lib/photoFile';
import { SAVE_ERR } from './editorForm';
import { fillSay } from './editorKri.svelte';
import { tick } from 'svelte';
import type { Editor } from './editorState.svelte';

// the form as students will see it once published; what's still empty shows as a dash, never as an example
export function showPreview(ed: Editor) {
  haptic.tap();
  const i = ed.input(), saved = ed.saved;
  sheets.preview({
    ...i, santa: i.santa ? { drawn: false } : undefined, teamMin: i.teamMin ?? undefined, teamMax: i.teamMax ?? undefined, volunteers: i.volunteers ? { need: i.volunteers, senior: !!i.volunteersSenior, taken: 0, mine: null } : null, id: saved?.id ?? 0, guestList: !!saved?.guestList, ageCheck: !!saved?.ageCheck, org: ed.mine?.org ?? ed.club!, status: 'published', title: i.title || '—', online: !!i.online, onlineUrl: i.onlineUrl ?? null,
    startsAt: Number.isFinite(ed.startTs) ? ed.startTs : nowTs() + 7 * 86400, seats: Number.isInteger(i.seats) && i.seats! > 0 ? i.seats : null,
    cover: ed.media.art.cover, slides: ed.f.cover ? ed.f.slides : [], tint: shade(ed.f.color), taken: saved?.taken ?? 0, freeLeft: i.freeFirst ?? null, externalUrl: i.externalUrl !== undefined ? i.externalUrl : saved?.externalUrl ?? null, guestHost: i.guestHost !== undefined ? i.guestHost : saved?.guestHost ?? null, price: i.price === undefined ? saved?.price ?? null : i.price,
    coHost: saved?.coHost ?? null, my: null, saved: false, friends: [], payToName: null, payPhone: null, badgeName: saved?.badgeName ?? null, photos: [], canAddPhotos: false, comments: 0, commentsOn: true, discuss: null, updates: [], myRating: null, canRate: false, ratings: null,
  });
}

// publish: out now (a member's draft I answer: my yes); send: a member's own to the club's President and Vices
export async function submit(ed: Editor, kind: 'publish' | 'draft' | 'save' | 'send') {
  const { f, kri } = ed;
  if (ed.id && !ed.saved || kri.filling) return; // the edit not read yet (a second event), or KRI still filling the card
  ed.tried = true;
  if (Object.values(ed.err).some(Boolean)) { haptic.error(); return; }
  if (ed.media.uploads) { haptic.error(); say(sw('ed.videoWait'), 'pleading_face_3d'); return; }
  if (ed.busy) return;
  const sentAt = ed.textDraft.stamp();
  ed.busy = kind;
  try {
    // Resolve member access before saving and ask before dropping a requested restriction.
    if (kri.fromChat && f.teamOnly && !ed.tagsRead) {
      await ed.readTags();
      if (!ed.tagsRead) { say(t('common.error'), 'warning_3d'); return; }
    }
    const tag = ed.tags.find(g => g.id === f.meetingTag), known = kri.known;
    if (known.paid && (!f.paid || !ed.tickets || !ed.canPrice)
      || known.visibility === 'leaders' && !f.leaders || known.visibility === 'members' && !f.teamOnly
      || known.forBoard && !f.forBoard || known.schoolOnly && !ed.schoolOnly
      || known.department && (f.forBoard || tag?.name.toLowerCase() !== known.department.toLowerCase())
      || known.cohost && !ed.coWant && !ed.saved || known.partner && !f.partner) {
      const actual = [ed.audienceVal, ed.tickets && ed.priceVal, f.partner && f.host, known.cohost && t('co.invite') + ' · ' + ed.coVal].filter(Boolean).join(' · ');
      if (!await sheets.ask({ title: sw('ed.chatReview'), text: actual, ok: t('common.save'), cancel: t('common.cancel') })) return;
    }
    // teams off on an event that has some: they break up (the server lets them go)
    if (ed.saved?.teams?.count && !(f.teams && ed.teamsOk) && !(await sheets.ask({ title: sw('ed.teamsOffAsk'), text: sw('ed.teamsOffText'), ok: t('common.save'), cancel: t('common.cancel'), danger: true }))) return;
    if (kind === 'draft' && kri.fromChat && ed.tickets && f.paid && !await sheets.ask({
      title: sw('ed.chatReview'), text: [ed.priceVal, f.payTo, f.payPhone].join(' · '), ok: sw('ed.saveDraft'), cancel: t('common.cancel'),
    })) return;
    const input = ed.input();
    let e: EventFull;
    if (ed.saved) e = await api.updateEvent(ed.saved.id, input);
    else {
      const snapshot = JSON.stringify(input);
      const pending = ed.pendingCreate ??= {
        key: crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`,
        input: snapshot,
        changed: false,
      };
      pending.changed ||= snapshot !== pending.input; // any earlier attempt may have committed
      const created = await api.createEvent(ed.org, input, pending.key);
      if (ed.staff) staffEvents.add(created.id); // from here on it is run as Admin runs any event
      ed.saved = created; // any later retry edits this draft, including after a lost reply from publish or submit
      e = created.again && pending.changed ? await api.updateEvent(created.id, ed.input()) : created;
      ed.saved = e;
    }
    if (ed.pendingCreate) {
      ed.pendingCreate = undefined;
      if (ed.coWant && ed.coOk) await api.cohostInvite(e.id, ed.coWant.id).catch(coSay);
    }
    const pub = kind === 'publish' ? await (ed.judge ? api.reviewEvent(e.id, true) : api.publishEvent(e.id)) : null;
    if (pub) e = pub;
    if (kind === 'send') e = await api.submitEvent(e.id);
    const moved = ed.live && e.taken > 0 && (ed.saved!.startsAt !== e.startsAt || ed.saved!.place !== e.place);
    studioChanged();
    haptic.ok();
    if (kind === 'publish') { burst(); say(phrase('say.published'), 'party_popper_3d'); }
    else if (kind === 'send') say(t('rv.sent'), 'party_popper_3d');
    else say(kind === 'draft' ? phrase('say.draftSaved') : moved ? t('say.eventMoved') : phrase('say.eventSaved'), 'sparkles_3d');
    ed.closeClean(sentAt);
    if (ed.staff) { if (!eventById(e.id)) data.opened.push(e); sheets.manage(e.id, true); } // on to Admin's own view of it
  } catch (x) {
    haptic.error();
    const why = x instanceof ApiErr ? SAVE_ERR[x.message] : undefined;
    say(why ? why() : x instanceof ApiErr && x.code === 'conflict' ? sw('ed.badSeats') : t('common.error'), 'warning_3d');
  } finally { ed.busy = ''; }
}

// Publish/Save: the check first; nothing found goes straight on
export function publish(ed: Editor) {
  const err = ed.err;
  if (Object.values(err).some(Boolean)) {
    ed.tried = true; haptic.error();
    // the first row that stops it comes into sight, or its page opens
    if (err.title) ed.panel?.querySelector<HTMLElement>('.name')?.focus();
    else if (err.when) {
      ed.only();
      void tick().then(() => ed.panel?.querySelector<HTMLElement>('.when')?.scrollIntoView({ block: 'center' }));
    }
    else if (err.place) ed.only('place'); else if (err.seats) ed.only('seats'); else if (ed.priceBad) ed.only('price'); else if (err.reg) ed.only('reg');
    else if (err.form) ed.only('form'); else if (err.teams || err.teamCap) ed.only('teams'); else if (err.host || err.link) ed.only('partner');
    return;
  }
  if (ed.goKind !== 'save' && (ed.found.length || ed.kri.fromChat) || ed.goKind === 'save' && ed.found.length) { ed.only('check'); return; }
  void submit(ed, ed.goKind);
}

// a note's one-tap fix: it changes the form, or opens the one place that needs the person
export function fix(ed: Editor, x: Finding) {
  const f = ed.f;
  haptic.tap(); ed.touch();
  if (x.id === 'priceText') { f.paid = true; f.price = String(x.n); ed.only('price'); }
  else if (x.id === 'priceDiff') f.price = String(x.n);
  else if (x.id === 'seatsText') { f.cap = 'limited'; f.seats = String(x.n); }
  else if (x.id === 'noPlace') { f.tba = false; ed.only('place'); }
  else if (x.id === 'noAbout') ed.only('about');
  else if (x.id === 'noCover') ed.only('cover');
  else if (x.id === 'past') { ed.only(); try { ed.panel?.querySelector<HTMLInputElement>('.when input[type=date]')?.showPicker(); } catch { /* old webviews: the field is in sight */ } }
  else if (x.id === 'clubInTitle') f.title = x.clean;
  else if (x.id === 'longTitle') { ed.only(); ed.panel?.querySelector<HTMLElement>('.name')?.focus(); }
}

// the club's President or a Vice sends a member's draft back: a reason from the list, never typed words
const REASONS: ReviewReason[] = ['details', 'when', 'cover', 'repeat', 'later'];
export function giveBack(ed: Editor, ev: MouseEvent) {
  const eid = ed.saved?.id;
  if (!eid) return;
  menu(ev.currentTarget as Element, REASONS.map((r) => ({ label: t(`rv.why.${r}`), onselect: async () => {
    try { await api.reviewEvent(eid, false, r); haptic.ok(); studioChanged(); say(t('rv.returnedSay'), 'sparkles_3d'); ed.closeClean(); }
    catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  } })), 'end');
}

export async function remove(ed: Editor) {
  if (!ed.saved || ed.busy) return;
  if (!(await sheets.ask({ title: sw('ed.deleteAsk'), ok: sw('ed.deleteGo'), cancel: t('tk.keep'), danger: true }))) return;
  ed.busy = 'delete';
  try { await api.deleteEvent(ed.saved.id); studioChanged(); say(phrase('say.draftDeleted'), 'waving_hand_3d_default'); ed.closeClean(); }
  catch { say(t('common.error'), 'warning_3d'); } finally { ed.busy = ''; }
}

// the event's rules (a PDF, an organizer's ask): put at once, not on Save; the server keeps only its pages as
// pictures (organizing.put_doc), the event's page opens them in the photo viewer
export async function pickDoc(ed: Editor, ev: Event) {
  const [file] = picked(ev);
  if (!file || !ed.saved) return;
  if (file.size > 5 * 1024 * 1024) { haptic.error(); say(sw('ed.docBig'), 'pleading_face_3d'); return; }
  const name = await sheets.askText({ title: sw('ed.docName'), placeholder: t('event.doc'), value: ed.saved.doc?.title ?? t('event.doc'), max: 40, line: true, ok: t('common.save'), cancel: t('common.cancel') });
  if (name == null || !ed.saved) return;
  const id = ed.saved.id;
  ed.docUp = true; ed.docName = name;
  try { const e = await api.putEventDoc(id, await withoutGps(file), name === t('event.doc') ? '' : name); ed.saved = { ...ed.saved, doc: e.doc }; haptic.ok(); }
  catch (err) { haptic.error(); say(sw(err instanceof ApiErr && (err.message === 'too_many_pages' || err.message === 'too_big') ? 'ed.docBig' : 'ed.docBad'), 'pleading_face_3d'); }
  finally { ed.docUp = false; }
}
export async function dropDoc(ed: Editor) {
  if (!ed.saved) return;
  const was = ed.saved.doc;
  ed.saved = { ...ed.saved, doc: null }; // optimistic; back if the server says no
  try { await api.dropEventDoc(ed.saved.id); haptic.soft(); } catch { if (ed.saved) ed.saved = { ...ed.saved, doc: was }; haptic.error(); }
}

// the co-host: a saved event invites at once (back if the server says no), a new one after its first save
const coSay = (x: unknown) => say(t(x instanceof ApiErr && x.message === 'declined' ? 'co.declinedOnce' : x instanceof ApiErr && x.code === 'rate_limited' ? 'co.limit'
  : x instanceof ApiErr && x.message === 'cohost' ? 'co.bad' : 'common.error'), 'pleading_face_3d');
export async function pickCo(ed: Editor, o: OrgRef) {
  haptic.tap(); ed.coQ = '';
  if (!ed.saved) { ed.coWant = o; return; }
  const was = ed.saved.cohost ?? null;
  ed.saved = { ...ed.saved, cohost: { org: o, status: 'pending' } };
  try { const r = await api.cohostInvite(ed.saved.id, o.id); ed.saved = { ...ed.saved, cohost: r.cohost ?? null }; haptic.ok(); say(t('co.sent'), 'party_popper_3d'); }
  catch (x) { ed.saved = { ...ed.saved, cohost: was }; haptic.error(); coSay(x); }
}
export async function dropCo(ed: Editor) {
  if (!ed.saved) { ed.coWant = null; haptic.soft(); return; }
  const was = ed.saved.cohost ?? null;
  if (was?.status === 'accepted' && !(await sheets.ask({ title: t('co.removeAsk', { club: nameOf(was.org) }), text: t('co.removeText'), ok: t('co.remove'), cancel: t('common.cancel'), danger: true }))) return;
  ed.saved = { ...ed.saved, cohost: null };
  try { await api.cohostEnd(ed.saved.id); haptic.soft(); if (was?.status === 'accepted') studioChanged(); }
  catch { ed.saved = { ...ed.saved, cohost: was }; haptic.error(); say(t('common.error'), 'warning_3d'); }
}

// the AI writes the description from a few words (the announcement fill, its description only): a card to take or leave
export async function aiWrite(ed: Editor) {
  haptic.tap(); ed.writing = true;
  try {
    const x = await api.eventFill(ed.org, `${ed.f.title}. ${ed.f.description}`.trim());
    if (x.description) ed.suggestion = x.description; else say(sw('ed.fillNone'), 'thinking_face_3d');
  } catch (e) { fillSay(e, 'warning_3d'); } finally { ed.writing = false; }
}
