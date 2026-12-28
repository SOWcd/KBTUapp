// The store reviewer's app runs on a made-up world (demoWorld.ts) in this tab's memory, its reads and its writes. Only
// /me and the campus map come from the server, which refuses this account everything else by itself (web_auth.DEMO_READS):
// nothing real is a request away, and nothing done here reaches anyone. This is presentation, never the boundary.
import { FIRST, myCard, student, world, type World } from './demoWorld';
import { ApiErr } from './errors';
import type { ChannelFeedPost, ChannelComment, ClubApplication, CommentThread, EventFull, FriendInvite, Friends, Id, Me, Media, MyRegistration, Org, PersonCard, PersonRef, Post, Round } from './types';

const copy = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T;
const now = () => Math.floor(Date.now() / 1000);
function find<T extends { id: Id }>(list: T[], id: number): T {
  const got = list.find((x) => x.id === id);
  if (!got) throw new ApiErr('not_found');
  return got;
}
const refOf = (p: PersonCard): PersonRef => ({ id: p.id, name: p.name, avatar: null, founder: false });

export class Demo {
  readonly owner: number;
  private me: Me;
  private world: World = world(now());
  private registrations = new Map<number, MyRegistration>();
  private saved = new Map<number, boolean>();
  private rated = new Map<number, Pick<MyRegistration, 'rating' | 'ratingDismissed'>>();
  private invited = new Set<string>();
  private club: ClubApplication | null = null;
  private orgs = new Map<number, Partial<Org>>();
  private rounds = new Map<number, Round>();
  private posts: ChannelFeedPost[] = this.world.forum;
  private comments = this.world.threads;
  private media = new Map<number, Media & { id: number }>();
  private reactions = new Map<number, Post['mine']>();
  private threads = new Map<string, CommentThread>();
  private blocked = new Set<number>();
  private sequence = FIRST * 2;

  constructor(me: Me) { this.owner = me.id; this.me = student(copy(me)); }
  dispose() { for (const media of this.media.values()) URL.revokeObjectURL(media.url); }

  private ticket(id: number): MyRegistration {
    // The colon is outside the real door-code alphabet: no door ever takes it.
    return { status: 'going', ticketCode: `DEMO:${id}`, cancelReason: null, holdUntil: null, checkedInAt: null, receipt: 'none' };
  }
  private event = (event: EventFull): EventFull => copy({ ...event,
    my: this.registrations.get(event.id) ?? (event.my ? { ...this.ticket(event.id), checkedInAt: event.my.checkedInAt, ...this.rated.get(event.id) } : null),
    myRating: this.rated.get(event.id)?.rating ?? null,
    saved: this.saved.get(event.id) ?? event.saved, friends: event.friends.filter((f) => !this.blocked.has(f.id)) });
  private anEvent = (id: number) => find([...this.world.events, ...this.world.past], id);
  private org = (org: Org): Org => {
    if (org.round && !this.rounds.has(org.round.id)) this.rounds.set(org.round.id, {
      id: org.round.id, title: org.name, picks: 0, closesAt: org.round.closesAt, resultsBy: null,
      open: true, status: 'open', nextText: '', interviews: false, departments: [], questions: [], mine: null,
    });
    return copy({ ...org, ...this.orgs.get(org.id), ...(org.round ? { round: { ...org.round,
      applied: !!this.rounds.get(org.round.id)?.mine } } : {}) });
  };
  private post = (p: Post): Post => {
    const mine = this.reactions.get(p.id) ?? p.mine;
    return copy({ ...p, mine, reactions: { fire: p.reactions.fire + Number(mine.fire), heart: p.reactions.heart + Number(mine.heart) } });
  };
  private person(id: number): PersonCard {
    const p = find(this.world.people, id);
    if (this.blocked.has(id)) return copy({ ...p, blocked: true, closed: true });
    return copy({ ...p, going: p.friendship === 'friends' ? this.world.events.filter((e) => e.friends.some((f) => f.id === id)).map(this.event) : [] });
  }
  private friends(): Friends {
    const of = (state: PersonCard['friendship']) => this.world.people.filter((p) => p.friendship === state)
      .map((p) => ({ person: refOf(p), fullName: p.name, course: p.course, school: null, at: p.friendsSince ?? now(), streak: 3, best: 5 }));
    return copy({ friends: of('friends'), incoming: of('incoming'), outgoing: of('requested'),
      going: this.world.events.map(this.event).filter((e) => e.friends.length), suggest: [] });
  }
  /** A blocked person's signed words are gone, an anonymous one's never (the server's rule, core.NOT_BLOCKED). */
  private shown = (x: { anon: boolean; person: PersonRef | null }) => x.anon || !x.person || !this.blocked.has(x.person.id);

