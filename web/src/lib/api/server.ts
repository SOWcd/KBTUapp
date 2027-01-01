// The API as one object (api in ./index): the account, events, clubs and friends here; a club's work and the rest beside it.
import type { Support, Sponsor, DonationReview, Id, PersonCard, AdminOrg, AdminEvent, OrgRole, TeamMember, Member, TeamSetup, MemberPatch, Friends, Friendship, FoundStudent, LinkCard, PersonRef, GalleryPage, AlbumPhoto, PostInput, ClassItem, JoinRequest, EventCard, EventFull, Me, Org, Post, Settings, Ts, FriendInvite, LeadersAnswer, MeetingAnswer, OrgPatch, PostPatch, Right, TeamPick, ShortLink, Fixable } from './types';
import type { Archived, Penpal, PenpalReport, ReportLogEntry, SantaChats, SantaMsg, SantaReport } from './types';
import type { MedalRank, StreakBoard } from './types';
import type { DraftClass, MyMarks, Quality, ScheduleDraft } from './types';
import type { Room, RoomMove } from './types';
import type { GameRequest, SigninAccount, SigninApp } from '../gpaquestWeb';
import type { Graph } from '../route';
import type { Fix } from '../locate';
import { tg } from '../tg';
import { call, receiptImage, type First, webSessionChanged, changeWebSession, query, type ApplePass } from './client';
import { studio } from './studio';
import { campus } from './campus';

let graphRead: Promise<Graph> | undefined;

const GPAQUEST_CONSENT = 'gq2'; // server gpaquest.CONSENT and the words both screens show
const SIGNIN_CONSENT = 'si1'; // server oidc.CONSENT: the words si.* of the consent screen for any other app

