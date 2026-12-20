// Store review actions live only in this tab's memory. No write, upload, AI call or people's read goes to the server.
// The server independently refuses every demo write; this is presentation, never an authorization boundary.
import { ApiErr } from './errors';
import type { ChannelFeedPost, ChannelComment, EventFull, Me, MyRegistration, Org, Post, Round, Media, CommentThread, ClassItem } from './types';

type Read = <T>(path: string) => Promise<T>;
const copy = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T;
const now = () => Math.floor(Date.now() / 1000);

export class Demo {
  readonly owner: number;
  private me: Me;
  private registrations = new Map<number, MyRegistration>();
  private saved = new Map<number, boolean>();
  private orgs = new Map<number, Partial<Org>>();
  private rounds = new Map<number, Round>();
  private posts: ChannelFeedPost[] = [];
  private comments = new Map<number, ChannelComment[]>();
  private media = new Map<number, Media & { id: number }>();
  private reactions = new Map<number, Post['mine']>();
  private threads = new Map<string, CommentThread>();
  private schedule: ClassItem[] = [{ weekday: 1, begins: '09:00', ends: '10:00', subject: 'Demo mathematics', kind: null, room: '305', teacher: null }];
  private sequence = 1;

  constructor(me: Me) { this.owner = me.id; this.me = copy(me); }
  dispose() { for (const media of this.media.values()) URL.revokeObjectURL(media.url); }

  private ticket(id: number): MyRegistration {
    // The colon is outside the real door-code alphabet. Never reuse a seeded production ticket's code.
    return { status: 'going', ticketCode: `DEMO:${id}`, cancelReason: null, holdUntil: null, checkedInAt: null, receipt: 'none' };
  }
  private event<T extends EventFull>(event: T): T {
    return { ...event, price: null, externalUrl: null, guestList: false, needsPhone: false,
      my: this.registrations.get(event.id) ?? (event.my ? this.ticket(event.id) : null),
      saved: this.saved.get(event.id) ?? event.saved };
  }
  private org(org: Org): Org {
    if (org.round && !this.rounds.has(org.round.id)) this.rounds.set(org.round.id, {
      id: org.round.id, title: org.name, picks: 0, closesAt: org.round.closesAt, resultsBy: null,
      open: true, status: 'open', nextText: '', interviews: false, departments: [], questions: [], mine: null,
    });
    return { ...org, ...this.orgs.get(org.id), ...(org.round ? { round: { ...org.round,
      applied: !!this.rounds.get(org.round.id)?.mine } } : {}) };
  }

  // Public catalogue reads still use the real server; overlay only this tab's own choices.
  decorate(path: string, data: unknown): unknown {
    const p = path.split('?')[0];
    if (p === '/me') {
      this.me = { ...(data as Me), settings: this.me.settings, demo: true };
      return copy(this.me);
    }
    if (p === '/events' || p === '/events/past') return (data as EventFull[]).map(e => this.event(e));
    if (/^\/events\/\d+$/.test(p)) return this.event(data as EventFull);
    if (p === '/orgs') return (data as Org[]).map(o => this.org(o));
    if (/^\/orgs\/\d+$/.test(p)) return this.org(data as Org);
    if (p === '/posts' || p === '/castings') return (data as Post[]).map(post => {
      const mine = this.reactions.get(post.id);
      return mine ? { ...post, mine, reactions: { fire: post.reactions.fire + Number(mine.fire) - Number(post.mine.fire),
        heart: post.reactions.heart + Number(mine.heart) - Number(post.mine.heart) } } : post;
    });
    return data;
  }