  /** The server's /me with the made-up student over it, and what this tab changed since. The map as it is. */
  decorate(path: string, data: unknown): unknown {
    if (path.split('?')[0] !== '/me') return data;
    const { settings, deleteAt, bio, showcase, counters, nick, name, avatar, photo, skin, frame, birthDate, birthdayToday, birthdayNotify, city, student: mine } = this.me;
    this.me = { ...student(data as Me), settings, deleteAt, bio, showcase, counters, nick, name, avatar, photo, skin, frame, birthDate, birthdayToday, birthdayNotify, city, student: mine };
    return copy(this.me);
  }

  async call(method: string, path: string, input: unknown): Promise<unknown> {
    const p = path.split('?')[0], q = new URLSearchParams(path.split('?')[1]), body = (input ?? {}) as Record<string, any>;
    const id = Number(p.split('/')[2]);
    if (method === 'GET') {
      const own = this.read(p, q, id);
      if (own !== undefined) return own;
    }
    if (method === 'PATCH' && p === '/me') {
      if (typeof body.bio === 'string') this.me.bio = body.bio;
      if (Array.isArray(body.showcase)) this.me.showcase = body.showcase;
      if ('nick' in body) { this.me.nick = body.nick || null; this.me.name = this.me.nick ?? 'Demo S.'; }
      for (const key of ['skin', 'frame', 'birthDate', 'birthdayNotify']) if (key in body) Object.assign(this.me, { [key]: body[key] });
      if (!this.me.birthDate) this.me.birthdayNotify = false;
      this.me.birthdayToday = this.me.birthDate?.slice(5) === new Date((now() + 5 * 3600) * 1000).toISOString().slice(5, 10); // Almaty's day
      if ('phone' in body) this.me.student!.phone = body.phone;
      if ('city' in body) this.me.city = body.city ? { name: body.city, hidden: false } : null;
      if ('cityHidden' in body && this.me.city) this.me.city.hidden = !!body.cityHidden;
      if ('avatarTg' in body) { this.me.photo.telegram = !!body.avatarTg; this.me.avatar = body.avatarTg ? this.me.photo.tg : this.me.photo.own; }
      for (const key of Object.keys(this.me.settings)) if (key in body) Object.assign(this.me.settings, { [key]: body[key] });
      return copy(this.me);
    }
    if (method === 'POST' && (p === '/me/delete' || p === '/me/keep')) {
      this.me.deleteAt = p === '/me/delete' ? now() + 7 * 86400 : null;
      return copy(this.me);
    }
    if (p === '/me/photo') {
      const own = input instanceof Blob ? URL.createObjectURL(input) : null;
      this.me.avatar = own; this.me.photo = { telegram: false, tg: null, own };
      return copy(this.me);
    }
    if (p === '/club-applications' && method === 'POST') {
      this.club = { id: this.sequence++, name: '', short: '', description: '', emoji: 'sparkles_3d', cover: 0, links: [], why: null, ...body, status: 'pending', reason: null, orgId: null, createdAt: now(), decidedAt: null, reapplyAt: null };
      return copy(this.club);
    }
    if (p === '/me/unlocked') return { unlocked: [] };
    if (['/posts/read', '/pymk/dismiss', '/roster/seen'].includes(p) && method === 'POST') return;
    if (method === 'POST' && /^\/friends\/\d+\/contact$/.test(p)) {
      const who = find(this.world.people, id);
      if (who.friendship !== 'friends' || this.blocked.has(id)) throw new ApiErr('not_found');
      return { state: 'unavailable' }; // fictional people have no external Telegram contact
    }
    if (method === 'POST' && p === '/friends/requests' || /^\/friends(\/requests)?\/\d+(\/(accept|decline))?$/.test(p)) {
      const who = find(this.world.people, Number(body.userId ?? p.match(/\d+/)![0]));
      who.friendship = p.endsWith('/accept') ? 'friends' : p === '/friends/requests' ? 'requested' : 'none';
      who.friendsSince = who.friendship === 'friends' ? now() : null;
      this.me.counters.friendRequests = this.friends().incoming.length;
      if (method === 'DELETE') return;
      return p === '/friends/requests' ? { person: refOf(who), friendship: who.friendship } : this.friends();
    }
    if (p === '/blocks' && method === 'POST') {
      const who = find(this.world.people, body.user);
      if (body.on === false) this.blocked.delete(who.id);
      else { this.blocked.add(who.id); who.friendship = 'none'; who.friendsSince = null; }
      return;
    }
    if (p === '/assistant' && method === 'POST') return { actions: [{ type: 'afisha' }, { type: 'map' }],
      text: 'This is a demo answer: in the review account nothing is sent to the assistant. For students it answers about classes, rooms, events and clubs.' };
    if (/^\/events\/\d+\/rating(\/dismiss)?$/.test(p) && method === 'PUT') {
      this.rated.set(id, p.endsWith('/dismiss') ? { ratingDismissed: true } : { rating: Number(body.score) });
      return this.event(this.anEvent(id));
    }
    if (/^\/events\/\d+\/invites$/.test(p) && method === 'POST') { this.invited.add(`${id}:${body.userId}`); return this.invites(id); }
    if (/^\/events\/\d+\/(registration|saved)$/.test(p)) {
      if (p.endsWith('/saved')) { this.saved.set(id, method === 'PUT'); return; }
      this.registrations.set(id, { ...this.ticket(id), ...(method === 'DELETE' ? { status: 'cancelled' as const, cancelReason: 'self' as const } : {}) });
      return this.event(this.anEvent(id));
    }
    if (/^\/orgs\/\d+\/(subscription|join-requests(?:\/mine)?)$/.test(p)) {
      const patch: Partial<Org> = p.endsWith('/subscription') ? { subscribed: method === 'PUT' } : { myRequest: method === 'POST' ? 'pending' : null };
      this.orgs.set(id, { ...this.orgs.get(id), ...patch });
      return this.org(find(this.world.orgs, id));
    }
    if (/^\/orgs\/\d+\/round$/.test(p) && method === 'GET') {
      const org = this.org(find(this.world.orgs, id));
      return org.round ? copy(this.rounds.get(org.round.id)!) : null;
    }
    if (/^\/rounds\/\d+\/apply$/.test(p)) {
      const round = this.rounds.get(id);
      if (!round) throw new ApiErr('not_found');
      round.mine = method === 'DELETE' ? null : { departments: [], answers: {}, stage: 'sent', invited: false, slot: null };
      return copy(round);
    }
    if (/^\/posts\/\d+\/reactions\/(fire|heart)$/.test(p)) {
      const post = find(this.world.posts, id);
      this.reactions.set(id, { ...(this.reactions.get(id) ?? post.mine), [p.split('/').at(-1)!]: method === 'PUT' });
      return this.post(post);
    }
    if (p === '/forum-posts/revealed') return { revealed: 0, next: null };
    if (p === '/forum-posts/visit') return { seen: 0, latest: 0 };
    if (p === '/forum-posts/feed/page') return { posts: copy(this.posts.filter((x) => this.shown(x) && (!q.get('tag') || x.tag === q.get('tag')))), cursor: null };
    if (p === '/forum-posts/photos' && input instanceof Blob) {
      const url = URL.createObjectURL(input), id = this.sequence++;
      const media = { id, url, thumb: url, w: 800, h: 800, blur: '' };
      this.media.set(id, media);
      return copy(media);
    }
    if (p === '/forum-posts' && method === 'POST') {
      const post: ChannelFeedPost = { id: this.sequence++, body: String(body.body ?? ''), anon: !!body.anon,
        nick: null, status: 'live', at: now(), msg: null, sign: body.anon ? '' : this.me.name, mine: true,
        person: null, comments: 0, thread: null, faces: [], reactions: [], hearts: 0, hearted: false, hot: false,
        photos: (body.photos ?? []).map((id: number) => this.media.get(id)).filter(Boolean),
        ...(body.poll ? { poll: { options: body.poll.options, days: body.poll.days, closes: now() + body.poll.days * 86400, closed: false, voted: false, total: 0, counts: null } } : {}) };
      this.posts.unshift(post);
      return copy(post);
    }
    if (p.startsWith('/forum-posts/feed/post/')) return copy(find(this.posts, Number(p.split('/').at(-1))));
    if (/^\/forum-(replies\/\d+|posts\/\d+\/tg\/\d+)\/report$/.test(p)) return;
    if (/^\/forum-posts\/\d+(?:\/.*)?$/.test(p)) {
      const post = find(this.posts, id), action = p.split('/')[3];
      if (action === 'heart') { post.hearted = !!body.hearted; post.hearts = Number(post.hearted); return { hearted: post.hearted, hearts: post.hearts }; }
      if (action === 'react') {
        const n = new Map((post.picks ?? []).map((x) => [x.emoji, x.n])), pick = (body.emoji ?? null) as string | null;
        if (post.pick) n.set(post.pick, n.get(post.pick)! - 1);
        if (pick) n.set(pick, (n.get(pick) ?? 0) + 1);
        post.picks = [...n].filter(([, k]) => k > 0).map(([emoji, k]) => ({ emoji, n: k }));
        post.pick = pick; post.hearted = !!pick; post.hearts = post.picks.reduce((sum, x) => sum + x.n, 0);
        return copy({ picks: post.picks, pick, hearted: post.hearted, hearts: post.hearts });
      }
      if (action === 'vote' && post.poll) {
        const { total } = post.poll, counts = post.poll.options.map((_, i) => (total ? [18, 14, 9][i] ?? 0 : 0)); // mine starts empty
        counts[body.choice]++;
        post.poll = { ...post.poll, voted: true, total: post.poll.total + 1, counts };
        return copy(post.poll);
      }
      if (action === 'coming' && post.help) { post.help.me = !!body.coming; post.help.coming = Number(post.help.me); return copy(post.help); }
      if (action === 'thread') {
        const comments = this.comments.get(id) ?? [];
        if (method === 'GET') return copy(comments.filter(this.shown));
        const to = comments.find(c => c.id === (body.to as { id?: number } | undefined)?.id);
        const comment: ChannelComment = { id: this.sequence++, body: String(body.body ?? ''), at: now(), state: 'sent', mine: true, anon: !!body.anon, nick: null, name: body.anon ? null : this.me.name, person: null, tg: false,
          to: to ? { id: to.id, tg: to.tg, body: to.body.slice(0, 140), mine: to.mine, anon: to.anon, nick: to.nick, name: to.name } : null };
        comments.push(comment); this.comments.set(id, comments); post.comments = comments.length;
        return { ...comment, comment: null };
      }
      if (action === 'edit') { post.body = String(body.body ?? ''); return { id, post: id, state: 'done' }; }
      if (method === 'DELETE' && !action) { this.posts = this.posts.filter(p => p.id !== id); return; }
    }
    if (/^\/forum-replies\/\d+\/edit$/.test(p) && method === 'POST') {
      for (const comments of this.comments.values()) {
        const comment = comments.find((c) => c.id === id && c.mine && !c.tg && !c.private && !c.assistant && c.state === 'sent');
        if (!comment) continue;
        comment.body = String(body.body ?? '').trim();
        comment.edited = true;
        for (const c of comments) if (c.to && !('gone' in c.to) && !c.to.tg && c.to.id === id) c.to.body = [...comment.body].slice(0, 140).join('');
        return { body: comment.body, edited: true };
      }
      throw new ApiErr('not_found');
    }
    if (/^\/forum-replies\/\d+$/.test(p) && method === 'DELETE') {
      for (const [post, comments] of this.comments) {
        this.comments.set(post, comments.filter(c => c.id !== id));
        const at = this.posts.find((x) => x.id === post);
        if (at) at.comments = this.comments.get(post)!.length;
      }
      return;
    }
    if (p === '/me/schedule') { if (method === 'DELETE') this.world.schedule = []; return copy(this.world.schedule); }
    if (/^\/(posts|events)\/\d+\/comments$/.test(p)) {
      const thread = this.threads.get(p) ?? { items: [], on: true, canModerate: false, asOrg: null };
      if (method === 'POST') thread.items.push({ id: this.sequence++, body: String(body.body ?? ''), at: now(),
        person: { id: this.owner, name: this.me.name, avatar: null, founder: false }, org: null, mine: true, canDelete: true });
      this.threads.set(p, thread);
      return copy(thread);
    }
    if (/^\/comments\/\d+$/.test(p) && method === 'DELETE') {
      for (const thread of this.threads.values()) thread.items = thread.items.filter(c => c.id !== id);
      return;
    }
    if (p === '/me/anthem' && method === 'POST') return { unlocked: [{ code: 'anthem', level: 1 }] };
    if (p === '/chats/suggest' && method === 'POST') return { status: 'sent', title: String(body.link ?? '') };
    if (p === '/research/import' && method === 'POST') throw new ApiErr('not_found'); // "couldn't read the form": nothing is fetched here
    if (['/helpus/anon', '/helpus/offer', '/map/flaws', '/reports', '/research/requests'].includes(p) && method === 'POST') return;
    // A newly added endpoint cannot silently escape to production. Extend only with an explicit local result.
    throw new ApiErr('forbidden', 'demo');
  }