export const server = {
  mc: (): Promise<import('./types').McState> => call('GET', '/mc'),
  mcSave: (nickname: string, discord: string): Promise<import('./types').McState> => call('PUT', '/mc', { nickname, discord, rules: true, consent: 'mc1' }),
  mcWithdraw: (): Promise<import('./types').McState> => call('DELETE', '/mc'),
  mcApps: (): Promise<import('./types').McApplicant[]> => call('GET', '/mc/apps'),
  mcGrads: (): Promise<import('./types').McGraduate[]> => call('GET', '/mc/grads'),
  mcGradAdd: (nickname: string): Promise<import('./types').McGraduate[]> => call('POST', '/mc/grads', { nickname }),
  mcGradRemove: (id: Id): Promise<import('./types').McGraduate[]> => call('DELETE', `/mc/grads/${id}`),
  mcCsv: (): Promise<{ url: string; name: string }> => call('POST', '/mc/csv'),
  mcSync: (): Promise<import('./types').McSync> => call('GET', '/mc/sync-token'),
  mcSyncRotate: (): Promise<import('./types').McSync> => call('POST', '/mc/sync-token'),
  mcSyncRevoke: (): Promise<import('./types').McSync> => call('DELETE', '/mc/sync-token'),
  acceptTerms: (version: string): Promise<void> => call('POST', '/me/terms', { version }), // the iPhone app, once, before a first post
  support: (): Promise<Support> => call('GET', '/donate'),
  sponsors: (): Promise<Sponsor[]> => call('GET', '/sponsors'),
  sponsorConsent: (show: boolean, consent: string, rev: number | null): Promise<Support> => call('PUT', '/donate/consent', { show, consent, rev }),
  sponsorAmount: (show: boolean, consent: string, rev: number | null): Promise<Support> => call('PUT', '/donate/amount', { show, consent, rev }),
  donationReceipt: (file: Blob, consent: string): Promise<Support> => call('POST', `/donate/receipt?consent=${encodeURIComponent(consent)}`, file),
  donationQueue: (): Promise<DonationReview[]> => call('GET', '/admin/donations'),
  reviewDonation: (id: Id, revision: number, action: 'confirm' | 'reject' | 'undo', amount?: number): Promise<void> => call('POST', `/admin/donations/${id}/review`, { revision, action, amount }),
  donationImage: (id: Id): Promise<string> => receiptImage(`/api/donate/receipts/${id}/image`),
  // the device kind rides along (the server keeps it at most once a day, for a broadcast to one platform)
  me: (withReportLog = false): Promise<Me & { reportLog?: ReportLogEntry[] }> => call('GET', `/me?platform=${tg.kind}${tg.playApp ? '&app=play' : ''}${withReportLog ? '' : '&reportLog=false'}`),
  webBotStart: (): Promise<{ nonce: string; url: string }> => call('POST', '/web/bot/start'),
  webBotFinish: async (nonce: string): Promise<boolean> => {
    const pending = await call<{ pending: true } | undefined>('POST', '/web/bot/finish', { nonce });
    if (pending) return false;
    delete (window as { __kbFirst?: First }).__kbFirst;
    webSessionChanged();
    return true;
  },
  webDemo: (code: string): Promise<void> => changeWebSession('/web/demo', { code }), // the stores' reviewers (android/README.md)
  webLogout: (): Promise<void> => changeWebSession('/web/logout'),
  webLogoutAll: (): Promise<void> => changeWebSession('/web/logout-all'),
  // the iPhone app's entrance with no Telegram on the phone: Telegram's page in the system's sign-in sheet, its proof signs in
  telegramSignInStart: (state: string): Promise<{ url: string }> => call('GET', '/web/telegram' + query({ state })),
  webLogin: (widget: unknown): Promise<void> => changeWebSession('/web/login', widget),
  // the iPhone app (logic/apple.py): Apple's identity token for this tap's nonce, with the consent of the policy's clause
  appleLogin: (p: ApplePass): Promise<void> => changeWebSession('/web/apple', p),
  linkApple: (p: ApplePass): Promise<void> => call('POST', '/me/logins/apple', p),
  unlinkApple: (): Promise<void> => call('DELETE', '/me/logins/apple'),
  // Telegram's sign-in page, back with #tgAuthResult (app: to the iPhone app's sign-in sheet through /tg-back)
  telegramLinkStart: (state: string, app?: boolean): Promise<{ url: string }> => call('GET', '/me/logins/telegram' + query({ state, ios: app ? 1 : undefined })),
  linkTelegram: (widget: unknown): Promise<void> => changeWebSession('/me/logins/telegram', widget), // a new session: the old one ends
  pushDevice: (token: string, consent: string): Promise<void> => call('POST', '/me/devices', { token, consent }),
  dropPushDevice: (): Promise<void> => call('DELETE', '/me/devices'), // notifications off on this device
  webPush: (): Promise<{ key: string; on: boolean }> => call('GET', '/me/webpush'),
  subscribeWebPush: (subscription: PushSubscriptionJSON): Promise<void> => call('POST', '/me/webpush', { subscription, consent: 'push1' }),
  msStart: (): Promise<{ url: string }> => call('POST', '/ms/start'), // the KBTU Microsoft sign-in link, opened outside Telegram
  joinDraw: (kind: 'channel' | 'group' | 'forum'): Promise<string[]> => call('POST', '/me/join/show', { kind }),
  joinOffer: (event: Id): Promise<('channel' | 'group')[]> => call('POST', '/me/join/show', { event }),
  joinSaid: (kind: 'channel' | 'group' | 'forum' | undefined, what: 'show' | 'go' | 'no' | 'push', offer?: true): Promise<void> =>
    call('POST', '/me/join', { kind, what, offer }),
  dmpHi: (): Promise<void> => call('POST', '/me/dmp-hi'), // DMP's one-time hello left (me.dmpHi): never again
  msMove: (token: string): Promise<void> => call('POST', '/ms/move', { token }), // the rebind screen's red button, with that offer's token
  msJoin: (token: string): Promise<void> => changeWebSession('/ms/join', { token }), // the iPhone app: my Apple sign-in onto the KBTU account already in Telegram; this phone is signed in to it
  msMoveCancel: (): Promise<void> => call('DELETE', '/ms/move'), // its "Not now": the offer goes
  msClaim: (claim: string): Promise<{ ok: true }> => call('POST', '/ms/claim', { claim }), // back from /ms.html (startapp=ms_<claim>): only the Telegram that started it takes it
  manualLogin: (i: { firstName: string; lastName: string; studentId: string; course: number }, consentVersion: string): Promise<Me> => call('POST', '/kbtu/manual', { ...i, consentVersion }), // only while it isn't
  updateMe: (patch: Partial<Settings> & { birthDate?: string | null; birthDateConsent?: boolean; birthdayNotify?: boolean; bio?: string; showcase?: string[]; nick?: string | null; avatarTg?: boolean; skin?: Id | 'sower' | Archived | null; frame?: string | null; phone?: string | null; school?: string | null; course?: number; city?: string | null; cityHidden?: boolean; notifyVia?: 'app' | 'telegram' }
    & { [k in Exclude<Fixable, 'course' | 'school'>]?: string }): Promise<Me> => call('PATCH', '/me', patch), // phone, city: null deletes it; a Fixable: once each (the server says `fixed` after)
  uploadMyPhoto: (file: Blob): Promise<Me> => call('POST', '/me/photo', file), // my own photo: "Photo from Telegram" goes off
  deleteMyPhoto: (): Promise<Me> => call('DELETE', '/me/photo'), // gone from the server too; Telegram's is back
  /** Deleting my account, with the KBTU login and password again; a wrong or another student's one: bad_input/'credentials';
   *  a President: conflict/'president'. */
  deleteMe: (photos: boolean = false, appleCode?: string): Promise<Me> => call('POST', '/me/delete', { photos, appleCode }), // in 7 days (Me.deleteAt); photos: my album photos go too
  deleteInfo: (): Promise<{ photos: number; paid: boolean }> => call('GET', '/me/delete'), // what the delete sheet says first
  consent: (version: string): Promise<Me> => call('POST', '/me/consent', { version }), // agree to a new policy version
  keepMe: (): Promise<Me> => call('POST', '/me/keep'),
  /** an organisation's list, "is this you?": yes saves exactly the fields shown (consent: the server's claims.CONSENT), not_me deletes the row */
  answerClaim: (id: Id, answer: 'yes' | 'no' | 'not_me', fields: string[]): Promise<Me> =>
    call('POST', '/me/claims', answer === 'yes' ? { id, answer, fields, consent: 'claims1' } : { id, answer }),
  starsInvoice: (amount: number): Promise<{ url: string }> => call('POST', '/donate/stars', { amount }), // Support the app in Telegram Stars: a link for openInvoice
  dmOn: (event?: Id): Promise<Me> => call('POST', '/me/dm', { event }),

  events: (q: { from?: Ts; to?: Ts; org?: Id } = {}): Promise<EventCard[]> => call('GET', '/events' + query({ from: q.from, to: q.to, org: q.org })),
  gallery: (before?: Id): Promise<GalleryPage> => call('GET', '/gallery' + query({ before })), // every photo I may see, newest first (students; before: the last id I have)
  postGalleryPhoto: (file: Blob, place?: AlbumPhoto['place'], consent?: string): Promise<AlbumPhoto> => call('POST', '/gallery' + query({ place, consent }), file),
  deleteGalleryPhoto: (id: Id): Promise<void> => call('DELETE', `/gallery/${id}`), // mine: from the Gallery and the albums I put it in
  pastEvents: (org?: Id, mine?: boolean): Promise<EventCard[]> => call('GET', '/events/past' + query({ org, mine: mine ? 1 : undefined })), // org: a club's latest few; mine: the ones I was signed up for or came to
  attendedEvents: (): Promise<EventCard[]> => call('GET', '/events/past?attended=1'), // my check-ins in the last month
  event: (id: Id): Promise<EventFull> => call('GET', `/events/${id}`),
  addSeats: (id: Id, add: number): Promise<EventFull> => call('POST', `/events/${id}/seats`, { add }),
  changePlace: (id: Id, place: string): Promise<EventFull> => call('POST', `/events/${id}/place`, { place }), // Studio's "Change room" during the event (Head+)          // "+N seats", the club's Head+: the waitlist moves in
  decline: (id: Id, note?: string): Promise<EventCard> => call('POST', `/events/${id}/decline`, note ? { note } : {}), // a leaders meeting or a club meeting: "Can't make it" (why, required)
  leadersAnswers: (id: Id): Promise<LeadersAnswer[]> => call('GET', `/events/${id}/leaders`), // DMP: the answers per club
  meetingAnswers: (id: Id): Promise<MeetingAnswer[]> => call('GET', `/events/${id}/meeting`), // a club meeting's Head+: everyone expected
  register: (id: Id, ref?: string, phone?: string, answers?: { q: string; a: string }[], team?: TeamPick, wish?: string, teamConsent?: string): Promise<EventCard> => call('POST', `/events/${id}/registration`, { ...(ref ? { ref } : {}), ...(phone ? { phone } : {}), ...(answers ? { answers } : {}), ...(team ? { team } : {}), ...(wish ? { wish } : {}), ...(teamConsent ? { teamConsent } : {}) }), // teamConsent: the version of the line the sign-up button showed (signing up is the teams consent) // wish: Secret Santa's wishlist // team: a team event's choice (create, join by link) // answers: each with its question's words // ref: a member's code from their link; phone: asked at the sign-up, kept (needsPhone)
  unregister: (id: Id, expected?: string): Promise<EventCard> => call('DELETE', `/events/${id}/registration${expected ? `?expected=${encodeURIComponent(expected)}` : ''}`),
  setSaved: (id: Id, on: boolean): Promise<void> => call(on ? 'PUT' : 'DELETE', `/events/${id}/saved`),

  orgs: (): Promise<Org[]> => call('GET', '/orgs'),
  // admin (pilot): clubs and their teams; who = @username or a Telegram ID of someone who opened the app once
  adminOrgs: (): Promise<AdminOrg[]> => call('GET', '/admin/orgs'),
  adminOrgEvents: (org: Id): Promise<AdminEvent[]> => call('GET', `/admin/orgs/${org}/events`),
  setRegUntil: (id: Id, until: Ts | 'now' | null): Promise<EventFull> => call('PUT', `/events/${id}/reg-until`, { until }), // registration closes now / then / at the start
  // game rooms (server logic/rooms.py): errors rate_limited rooms (a day's) / codes (wrong codes, an hour's), not_found
  // code, closed started, full; a move made on another version comes back applied: false with the room as it is
  roomCreate: (game: 'spy'): Promise<Room> => call('POST', '/rooms', { game }),
  roomJoin: (code: string): Promise<Room> => call('POST', '/rooms/join', { code }),
  room: (id: Id, v?: number): Promise<Room | undefined> => call('GET', `/rooms/${id}${v === undefined ? '' : `?v=${v}`}`), // undefined: still version v
  roomMove: (id: Id, v: number, move: RoomMove, actionId: string = Math.random().toString(36).slice(2) + Date.now().toString(36)): Promise<{ applied: boolean; room: Room | null }> =>
    call('POST', `/rooms/${id}`, { id: actionId, v, ...move }),
  santaStart: (org: Id, title: string, startsAt: Ts, budget: number, regUntil: Ts): Promise<EventFull> => call('POST', `/orgs/${org}/santa`, { title, startsAt, budget, regUntil }), // Studio's one button: the club's game made and published, or the running one (errors bad_input budget (none or out of bounds) / until)
  santaSettings: (id: Id, s: { budget?: number; regUntil?: Ts }): Promise<EventFull> => call('PUT', `/events/${id}/santa`, s), // the game's budget and deadline, until the draw
  santaWish: (id: Id, wish: string): Promise<{ wish: string }> => call('PUT', `/events/${id}/santa/wish`, { wish }), // my own wishlist changed while I'm in (errors bad_input wish, closed after the gifts day began)
  santaChat: (id: Id): Promise<SantaChats> => call('GET', `/events/${id}/santa/chat`), // my two threads of a drawn game (error not_found: none)
  santaWrite: (id: Id, side: 'to' | 'from', text: string): Promise<SantaMsg> => call('POST', `/events/${id}/santa/chat`, { side, text }), // errors rate_limited, closed (reported)
  santaReport: (id: Id, side: 'to' | 'from'): Promise<void> => call('POST', `/events/${id}/santa/chat/report`, { side }), // the thread is closed for both and goes to the app's staff
  santaReports: (): Promise<SantaReport[]> => call('GET', '/admin/santa-reports'), // the staff: reported threads, whole
  santaReportDone: (id: Id): Promise<void> => call('POST', `/admin/santa-reports/${id}/done`),
  penpal: (version?: string): Promise<Penpal | undefined> => call('GET', version ? `/penpal?v=${version}` : '/penpal'),
  penpalJoin: (consent: string): Promise<Penpal> => call('POST', '/penpal/join', { consent, adult: true }), // errors forbidden <why>, conflict paired, rate_limited penpal_joins, closed
  penpalLeave: (waiting = false): Promise<Penpal> => call('POST', '/penpal/leave', { waiting }), // waiting: the queue alone; else out of the queue or the pair, or done with an ended one
  penpalWrite: (text: string): Promise<SantaMsg> => call('POST', '/penpal/msgs', { text }), // the server cuts links, handles and phone numbers; errors rate_limited, closed
  penpalReport: (): Promise<Penpal> => call('POST', '/penpal/report'),
  penpalReveal: (yes: boolean): Promise<Penpal> => call('POST', '/penpal/reveal', { yes }), // until the deadline; errors closed
  penpalReports: (): Promise<PenpalReport[]> => call('GET', '/admin/penpal-reports'), // the staff: reported threads, whole
  penpalReportDone: (id: Id): Promise<void> => call('POST', `/admin/penpal-reports/${id}/done`),
  penpalBan: (id: Id, side: 'a' | 'b', on: boolean): Promise<void> => call('POST', `/admin/penpal-reports/${id}/ban`, { side, on }),
  santaRemind: (id: Id): Promise<{ n: number; nudgeAt: Ts | null }> => call('POST', `/events/${id}/santa/remind`), // "Remind those not in yet", once a day (error conflict soon)
  santaDraw: (id: Id): Promise<EventFull> => call('POST', `/events/${id}/santa/draw`), // Secret Santa: the one draw (errors conflict few / drawn)
  openDoor: (id: Id): Promise<EventFull> => call('POST', `/events/${id}/door-open`), // the President or a Vice opens check-in early (from 4 h before the start)
  // the club's own team (the rank rule): Vice+ manage people below them, the President hands the club over
  team: (org: Id): Promise<TeamMember[]> => call('GET', `/orgs/${org}/members`),
  /** everyone in a club or school, as anyone sees them (403 when the club hides the list) */
  people: (org: Id): Promise<Member[]> => call('GET', `/orgs/${org}/people`),
  // the club's invite link (Vice+): the same token until replaced; a student who opens it is a Member at once
  acceptInvite: (token: string): Promise<Org> => call('POST', `/invites/${token}`),
  teamLink: (org: Id): Promise<{ token: string; expiresAt: Ts }> => call('POST', `/orgs/${org}/team-link`), // the link for the whole team, 7 days: the live one, else a new one
  teamLinkOff: (org: Id): Promise<void> => call('DELETE', `/orgs/${org}/team-link`),
  teamLinkBack: (org: Id): Promise<{ expiresAt: Ts }> => call('POST', `/orgs/${org}/team-link/back`), // Undo of off: the same link
  removeMember: (org: Id, user: Id): Promise<void> => call('DELETE', `/orgs/${org}/members/${user}`), // my own id = leave; a President: conflict/'president'
  transfer: (org: Id, user: Id): Promise<TeamMember[]> => call('POST', `/orgs/${org}/transfer`, { userId: user }),
  // Team 2.0: the club's own roles (Vice+) and tags (Head+), probation, removal by request, bans
  addBack: (org: Id, person: Id): Promise<void> => call('POST', `/orgs/${org}/members/${person}/back`), // still in the club's group: a member again
  teamSetup: (org: Id): Promise<TeamSetup> => call('GET', `/orgs/${org}/team`),
  saveRole: (org: Id, input: { name: string; tr?: Partial<Record<'ru' | 'kk' | 'en', string>>; color: string; rights: Right[] }, id?: Id): Promise<TeamSetup> => (id == null ? call('POST', `/orgs/${org}/roles`, input) : call('PATCH', `/orgs/${org}/roles/${id}`, input)), // conflict/'taken'
  deleteRole: (org: Id, id: Id): Promise<TeamSetup> => call('DELETE', `/orgs/${org}/roles/${id}`),
  assignRole: (org: Id, id: Id, users: Id[]): Promise<{ team: TeamMember[]; setup: TeamSetup; skipped: number }> => call('PUT', `/orgs/${org}/roles/${id}/people`, { users }), // ticked get it, the rest lose it
  saveTag: (org: Id, input: { name: string; color: string; department?: boolean }, id?: Id): Promise<TeamSetup> => (id == null ? call('POST', `/orgs/${org}/tags`, input) : call('PATCH', `/orgs/${org}/tags/${id}`, input)),
  deleteTag: (org: Id, id: Id): Promise<TeamSetup> => call('DELETE', `/orgs/${org}/tags/${id}`),
  updateMember: (org: Id, user: Id, patch: MemberPatch): Promise<TeamMember[]> => call('PATCH', `/orgs/${org}/members/${user}`, patch),
  removeFromClub: (org: Id, user: Id, ban: boolean, note: string): Promise<{ done: boolean }> => call('POST', `/orgs/${org}/members/${user}/remove`, { ban, note }), // a Head's: a request (done: false)
  decideRemoval: (id: Id, approve: boolean): Promise<void> => call('POST', `/removals/${id}`, { approve }),
  unban: (org: Id, user: Id): Promise<void> => call('DELETE', `/orgs/${org}/bans/${user}`),
  adminCreateOrg: (i: { name: string; short: string; emoji: string; official: boolean }): Promise<AdminOrg> => call('POST', '/admin/orgs', i),
  // who: an @username or Telegram ID typed by hand; { userId }: a row of the club's team (the app's id never moves to someone else)
  adminSetRole: (org: Id, who: string | { userId: Id }, role: OrgRole | 'none'): Promise<AdminOrg> => call('PUT', `/admin/orgs/${org}/role`, typeof who === 'string' ? { who, role } : { ...who, role }),
  adminSetAward: (org: Id, year: number, title: string, on: boolean): Promise<AdminOrg> => call('PUT', `/admin/orgs/${org}/award`, { year, title, on }),
  adminHideOrg: (org: Id, hidden: boolean): Promise<AdminOrg> => call('PUT', `/admin/orgs/${org}/hidden`, { hidden }), // hide, never delete
  adminPresLink: (org: Id): Promise<{ token: string; expiresAt: Ts }> => call('POST', `/admin/orgs/${org}/president-link`), // the President's one-time link, shown as a QR
  org: (id: Id): Promise<Org> => call('GET', `/orgs/${id}`),
  subscribe: (id: Id, on: boolean): Promise<Org> => call(on ? 'PUT' : 'DELETE', `/orgs/${id}/subscription`),
  apply: (org: Id, answers?: Record<string, string | string[]>): Promise<Org> => call('POST', `/orgs/${org}/join-requests`, answers ? { answers } : undefined), // join application
  withdraw: (org: Id): Promise<Org> => call('DELETE', `/orgs/${org}/join-requests/mine`),

  schedule: (): Promise<ClassItem[]> => call('GET', '/me/schedule'),
  readSchedulePicture: (file: Blob, consent: string): Promise<{ result: 'ok' | 'not' | 'other' }> => call('POST', '/me/schedule/picture' + query({ consent: consent || undefined }), file), // read into my draft, never kept
  scheduleDraft: (): Promise<ScheduleDraft> => call('GET', '/me/schedule/draft'),
  dropScheduleDraft: (): Promise<void> => call('DELETE', '/me/schedule/draft'),
  saveSchedule: (body: { days: number[]; term: string; upto: number; reads: number[]; revision: number; classes: Omit<DraftClass, 'check'>[] }): Promise<ClassItem[]> => call('PUT', '/me/schedule', body), // the week as I checked it
  timetablePhotoOff: (): Promise<{ yes: boolean }> => call('DELETE', '/me/timetable-photo'), // that yes taken back
  gqBrowser: (): Promise<{ account: number; name: string; agreed: boolean }> => call('GET', '/gpaquest/browser'),
  gqApprove: (game: GameRequest, account: { account: number; name: string; agreed: boolean }): Promise<{ code: string }> =>
    call('POST', '/gpaquest/browser', { ...game, account: account.account, name: account.name, ...(account.agreed ? {} : { consent: GPAQUEST_CONSENT }) }),
  gqAgree: (): Promise<void> => call('POST', '/gpaquest/consent', { consent: GPAQUEST_CONSENT }), // GPA Quest's sign-in: my yes (server gpaquest.CONSENT, web gq.si*)
  gqPass: (): Promise<{ pass: string }> => call('POST', '/gpaquest/pass'), // a new pass for the game's frame alone: never kept, never logged
  // Sign in with KBTU App (server logic/oidc.py): query is the authorize page's own, checked whole by the server
  signinApp: (query: string): Promise<SigninApp | { redirect: string }> => call('GET', `/signin/app${query}`),
  signinAccount: (query: string): Promise<SigninAccount> => call('GET', `/signin/account${query}`),
  signinApprove: (query: string, app: SigninApp, account: SigninAccount): Promise<{ redirect: string }> =>
    call('POST', '/signin/approve', { query, account: account.account, name: account.name,
                                      ...(account.agreed ? {} : { consent: app.id === 'gpaquest' ? GPAQUEST_CONSENT : SIGNIN_CONSENT }) }),
  signinWithdraw: (app: string): Promise<void> => call('DELETE', `/signin/apps/${encodeURIComponent(app)}`), // my yes and that app's number taken back
  deleteSchedule: (): Promise<void> => call('DELETE', '/me/schedule'), // my week gone from the server (the Week sheet)

  posts: (scope: 'all' | 'subs' | 'clubs' | { org: Id }): Promise<Post[]> => call('GET', '/posts?scope=' + encodeURIComponent(typeof scope === 'string' ? scope : `org:${scope.org}`)),
  post: (id: Id): Promise<Post> => call('GET', `/posts/${id}`),
  react: (postId: Id, kind: 'fire' | 'heart', on: boolean): Promise<Post> => call(on ? 'PUT' : 'DELETE', `/posts/${postId}/reactions/${kind}`),
  createPost: (org: Id, input: PostInput, createKey: string): Promise<Post> => call('POST', `/orgs/${org}/posts`, { ...input, createKey }), // Head+; a broadcast tells every club member
  updatePost: (id: Id, patch: PostPatch): Promise<Post> => call('PATCH', `/posts/${id}`, patch), // the club's Head+: text, label, photo ("edited"), the pin
  castings: (): Promise<Post[]> => call('GET', '/castings'), // the Clubs tab's strip: not over yet, soonest first
  cancelCasting: (id: Id): Promise<Post> => call('POST', `/posts/${id}/casting/cancel`), // the club's Head+
  hidePost: (id: Id): Promise<void> => call('DELETE', `/posts/${id}`), // the club's Head+ or the admin
  readPosts: (ids: Id[]): Promise<void> => call('POST', '/posts/read', { ids }), // seen in News: unread marks go
  postVideo: (id: Id): Promise<{ src: string; poster: string | null }> => call('GET', `/posts/${id}/video`), // a channel's video: its CDN file (expires); 404 → the widget

  // a badge held in several variants (a performer who also volunteered): each shows (awards: a chunk every card's sheet
  // loads anyway, out of the start: fetched beside the call)
  person: (id: Id): Promise<PersonCard> => Promise.all([call<PersonCard>('GET', `/users/${id}`), import('../awards')]).then(([p, { splitVariants }]) => (p?.awards ? { ...p, awards: { ...p.awards, achievements: splitVariants(p.awards.achievements) } } : p)),

  // friends: a request the other one answers, or my one invite link (r_<code>) whose landing makes friends in one tap
  friends: (): Promise<Friends> => call('GET', '/friends'),
  streakBoard: (): Promise<StreakBoard> => call('GET', '/streaks/board'),
  medalRanking: (): Promise<MedalRank[]> => call('GET', '/awards/ranking'),
  findFriend: (username: string): Promise<FoundStudent> => call('GET', '/friends/find?username=' + encodeURIComponent(username)), // not_found: no student with that @username
  askFriend: (user: Id): Promise<{ person: PersonRef; friendship: Friendship }> => call('POST', '/friends/requests', { userId: user }), // 'friends' when they had asked me
  answerFriend: (user: Id, accept: boolean): Promise<Friends> => call('POST', `/friends/requests/${user}/${accept ? 'accept' : 'decline'}`),
  takeBackRequest: (user: Id): Promise<void> => call('DELETE', `/friends/requests/${user}`),
  unfriend: (user: Id): Promise<void> => call('DELETE', `/friends/${user}`),
  dismissSuggestion: (user: Id): Promise<void> => call('POST', '/pymk/dismiss', { id: user }), // People you may know's x: never suggested to each other again
  linkCard: (code: string): Promise<LinkCard> => call('GET', `/invite/${code}`), // whose invite link it is (adds nobody; guests too)
  addByLink: (code: string): Promise<{ person: PersonRef; friendship: Friendship; created: boolean }> => call('POST', `/invite/${code}`), // friends at once ('requested': they quietly declined me)
  friendJoined: (since: Ts): Promise<{ usedBy: PersonRef | null; at: Ts }> => call('GET', `/friends/joined?since=${since}`), // my invite QR on screen: the newest friend since
  // The route graph is static. The map, keypad and route panel share it, and a failed read can be retried.
  mapGraph: (): Promise<Graph> => (graphRead ??= call<Graph>('GET', '/map/graph?map=kbtu').catch((error) => {
    graphRead = undefined;
    throw error;
  })),
  mapRooms: (): Promise<{ updated: string; rooms: Record<string, Record<string, number[]>> }> => call('GET', '/map/rooms'), // "free now" on the map; 404 when off (ROOMS_FILE)
  markUnlocked: (code: string, level: number): Promise<{ unlocked: Me['unlocked'] }> => call('POST', '/me/unlocked', { code, level }), // the unlock moment was shown
  anthemHeard: (): Promise<{ unlocked: Me['unlocked'] }> => call('POST', '/me/anthem'), // the anthem heard start to finish without skipping: its award (once)
  sundayHere: (fix: Fix): Promise<{ unlocked: Me['unlocked'] }> => call('POST', '/me/sunday', { ...fix, consent: 'geo1' }), // "I'm at KBTU": checked, never kept (server sunday.CONSENT)
  calendarFeed: (): Promise<{ page: string; feed: string }> => call('POST', '/me/calendar'), // my events in the phone's calendar (a kept secret address)
  resetCalendar: (): Promise<void> => call('DELETE', '/me/calendar'), // the old address stops; the next calendarFeed() makes a new one
  eventInvites: (id: Id): Promise<FriendInvite[]> => call('GET', `/events/${id}/invites`), // "Bring a friend": my friends and where they stand
  inviteFriend: (id: Id, userId: Id): Promise<FriendInvite[]> => call('POST', `/events/${id}/invites`, { userId }), // the bot brings them our card; once per friend and event
  addAlbumPhoto: (id: Id, file: Blob): Promise<EventFull> => call('POST', `/events/${id}/photos`, file), // the guests' album (canAddPhotos); re-encoded like a cover
  removeAlbumPhoto: (id: Id, photo: Id): Promise<EventFull> => call('DELETE', `/events/${id}/photos/${photo}`), // mine, or any as the club's Head+
  // Vice+: applications and whether the club takes them
  joinRequests: (org: Id): Promise<JoinRequest[]> => call('GET', `/orgs/${org}/join-requests`),
  decideJoin: (id: Id, accept: boolean): Promise<void> => call('POST', `/join-requests/${id}/${accept ? 'accept' : 'reject'}`),
  memberMarks: (org: Id, user: Id): Promise<{ marks: Quality[] }> => call('GET', `/orgs/${org}/members/${user}/marks`),
  setMark: (org: Id, user: Id, q: Quality, on: boolean): Promise<{ marks: Quality[] }> => call(on ? 'PUT' : 'DELETE', `/orgs/${org}/members/${user}/marks/${q}`),
  myMarks: (): Promise<MyMarks> => call('GET', '/me/marks'),
  hideMark: (org: Id, quality: Quality, hidden: boolean): Promise<MyMarks> => call('PATCH', '/me/marks', { org, quality, hidden }),
  showMarks: (shown: boolean): Promise<MyMarks> => call('PATCH', '/me/marks', { shown }),
  setRecruiting: (org: Id, on: boolean): Promise<Org> => call('PATCH', `/orgs/${org}`, { recruiting: on }),
  /** the club's profile (Vice+): name, letters, emoji, cover, about, links */
  updateOrg: (org: Id, patch: OrgPatch): Promise<Org> => call('PATCH', `/orgs/${org}`, patch),
  deleteOrg: async (org: Id): Promise<void> => { await call('DELETE', `/orgs/${org}`); }, // the President's own empty club (made by mistake)
  shortLinks: (org: Id): Promise<ShortLink[]> => call('GET', `/orgs/${org}/links`), // Vice+
  addShortLink: (org: Id, link: { slug: string; kind: ShortLink['kind']; eventId?: Id }): Promise<ShortLink[]> => call('POST', `/orgs/${org}/links`, link), // conflict 'taken' / 'limit'
  dropShortLink: (slug: string): Promise<void> => call('DELETE', `/links/${slug}`), // the club's Vice+, or the admin revoking it
  ...studio,
  ...campus,
};
