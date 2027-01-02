// A person's card and a club's page, fetched from the touch and kept for the session.
import { api, ApiErr, type EventCard, type Id, type Org, type PersonCard, type Post } from '../api';
import { data } from './data.svelte';
import { session } from './session.svelte';

// a person's card, fetched from the touch (B4: the card opened as a plain one, then jumped into its skin) and kept for
// the session, so a second look opens whole at once while it refreshes
export const people = new Map<Id, { at: number; p: Promise<PersonCard>; card?: PersonCard }>();
export function prefetchPerson(id: Id): void {
  const a = people.get(id);
  if (a && Date.now() - a.at < 10_000) return;
  // a guest's card is refused (server profiles.person): no request; every avatar's touch sent one (need_student, stats)
  const p = session.me?.student ? api.person(id) : Promise.reject(new ApiErr('need_student'));
  const e: { at: number; p: Promise<PersonCard>; card?: PersonCard } = { at: Date.now(), p, card: a?.card };
  e.p.then((c) => (e.card = c), () => (e.at = 0));
  people.set(id, e);
}
export function personCard(id: Id): { p: Promise<PersonCard>; card?: PersonCard } {
  prefetchPerson(id);
  return people.get(id)!;
}
// a card after a friend action (or its stranger view when refused) replaces the old fetch whole: a reopen within 10 s
// brought the old one back (an unfriended person with their friends-only data)
export function keepPerson(c: PersonCard): void { people.set(c.id, { at: Date.now(), p: Promise.resolve(c), card: c }); }
export function forgetPeople(): void { people.clear(); }
// "Bring a friend": an invite just sent goes onto their kept card (a fetch still on its way too), so the Invite sheet
// reopened shows it "Invited" at once (it showed "Invite" again: Amina)
export function noteInvited(id: Id, eid: Id): void {
  const a = people.get(id);
  if (!a) return;
  const add = (c: PersonCard): PersonCard => (c.invited?.includes(eid) ? c : { ...c, invited: [...(c.invited ?? []), eid] });
  const e = { at: a.at, p: a.p.then(add), card: a.card && add(a.card) };
  e.p.then((c) => (e.card = c), () => {});
  people.set(id, e);
}

// a club's page past the list's card (its people and chats, coming up, recent, news): four reads that land as one, so
// the sheet fills in once and nothing shown moves; asked from the touch and kept for the session, so a second look
// opens whole at once while it refreshes (as a person's card above). Only the club itself can fail it: without the
// other three the page still shows (events null: the Afisha's copy stays)
export interface ClubPage { org: Org; events: EventCard[] | null; past: EventCard[]; posts: Post[] | null }
const clubs = new Map<Id, { at: number; p: Promise<ClubPage>; page?: ClubPage }>();
export function prefetchClub(id: Id): void {
  const a = clubs.get(id);
  if (a && Date.now() - a.at < 10_000) return;
  const p = Promise.all([api.org(id), api.events({ org: id }).catch(() => null), api.pastEvents(id).catch(() => []), api.posts({ org: id }).catch(() => null)])
    .then(([org, events, past, posts]): ClubPage => ({ org, events, past, posts }));
  const e: { at: number; p: Promise<ClubPage>; page?: ClubPage } = { at: Date.now(), p, page: a?.page };
  const mine = marks(id);
  p.then((c) => {
    e.page = c;
    // the catalog's copy may predate my acceptance or the club's answer: my own marks come from the page, unless I
    // applied or withdrew since it was asked (that answer is newer); it lands once, so a reopen within 10 s writes nothing
    const o = data.orgs.find((x) => x.id === id);
    if (o && marks(id) === mine) Object.assign(o, { myRole: c.org.myRole, myRequest: c.org.myRequest, round: c.org.round });
  }, () => (e.at = 0));
  clubs.set(id, e);
}
const marks = (id: Id) => { const o = data.orgs.find((x) => x.id === id); return JSON.stringify(o ? [o.myRole, o.myRequest, o.round] : null); };
export function clubPage(id: Id): { p: Promise<ClubPage>; page?: ClubPage } {
  prefetchClub(id);
  return clubs.get(id)!;
}