  private invites = (id: number): FriendInvite[] => this.friends().friends.map(({ person }) => ({ person,
    state: this.anEvent(id).friends.some((x) => x.id === person.id) ? 'going' : this.invited.has(`${id}:${person.id}`) ? 'invited' : 'none' }));

  /** The reads that need nothing but the world; undefined: answered in call(), or refused there. */
  private read(p: string, q: URLSearchParams, id: number): unknown {
    const w = this.world, words = (q.get('q') ?? '').toLowerCase();
    const events = (list: EventFull[], org = Number(q.get('org'))) => list.filter((e) => !org || e.org.id === org).map(this.event);
    switch (p) {
      case '/events': return events(w.events);
      case '/events/past': return events(w.past);
      case '/orgs': return w.orgs.map(this.org);
      case '/posts': return w.posts.filter((x) => !q.get('scope')?.startsWith('org:') || x.org.id === Number(q.get('scope')!.slice(4))).map(this.post);
      case '/friends': return this.friends();
      case '/search': return { events: events(w.events).filter((e) => e.title.toLowerCase().includes(words)), clubs: w.orgs.filter((o) => o.name.toLowerCase().includes(words)).map(this.org) };
      case '/search/more': return { people: [], posts: copy(this.posts.filter((x) => this.shown(x) && x.body.toLowerCase().includes(words))) };
      case '/streaks/board': return { top: this.friends().friends.map((f, i) => ({ person: f.person, now: 5 - i, best: 8 - i, place: i + 1 })), me: null, total: 3 };
      case '/awards/ranking': return this.friends().friends.map((f, i) => ({ person: f.person, levels: 9 - 2 * i }));
      case '/castings': case '/sponsors': case '/roster/requests': case '/screens': case '/research': case '/research/requests': case '/me/research-requests': case '/map/flaws/mine': return [];
      case '/chats': return { forYou: [], all: [] };
      case '/gallery': return { photos: [], more: false };
      case '/credits': return { founder: null, idea: null, team: [], people: [], mine: null, version: '' };
      case '/me/marks': return { marks: [], shown: null };
      case '/me/webpush': return { key: '', on: false };
      case '/me/delete': return { photos: 0, paid: false };
      case '/club-applications/mine': return { application: copy(this.club) };
      case '/friends/joined': return { usedBy: null, at: now() };
      case '/friends/find': throw new ApiErr('not_found');
    }
    if (/^\/events\/\d+$/.test(p)) return this.event(this.anEvent(id));
    if (/^\/events\/\d+\/invites$/.test(p)) return this.invites(id);
    if (/^\/orgs\/\d+$/.test(p)) return this.org(find(w.orgs, id));
    if (/^\/orgs\/\d+\/events$/.test(p)) return events(w.events, id);
    if (/^\/orgs\/\d+\/people$/.test(p)) return copy(find(w.orgs, id).leaders ?? []);
    if (/^\/users\/\d+$/.test(p)) return id === this.owner ? myCard(this.me) : this.person(id);
  }
}
