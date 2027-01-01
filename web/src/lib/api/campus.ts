// Around the clubs: forum, subjects, channels, library, research, KRI, awards, Admin, chats and the registry.
import type { ChatFill } from '../eventFill';
import type { ResearchAnswers, ResearchSurvey, ResearchImport, ResearchInput, ResearchRequest, ResearchResults, Credits, ClubApplication, Id, OfficialPath, PersonRef, Media, EventCard, Ts, ReportItem, RegistryOrg, SentMemo, RosterMember, RegistryHit, Chat, ChatSection, Chats, ClubApplicationInput, OfficialRequest, OrgRef, TakenDown, Staff, StaffRow, AuditRow, PlatformRole, GrantItem, AdminStats, DeckStats, AdminDay, AdminAi, StudioChat, ChatTree, WaitingChat, SwearRow, ChatRoles, RosterRequest, Skill, ForumMe, ForumCard, Ask, AskInput, Contact, ForumMod, TgComment, TgcRule, Subjects, SubjectCard } from './types';
import type { LibAct, LibRoom, LibState, LibTable, LibWall } from './types';
import type { OutsideEvent, OutsidePatch } from './types';
import { ApiErr } from './errors';
import { call, query, receiptImage } from './client';

export const campus = {
  // the forum (F1 find people): 404 with the server's flag off, 403 for students while it's tried out
  forumMe: (): Promise<ForumMe> => call('GET', '/forum/me'),
  setForumMe: (patch: Partial<{ skills: Id[]; open: boolean; pings: boolean }>): Promise<ForumMe> => call('PUT', '/forum/me', patch),
  skills: (q: string): Promise<Skill[]> => call('GET', `/forum/skills?q=${encodeURIComponent(q)}`),
  newSkill: (name: string, force?: boolean): Promise<{ skill?: Skill; didYouMean?: Skill[] }> => call('POST', '/forum/skills', { name, force }),
  asks: (skill?: Id | null): Promise<Ask[]> => call('GET', `/forum/asks${skill ? `?skill=${skill}` : ''}`),
  newAsk: (a: AskInput): Promise<Ask> => call('POST', '/forum/asks', a),
  closeAsk: (id: Id, found: boolean | null): Promise<Ask> => call('POST', `/forum/asks/${id}/close`, { found }),
  askPeople: (id: Id): Promise<ForumCard[]> => call('GET', `/forum/asks/${id}/people`),
  findPeople: (q: string, skill?: Id | null): Promise<ForumCard[]> => call('GET', `/forum/people?q=${encodeURIComponent(q)}${skill ? `&skill=${skill}` : ''}`),
  contacts: (): Promise<Contact[]> => call('GET', '/forum/contacts'),
  offer: (to: { ask?: Id; to?: Id }): Promise<{ status: 'pending' }> => call('POST', '/forum/contacts', to),
  answerOffer: (id: Id, yes: boolean, token?: string | null): Promise<Contact[]> => call('POST', `/forum/contacts/${id}`, { yes, token }), // token: the offer's own
  block: (user: Id, on: boolean = true): Promise<void> => call('POST', '/blocks', { user, on }),
  forumMod: (): Promise<ForumMod> => call('GET', '/forum/mod'), // moderators: held requests, new skills
  // the subjects' cards: 404 without the server's file
  subjects: (): Promise<Subjects> => call('GET', '/subjects'),
  subject: (id: string): Promise<SubjectCard> => call('GET', `/subjects/${encodeURIComponent(id)}`),
  subjectReviews: (q: string): Promise<import('./types').ChannelFeedPost[]> => call('GET', '/subjects/reviews' + query({ q })),  // reviews whose words have q
  joinSubject: (id: string, note: string): Promise<SubjectCard> => call('PUT', `/subjects/${encodeURIComponent(id)}/me`, { note }),
  leaveSubject: (id: string): Promise<void> => call('DELETE', `/subjects/${encodeURIComponent(id)}/me`),
  subjectOffer: (ask: Id): Promise<{ id: Id; status: 'pending' | 'accepted' | 'declined' }> => call('POST', '/subjects/offer', { ask }),
  withdrawSubjectOffer: (id: Id): Promise<void> => call('DELETE', `/subjects/offer/${id}`),
  releaseAsk: (id: Id): Promise<Ask> => call('POST', `/forum/asks/${id}/release`),
  hideAsk: (id: Id): Promise<void> => call('POST', `/forum/asks/${id}/hide`),
  liftHold: (id: Id): Promise<void> => call('POST', `/forum/holds/${id}`), // a subject take-down lifted (Done's Undo makes it again)
  skillMod: (id: Id, change: { approve?: true; name?: string; into?: Id; delete?: true }): Promise<Skill | null> => call('PATCH', `/forum/skills/${id}`, change),
  // opened by someone's invite link or shared card; link: which one (ev_12, r, ...), each counted for them once a day
  refer: (code: string, link: string): Promise<void> => call('POST', '/referral', { code, link }),
  channelRevealed: (): Promise<{ revealed: number; next: number | null /* when I may post again (the pace); null: now */ }> => call('GET', '/forum-posts/revealed'), // how many anonymous authors were ever revealed (a count)
  channelFeed: (order: import('./types').ChannelOrder, cursor?: string, tag?: import('./types').ForumTag | 'mc'): Promise<import('./types').ChannelFeedPage> =>
    call('GET', '/forum-posts/feed/page' + query({ order, cursor, tag })),
  channelPost: (id: number): Promise<import('./types').ChannelFeedPost> => call('GET', `/forum-posts/feed/post/${id}`),
  channelVisit: (): Promise<import('./types').ChannelVisit> => call('GET', '/forum-posts/visit'),
  markChannelSeen: (msg: number): Promise<void> => call('PUT', '/forum-posts/visit', { msg }),
  setChannelHeart: (id: Id, hearted: boolean): Promise<import('./types').ChannelHeart> => call('PUT', `/forum-posts/${id}/heart`, { hearted }),
  setChannelReaction: (id: Id, emoji: string | null): Promise<import('./types').ChannelReactions> => call('PUT', `/forum-posts/${id}/react`, { emoji }),
  voteChannelPoll: (id: Id, choice: number): Promise<import('./types').ChannelPoll> => call('PUT', `/forum-posts/${id}/vote`, { choice }),
  setChannelComing: (id: Id, coming: boolean): Promise<{ coming: number; me: boolean }> => call('PUT', `/forum-posts/${id}/coming`, { coming }), // an ask for help: "I'm coming"
  newChannelPost: (body: string, anon: boolean, photos: Id[] = [], topic: string | null = null, poll: import('./types').ChannelPollDraft | null = null, again?: boolean /* a retry after a lost answer: never posted twice */, mc: import('../build').Spot | null = null /* a build's place (topic 'mc') */, org?: Id /* signed as my club */): Promise<import('./types').ChannelPost> => call('POST', '/forum-posts', { body, anon, photos, ...(topic ? { topic } : {}), ...(poll ? { poll } : {}), ...(mc ? { mc } : {}), again, org }), // a post with photos cannot be a poll
  uploadChannelPhoto: (file: Blob): Promise<Media & { id: Id }> => call('POST', '/forum-posts/photos', file), // a photo for my next post, re-encoded (no EXIF); unposted ones go in an hour
  appealChannelPost: (id: Id, body = '', photos: Id[] = []): Promise<import('./types').ChannelPost> => call('POST', `/forum-posts/${id}/appeal`, { body, photos }), // hidden by the AI: to a moderator (3 a day)
  channelPostWhy: (id: Id, body: string): Promise<{ explain: import('./types').ForumWhy | null }> => call('POST', `/forum-posts/${id}/why`, { body }), // the AI's reason for my refused or held post, once
  channelReplyWhy: (id: Id): Promise<{ explain: import('./types').ForumWhy | null }> => call('POST', `/forum-replies/${id}/why`), // the same for my held reply
  deleteChannelPost: (id: Id): Promise<void> => call('DELETE', `/forum-posts/${id}`), // mine: the bot takes it out of the channel
  keepChannelPost: (id: Id): Promise<{ until: number }> => call('POST', `/forum-posts/${id}/keep`), // mine, live, unanswered: another day on top, once
  // mine, live: the same AI look as a new post; done: changed (the bot edits the channel message in place), held: a moderator first
  editChannelPost: (id: Id, body: string, photos: Id[] = []): Promise<{ id: Id; post: Id; state: 'done' | 'held' | 'gone' }> => call('POST', `/forum-posts/${id}/edit`, { body, photos }),
  channelEditDecide: (id: Id, ok: boolean): Promise<void> => call('POST', `/forum-edits/${id}/mod`, { ok }), // moderators: a waiting edit out, or declined (the post as it was)
  channelMod: (): Promise<import('./types').ChannelMod> => call('GET', '/forum-posts/mod'), // moderators: held, and this week's live
  channelModDecide: (id: Id, ok: boolean, again: boolean = false, seen?: string): Promise<void> => call('POST', `/forum-posts/${id}/mod`, { ok, again, seen }), // held: out or removed; live: only removed, or kept (seen: the words the card showed); again: a lost send, re-sent
  channelModRestore: (id: Id): Promise<void> => call('POST', `/forum-posts/${id}/restore`), // a moderator's take-down undone: published anew
  channelModRepublish: (id: Id): Promise<void> => call('POST', `/forum-posts/${id}/republish`), // a live post sent anew (its message lost in Telegram)
  forumCommentPhoto: (path: string): Promise<string> => /^\/api\/forum-comment-photos\/[0-9a-f]{64}(?:\?thumb=1)?$/.test(path)
    ? receiptImage(path) : Promise.reject(new ApiErr('not_found')),
  discardForumCommentPhoto: (id: string): Promise<void> => call('DELETE', `/forum-comment-photos/${id}`),
  channelReplies: (post: Id): Promise<import('./types').ChannelReply[]> => call('GET', `/forum-posts/${post}/replies`), // my replies under my anonymous post
  newChannelReply: (post: Id, body: string, link: string, to?: { id: Id; tg: boolean }, photos?: string[], again?: boolean): Promise<import('./types').ChannelReply> => call('POST', `/forum-posts/${post}/replies`, { body, link, to, photos, again }), // the AI first; the bot sends it seconds later
  channelThread: async (post: Id, cursor = '') => {
    type Comments = import('./types').ChannelComment[];
    const page = await call<Comments | { items: Comments; cursor: string | null }>('GET', `/forum-posts/${post}/thread` + query({ cursor }));
    return Array.isArray(page) ? { items: page, cursor: null } : page; // demo and older servers return the latest page alone
  },
  translateChannel: (post: Id, to: import('./types').Lang, comments: boolean): Promise<import('./types').ChannelTranslations> =>
    call('POST', `/forum-posts/${post}/translate`, { to, comments }),
  setChannelSensitive: (post: Id, sensitive: boolean): Promise<void> => call('PUT', `/forum-posts/${post}/sensitive`, { sensitive }),
  newChannelComment: (post: Id, body: string, anon = false, to?: { id: Id; tg: boolean }, photos?: string[], again?: boolean, org?: Id): Promise<import('./types').ChannelReply> => call('POST', `/forum-posts/${post}/thread`, { body, anon, to, photos, again, org }), // to: Reply, as a reply to that comment in the group
  editChannelComment: (id: Id, body: string): Promise<{ body: string; edited: boolean }> => call('POST', `/forum-replies/${id}/edit`, { body }),
  newPrivateChannelAnswer: (post: Id, body: string, anon: boolean): Promise<import('./types').ChannelReply> =>
    call('POST', `/forum-posts/${post}/private`, { body, anon, consent: 'fpa1' }),
  reportChannelComment: (post: Id, c: { id: Id; tg: boolean }): Promise<void> => call('POST', c.tg ? `/forum-posts/${post}/tg/${c.id}/report` : `/forum-replies/${c.id}/report`), // as a /report in the group
  deleteChannelReply: (id: Id): Promise<void> => call('DELETE', `/forum-replies/${id}`), // mine: out of the group
  deleteChannelComment: (post: Id, c: { id: Id; tg: boolean; private?: boolean }): Promise<void> => call('DELETE', c.private ? `/forum-posts/private/${c.id}` : c.tg ? `/forum-posts/${post}/tg/${c.id}` : `/forum-replies/${c.id}`), // mine, from the thread: out of the group
  channelReplyMod: (id: Id, ok: boolean, again: boolean = false, seen?: string): Promise<void> => call('POST', `/forum-replies/${id}/mod`, { ok, again, seen }), // held: out or removed; live: kept or taken down (seen: the words the card showed); again: a lost send, re-sent
  channelReplyRestore: (id: Id): Promise<void> => call('POST', `/forum-replies/${id}/restore`), // a take-down undone
  mapFlaw: (f: { ver: string; floor: number; u: number; v: number; px: number; py: number; body: string }): Promise<void> => call('POST', '/map/flaws', f), // a long press on the map
  mapFlaws: (): Promise<{ id: Id; ver: string; floor: number; u: number; v: number; px: number | null; py: number | null; body: string; at: Ts; done: Ts | null }[]> => call('GET', '/map/flaws'), // the admin
  // KBTU's psychologist (server bookings.py): never counted, never kept on the phone
  slots: (): Promise<import('./types').Slots> => call('GET', '/slots'),
  bookHour: (body: Record<string, unknown>): Promise<{ booked: Ts }> => call('POST', '/slots', body),
  forgetSlot: (): Promise<void> => call('DELETE', '/slots'),
  // library seats (server logic/library.py): a scanned sticker's code goes with every seat action (I'm at the table)
  library: (): Promise<LibState> => call('GET', '/library'),
  libTable: (code: string): Promise<LibTable> => call('POST', '/library/table', { code }),
  libSit: (code: string, seat: number, consent?: string): Promise<LibAct> => call('POST', '/library/sit', { code, seat, consent }),
  libReport: (code: string, seat: number, consent?: string): Promise<LibAct> => call('POST', '/library/report', { code, seat, consent }),
  libStill: (code: string, report: Id): Promise<LibAct> => call('POST', '/library/still', { code, report }),
  libHere: (): Promise<LibState> => call('POST', '/library/here'),
  libLeave: (): Promise<LibState> => call('POST', '/library/leave'),
  libWithdraw: (): Promise<void> => call('DELETE', '/library/consent'),
  libRooms: (): Promise<LibRoom[]> => call('GET', '/admin/library'),
  libAddRoom: (name: string): Promise<LibRoom[]> => call('POST', '/admin/library/rooms', { name }),
  libEditRoom: (id: Id, patch: { name?: string; gone?: boolean }): Promise<LibRoom[]> => call('PATCH', `/admin/library/rooms/${id}`, patch),
  libAddTables: (room: Id, seats: number, n: number): Promise<LibRoom[]> => call('POST', `/admin/library/rooms/${room}/tables`, { seats, n }),
  libEditTable: (id: Id, patch: { label?: string; seats?: number; gone?: boolean }): Promise<LibRoom[]> => call('PATCH', `/admin/library/tables/${id}`, patch),
  libStickers: (room: Id, pages: string[]): Promise<void> => call('POST', `/admin/library/rooms/${room}/stickers`, { pages }), // the PDF comes in the bot's chat
  libWall: async (key: string): Promise<LibWall | null> => { // the big screen: no sign-in, the room's key is all it needs
    const r = await fetch(`/api/library/screen/${encodeURIComponent(key)}`).catch(() => null);
    return r?.ok ? r.json() : null;
  },
  mapFlawsMine: (): Promise<{ id: Id; ver: string; floor: number; u: number; v: number; px: number | null; py: number | null; body: string }[]> => call('GET', '/map/flaws/mine'), // my own open ones, pins on the map
  mapFlawDone: (id: Id, done: boolean): Promise<void> => call('POST', `/map/flaws/${id}/done`, { done }),
  research: (): Promise<ResearchSurvey[]> => call('GET', '/research'),
  answerResearch: (slug: string, answers: ResearchAnswers, anonymous: boolean, consent: string): Promise<void> => call('POST', `/research/${encodeURIComponent(slug)}/answers`, { answers, anonymous, consent }),
  proposeResearch: (body: ResearchInput): Promise<void> => call('POST', '/research/requests', body),
  importResearch: (url: string): Promise<ResearchImport> => call('POST', '/research/import', { url }),
  researchResults: (slug: string): Promise<ResearchResults> => call('GET', `/research/${encodeURIComponent(slug)}/results`),
  exportResearch: (slug: string): Promise<void> => call('POST', `/research/${encodeURIComponent(slug)}/export`), // a CSV into my chat with the bot
  closeResearch: (slug: string): Promise<void> => call('POST', `/research/${encodeURIComponent(slug)}/close`),
  researchRequests: (): Promise<ResearchRequest[]> => call('GET', '/admin/research'),
  approveResearch: (id: Id, approved: boolean): Promise<void> => call('POST', `/admin/research/${id}`, { approved }),

  // to the creator (server logic/helpus.py): an anonymous line, a signed offer to help; the admin's list of both
  helpAnon: (body: string): Promise<void> => call('POST', '/helpus/anon', { body }),
  helpOffer: (kinds: string[], note: string, consent: string): Promise<void> => call('POST', '/helpus/offer', { kinds, note, consent }),
  helpList: (): Promise<{ anon: { body: string; day: number; new: boolean }[]; offers: { id: Id; person: PersonRef; username: string | null; kinds: ('code' | 'design' | 'ideas' | 'partner' | 'lang' | 'test')[]; note: string | null; at: Ts; new: boolean }[] }> => call('GET', '/helpus'),
  helpSeen: (day: number, offer: Id): Promise<void> => call('POST', '/helpus/seen', { day, offer }), // read up to what the list showed
  kriGoogle: (on: boolean): Promise<{ yes: boolean }> => (on ? call('POST', '/assistant/google', { consent: 'kri-g1' }) : call('DELETE', '/assistant/google')), // the assistant's own yes to Google (server assistant.GOOGLE_YES: the card's version), given or taken back
  kriVoice: (audio: Blob, yes: boolean): Promise<{ text: string }> => call('POST', '/assistant/voice' + (yes ? '?consent=kri-v1' : ''), audio), // a recording into text for the field (server assistant.VOICE_YES: my yes goes with the first one); nothing of it is kept
  kriVoiceOff: (): Promise<{ yes: boolean }> => call('DELETE', '/me/voice'), // that yes taken back
  kriDislikeOff: (): Promise<{ yes: boolean }> => call('DELETE', '/me/dislike'), // the 👎 choice forgotten: the next one asks again
  assistantVote: (mark: string, vote: 'up' | 'down', qa: { pair?: string; q?: string; a?: string; consent?: 'kri-d1'; send?: boolean }): Promise<{ sent: boolean }> => call('POST', '/assistant/vote', { mark, vote, ...qa }), // 👍/👎 on an answer's signed topic; a 👎 sends its signed question and answer, no name, on my own yes
  eventFill: (org: Id, text: string, have?: ChatFill, question?: string): Promise<ChatFill> => call('POST', `/orgs/${org}/events/fill`, { text, have, question }),
  qrCheckin: (p: string): Promise<{ title: string; done: boolean; left: boolean; again: boolean; refused?: boolean /* an event's door: no seat of theirs, not counted */; guests?: boolean /* waits for the sign-in at a guest list: someone outside KBTU goes to the organizers */ }> => call('POST', '/checkin', { p }), // a scan of a check-in QR (ci_…): done = counted, else waits for my sign-up
  screens: (): Promise<import('./types').ScreenSession[]> => call('GET', '/screens'), // the check-in sessions I run
  screenAct: (id: Id, act: 'start' | 'finish' | 'out' | 'in' | 'show'): Promise<import('./types').ScreenSession> => call('POST', `/screens/${id}/${act}`), // out/in: the QR marks leaving or arriving; show: this phone is showing it (the lease, checkin.py)
  clubScreen: (org: Id, title: string, who: 'club' | 'all' | Id): Promise<import('./types').ScreenSession> => call('POST', `/orgs/${org}/screens`, { title, who }), // a club's own session, no event (who runs its sessions; capped); who: the expected list frozen now (a tag's id: its people)
  screenBadge: (id: Id, qr: string): Promise<{ person: string; done: boolean }> => call('POST', `/screens/${id}/badge`, { qr }), // marked by hand: a student's badge QR scanned by who runs it
  screenPeople: (id: Id): Promise<{ came: string[]; other: string[]; absent: string[] }> => call('GET', `/screens/${id}/people`), // the host's three lists: the members who came, who came not on the list, the members who haven't
  screenCsv: (id: Id): Promise<{ url: string; name: string }> => call('POST', `/screens/${id}/csv`), // a short-lived link for Telegram's download
  screenGrant: (id: Id, code: string): Promise<{ granted: number; batch: string }> => call('POST', `/screens/${id}/grant`, { code }), // the owner: an award to everyone counted (Admin → Awards); undoBatch(batch)
  restore: (target: TakenDown['target'], id: Id): Promise<void> => call('POST', `/admin/taken-down/${target}/${id}/restore`), // admin: undo one
  resolveReport: (target: ReportItem['target'], id: Id, remove: boolean, abuse?: boolean, rule?: TgcRule, seen?: string, photoRevision?: string | null): Promise<void> => call('POST', `/admin/reports/${target}/${id}`, { remove, abuse, rule, seen, photoRevision }), // admin: take it down or leave it (seen: a forum post's words on the card; a Telegram comment: the terms clause it broke, or the reports were abuse)
  tgComment: (): Promise<TgComment | null> => call('POST', '/me/tg-comment'), // my own deleted Telegram comment, to me alone
  myClubApplication: (): Promise<ClubApplication | null> => call<{ application: ClubApplication | null }>('GET', '/club-applications/mine').then((r) => r.application), // starting a club: my latest application
  applyClub: (input: ClubApplicationInput): Promise<ClubApplication> => call('POST', '/club-applications', input),
  decideClubApplication: (id: Id, approve: boolean, reason?: string): Promise<ClubApplication> => call('POST', `/admin/club-applications/${id}`, { approve, reason: reason ?? '' }),
  officialPath: (org: Id): Promise<OfficialPath | null> => call<{ path: OfficialPath | null }>('GET', `/orgs/${org}/official-path`).then((r) => r.path), // the club's team: the Ascent's checklist (null: official already)
  askOfficial: (org: Id): Promise<OfficialPath | null> => call<{ path: OfficialPath | null }>('POST', `/orgs/${org}/official-path`).then((r) => r.path), // its President or a Vice, at the top: asks DMP for the ✓
  decideOfficial: (id: Id, approve: boolean, reason?: string): Promise<OfficialRequest> => call('POST', `/admin/official-requests/${id}`, { approve, reason: reason ?? '' }), // admin
  /** Admin → Awards: give a person a manual award (the bot sends them its card); undo: ungrant(its id) */
  giveGrant: (userId: Id, code: GrantItem['code'], orgId?: Id): Promise<GrantItem> => call('POST', '/admin/grants', { userId, code, orgId }), // orgId: Club founder's club
  /** the scanner: a person's card QR is one grant; `run` names this opening of the camera for undoBatch('s_' + run) */
  grantScan: (qr: string, code: GrantItem['code'], run?: string): Promise<GrantItem> => call('POST', '/admin/grants/scan', { qr, code, run }),
  /** undo a scanner run ('s_…'), a link's people ('l_' + token), a check-in session's (screenGrant's batch) */
  undoBatch: (batch: string): Promise<{ undone: number }> => call('POST', '/admin/grants/undo', { batch }),
  /** Admin → Awards' rows: how many hold each award (a badge once a person); who holds one, newest first */
  awardCounts: (): Promise<Record<string, number>> => call('GET', '/admin/awards'),
  awardPeople: (award: string): Promise<GrantItem[]> => call('GET', `/admin/awards/${award}/people`),
  /** one person's manual awards (the chips) */
  awardsOf: (userId: Id): Promise<import('./types').BadgeHolder> => call('GET', `/admin/grants/of/${userId}`),
  /** my award links of the last 30 days, live first, with who used each; revoke stops one now */
  grantLinks: (): Promise<import('./types').GrantLink[]> => call('GET', '/admin/grant-links'),
  revokeLink: (token: string): Promise<void> => call('DELETE', `/admin/grant-links/${token}`),
  /** undo one of my grants, at any time */
  ungrant: (id: Id): Promise<void> => call('DELETE', `/admin/grants/${id}`),
  /** a manual award back off a person, at any time (a mistake): every grant of it */
  takeBackGrant: (userId: Id, code: GrantItem['code']): Promise<import('./types').BadgeHolder> => call('POST', '/admin/grants/take-back', { userId, code }),
  useGrantLink: (token: string): Promise<{ code: string }> => call('POST', `/grant-links/${token}`),
  /** Admin → Awards → Show QR: open one for an award, its current code (closing it: revokeLink); a student's scan of it */
  openBadgeQr: (code: GrantItem['code']): Promise<import('./types').BadgeQr> => call('POST', '/admin/badge-qr', { code }),
  badgeQr: (token: string): Promise<import('./types').BadgeQr> => call('GET', `/admin/badge-qr/${token}`),
  claimBadgeQr: (p: string): Promise<{ code: string }> => call('POST', '/badge-qr', { p }),
  /** find a student with their manual awards; the owner's check-in sessions */
  badgeSessions: (): Promise<import('./types').BadgeSession[]> => call('GET', '/admin/badges/sessions'),
  staff: (): Promise<Staff> => call('GET', '/admin/staff'), // admin: the app's team and the banned
  staffSearch: (q: string): Promise<StaffRow[]> => call('GET', '/admin/people?q=' + encodeURIComponent(q)),
  search: (q: string): Promise<{ events: EventCard[]; clubs: OrgRef[] }> => call('GET', '/search?q=' + encodeURIComponent(q)), // the one search: by any name, what I may see (the admin: all)
  searchMore: (q: string): Promise<import('./types').SearchMore> => call('GET', '/search/more?q=' + encodeURIComponent(q)), // the global search: what the app doesn't hold
  staffMutes: (): Promise<import('./types').StaffMute[]> => call('GET', '/admin/notifications'), // staff: my work-item notifications
  setStaffMute: (kind: string, on: boolean): Promise<import('./types').StaffMute[]> => call('PUT', `/admin/notifications/${kind}`, { on }), // admin → People: by name, @username, student ID or id
  inbox: (): Promise<import('./types').Inbox> => call('GET', '/admin/inbox'), // staff: everything waiting, and what was done lately
  undoDone: (id: Id): Promise<void> => call('POST', `/admin/done/${id}/undo`), // a Done row taken back (each undo keeps its own rules)
  adminDeleteEvent: (id: Id): Promise<void> => call('DELETE', `/admin/events/${id}`), // admin: hidden now, gone in a day (Undo till then)
  setStaff: (userId: Id, role: PlatformRole): Promise<Staff> => call('POST', '/admin/staff', { userId, role }), // admin role: the owner only
  ban: (userId: Id, on: boolean, reason?: string): Promise<Staff> => call('POST', '/admin/ban', { userId, on, reason: reason ?? null }), // a reason to ban (he sees it)
  audit: (): Promise<AuditRow[]> => call('GET', '/admin/audit'), // the owner: the last 200 actions done with power
  adminStats: (): Promise<AdminStats> => call('GET', '/admin/stats'),
  deckStats: (): Promise<DeckStats> => call('GET', '/smp'),
  adminDay: (day: number): Promise<AdminDay> => call('GET', `/admin/stats/${day}`),
  adminAi: (): Promise<AdminAi> => call('GET', '/admin/ai'),
  aiRetry: (): Promise<void> => call('POST', '/admin/ai/retry'),
  /** the people of the app: the whole screen in one read; my answer to "name me?" (the text's version, and the latest answer the app saw: a yes on top of anything newer is refused) */
  credits: (): Promise<Credits> => call('GET', '/credits'),
  creditsConsent: (show: boolean, version: string, rev: number | null): Promise<unknown> => call('PUT', '/credits/consent', { show, consent: version, rev }),
  chats: (): Promise<Chats> => call('GET', '/chats'), // the chats directory
  /** any chat suggested from the app: @name, a t.me link or an invite link */
  suggestChat: (link: string): Promise<{ status: 'sent' | 'waiting' | 'exists' | 'org' | 'limit' | 'later' | 'slow' | 'notchat' | 'bad'; title: string }> => call('POST', '/chats/suggest', { link }),
  chatOpened: (id: Id): Promise<void> => call('POST', `/chats/${id}/opened`), // the tick
  addChat: (input: { title: string; url: string; kind: Chat['kind']; school: string | null; course: number | null }): Promise<Chat> => call('POST', '/admin/chats', input), // moderators, admin
  outsideQueue: (): Promise<OutsideEvent[]> => call('GET', '/admin/outside'), // the admin: events outside KBTU, drafts first
  outsideImport: (url: string): Promise<{ made: number; over: number; had: number }> => call('POST', '/admin/outside/import', { url }),
  outsideSave: (id: Id, patch: OutsidePatch): Promise<OutsideEvent> => call('PUT', `/admin/outside/${id}`, patch),
  readGroups: (): Promise<{ id: number; title: string; name: string; on: boolean }[]> => call('GET', '/admin/groups'), // the admin: the group chats read for announcements
  readGroup: (id: number, on: boolean): Promise<void> => call('PUT', `/admin/groups/${id}`, { on }),
  foundOrg: (id: Id, org: Id): Promise<{ event: Id; org: OrgRef }> => call('POST', `/admin/found/${id}/org`, { orgId: org }), // an event found in a group: whose it is, its draft
  foundDrop: (id: Id, dropped: boolean): Promise<void> => call('PUT', `/admin/found/${id}`, { dropped }), // dismissed, or the Undo
  setChatOrg: (id: Id, org: Id | null): Promise<Chat> => call('PUT', `/admin/chats/${id}/org`, { orgId: org }), // the admin: whose a catalog chat is
  setChatSection: (id: Id, section: ChatSection): Promise<Chat> => call('PUT', `/admin/chats/${id}/section`, { section }), // staff: what a chat is for (the AI's mark goes)
  chatTree: (org: Id): Promise<ChatTree> => call('GET', `/orgs/${org}/chats/tree`), // the club's groups as a tree (Vice+)
  placeChat: (org: Id, chat: Id, place: 'main' | 'dept' | 'other' | null, tag?: Id): Promise<ChatTree> => call('PUT', `/orgs/${org}/chats/${chat}/place`, { place, tag }), // a label only
  followChat: (org: Id, chat: Id, on: boolean): Promise<ChatTree> => call('PUT', `/orgs/${org}/chats/${chat}/follow`, { on }), // the club's members follow this group
  orgChats: (org: Id): Promise<StudioChat[]> => call('GET', `/orgs/${org}/chats`), // Vice+ (and the admin): the org's chats in Studio
  addOrgChat: (org: Id, link: string): Promise<StudioChat[]> => call('POST', `/orgs/${org}/chats`, { link }), // @name, t.me link or invite link; bad_input notchat, conflict taken / limit, unavailable
  mainOrgChat: (org: Id, chat: Id): Promise<StudioChat[]> => call('PUT', `/orgs/${org}/chats/${chat}/main`), // a public channel only
  dropOrgChat: (org: Id, chat: Id): Promise<StudioChat[]> => call('DELETE', `/orgs/${org}/chats/${chat}`),
  waitingChats: (org: Id): Promise<WaitingChat[]> => call('GET', `/orgs/${org}/chats/waiting`), // chats I made our bot an admin in, mine to link here
  linkWaitingChat: (org: Id, wait: Id): Promise<StudioChat[]> => call('POST', `/orgs/${org}/chats/waiting/${wait}`), // conflict rights: the bot or I no longer its admin; taken / not_found
  rosterSeen: (): Promise<void> => call('POST', '/roster/seen'), // the join toasts shown
  rosterClaim: (row: Id): Promise<void> => call('POST', `/roster/${row}/claim`), // "Yes, it's me" on a row under another name
  rosterRequests: (org?: Id): Promise<RosterRequest[]> => call('GET', org ? `/roster/requests?org=${org}` : '/roster/requests'), // the claims I confirm (President; DMP for a club without one)
  rosterDecide: (row: Id, ok: boolean): Promise<void> => call('POST', `/roster/requests/${row}`, { ok }), // the main channel's posts in the club's news
  mirrorOrgChat: (org: Id, chat: Id, on: boolean): Promise<StudioChat[]> => call('PUT', `/orgs/${org}/chats/${chat}/mirror`, { on }),
  newsOrgChat: (org: Id, chat: Id, topic: number | null): Promise<StudioChat[]> => call('PUT', `/orgs/${org}/chats/${chat}/news`, { topic }),
  swearOrgChat: (org: Id, chat: Id, on: boolean): Promise<StudioChat[]> => call('PUT', `/orgs/${org}/chats/${chat}/swear`, { on }), // President or Vice; conflict rights: the bot can't delete and restrict there
  swearReport: (org: Id): Promise<SwearRow[]> => call('GET', `/orgs/${org}/chats/swear`), // President, Vice, Heads
  chatRoles: (org: Id, chat: Id): Promise<ChatRoles> => call('GET', `/orgs/${org}/chats/${chat}/roles`), // the group's admins against the club's roles, asked of Telegram now
  deleteChat: (id: Id): Promise<void> => call('DELETE', `/admin/chats/${id}`), // a suggestion declined too
  approveChat: (id: Id): Promise<Chat> => call('POST', `/admin/chats/${id}/approve`), // a suggested chat into the catalog
  registry: (back: number = 0): Promise<RegistryOrg[]> => call('GET', `/registry/orgs?back=${back}`), // DMP Head+ and the admin; a month `back` months ago (0–12)
  registryRoster: (org: Id): Promise<RosterMember[]> => call('GET', `/registry/orgs/${org}/members`),
  /** DMP Head+ (and the admin) give a club the ✓ or take it back; its President hears it from the bot */
  setOfficial: (org: Id, on: boolean): Promise<OrgRef> => call('POST', `/registry/orgs/${org}/official`, { on }),
  registryChats: (): Promise<ChatTree[]> => call('GET', '/registry/chats'), // every organisation's groups as trees (DMP Head+, the admin)
  registryMemos: (): Promise<SentMemo[]> => call('GET', '/registry/memos'), // the memos clubs marked sent in the last 7 days
  registrySearch: (q: string): Promise<RegistryHit[]> => call('GET', `/registry/search?q=${encodeURIComponent(q)}`), // a club member by name or student ID
  registryExport: (): Promise<void> => call('POST', '/registry/export'), // every roster as a CSV into my chat with the bot
};