  async call(method: string, path: string, input: unknown, read: Read): Promise<unknown> {
    const p = path.split('?')[0], body = (input ?? {}) as Record<string, any>;
    const id = Number(p.split('/')[2]);
    if (method === 'PATCH' && p === '/me') {
      for (const key of Object.keys(this.me.settings)) if (key in body) Object.assign(this.me.settings, { [key]: body[key] });
      return copy(this.me);
    }
    if (/^\/events\/\d+\/(registration|saved)$/.test(p)) {
      if (p.endsWith('/saved')) { this.saved.set(id, method === 'PUT'); return; }
      this.registrations.set(id, { ...this.ticket(id), ...(method === 'DELETE' ? { status: 'cancelled' as const, cancelReason: 'self' as const } : {}) });
      return this.event(await read<EventFull>(`/events/${id}`));
    }
    if (/^\/orgs\/\d+\/(subscription|join-requests(?:\/mine)?)$/.test(p)) {
      const patch: Partial<Org> = p.endsWith('/subscription') ? { subscribed: method === 'PUT' } : { myRequest: method === 'POST' ? 'pending' : null };
      this.orgs.set(id, { ...this.orgs.get(id), ...patch });
      return this.org(await read<Org>(`/orgs/${id}`));
    }
    if (/^\/orgs\/\d+\/round$/.test(p) && method === 'GET') {
      const org = await read<Org>(`/orgs/${id}`);
      if (!org.round) return null;
      this.org(org);
      const round = this.rounds.get(org.round.id)!;
      return copy(round);
    }
    if (/^\/rounds\/\d+\/apply$/.test(p)) {
      const round = this.rounds.get(id);
      if (!round) throw new ApiErr('not_found');
      round.mine = method === 'DELETE' ? null : { departments: [], answers: {}, stage: 'sent', invited: false, slot: null };
      return copy(round);
    }
    if (/^\/posts\/\d+\/reactions\/(fire|heart)$/.test(p)) {
      const post = (await read<Post[]>('/posts?scope=all')).find(p => p.id === id);
      if (!post) throw new ApiErr('not_found');
      const mine = { ...(this.reactions.get(id) ?? post.mine), [p.split('/').at(-1)!]: method === 'PUT' };
      this.reactions.set(id, mine);
      return (this.decorate('/posts', [post]) as Post[])[0];
    }
    if (p === '/forum-posts/revealed') return { revealed: 0, next: null };
    if (p === '/forum-posts/visit') return { seen: 0, latest: 0 };
    if (p === '/forum-posts/feed/page') return { posts: copy(this.posts), cursor: null };
    if (p === '/forum-posts/photos' && input instanceof Blob) {
      const url = URL.createObjectURL(input), id = this.sequence++;
      const media = { id, url, thumb: url, w: 800, h: 800, blur: '' };
      this.media.set(id, media);
      return copy(media);
    }
    if (p === '/forum-posts' && method === 'POST') {
      const post: ChannelFeedPost = { id: this.sequence++, body: String(body.body ?? ''), anon: !!body.anon,
        nick: null, status: 'live', at: now(), msg: null, sign: body.anon ? '' : 'Demo Reviewer', mine: true,
        person: null, comments: 0, thread: null, faces: [], reactions: [], hearts: 0, hearted: false, hot: false,
        photos: (body.photos ?? []).map((id: number) => this.media.get(id)).filter(Boolean),
        ...(body.help ? { help: { until: now() + body.help * 3600, coming: 0, me: false, who: [] } } : {}) };
      this.posts.unshift(post);
      return copy(post);
    }
    if (p.startsWith('/forum-posts/feed/post/')) return copy(this.post(Number(p.split('/').at(-1))));
    if (/^\/forum-posts\/\d+(?:\/.*)?$/.test(p)) {
      const post = this.post(id), action = p.split('/')[3];
      if (action === 'heart') { post.hearted = !!body.hearted; post.hearts = Number(post.hearted); return { hearted: post.hearted, hearts: post.hearts }; }
      if (action === 'coming' && post.help) { post.help.me = !!body.coming; post.help.coming = Number(post.help.me); return copy(post.help); }
      if (action === 'thread' || action === 'replies') {
        const comments = this.comments.get(id) ?? [];
        if (method === 'GET') return copy(comments);
        const to = comments.find(c => c.id === (body.to as { id?: number } | undefined)?.id);
        const comment: ChannelComment = { id: this.sequence++, body: String(body.body ?? ''), at: now(), state: 'sent', mine: true, anon: !!body.anon, nick: null, name: body.anon ? null : 'Demo Reviewer', person: null, tg: false,
          to: to ? { id: to.id, tg: to.tg, body: to.body.slice(0, 140), mine: to.mine, anon: to.anon, nick: to.nick, name: to.name } : null };
        comments.push(comment); this.comments.set(id, comments); post.comments = comments.length;
        return { ...comment, comment: null };
      }
      if (action === 'edit') { post.body = String(body.body ?? ''); return { id, post: id, state: 'done' }; }
      if (method === 'DELETE' && !action) { this.posts = this.posts.filter(p => p.id !== id); return; }
    }
    if (/^\/forum-replies\/\d+$/.test(p) && method === 'DELETE') {
      for (const [post, comments] of this.comments) {
        this.comments.set(post, comments.filter(c => c.id !== id));
        this.post(post).comments = this.comments.get(post)!.length;
      }
      return;
    }
    if (p === '/research' || p === '/research/requests' || p === '/me/research-requests') return [];
    if (p === '/friends') return { friends: [], incoming: [], outgoing: [], going: [], suggest: [] };
    if (p === '/me/schedule') { if (method === 'DELETE') this.schedule = []; return copy(this.schedule); }
    if (/^\/(posts|events)\/\d+\/comments$/.test(p)) {
      const thread = this.threads.get(p) ?? { items: [], on: true, canModerate: false, asOrg: null };
      if (method === 'POST') thread.items.push({ id: this.sequence++, body: String(body.body ?? ''), at: now(),
        person: { id: this.owner, name: 'Demo Reviewer', avatar: null, founder: false }, org: null, mine: true, canDelete: true });
      this.threads.set(p, thread);
      return copy(thread);
    }
    if (/^\/comments\/\d+$/.test(p) && method === 'DELETE') {
      for (const thread of this.threads.values()) thread.items = thread.items.filter(c => c.id !== id);
      return;
    }
    if (['/helpus/anon', '/helpus/offer', '/map/flaws'].includes(p) && method === 'POST') return;
    if (p === '/map/flaws/mine') return [];
    if (p === '/reports' && method === 'POST') return;
    // A newly added endpoint cannot silently escape to production. Extend only with an explicit local result.
    throw new ApiErr('forbidden', 'demo');
  }

  private post(id: number): ChannelFeedPost {
    const post = this.posts.find(p => p.id === id);
    if (!post) throw new ApiErr('not_found');
    return post;
  }
}
