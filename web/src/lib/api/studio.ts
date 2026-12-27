// A club's own work: Studio, its events and their door, castings, cohosts, volunteers, appeals and the help desk.
import type { Id, Video, Media, Attendee, DoorPerson, EventUpdate, CheckinResult, CohostInvite, CrewKind, CrewMember, EventReport, ReportPatch, EventCard, EventFull, EventInput, Ts, CommentThread, ReportReason, LentStudio, MemoDraft, MemoSign, Round, RoundInput, RoundApp, AppStage, RoundSlot, VolunteerApp, TeamAsk, TeamInvite, TeamsBoard, VolLedger, VolPerson, VolDoor, Appeal, AppealHelp, AppealTopic, AppealStatus, SgQueue, Solved, RejectWhy } from './types';
import type { BracketMatch, BracketSeed, EventBracket, EventGroups, EventMatch, MatchScore } from './types';
import type { ReportLogEntry, ReportMarkPatch, ReviewReason } from './types';
import { call, uploadVideo, receiptImage } from './client';

export const studio = {

  // Studio (own org): Member+ reads and scans, Head+ creates, edits and sees attendees
  orgEvents: (org: Id): Promise<EventCard[]> => call('GET', `/orgs/${org}/events`),
  /** the creator's Studio of a club he isn't in (Admin; X-Staff-Org): its President's membership and every role to view it as */
  lentStudio: (org: Id): Promise<LentStudio> => call('GET', `/orgs/${org}/lent`),
  /** next week's memo to DMP, signed by me (Head+) */
  memo: (org: Id, later?: boolean): Promise<MemoDraft> => call('GET', `/orgs/${org}/memo${later ? '?later=true' : ''}`),
  /** "Open in Outlook" / "Copy": the others see it */
  memoOpened: (org: Id): Promise<void> => call('POST', `/orgs/${org}/memo/opened`),
  /** "Sent it to DMP?" -> Yes: these events leave the next memos */
  memoSent: (org: Id, ids: Id[]): Promise<void> => call('POST', `/orgs/${org}/memo/sent`, { ids }),
  memoAgain: (org: Id, event: Id): Promise<void> => call('POST', `/orgs/${org}/memo/again/${event}`),
  /** one memo item written from the sheet's small form (no event needed) */
  memoItem: (org: Id, item: { kind: string; fields: object; place: string; startsAt: Ts; endsAt: Ts | null }): Promise<string> => call<{ text: string }>('POST', `/orgs/${org}/memo/item`, item).then((r) => r.text),
  /** my Latin name and positions, fixed once; empty = computed */
  memoSign: (org: Id, sign: MemoSign): Promise<MemoDraft> => call('PUT', `/orgs/${org}/memo/sign`, sign),
  // casting (a club's recruitment round): the team opens and runs it, students apply
  round: (org: Id): Promise<Round | null> => call('GET', `/orgs/${org}/round`),
  openRound: (org: Id, input: RoundInput): Promise<Round> => call('POST', `/orgs/${org}/round`, input),
  updateRound: (id: Id, patch: Partial<RoundInput> & { close?: boolean }): Promise<Round> => call('PATCH', `/rounds/${id}`, patch),
  applyRound: (id: Id, body: { departments: Id[]; answers: Record<string, string | string[]>; source?: string }): Promise<Round> => call('POST', `/rounds/${id}/apply`, body),
  withdrawRound: (id: Id): Promise<Round | null> => call('DELETE', `/rounds/${id}/apply`),
  roundApps: (id: Id): Promise<RoundApp[]> => call('GET', `/rounds/${id}/apps`),
  voteApp: (id: Id, body: { verdict: 'no' | 'maybe' | 'next'; stars?: number | null; note?: string }): Promise<{ stage: AppStage }> => call('POST', `/round-apps/${id}/vote`, body),
  decideApp: (id: Id, body: { stage: AppStage; tagId?: Id | null }): Promise<{ stage: AppStage; takenTag: Id | null }> => call('POST', `/round-apps/${id}/decide`, body),
  /** the results decided so far (the round goes on); final: the undecided get a no and the round ends */
  sendRound: (id: Id, final: boolean): Promise<{ accepted: number; declined: number }> => call('POST', `/rounds/${id}/send`, { final }),
  // interviews: the team's slots and invitations, an invited applicant's time
  roundSlots: (id: Id): Promise<RoundSlot[]> => call('GET', `/rounds/${id}/slots`),
  addSlots: (id: Id, body: { date: string; from: string; to: string; minutes: number; capacity: number; place: string }): Promise<RoundSlot[]> => call('POST', `/rounds/${id}/slots`, body),
  dropSlot: (id: Id): Promise<RoundSlot[]> => call('DELETE', `/round-slots/${id}`),
  // the venue moved: the shortlisted it concerns hear it once ('limit': the round's three notices today are used up, saved quietly)
  callSlot: (id: Id): Promise<{ queued: number; slots: RoundSlot[] }> => call('POST', `/round-slots/${id}/call`),
  slotPlace: (id: Id, place: string): Promise<{ slots: RoundSlot[]; notice: 'sent' | 'limit' | 'none' }> => call('PATCH', `/round-slots/${id}`, { place }),
  inviteRound: (id: Id): Promise<{ invited: number }> => call('POST', `/rounds/${id}/invite`),
  bookSlot: (id: Id, slotId: Id | null): Promise<RoundSlot[]> => call('POST', `/rounds/${id}/book`, { slotId }),
  markShowed: (app: Id, came: boolean | null): Promise<{ showed: boolean | null }> => call('POST', `/round-apps/${app}/came`, { came }),
  createEvent: (org: Id, input: EventInput): Promise<EventFull> => call('POST', `/orgs/${org}/events`, input), // a draft
  updateEvent: (id: Id, input: EventInput): Promise<EventFull> => call('PATCH', `/events/${id}`, input),
  publishEvent: (id: Id): Promise<EventFull & { told?: boolean; tellAfter?: number | null }> => call('POST', `/events/${id}/publish`), // told: the followers heard (a public event); else from when they may
  submitEvent: (id: Id): Promise<EventFull> => call('POST', `/events/${id}/submit`), // a member's own draft to the club's President and Vices
  reviewEvent: (id: Id, ok: boolean, reason?: ReviewReason): Promise<EventFull & { told?: boolean; tellAfter?: number | null }> => call('POST', `/events/${id}/review`, { ok, reason }), // their answer: yes publishes it
  cancelEvent: (id: Id): Promise<EventFull> => call('POST', `/events/${id}/cancel`),
  deleteEvent: (id: Id): Promise<void> => call('DELETE', `/events/${id}`), // drafts only
  attendees: (id: Id): Promise<Attendee[]> => call('GET', `/events/${id}/attendees`), // the co-host's event team too, without receipts
  /** a co-host club (server logic/cohosts.py): the host's Head+ invites one or ends it; the co-host's Vice+ answers in
   *  Studio (its invites) or leaves */
  cohostInvite: (id: Id, org: Id): Promise<EventFull> => call('PUT', `/events/${id}/cohost`, { orgId: org }),
  cohostEnd: (id: Id): Promise<void> => call('DELETE', `/events/${id}/cohost`),
  /** the co-host's event team moves the event: its place alone (a room, a venue and its 2GIS link, online and its link, or none yet) */
  cohostPlace: (id: Id, body: { place: string; placeUrl: string | null; online: boolean; onlineUrl: string | null }): Promise<EventFull> => call('PUT', `/events/${id}/cohost/place`, body),
  /** the event's rules (a PDF, 5 MB and 30 pages at most): its pages come back as pictures in `doc`; replaces the old one */
  putEventDoc: (id: Id, file: Blob, title: string): Promise<EventFull> => call('PUT', `/events/${id}/doc?title=${encodeURIComponent(title)}`, file),
  dropEventDoc: (id: Id): Promise<void> => call('DELETE', `/events/${id}/doc`),
  cohostAnswer: (id: Id, yes: boolean, mute: boolean = false): Promise<CohostInvite[]> => call('POST', `/events/${id}/cohost/answer`, { yes, mute }), // mute: "don't suggest again" (that host club)
  cohostUnmute: (org: Id, host: Id): Promise<void> => call('DELETE', `/orgs/${org}/mutes/${host}`),
  /** the volunteers ledger (server logic/vol.py): readers the list, a volunteer their own; edits the President's, each with a reason */
  /** appeals to the Student Government (server logic/appeals.py); consent: the section's version, on the first send or AI help */
  appeals: (): Promise<{ items: Appeal[]; solved: Solved[] }> => call('GET', '/appeals'), // solved: the public feed (students: from 3 entries)
  sendAppeal: (a: { text: string; topic: AppealTopic | null; anon: boolean; key: string; consent?: string }): Promise<Appeal> => call('POST', '/appeals', a),
  dropAppeal: (id: Id): Promise<void> => call('DELETE', `/appeals/${id}`),
  appealHelp: (text: string, lang: string, aiConsent: 'apl-ai1'): Promise<AppealHelp> => call('POST', '/appeals/help', { text, lang, aiConsent }),
  sgQueue: (): Promise<SgQueue> => call('GET', '/sg/appeals'),
  /** the help desk (the same appeals, desk "help"): KRI's question handed to a person; its own consent version */
  myAsks: (): Promise<{ items: Appeal[] }> => call('GET', '/ask'),
  sendAsk: (a: { text: string; anon: boolean; key: string; consent?: string }): Promise<Appeal> => call('POST', '/ask', a),
  dropAsk: (id: Id): Promise<void> => call('DELETE', `/ask/${id}`),
  helpQueue: (): Promise<SgQueue> => call('GET', '/help/appeals'),
  helpAppeal: (id: Id): Promise<Appeal> => call('GET', `/help/appeals/${id}`),
  helpAct: (id: Id, change: { status?: AppealStatus; answer?: string }): Promise<Appeal> => call('POST', `/help/appeals/${id}`, change),
  sgAppeal: (id: Id): Promise<Appeal> => call('GET', `/sg/appeals/${id}`),
  sgAct: (id: Id, change: { status?: AppealStatus; answer?: string }): Promise<Appeal> => call('POST', `/sg/appeals/${id}`, change),
  solvedAdd: (e: { raised: string; changed: string; topic: AppealTopic | null }): Promise<Solved> => call('POST', '/sg/solved', e),
  solvedDrop: (id: Id): Promise<void> => call('DELETE', `/sg/solved/${id}`),
  solvedRestore: (id: Id): Promise<Solved> => call('POST', `/sg/solved/${id}/restore`), // the delete's Undo (a day)
  volLedger: (): Promise<VolLedger> => call('GET', '/vol'),
  volMine: (): Promise<VolPerson> => call('GET', '/vol/mine'),
  volPerson: (id: Id): Promise<VolPerson> => call('GET', `/vol/people/${id}`),
  volLink: (id: Id, user: Id | null): Promise<VolPerson> => call('POST', `/vol/people/${id}/link`, { user }),
  volShiftGone: (id: Id, gone: boolean, reason: string): Promise<VolPerson> => call('PATCH', `/vol/shifts/${id}`, { gone, reason }), // taken out or back; nobody types hours or times
  volDoor: (session: Id): Promise<VolDoor> => call('GET', `/vol/meets/${session}/door`),
  volResolve: (shift: Id, left: Ts | null): Promise<VolDoor> => call('POST', `/vol/shifts/${shift}/resolve`, { left }), // left null: "was here until the end"
  volHand: (session: Id): Promise<VolDoor & { token: string }> => call('POST', `/vol/meets/${session}/hand`), // the one-time link's token, given once
  volUnhand: (session: Id): Promise<VolDoor> => call('DELETE', `/vol/meets/${session}/hand`),
  volTake: (token: string): Promise<import('./types').ScreenSession> => call('POST', '/vol/hand', { token }), // the link opened: that session, mine to run
  volAddMiss: (id: Id, n: 1 | -1, reason: string): Promise<VolPerson> => call('POST', `/vol/people/${id}/misses`, { n, reason }),
  volDropMiss: (id: Id, reason: string): Promise<VolPerson> => call('POST', `/vol/misses/${id}/drop`, { reason }),
  volTeam: (session: Id, team: boolean): Promise<VolLedger> => call('POST', `/vol/meets/${session}`, { team }),
  volAccess: (user: Id, on: boolean): Promise<VolLedger> => call('POST', '/vol/access', { user, on }),
  /** door helpers (server logic/crew.py): a running club's President or Vice gives a student the scanner or the door */
  crewPut: (id: Id, user: Id, kind: CrewKind): Promise<CrewMember[]> => call('PUT', `/events/${id}/crew`, { userId: user, kind }),
  crewDrop: (id: Id, user: Id): Promise<CrewMember[]> => call('DELETE', `/events/${id}/crew/${user}`),
  /** a club's report after its event (server logic/evreports.py): read, its fields, one person's mark (null: off) */
  eventReport: (id: Id, org?: Id): Promise<EventReport> => call('GET', `/events/${id}/report${org ? `?org=${org}` : ''}`), // org: the co-host's own report (the host's without it)
  eventReportSave: (id: Id, patch: ReportPatch, org?: Id): Promise<EventReport> => call('PATCH', `/events/${id}/report${org ? `?org=${org}` : ''}`, patch),
  eventReportMark: (id: Id, user: Id, patch: ReportMarkPatch, org?: Id): Promise<EventReport> => call('PUT', `/events/${id}/report/marks/${user}${org ? `?org=${org}` : ''}`, patch),
  /** the feature's own consent, mine: given (the version shown) or withdrawn (my marks and author links go) */
  reportConsent: (version: string | null): Promise<{ consent: boolean; reportLog?: ReportLogEntry[] }> => (version ? call('POST', '/reports/consent', { consent: version }) : call('DELETE', '/reports/consent')),
  exportTeamLog: (oid: Id): Promise<void> => call('POST', `/orgs/${oid}/reports/export`),
  cohostInvites: (org: Id): Promise<CohostInvite[]> => call('GET', `/orgs/${org}/cohosts`),
  /** volunteers: I apply (a short "why") or take it back; the organizers list them and say yes or no */
  /** "Create chat": Telegram's add-the-bot-to-a-group link for this event */
  chatStart: (id: Id): Promise<string> => call<{ url: string }>('POST', `/events/${id}/chat`).then((r) => r.url),
  /** "Paste the group's link": any t.me or invite link (bad_input otherwise), null removes it; the link as saved */
  chatSet: (id: Id, link: string | null): Promise<{ chat: string | null }> => call('PUT', `/events/${id}/chat`, { link }),
  volunteer: (id: Id, note: string): Promise<EventFull> => call('POST', `/events/${id}/volunteer`, { note }),
  volunteerLeave: (id: Id): Promise<EventFull> => call('DELETE', `/events/${id}/volunteer`),
  volunteers: (id: Id): Promise<VolunteerApp[]> => call('GET', `/events/${id}/volunteers`),
  volunteerDecide: (id: Id, user: Id, yes: boolean): Promise<VolunteerApp[]> => call('PUT', `/events/${id}/volunteers/${user}`, { yes }),
  /** team events (server evteams.py): mine (make, join by link, leave; the captain's name, "find us teammates", remove),
   *  an invite link's team, and the organizer's list, Form teams and moves (team null: no team) */
  teamCreate: (id: Id, name: string): Promise<EventFull> => call('POST', `/events/${id}/team`, { name }),
  teamJoin: (id: Id, token: string): Promise<EventFull> => call('POST', `/events/${id}/team/join`, { token }),
  teamLeave: (id: Id): Promise<EventFull> => call('DELETE', `/events/${id}/team`),
  teamEdit: (id: Id, change: { name?: string; open?: boolean }): Promise<EventFull> => call('PATCH', `/events/${id}/team`, change),
  teamNewLink: (id: Id): Promise<EventFull> => call('POST', `/events/${id}/team/link`),
  teamConsent: (version: string | null): Promise<{ consent: boolean }> => (version ? call('POST', '/teams/consent', { consent: version }) : call('DELETE', '/teams/consent')), // teams' own consent: given (its version) or taken back (null)                  // the captain's: a fresh token, the old link stops working
  teamRemove: (id: Id, user: Id): Promise<EventFull> => call('DELETE', `/events/${id}/team/members/${user}`),
  teamInvite: (token: string): Promise<TeamInvite> => call('GET', `/team-invites/${encodeURIComponent(token)}`),
  teams: (id: Id): Promise<TeamsBoard> => call('GET', `/events/${id}/teams`),
  teamsForm: (id: Id, all = false): Promise<TeamsBoard> => call('POST', `/events/${id}/teams/form`, all ? { all } : {}), // all: short teams not looking for people too
  teamsMove: (id: Id, user: Id, team: Id | null): Promise<TeamsBoard> => call('PUT', `/events/${id}/teams/people/${user}`, { team }),
  eventGroups: (id: Id): Promise<EventGroups> => call('GET', `/events/${id}/groups`),
  drawGroups: (id: Id, size: number, advance = 2): Promise<EventGroups> => call('POST', `/events/${id}/groups`, { size, advance }),
  moveGroupTeams: (id: Id, group: Id, team_ids: Id[]): Promise<EventGroups> => call('PUT', `/events/${id}/groups/${group}/teams`, { team_ids }),
  scoreMatch: (event: Id, match: Id, score: MatchScore | null): Promise<EventMatch | BracketMatch> => call('PUT', `/matches/${match}`, score, event),
  removeGroups: (id: Id): Promise<void> => call('DELETE', `/events/${id}/groups`),
  eventBracket: (id: Id): Promise<EventBracket> => call('GET', `/events/${id}/bracket`),
  drawBracket: (id: Id, seed: BracketSeed): Promise<EventBracket> => call('POST', `/events/${id}/bracket`, { seed }),
  // one attendee's @username, asked on a tap (never in the list): the host's organizer, audited and capped
  attendeeContact: (id: Id, user: Id): Promise<{ username: string | null; asked?: boolean }> => call('GET', `/events/${id}/people/${user}/contact`),
  // none: the bot asks them to write to the organizer (a template, his Telegram on its button), once
  askToWrite: (id: Id, user: Id): Promise<{ asked: boolean }> => call('POST', `/events/${id}/people/${user}/ask`),
  removePerson: (id: Id, user: Id): Promise<void> => call('DELETE', `/events/${id}/people/${user}`), // the organizer's, before the start; the bot tells them
  removeTeam: (id: Id, team: Id, people: Id[]): Promise<void> => call('DELETE', `/events/${id}/teams/${team}`, { people }), // the roster the confirm showed: changed since, refused
  teamsRemind: (id: Id, user: Id): Promise<{ queued: boolean; consent: boolean; off?: boolean }> => call('POST', `/events/${id}/teams/people/${user}/remind`), // the bot's "agree to teams", once a day
  /** the host club's members' asks to come as guests (server seats.team_ask): its President and Vices list and answer */
  teamAsks: (id: Id): Promise<TeamAsk[]> => call('GET', `/events/${id}/team-asks`),
  teamDecide: (id: Id, user: Id, yes: boolean): Promise<void> => call('PUT', `/events/${id}/team-asks/${user}`, { yes }),
  /** the bot sends the attendee list as a CSV to my chat; forbidden/'no_dm' when it can't write to me */
  exportAttendees: (id: Id): Promise<void> => call('POST', `/events/${id}/attendees/export`),
  exportMembers: (oid: Id): Promise<void> => call('POST', `/orgs/${oid}/members/export`),
  guardJoin: (t: string): Promise<{ ok: boolean }> => call('POST', '/guard', { t }),
  clubChatLink: (org: Id): Promise<{ url: string }> => call('POST', `/orgs/${org}/chat-link`), // into the club's chat: for me, once, ten minutes
  pickOrgChat: (oid: Id, kind: 'group' | 'channel'): Promise<{ url: string }> => call('POST', `/orgs/${oid}/chats/pick`, { kind }),
  checkin: (id: Id, code: string, admit?: boolean): Promise<CheckinResult> => call('POST', `/events/${id}/checkin`, { code, admit }), // admit: a flagged receipt let in after a look
  // no QR at the door (a dead phone): the door list and a check-in by name, taken back within 10 min
  door: (id: Id): Promise<DoorPerson[]> => call('GET', `/events/${id}/door`),
  // the organizer's updates (Head+, three a day): pinned on the event, the bot pings the people going
  postUpdate: (id: Id, body: string): Promise<EventUpdate[]> => call('POST', `/events/${id}/updates`, { body }),
  rate: (id: Id, score: number, comment?: string): Promise<EventFull> => call('PUT', `/events/${id}/rating`, { score, comment: comment ?? '' }), // one tap after the event (checked-in people)
  dismissRating: (id: Id): Promise<void> => call('PUT', `/events/${id}/rating/dismiss`),
  deleteUpdate: (id: Id, update: Id): Promise<void> => call('DELETE', `/events/${id}/updates/${update}`),
  checkinPerson: (id: Id, user: Id, admit?: boolean): Promise<CheckinResult> => call('POST', `/events/${id}/checkin`, { userId: user, admit }),
  undoCheckin: (id: Id, user: Id, at?: number | null /* the check-in being taken back: another helper's newer one stays */): Promise<void> => call('DELETE', `/events/${id}/checkin/${user}${at ? `?at=${at}` : ''}`),
  /** an age_check event's door (server organizing.mark_age): a ticket holder 18+ or not, after a look at the ID */
  doorPending: (id: Id): Promise<{ pending: number; pendingCame: number; list?: import('./types').ListGuest[] }> => call('GET', `/events/${id}/door-pending`),
  tickPending: (id: Id, key: string, came: boolean | null /* null: the age alone, of someone in */ = true, adult?: boolean, at?: number | null /* as undoCheckin */): Promise<{ pending: number; pendingCame: number; at?: number; already?: number /* let in before, by another helper: when */ }> => call('POST', `/events/${id}/door-pending/tick`, { key, came, adult, at }),
  /** someone not on the list let in at the door (server guests.walk_in): checked in at once, kept by a corrected list */
  walkIn: (id: Id, name: string, team?: string, adult?: boolean): Promise<import('./types').ListGuest & { pending: number; pendingCame: number }> => call('POST', `/events/${id}/door-pending/walk-in`, { name, team, adult }),
  /** the organizers' own guest list from Studio (server organizing.guest_list): rows [name, student ID, 18+, username, team]; save false: a preview, nothing written */
  guestList: (id: Id, rows: string[][], save: boolean, dropped = 0): Promise<import('./types').GuestListResult> => call('POST', `/events/${id}/guest-list`, { rows, save, dropped }),
  /** the bot sends the door's list as a CSV to my chat (came / not, walk-ins, teams); forbidden/'no_dm' as the attendees' */
  exportGuestList: (id: Id): Promise<void> => call('POST', `/events/${id}/guest-list/export`),
  markAge: (id: Id, user: Id, adult: boolean): Promise<{ adult: boolean }> => call('POST', `/events/${id}/age`, { user_id: user, adult }),
  /** the bot asks the checked-in guests marked under 18 to leave (once in 10 min: rate_limited); count = messaged */
  notifyMinors: (id: Id): Promise<{ count: number }> => call('POST', `/events/${id}/age/notify`),
  // Head+; re-encoded by the server, use its id as coverId; logo: a club's logo, its dark frame cut off (media.trim_frame)
  uploadPhoto: (file: Blob, logo = false): Promise<Media> => call('POST', logo ? '/photos?logo=1' : '/photos', file),
  uploadVideo, // Head+; in pieces, then compressed: its id as videoId (wide: wideVideoId)
  video: (id: Id): Promise<Video> => call('GET', `/videos/${id}`), // my upload, while it is compressed
  /** Paid events: my receipt for the seat I hold → the ticket at once (Kaspi's PDF or an image; the server reads it). */
  uploadReceipt: (event: Id, file: Blob): Promise<EventCard> => call('POST', `/events/${event}/receipt`, file),
  /** A receipt's image (its sender, the event's Head+, the admin), as an object URL to show. */
  receiptImage: (id: Id): Promise<string> => receiptImage(`/api/receipts/${id}/image`),
  /** Head+: the receipt is fine, or rejected (the ticket stops working, the seat goes on, the bot tells the student). */
  // why: a rejection's reason, which the bot names to the student (server seats.REJECT_WHY)
  reviewReceipt: (id: Id, reject: boolean, why?: RejectWhy): Promise<void> => call('POST', `/receipts/${id}/review`, why ? { reject, why } : { reject }),
  comments: (kind: 'post' | 'event', id: Id): Promise<CommentThread> => call('GET', `/${kind}s/${id}/comments`), // students
  addComment: (kind: 'post' | 'event', id: Id, body: string, asOrg?: boolean, replyTo?: Id | null): Promise<CommentThread> => call('POST', `/${kind}s/${id}/comments`, { body, asOrg: !!asOrg, ...(replyTo ? { replyTo } : {}) }), // 500 chars, 10 a minute
  setComments: (kind: 'post' | 'event', id: Id, on: boolean): Promise<CommentThread> => call('PATCH', `/${kind}s/${id}/comments`, { on }), // the club's Head+
  deleteComment: (id: Id): Promise<void> => call('DELETE', `/comments/${id}`), // mine, or as the club's Head+
  report: (target: 'comment' | 'post' | 'event' | 'user' | 'photo' | 'ask' | 'fpost', id: Id, reason: ReportReason, note?: string): Promise<void> => call('POST', '/reports', { target, id, reason, note }), // → the moderators' queue
};
