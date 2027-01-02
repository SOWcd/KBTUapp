// The API contract, as the server (server/kbtu) answers it: screens only ever see these shapes. JSON fields are camelCase; time is unix seconds (UTC).

export type Id = number;
/** an archived lanyard (web awards.ts ARCHIVE_LOOKS, server logic.ARCHIVE): the creator's to wear, and theirs he grants (Me.looks) */
export type Archived = 'dota_ancient' | 'dota_clash' | 'dota_rune' | 'sigil' | 'autograph';
export type Ts = number;
export type Lang = 'ru' | 'kk' | 'en';
export type OrgRole = 'member' | 'head' | 'vice' | 'president';
export type PlatformRole = 'user' | 'moderator' | 'admin';
type OrgKind = 'club' | 'school' | 'council' | 'office' | 'app';

export interface ApiError { error: 'unauthorized' | 'need_student' | 'forbidden' | 'not_found' | 'full' | 'closed' | 'conflict' | 'guest_list' | 'rate_limited' | 'bad_input' | 'unavailable'; message?: string }

/** Image prepared by the server: WebP, thumbnail and a tiny inline blur preview. */
/** An application to start a club: it opens after the creator's check. `applicant` for moderators and the admin. */
export interface ClubApplication {
  id: Id; name: string; short: string; description: string; emoji: string; cover: number; links: string[]; why: string | null;
  status: 'pending' | 'approved' | 'rejected'; reason: string | null; orgId: Id | null; createdAt: Ts; decidedAt: Ts | null; reapplyAt: Ts | null;
  applicant?: { person: PersonRef; fullName: string; username: string | null; course: number | null; school: string | null } | null;
}
/** The Ascent (server clubs.py, official_path): a student initiative's checklist, any order, locking nothing; members
 *  and events count toward the profile and the top; at the top it may ask DMP for the ✓ (request: the latest) */
export type PathStep = 'profile' | 'round' | 'channel' | 'collab' | 'top';
export interface OfficialRequest { id: Id; status: 'pending' | 'approved' | 'rejected'; reason: string | null; createdAt: Ts; decidedAt: Ts | null; againAt: Ts | null }
export interface OfficialPath { steps: Record<PathStep, boolean>; members: number; events: number; guests: number /* the most different outside guests two of those events drew */; request: OfficialRequest | null }
export interface ClubApplicationInput { name: string; short: string; description: string; emoji: string; cover: number; why?: string; links?: string[] }

/** A curated Telegram chat: for everyone, or aimed at a school and/or a course; a tick once I've opened it. */
export interface Chat { id: Id; title: string; kind: 'channel' | 'group' | 'forum'; url: string; members: number | null; photo: string | null /* from its t.me page */; school: string | null; course: number | null; opened: boolean;
  org?: OrgRef | null /* whose chat it is */; section: ChatSection | null /* what it's for; null: not sorted yet */; sectionAi: boolean /* the AI's section, no one checked (Admin) */ }
export type ChatSection = 'study' | 'reviews' | 'admission' | 'schools' | 'clubs' | 'fun';
export const CHAT_SECTIONS: ChatSection[] = ['study', 'reviews', 'admission', 'schools', 'clubs', 'fun'];
/** A club's or school's own chat on its page: `main` its one channel with the Subscribe button; a closed one
 *  (an invite link) shows without a way in, `url` null. */
interface OrgChat { id: Id; title: string; kind: Chat['kind']; members: number | null; about: string | null; photo: string | null; closed: boolean; main: boolean; url: string | null }
/** The same in Studio: the invite link too, and whether our bot keeps the card. */
export interface WaitingChat { id: Id; title: string; kind: 'group' | 'channel' }  // a chat I made our bot an admin in, no club's yet (ten minutes)
export interface StudioChat extends OrgChat { url: string; bot: boolean; mirror: boolean /* its posts in the club's news (the main channel) */; news: number | null /* a group: the club's news source instead (0: topic not picked yet; else the topic) */; topics: { id: number; title: string }[] /* that group's topics, as the server's userbot listed them */; swear: boolean /* a group's swear filter */; swearMiss: ('delete' | 'ban')[] /* the bot's rights it lacks there: the filter paused */ }
/** A person's swear warnings in the club's groups, 30 days: the club's own people by name, anyone else null ("a chat member"). */
// Studio → Chats → Roles and admins: app names only (an app id for the club's own people), never a Telegram id
export interface ChatRoles { state: 'ok' | 'gone' | 'notAdmin' | 'unavailable'; admins?: { id: Id | null; name: string }[]; others?: number;
  leaders?: { id: Id; name: string; inGroup: boolean }[]; capped?: boolean }
/** A group in a club's tree (Studio → Chats, DMP): counts only. sync: the creator's chat sync link keeps the club's list from it
 *  (paused: stopped on a doubt); by: who placed it (the sync, the club's label); guess: a loose group's likely place. */
export interface TreeChat { id: Id | null; title: string | null; members: number | null; forum: boolean; bot: boolean;
  sync: 'on' | 'paused' | 'off'; at: Ts | null; by: 'sync' | 'hand' | null; place: 'main' | 'dept' | 'other' | null; tag: Id | null; guess?: { place: 'main' | 'dept'; tag?: Id } | null }
export interface ChatTree { org: OrgRef; groups: number; kept: number; last: Ts | null; main: TreeChat | null;
  depts: { id: Id; name: string; color: string; chats: TreeChat[] }[]; other: TreeChat[]; loose: TreeChat[] }
export interface SwearRow { person: PersonRef | null; warns: number; mutes: number; stems: string[] }
export interface Claim { id: Id; org: string; phone?: string; school?: string; course?: number }
export interface Chats { forYou: Chat[]; all: Chat[]; pending?: (Chat & { at: Ts })[] /* admins and moderators: suggested, waiting */ }

/** DMP's view of a club member: contacts only of Presidents and Vices. */
interface DmpPerson { person: PersonRef; fullName: string; studentId: string; course: number | null; school: string | null; username: string | null; email: string | null; phone: string | null }
/** A club in DMP's registry with its live numbers for this month. */
export interface RegistryOrg { org: OrgRef; members: number; president: DmpPerson | null; month: { events: number; registrations: number; came: number } }
export interface RosterMember extends DmpPerson { role: OrgRole; joinedAt: Ts; lastCame: Ts | null; quiet: boolean /* no check-in at the club's events for 60 days */ }
/** A memo a club marked sent in the last 7 days (DMP's registry): its events, who said "sent" and when. */
export interface SentMemo { org: OrgRef; sentAt: Ts; by: string | null; events: { id: Id; title: string; startsAt: Ts }[] }
export interface RegistryHit extends DmpPerson { clubs: { org: OrgRef; role: OrgRole }[] }

/** A comment under a post or an event: a student (short name) or the club itself. */
export interface Comment { id: Id; person: PersonRef | null; org: OrgRef | null; body: string; at: Ts; mine: boolean; canDelete: boolean;
  replyTo?: { id: Id; name: string; body: string } | null /* the comment it answers, quoted while still up */;
  held?: 'threat' | 'sexual' | 'private' /* mine, hidden by the AI till a moderator lets it in: why (server moderation.NOTED) */ }
/** A thread: oldest first; the club's Head+ moderate it and may write as the club (`asOrg`). */
export interface CommentThread { items: Comment[]; on: boolean; canModerate: boolean; asOrg: OrgRef | null }
export type ReportReason = 'spam' | 'insult' | 'danger' | 'other' | 'rules' | 'offtopic' | 'me'; // rules, offtopic, me: a photo's own three
/** the clause of the terms' section 3 a removed Telegram comment broke (server tgcomments.RULES) */
export type TgcRule = 'abuse' | 'fake' | 'spam' | 'pdata' | 'disrupt' | 'other';
/** The admin's queue: one row per reported thing still up. */
/** Something the admin took down from the reports in the last 30 days, still down: Restore undoes it. */
/** The app's team: the owner (admin + founder), admins, moderators; and who is banned (why). */
export interface StaffRow { person: PersonRef; username: string | null; role: PlatformRole; owner: boolean; banReason: string | null; banned?: boolean; adminBan?: boolean /* banned while an admin: the owner's to lift */ }
export interface StaffMute { kind: string; on: boolean } // Admin → My notifications: a work item the bot sends me, on or off
export interface Staff { team: StaffRow[]; banned: StaffRow[]; owner: boolean /* me: may give the admin role, reads the log */ }
export interface AuditRow { id: Id; actor: PersonRef | null; action: string; target: string; targetName: string | null; data: Record<string, unknown>; at: Ts }
/** An anonymous post's random nick: indexes the app words in its language (i18n/nicks.ts); null on a named post or one
 *  from before nicks (signed "Anon") */
export type Nick = [number, number] | null;
/** A post of mine in the forum channel (server logic/fchannel.py): live (in the channel, or seconds from it), held for
 *  a moderator (from before posts went out at once, or a send that failed), hidden (a moderator removed it, or the AI hid it). */
export interface ChannelPost { id: Id; body: string; anon: boolean; nick: Nick; status: 'live' | 'held' | 'hidden'; at: Ts; ai?: boolean /* held by the AI's word: why() tells */; photos?: Media[] }
/** Why the AI refused or held my post or reply, in its own words (server ai.explain): quote an exact piece of my text
 *  (to mark), a sentence why, one on what to change. Mine alone; null: the app's own words */
export interface ForumWhy { quote: string | null; reason: string; fix: string | null }
export interface ChannelHeart { hearts: number; hearted: boolean }
/** The app's reactions on a channel post (server fchannel.REACTIONS): per emoji, the set's order; pick: mine. Never who. */
export interface ChannelReactions extends ChannelHeart { picks: { emoji: string; n: number }[]; pick: string | null }
/** A poll post (server fchannel._polls): counts once I voted and 5 have, or once it closed; my own choice isn't kept
 *  on the server. closes: null until it went out. */
export interface ChannelPoll { options: string[]; days: 1 | 3 | 7; closes: Ts | null; closed: boolean; voted: boolean; total: number; counts: number[] | null }
export type ChannelPollDraft = Pick<ChannelPoll, 'options' | 'days'>;
interface ChannelHelp { until: Ts; coming: number; me: boolean; who?: PersonRef[] }
export type ChannelOrder = 'new';
/** a forum post's topic, named by the AI's moderation look (server ai.POST_TAGS); the feed's filter */
export const FORUM_TAGS = ['study', 'campus', 'events', 'career', 'market', 'life'] as const;
export type ForumTag = (typeof FORUM_TAGS)[number];
export interface ChannelFeedPage { posts: ChannelFeedPost[]; cursor: string | null }
export type ChannelTranslations = Record<string, { source: string; text: string }>;
export interface ChannelVisit { seen: number; latest: number }
/** What changed since `seq` (GET /api/live, server live.py): forum cards, ids no longer in my feed, ids by topic (fc a post's
 *  comments, ce/cp an event's and a news post's; 0: a list as a whole, ev the events, po the news). reset: too far behind,
 *  read the lists again. latest: the channel's newest message. */
export interface LiveNews { seq: number; reset?: boolean; posts?: ChannelFeedPost[]; gone?: Id[]; topics?: Partial<Record<'fc' | 'ce' | 'cp' | 'ev' | 'po', Id[]>>; latest?: number }
/** The Forum tab's feed (GET /api/forum-posts/feed/page): the channel's posts, signed as there (a name or the anonymous line),
 *  plus my own on their way or removed. msg: its message in @KBTUappForum once the bot sent it. Never whose a mask is. */
export interface ChannelFeedPost extends ChannelHeart { id: Id; body: string; status: 'live' | 'held' | 'hidden'; at: Ts; human?: boolean /* my post a moderator is to look at: held, or hidden by the AI */; msg: number | null; anon: boolean; nick: Nick; sign: string; mine: boolean; sensitive?: boolean; topic?: string | null /* 'sj:<id>': a subject's review */; tag?: ForumTag | null /* its topic (null: none named) */
  canKeep?: boolean; // mine alone: it can have another day on top (keepChannelPost)
  person: PersonRef | null /* a signed post's author; never on an anonymous one, nor a club's */; flame?: number /* their days in a row in the Forum, signed words only (2+; students see it); the same number for everyone */; comments: number /* the students' comments the bot saw */; thread: number | null /* the bot's first comment in the group: the comments link */
  /** signed as a club (sign: its name); by: who of its team wrote it, to that team and the owner alone */
  org?: OrgRef | null; by?: PersonRef; ours?: boolean /* I may write as that club: edit it if I wrote it, delete it whoever did */
  /** the newest commenters, three at most, for students only (a guest: []): a face, no id, no name (name: one letter, the
   *  photo's fallback); a masked one: no photo and no letter, never whose */
  faces: { avatar: string | null; name: string; birthdayToday?: boolean }[]
  /** Telegram's top reactions on the channel post; a custom emoji as "custom:<id>", a paid one as "paid" */
  reactions: { emoji: string; n: number }[]
  hot: boolean /* being discussed: 5+ students' comments in the last hour, or 3+ people besides its author in the last day */
  photos: (Media & { id?: Id /* on my own posts: Edit names them */ })[] /* up to 4, in order (an album in the channel) */
  /** changed by its author since it went out (a mark, never when); edit: my own edit waiting for a moderator, or one a
   *  moderator declined lately (to me alone) */
  edited?: boolean; edit?: 'held' | 'declined'
  /** an ask for help: up until `until` (then out of the feed), how many said "I'm coming", whether I did; who: to
   *  its author alone */
  help?: ChannelHelp
  lang?: Lang | null;
  /** the app's reactions (the server always sends them; optional until the chips replace hearts) and a poll's side */
  picks?: ChannelReactions['picks']; pick?: ChannelReactions['pick']; poll?: ChannelPoll
  /** my held or hidden post (to me alone): why: what the AI hid it for, I sent it to a moderator, anonymous with photos, or the AI's own words (kept: a reload keeps them) */
  review?: { kind: 'appeal' | 'photo' | 'tg' | 'ai' | ForumHarm; explain: ForumWhy | null } }
/** What the AI hides at once (server fchannel.HARM) */
export type ForumHarm = 'threat' | 'sexual' | 'private';
/** The moderators' list: held posts and the ones the AI hid (why), noted ones (up, note: what the AI doubts) and this week's live ones. An anonymous
 *  post's author is null for everyone; the owner's reveal is separate and audited. */
export type ChannelModPost = ChannelPost & { poll?: ChannelPollDraft; note?: string | null; appeal?: boolean /* its author disputes the AI */; own?: boolean /* mine, and I'm not the founder: another moderator decides */; why: string | null; aiWhy?: string | null /* the AI's own reason, once asked */; author: PersonRef | null; org?: OrgRef | null /* a club's (author: its writer, to its team and the owner alone) */; undo?: boolean
  /** an edit of a live post waiting for a moderator (body, photos: the new ones; was: the live words) */
  edit?: { id: Id; was: string } };
/** removed: taken down by a moderator this week; undo: its channel message still up (the first minute), Undo keeps it */
export interface ChannelMod { held: ChannelModPost[]; noted?: ChannelModPost[]; live: ChannelModPost[]; removed: ChannelModPost[]; edits: ChannelModPost[]
  replies: { held: ChannelModReply[]; live: ChannelModReply[]; removed: ChannelModReply[] } }
/** My reply, as the anonymous author, in my post's comments (server fchannel.reply_*): comment, the comment answered
 *  (its message id; null: the thread); state where it stands. Only I see these as mine. */
export interface ChannelReply { id: Id; body: string; comment: number | null; state: 'checking' | 'held' | 'maybe' | 'soon' | 'sent' | 'removed' | 'missing'; why?: ForumHarm; reason?: string | null /* the AI hid it: what for, in its own words once they came */; at: Ts; ai?: boolean; nick?: Nick; photos?: Media[] }
/** A comment under a channel post (server fchannel.thread): written in the app, signed with a name or a mask (anon,
 *  nick); or in Telegram (tg: its id is the group message's). person: the signed author as the app shows them (null: a mask). mine: my own, with state
 *  (where it stands; others' are all 'sent'). */
/** The comment a reply answers, as the thread shows it (a mask stays a mask); gone: it left the thread */
export type ChannelQuote = { id: Id; tg: boolean; body: string; mine: boolean; anon: boolean; nick: [number, number] | null; name: string | null; photo?: boolean; kind?: CommentKind | null; org?: OrgRef } | { gone: true };
/** What a comment written in Telegram holds besides words (server tgc_photos.KINDS) */
export type CommentKind = 'photo' | 'sticker' | 'gif' | 'round' | 'video' | 'voice' | 'audio' | 'file';
export interface ChannelComment { id: Id; body: string; edited?: boolean; lang?: Lang | null; at: Ts; state: ChannelReply['state']; why?: ForumHarm; reason?: string | null; mine: boolean; anon: boolean; nick: [number, number] | null; name: string | null; person: PersonRef | null; org?: OrgRef | null /* signed as a club */; by?: PersonRef /* who wrote it, to that club's team and the owner alone */; ours?: boolean /* I may delete that club's */; flame?: number /* as a post's */; tg: boolean; private?: boolean; assistant?: boolean; to?: ChannelQuote | null; photos?: Media[]; kind?: CommentKind | null }
/** A reply in the moderators' list: the words and the post they answer, whose only when named (author, or its club's org); reports: /report in the group */
export interface ChannelModReply { id: Id; body: string; post: Id; postBody: string; why: string | null; note?: string | null; aiWhy?: string | null; reports: number; at: Ts; undo: boolean; anon: boolean; nick: Nick; author?: PersonRef | null; org?: OrgRef | null; photos?: Media[]; own?: boolean /* under my post or my comment: another moderator decides */ }
/** A check-in session I run (/show, server checkin.py): the screen's numbers plus how many screens show it. */
export interface ScreenSession { session: Id; org?: Id | null; roll?: boolean /* a roll call: its board is Roll.svelte */; meetup?: boolean; department?: string | null; event: Id | null /* an event's old guest QR session (history only) */; phase: 'in' | 'out'; departed: number; title: string; started: Ts | null; ended: Ts | null; done: number; pending: number; expected: number; came?: number /* of the expected, who counted */; param: string | null; next: number; ttl?: number /* s the code lives after the last poll */; created?: Ts; vol?: boolean /* the volunteers ledger's session: its door (VolDoor) */; last?: { name: string; at: Ts } | null /* show: the last one counted */ }
/** A roll call's one screen (server roll.py): the QR (param), the list's rows with who came (how), the scans on no row. */
export interface RollRow { key: string; name: string; note: string | null; user: Id | null; at: Ts | null; how: 'scan' | 'hand' | 'door' /* let in by the event's scanner or its lists */ | null }
export interface RollOther { user: Id; name: string; note: string | null; at: Ts; student: boolean }
export interface RollBoard { session: Id; org: Id | null; event: Id | null; title: string; shut?: 'not_open' | 'over' | null /* its event's door is: nobody new is marked */; started: Ts | null; ended: Ts | null; param: string | null; next: number; rows: RollRow[]; other: RollOther[] }
/** The check-in the capsule shows (/api/me): one I run (ScreenSheet's numbers, for its first frame). until: when its event is over */
export type MyCheckin = ScreenSession & { until: Ts };
/** text: a photo's thumbnail path (media/...), a profile's nick and "about me", else the words */
export interface TakenDown { target: 'comment' | 'post' | 'event' | 'photo' | 'user' | 'tgc'; id: Id; text: string; at: Ts }
/** My own comment the bot deleted in the forum channel's Telegram group (POST /api/me/tg-comment): to me alone. */
export interface TgComment { body: string; link: string | null; student: boolean; removed?: boolean;
  verdict?: 'pending' | 'confirmed' | 'restored'; rule?: TgcRule | null } // removed after reports: what became of it
/** The creator's slides' numbers (/smp): the app's totals, counts only; growth: students by each night's end, oldest first. */
export interface DeckStats { students: number; users: number; week: number; month: number; events: number; tickets: number; checkins: number; clubs: number; members: number; friendships: number; growth: number[] }
/** The admin panel's numbers: online (10 min), active day/week/month, totals, new today; 30 nightly rows. */
export interface AdminStats { online: number; day: number; week: number; month: number; users: number; students: number; newToday: number; studentsToday: number;
  days: { day: number; active: number; new: number; students: number }[];
  notificationCounts?: { category: keyof Settings; sent: number; turnedOff: number }[];
  /** the translator: Cloudflare's keys set, translated today (UTC), the last error */
  ai?: { on: boolean; today: number; error: string | null };
  today?: number /* opened the app today so far (the visits log) */;
  /** Microsoft-confirmed students by the month their account was made ('YYYY-MM'; '' unknown), counts only; msCutoff the MS_AGE_CUTOFF in force (MM-DD) or null */
  msMonths?: Record<string, number>; msCutoff?: string | null;
  /** invite links, the best first: a student's own (person) or one the owner named (name); of those who signed in by it, how many
   *  did each thing. As of last night, in whole fives, null under five; signed null: all of them are (server daily.links_night) */
  links?: { id: Id; name: string | null; person: PersonRef | null; opens: number | null; signed: number | null; back: number | null; week: number | null; events: number | null; clubs: number | null; forum: number | null }[] }
/** One day of the admin's chart: who opened the app; people null for a day before the visits were kept. */
export interface AdminDay { day: number; active: number; new: number; people: { id: Id; name: string; username: string | null; new: boolean; student: boolean; profile: boolean }[] | null }
/** The AI page in Admin: the translator's state and work. */
export interface AdminAi { on: boolean; today: number; error: string | null; chain: string[]; usage: Record<string, Record<string, [number, number, number, number]>>; // [ok, fail, ms, timed]
  accounts?: Record<string, { usage?: unknown; limits?: unknown }>; // Munito's own view per key, as Munito gives it
  events: { done: number; waiting: number }; clubs: { done: number; waiting: number };
  failed: { kind: 'event' | 'org'; id: Id; title: string }[];
  /** the assistant's feedback, 30 days, none of it tied to a person (logic/assistant_votes.py seen); `day`: UTC days, `week`: UTC weeks */
  assistant: { unknown: { topic: string; n: number }[]; down: { topic: string; n: number }[]; up: number; downs: number;
    sent: { id: Id; day: number; q: string; a: string }[]; care: { week: number; n: number }[] } }
/** The assistant's answer: its buttons, the signed topic a 👍/👎 sends back, the fixed help card when the model sees distress. */
/** KRI's buttons (server assistant.answer's whitelist): each opens a screen, nothing changes until the student taps */
// map without a room: the whole map; studio, new_event: a club of mine in Studio (the server names it in the brief)
export type AssistAction = { type: 'map'; room?: string } | { type: 'event' | 'club' | 'studio' | 'new_event' | 'route'; id: number }
  | { type: 'timetable' | 'gallery' | 'news' | 'ask' | 'afisha' | 'clubs' | 'profile' | 'forum' | 'tickets' | 'friends' | 'awards' | 'subjects' | 'post' }
  | { type: 'settings'; kind: 'school' | 'course' | 'notify' };
export interface AssistReply { text: string; actions: AssistAction[]; mark?: string; pair?: string; care?: true; support?: true; help?: string; quick?: true /* said at once, with no model: nothing was thought about */ }
/** What the server is reading for an answer, in its order (server logic/assistant_live.py); `thinking`: the model has been asked. */
export type AssistStep = 'card' | 'places' | 'timetable' | 'events' | 'clubs' | 'docs' | 'thinking';
/** One event of an answer being written: step*, thought, delta*, done; reset: the model died midway, the words go and it starts again. */
export type AssistEvent = { type: 'step'; step: AssistStep; about?: string /* the room or the document being read */ } | { type: 'thought'; ms: number } | { type: 'delta'; text: string } | { type: 'reset' } | { type: 'done'; answer: AssistReply };
/** One of the owner's manual grants ("You gave" on the Awards page). */
export interface GrantItem { id: Id; code: 'bugs' | 'dmp' | 'creator_laugh' | 'creator_found' | 'init26' | 'init26f' | 'init26p' | 'supporter' | 'club_founder'; at: Ts; person: PersonRef }
export interface ReportItem { target: 'comment' | 'post' | 'event' | 'user' | 'photo' | 'ask' | 'tgc' | 'fpost'; id: Id; text: string; where: { kind: 'post' | 'event' | 'person' | 'ask' | 'tgc' | 'fpost' | 'gallery'; id: Id; link?: string | null; msg?: number /* fpost: its message in the forum channel */ }; count: number; reasons: Partial<Record<ReportReason, number>>;
  notes: { reason: ReportReason; note: string; at: Ts }[] /* what reporters wrote, newest first, never who */; at: Ts;
  // a Telegram comment (tgc): removed on the reports and the AI (confirm or restore), the AI's word, each reporter as
  // accuracy and days since Microsoft verified them, never a name
  removed?: boolean; ai?: 'ok' | 'flag' | 'none' | null; rule?: TgcRule | null /* the AI's guess at the clause broken */; reporters?: { right: number; wrong: number; days: number | null }[]
  photoRevision?: string | null;
  photos?: Media[] /* fpost: its photos (two people's reports take such a post out of the channel at once) */
  was?: string | null /* fpost: its words when reported, if edited since */
  anon?: boolean; nick?: Nick; author?: PersonRef | null /* fpost: anonymous (its random nick, never who) or signed (its author) */; org?: OrgRef | null /* or a club's */
  note?: string | null /* comment: the check's doubt (forum's words, whyLine), reported or not; removed: held out of sight */ }

/** DMP's view of a leaders meeting: per club, who said yes, who no, who hasn't answered. */
export interface LeadersAnswer { org: OrgRef; people: { person: PersonRef; fullName: string; role: OrgRole; answer: 'yes' | 'no' | 'none' }[] }
/** A club meeting's person for its Head+: the answer ("no" with why), whether they came. */
export interface MeetingAnswer { person: PersonRef; fullName: string; role: OrgRole; answer: 'yes' | 'no' | 'none'; note: string | null; came: boolean;
  probation?: boolean }

/** "Bring a friend": a friend and where they stand with the event (going only if they show where they go). */
export interface FriendInvite { person: PersonRef; state: 'none' | 'invited' | 'going' }

/** A photo in an event's album: the one who added it or the club's Head+ may take it out. */
export interface AlbumPhoto extends Media { id: Id; canDelete: boolean; by: string | null; mine: boolean; event?: GalleryEvent; place?: 'main' | 'b2' | 'dorm' | 'away'; at?: Ts; uid?: Id; pending?: boolean; failed?: boolean; key?: Id } // place: where it was taken, as the poster's phone named it (lib/place.ts; the server's gallery.PLACES); by: who added it (nick or "First L."); event: in the Gallery; uid: a Gallery post's author (their profile); at: when it was posted or uploaded (the feed's days; the Gallery on for me); pending: mine, still uploading; failed: mine, the upload didn't get through (Retry, Remove); key: the tile my upload had while it went up, kept so the server's takes over the same element
interface GalleryEvent { id: Id; title: string; i18n?: Partial<Record<'ru' | 'kk' | 'en', { title?: string }>> }
/** An event's album on the Gallery's shelf: its cover (the event's own, else its newest photo), its day and how many photos I see in it. */
export interface GalleryAlbum { id: Id; title: string; n: number; at: Ts /* the event's start */; cover: Media; i18n?: GalleryEvent['i18n'] }
export interface GalleryPage { photos: AlbumPhoto[]; more: boolean; albums?: GalleryAlbum[] /* the first page of everything: newest first */; post?: { placeConsent?: boolean | null } } // post: I may post (GALLERY); null consent: ask on first upload

/** An event's video (server video.py): our own compressed copy, its poster a photo; `error`: too_long | not_a_video. */
export interface Video { id: Id; status: 'uploading' | 'queued' | 'working' | 'ready' | 'failed'; url: string | null; duration: number | null;
  poster: Media | null; error: string | null }

export interface Media {
  id?: Id; url: string; thumb: string; w: number; h: number; blur: string; color?: string | null /* a photo's average colour */;
  focus?: [number, number] | null; // an event cover's point that every frame keeps in view, 0..1; null = the middle
  /** An event cover's formats that have their own crop ({focus}) or their own photo (a whole Media) over it; read
   *  through lib/photo coverFor, never by hand. */
  formats?: Partial<Record<CoverFormat, Partial<Media>>>;
}
/** Where an event's cover shows: the Feed's tall slide and its story, the event's card (the Afisha's hero, its own page,
 *  a share card), a list's square thumbnail. */
export type CoverFormat = 'feed' | 'card' | 'list';
/** Why a member's draft came back from the club's President or a Vice (server organizing.REVIEW_REASONS). */
export type ReviewReason = 'details' | 'when' | 'cover' | 'repeat' | 'later';

/** `logo`: the club's uploaded mark (a thumbnail URL); without one it is its emoji on its cover. */
export interface OrgRef { id: Id; slug: string; name: string; short: string; emoji: string; cover: number; kind: OrgKind; official: boolean; logo?: string | null;
  gov?: boolean /* the Student Government: a mark and first in lists, no rights */;
  abbr?: string | null /* the short name (lib/short.ts): a club's own, a school's set by api/client.ts from i18n */;
  i18n?: Partial<Record<'ru' | 'kk' | 'en', { name?: string; description?: string; abbr?: string }>> /* applied by api/client.ts */;
  orig?: Record<string, string> /* the fields as typed, before api/client.ts showed a translation */ }

/** A club as the admin sees it (pilot): its leaders by Telegram name, and how many members it has. `student`: signed in
 *  with KBTU — a role counts only then. */
export interface AdminMember { id: Id; role: OrgRole; username: string | null; name: string; student: boolean; founder?: true }
export interface AdminOrg extends OrgRef { team: AdminMember[]; members: number; hidden: boolean; shortLinks: string[]; awards: OrgAward[] }
/** a KBTU Awards nomination a club won (the ceremony's English name), newest year first */
interface OrgAward { year: number; title: string }
/** a club's own kbtu.sow.kz/<slug>: only ever into the app (the club, one of its events, its round) */
export interface ShortLink { slug: string; kind: 'club' | 'event' | 'round'; eventId: Id | null; eventTitle: string | null; createdAt: Ts }
// a club's event in Admin's delete list, with what deleting it takes along
export interface AdminEvent { id: Id; title: string; status: 'draft' | 'published' | 'cancelled'; startsAt: Ts | null; endsAt: Ts | null; people: number; came: number; paid: number; photos: number }

export type OrgCategory = 'it' | 'art' | 'sport' | 'business' | 'science' | 'volunteer';

export interface Org extends OrgRef {
  description: string;
  links: string[];              // socials: Instagram, TikTok, YouTube, a site (lib/social.ts names them); never Telegram (its chats are `chats`)
  groupLink?: string | null;    // the group invite of the round that took me (api.org only, members)
  clubChat?: boolean;           // I'm new here and the club has a chat our bot lets me into (api.org only)
  contact?: string | null;      // "Message the club": the President's @username, else a Vice's; none for a club hiding its members; api.org only, to students
  writable?: boolean;           // there is a `contact` to write to: its yes or no, in the list too (a club's sheet lays its footer out before api.org lands)
  subscribers: number;
  members: number;
  upcoming: number;
  eventRating?: number | null;  // club or school average from public events after voting closes
  recruiting: boolean;          // takes join applications any time (Studio's "always open" switch)
  joinQuestions?: (RoundQuestion & { id: Id })[]; // the club's own questions for them (as a round's; id: the position)
  membersHidden: boolean;       // the club hides its member list from outsiders
  leaders?: Member[];           // President and Vice, from api.org only
  chats?: OrgChat[];            // its Telegram chats, the main channel first, from api.org only
  myRequest: 'pending' | null; // my application
  round?: { id: Id; closesAt: Ts; applied: boolean; told?: boolean; quick?: boolean; closed?: boolean } | null; // a recruitment round taking applications (casting), whether I applied; quick: nothing to answer or pick; closed: its intake is over, only on my own application; told: my result went out
  subscribed: boolean;
  myRole: OrgRole | null;
  myTitle?: string | null;      // the club's own name for my role
  myTitleKk?: string | null; myTitleEn?: string | null; // and in Kazakh, English (perms.inLang)
  myRights?: Right[];           // what I may do in it
  canBroadcast: boolean;
  canOversee?: boolean;         // DMP: may hold a leaders meeting
  top?: boolean;                // a student initiative at the Ascent's top: an official club's tools, no ✓ (server clubs.py)
  awards?: OrgAward[];          // KBTU Awards it won, newest first (its card's plaque)
  category: OrgCategory | null; // its interest (the Clubs tab's tiles), set by its President or Vice
  quiet: boolean;               // 30 days without an event, post or round (official clubs never): folded at the end of Initiatives
  rank: number;                 // Popular's order, the server's (members and recent activity)
  friends: PersonRef[];         // up to two of my friends in it, privacy-filtered (server clubs.org_shapes)
  friendsN: number;             // how many there are
}

/** The club's own profile (Vice+): only what is sent changes. */
/** `logoId`: an upload of mine (uploadPhoto); null takes the logo off. */
export interface OrgPatch { category?: OrgCategory | null; name?: string; short?: string; emoji?: string; cover?: number; description?: string; links?: string[]; recruiting?: boolean; joinQuestions?: RoundQuestion[]; membersHidden?: boolean; logoId?: Id | null; slug?: string; abbr?: string } // slug: the President's (A5)

/** A person as other students see them: the nick if they have one, else the short name, and with a nick the short
 *  name too (`realName`: a nick is a display name, not a mask); their photo (their own or Telegram's); the founder
 *  mark. Organizers get the full name too: lists' `fullName`. */
/** Someone in a club as anyone sees them: name and role, never the @username (api.team is the club's own) */
export interface Member { person: PersonRef; role: OrgRole; title: string | null; titleKk?: string | null; titleEn?: string | null }

export interface PersonRef { birthdayToday?: boolean; id: Id; name: string; nick?: string | null; realName?: string /* with a nick: the short name, the lanyard shows it first */; avatar: string | null; founder: boolean; mark?: 'idea' | null; staff?: 'admin' | 'moderator' | null }  // mark: the idea author's blue seal
/** The people of the app (server logic/credits.py). A line is the team's words about what shipped; `person: null`:
 *  no yes from them (or no account, banned, deleted): the app signs the line "Student", each such line a row of its
 *  own (nothing says two of them are one person's), nothing else comes */
export type CreditKind = 'idea' | 'find' | 'code';
export interface CreditItem { kind: CreditKind; text: Record<Lang, string>; on: string /* YYYY-MM-DD it shipped */ }
export interface CreditPerson { person: PersonRef | null; gh?: string /* a GitHub login: a nameless card's lines together under it, or a named person's own */; items: CreditItem[] }
export interface Credits {
  founder: PersonRef | null;
  idea: CreditPerson | null;       // the idea's author (named after her own yes); null: nobody marked
  team: (CreditPerson & { person: PersonRef })[];  // the core developers the creator picked, first added first; who said yes
  people: CreditPerson[];          // newest shipped first, a named person's lines together
  /** what is mine there; consent: my yes, my no (hidden), or null (never answered: not named yet, asked once); null: nothing of mine, nothing is asked */
  mine: { consent: boolean | null; rev: number | null /* my latest answer: a yes names it, so a late one never undoes a no */; idea: boolean; team?: boolean; items: CreditItem[]; gh?: string /* the GitHub login my named card would show */ } | null;
  version: string;                 // the consent text's version a yes sends back (server credits.CONSENT)
}
/** at the door (Member+): the real short name beside a nick */
type DoorRef = PersonRef & { realName: string };

export interface Settings {
  lang: Lang;
  theme: 'light' | 'dark' | null;
  nRemind: boolean;
  nDoor: boolean;
  nNewEvents: boolean;
  nOutside: boolean;            // events outside KBTU: the one that starts off
  nForumComments: boolean;
  nForumHot: boolean;           // a post worth joining, reactions to mine (at most one a day)
  nBroadcasts: boolean;
  nDigests: boolean;
  nFriends: boolean;
  nProjectPings: boolean;
  nGpaQuest: boolean;           // GPA Quest's notices (server gpaquest_notices.py): off, none of the four below goes
  nGqDuel: boolean;
  nGqClan: boolean;
  nGqFriend: boolean;
  nGqStreak: boolean;
  showGoing: boolean;
  friendsWrite: boolean;       // explicit permission for current friends; off by default
  canFriend: boolean;           // others may send me a friend request
  showBoard: boolean;           // show me in the app-wide student leaderboards
  suggestMe: boolean;           // People you may know: shared clubs or mutual friends, both opted in (server logic/pymk.py)
  mutualNames: boolean;         // my own yes to be named as a mutual friend in others' suggestions (server pymk.NAME_CONSENT)
}

export type Fixable = 'studentId' | 'lastName' | 'firstName' | 'middleName' | 'lastLat' | 'firstLat' | 'middleLat' | 'course' | 'school';
interface StudentProfile {
  studentId: string;
  firstName: string;
  lastName: string;
  email: string | null;
  phone: string | null;
  course: number | null;
  courseMin: number | null; // the year the ID says: Settings raises the course from it, never below (null: no year in it)
  school: string | null;
  schoolSlug?: string | null; // the school as its org's slug, whatever way `school` is written; absent in an older saved copy
  program: string | null;
  syncedAt: Ts;
  ms: boolean;     // signed in with the KBTU Microsoft account
  manual: boolean; // the student ID typed in, not confirmed by KBTU (the forum channel won't take posts)
  consent: string; // the policy version agreed to (lib/legal.ts); 'staff' and 'admin': added by hand
  middleName: string | null;
  lastLat: string | null;   // the name in Latin (KBTU's directory, the freshmen list or typed here): the exports, the English UI
  firstLat: string | null;
  middleLat: string | null;
  freeFirst: boolean; // a paid event's free 1st-year seat is mine to take (the server's rule: year, ID, account age)
  fixable: Fixable[]; // what Settings → My data still lets me correct myself (once each; then support)
  undo?: { school?: string | null }; // spent, yet the value before can come back once, free
}

/** A club role: the level (what one may do) and the club's own name for it, if it has one. */
/** A club role's rights: door (check people in), events, posts (news, replies as the club), people (tags, probation),
 *  team (applications, invites, roles, removing), money (price, Kaspi), profile (the club's page). */
export type Right = 'door' | 'events' | 'posts' | 'people' | 'casting' | 'team' | 'money' | 'memo' | 'profile' | 'reports';
export interface Membership { org: OrgRef; role: OrgRole; title?: string | null; titleKk?: string | null; titleEn?: string | null; rights?: Right[]; oversee?: boolean; channel?: { title: string; mirror: boolean } | null; storiesLocked?: true; ako?: 'manage' | 'review' }  // ako: the org takes applications (server logic/ako.py): head+ run them, a member reviews; storiesLocked: a writer of a student initiative below the Ascent's collab (server clubs.stories_open); rights, oversee (DMP staff there): in my own memberships; channel (the main chat, mirror: its posts reach the news): to Vice+ only

/** The creator's Studio of a club he isn't in (GET /orgs/{id}/lent): its President's membership, and every role of the
 *  club's model (the levels, then the club's own) with the rights the server lends him as it (X-Staff-Role: key) */
export interface LentStudio { membership: Membership; roles: { key: string; level: OrgRole; title: string | null; titleKk: string | null; titleEn: string | null; rights: Right[] }[] }

/** an area a deployment can switch off: `portal` is the university's own sign-in */
export type Area = 'timetable' | 'map' | 'assistant' | 'forum' | 'portal' | 'penpal' | 'chessTournaments' | 'mc' | 'mutualNames' | 'importantNews' | 'translate' | 'springBuilder';
export interface Me {
  demo?: boolean; // authenticated store review; writes are simulated only in this tab
  birthDate?: string | null; // full ISO date, only in my own account
  birthdayToday?: boolean;
  birthdayNotify?: boolean;
  bday?: { offer: boolean; today: boolean }; // the birthday card, absent while its switch is off: may it be offered, is mine open today
  id: Id;
  tg: { id: number; username: string | null; firstName: string; lastName: string };
  avatar: string | null;        // what everyone sees: my own photo, or Telegram's
  name: string;                 // what everyone sees: my nick, else the short name (first name + surname initial), or the Telegram name for guests
  nick: string | null;
  photo: { telegram: boolean /* "Photo from Telegram" */; tg: string | null; own: string | null };
  student: StudentProfile | null; // null = guest
  msOnly?: boolean;             // the creator's staff (kbtu.admin staff-ok): Microsoft and the policy, no student ID
  msPending?: { first: string; last: string; email: string; prefill?: { studentId: string } | null } | null; // signed in with Microsoft, the student ID still to type (prefill: an organizers' check-in list has it)
  /** what organisations' lists have about me (the phone's middle digits hidden): "is this you?" on Profile, saved only on my yes */
  claims?: Claim[];
  consentNow?: string; // GET /api/me only: the policy version in force
  consentAccepted?: boolean; // this account accepted the policy in force
  logins?: { telegram: boolean; apple: boolean }; // GET /api/me outside Telegram: which sign-ins reach this account (logic/apple.py)
  board?: boolean;     // GET /api/me only: the policy's section 12 is in force for me (the assistant, the event questions; the server's BOARD switch)
  forumPlus?: boolean; // FORUM_PLUS: private answers and the answer guarantee
  forumTags?: boolean; // FORUM_TAGS: posts carry a topic (ForumTag), the feed filters by it
  forumMc?: boolean; // FORUM_MC: the Minecraft server's place in the Forum (screens/forum/Smp): builds with their coordinates
  friendWrite?: true;  // GET /api/me only: Write on a friend's profile is on (`admin friend-write`)
  forumClubs?: OrgRef[]; // GET /api/me only: the clubs I may write as in the Forum; absent: none
  forumChannel?: boolean; // GET /api/me only: the forum channel is on (FORUM_CHANNEL): the Forum tab
  memberList?: boolean; // GET /api/me only: this deployment confirms people against the organiser's list by an e-mail code
  mcOrg?: Id | null; // configured SMP organizer, no application data in the persisted profile
  off?: Area[];        // GET /api/me only: the areas this deployment switched off (the server's ENABLE_*=0); absent: none
  subjects?: boolean;  // GET /api/me only: the subjects' cards are on (SUBJECTS_FILE): the Forum tab's row, the timetable's way in
  teams?: { consent: boolean };   // GET /api/me only: my own consent to team events (server evteams.CONSENT)
  kriVoice?: boolean;  // GET /api/me only: the assistant's mic is here (the server has speech-to-text); my own yes to it (server assistant.VOICE_YES); absent: no mic
  timetablePhoto?: boolean; // GET /api/me only: the timetable can come from a picture (TIMETABLE_PHOTO); my own yes to it (server timetable_photo.PHOTO_YES); absent: off
  kriDislike?: boolean | null; // GET /api/me only: my choice for the assistant's 👎 (server assistant.DISLIKE_YES): send its words, only rate, null: not asked
  kriGoogle?: boolean; // GET /api/me only: Google may answer my assistant first (key, switch, my policy); my own yes to it (server assistant.GOOGLE_YES); absent: never
  reports?: { consent: boolean; legacy?: boolean }; // GET /api/me only: my report consent, including an older consent I can still withdraw
  support?: (PersonRef & { username: string })[]; // GET /api/me: "Support & ideas": the creator, then the main admin
  terms?: boolean;     // GET /api/me only, in the iPhone app: the Terms wait for my yes before a first post (server apple.terms_due)
  donate?: string;     // GET /api/me only: the creator's Kaspi number for "Support the app" (DONATE_PHONE); absent: no row
  tgComment?: boolean; // GET /api/me only: a comment of mine the bot deleted in the channel's Telegram group waits for me
  msMove?: { name: string; mail: string; token: string; join: boolean /* the iPhone app: my Apple sign-in joins it, its Telegram stays */; apple: boolean /* it was made on an iPhone and has no Telegram: only that phone links one, this screen says how */ } | null; // signed in with Microsoft here, its KBTU account on another Telegram: the rebind screen (whose, a masked mail, the offer's one-time token)
  relink?: boolean; // typed in before Oct 20 (no Microsoft): signed out until Microsoft confirms that row
  role: PlatformRole;
  canDm: boolean;               // the bot may write (Telegram's "allow messages", or the chat opened)
  notify: { via: 'app' | 'telegram'; app: boolean }; // one channel for my notifications (server push.py): my pick; app: a live app token of mine
  founder: boolean;
  mark?: 'idea' | null;
  no: number | null;            // the card number: the order of first KBTU sign-in, the Creator's 0; null for guests
  // students my links brought (signed in with KBTU), my shared links' opens (once per opener per link per day), my badge's code for the link
  referrals: { count: number; opens: number; code: string } | null;
  qr: string | null;            // my badge QR, "<id>_<code>": a random code, so nobody can make up another's; null for guests
  wallet?: string;              // my badge as an Apple Wallet pass (server/kbtu/wallet.py): its link; absent: off
  oversee: boolean;             // DMP staff: the registry in Studio with DMP picked
  checkin?: MyCheckin | null;   // my running check-in: the capsule
  appeals?: true; // an old appeal of mine to the Student Government is still kept
  ask?: { consent: boolean; staff: boolean };  // the help desk (KRI's "Ask a person", ASK) is on for me; its own consent; its queue mine
  library?: { consent: boolean; legacy?: boolean };              // library seats are on for me (LIBRARY); agreed to its own consent (server library.CONSENT)
  recap?: true;                 // the semester recap is open to me (server logic/recap.py; `admin recap on`)
  gpaquest?: true;              // GPA Quest's entries are mine (server ENABLE_GPAQUEST + GPAQUEST_TESTERS): absent, none
  gqSignin?: true;              // its sign-in is on for me (server ENABLE_GPAQUEST_SIGNIN, logic/gpaquest.py): the frame may get a pass
  gqNotices?: true;             // its notices may reach me (server ENABLE_GPAQUEST_NOTICES): Settings shows their switches
  signins?: { id: string; name: string; old?: true }[]; // the apps I signed in to with the app (server oidc.signed_in), GPA Quest too: Settings takes each back
  gqConsent?: boolean;          // my yes to that sign-in is kept: true to today's words, false to older ones (asked again); Settings takes it back, whatever is switched on
  outsideEvents?: boolean;      // an event outside KBTU is published: Settings shows their switch
  psych?: boolean;              // booking KBTU's psychologist in the app is on for me (server bookings.py, PSYCH)
  vol?: VolMe;                  // GET /api/me only: the volunteers ledger's club (server logic/vol.py, VOLUNTEERS); absent: nothing of it for me
  inChannel?: boolean;          // in the app's Telegram channel / topics group (server logic/appchats.py): Profile hides their rows
  inGroup?: boolean;
  inForum?: boolean;            // in the Forum's Telegram channel
  // an ask to come into one of them is due (server appchats.asks; absent: none, and always while `admin join` is off).
  // look: a, a card in the page's flow; b, a sheet. ask: on the Afisha; forum: on the Forum tab, notice: with the phone's notices
  join?: { look: 'a' | 'b'; ask?: 'channel' | 'group'; forum?: true; notice?: true };
  joinOffer?: true;             // the post-signup offer is enabled on this server
  chessInvites?: number;
  game?: { game: Room['game']; id: Id } | null; // a game I'm still in (server rooms.mine): the launch opens it again
  androidApp?: boolean; // opened the installed Android app (Google Play) in the last 90 days: no install row, no tester sheet
  bigScreen?: 'pair' | null; // Profile's check-in row: who runs events, or holds a handed-over door
  bio: string;
  showcase: string[];
  settings: Settings;
  memberships: Membership[];
  office?: OrgRef | null;       // an office I'm in, before my KBTU sign-in (no memberships yet): for its one greeting
  dmpHi?: OrgRef | null;        // on DMP's list (server kbtu.admin dmp), not signed in, not greeted yet: its hello, then Microsoft
  counters: { tickets: number; unreadBroadcasts: number; friendRequests: number; inbox: number /* staff: everything waiting in Admin → Inbox (server logic/inbox.py) */ };
  /** The badge I show: a club's (an official club I'm in), 'sower' (the creator's own), an archived look (the
   *  creator's alone), null: the KBTU one. Badges as skins; never picked, a new club's comes by itself. */
  skin: Id | 'sower' | Archived | null;
  /** The archived looks I may wear: all for the creator, else those granted me (server badges.granted, admin look-grant). */
  looks?: Archived[];
  /** The frame over my photo on the lanyard (public/frames/<id>.svg), apart from the lanyard; null: none. */
  frame: string | null;
  /** "Delete my account" asked: when it goes (a week later); null: not asked, or changed my mind. */
  deleteAt: Ts | null;
  city: { name: string; hidden: boolean } | null;  // from the club's roster; hidden: off my profile
  /** the clubs' rosters: welcome = listed under my Telegram username, Microsoft sign-in still to do (clubs and
   *  positions only); joined = just joined (a toast, then rosterSeen); ask = listed under another name */
  roster: { welcome?: RosterSpot[]; joined?: { org: OrgRef; title: string | null }[]; ask?: (RosterSpot & { id: Id; dept: string | null })[] } | null;
  unlocked: { code: string; level: number }[]; // new achievement levels the app hasn't celebrated yet (the unlock moment)
}

type RegStatus = 'hold' | 'going' | 'waitlist' | 'cancelled';

export interface MyRegistration {
  status: RegStatus;
  cancelReason: 'self' | 'hold_expired' | 'receipt_rejected' | 'removed' | null;
  ticketCode: string | null;
  holdUntil: Ts | null;
  checkedInAt: Ts | null;
  receipt: 'none' | 'accepted' | 'rejected';
  receiptFlags?: string[];      // why my receipt looks wrong, until the organizer looks at it: another file may replace it
  free?: boolean;               // one of a paid event's free seats for 1st-year students
  rating?: number | null;       // came: my rating after the event
  ratingDismissed?: boolean;   // the in-app prompt was dismissed for this event
  ics?: string | null;          // going: the signed calendar file's path
  note?: string | null;         // "Can't make it": why (a club meeting asks)
}

/** A co-host invite waiting for my club's answer (its Vice+, Studio's To do): the host's event as it stands */
/** `channel`: our name goes on the host's @KBTUevents post (we are official, the host an initiative; collab-review S3) */
export interface CohostInvite { event: { id: Id; title: string; startsAt: Ts; place: string; status: EventCard['status']; description: string; price: number | null; cover: EventCard['cover'] };
  host: OrgRef; at: Ts; channel: boolean }
/** an event's temporary door helper (server logic/crew.py): `scan` the scanner only, `door` the whole door; `org` the club that gave it */
export type CrewKind = 'scan' | 'door';
export interface CrewMember { person: PersonRef; kind: CrewKind; org: Id }

/** a club's report after its event (server logic/evreports.py, REPORTS=1), for the club's people with the "reports" right */
export type ReportMark = 'present' | 'late' | 'absent' | 'excused';
export interface ReportLogEntry { event: Id; org: Id; title: string; club: string; date: Ts; status: ReportMark; comment: string }
export interface ReportPerson { person: PersonRef; fullName: string; depts: Id[]; team: boolean /* false: left the club since, marked */; status: ReportMark | null; comment: string; consent: boolean /* agreed to be marked */ }
export type ReportMarkPatch = Partial<Pick<ReportPerson, 'status' | 'comment'>>;
export interface EventReport {
  depts: { id: Id; name: string; color: string }[]; // the club's departments
  dept: Id | null; guests: number | null; note: string;
  signed: number; came: number; // what the app knows: going, checked in
  filledBy: PersonRef | null; filledAt: Ts | null; editedBy: PersonRef | null; editedAt: Ts | null;
  people: ReportPerson[]; // the club's team, and anyone marked who has left it
}
export type ReportPatch = Partial<Pick<EventReport, 'dept' | 'guests' | 'note'>>;

/** An event held outside KBTU as the app's admin runs it (server logic/outside.py); `timed` false: only its day is known. */
export interface OutsideEvent {
  id: Id; title: string; description: string; startsAt: Ts; endsAt: Ts | null; timed: boolean; place: string;
  url: string; leadsTo: string /* the registration's site, for people */; cover: Media | null; emoji: string; color: string;
  status: 'draft' | 'published' | 'dropped'; source: string; over: boolean;
  views: number /* opened, once a person a day */; going: number;
}
export type OutsidePatch = { status?: OutsideEvent['status']; title?: string; description?: string; place?: string; url?: string;
  date?: string; start?: string; endDate?: string; end?: string; coverId?: Id | null };

export interface EventCard {
  teamsConsent?: boolean; // a team event's sign-up only: my teams consent after it (server evteams.signup)
  /** the other languages (ai.py), applied by api/client.ts; `orig`: the text as typed */
  i18n?: Partial<Record<'ru' | 'kk' | 'en', { title?: string; description?: string }>>; orig?: Record<string, string>;
  id: Id;
  org: OrgRef;
  coHost?: OrgRef | null;       // a club of the app hosting it with `org` ("Crystal × JCC"): once its Vice+ said yes
  status: 'draft' | 'published' | 'cancelled';
  title: string;
  startsAt: Ts;
  endsAt: Ts | null;
  publishedAt?: Ts | null;      // when it went out: News shows a new event of my clubs and follows as a card
  place: string;
  placeUrl: string | null;      // 2GIS link for off-campus places
  online: boolean;              // an online event: no place, the word "Online" in the reader's language
  onlineUrl: string | null;     // its meeting link (server-checked https; any host when typed by hand, so its host is shown)
  cover: Media | null;          // photo or poster; null → emoji + colour
  video?: Video | null;         // a short vertical video the Feed plays (ready ones only; the editor also sees one being compressed)
  slides: Media[];              // photos after the cover, swiped sideways
  emoji: string | null;
  color: string | null;
  tint: string;                 // sheet tint
  seats: number | null;         // null = no limit
  taken: number;                // hold + going
  visibility?: 'public' | 'members' | 'leaders'; // members: the club's team only; leaders: DMP's meeting of club leaders
  leadersFrom?: 'president' | 'vice' | 'head' | null; // a leaders meeting: the lowest role invited
  meeting?: boolean;            // a club meeting: team-only, the whole club or one tag expected to answer and come
  firstYear: boolean;
  school?: string;              // a school's own event: its slug; only that school's students see it (server seats.school_ok)
  needsPhone?: boolean;         // sign-up asks for the phone if none is kept
  form?: Question[] | null;     // the event's own questions at sign-up, answered in the same tap
  santa?: { drawn: boolean; budget?: number }; // Secret Santa is on (server santa.py): sign-up asks a wishlist; drawn: sign-up is closed; budget: the gift's, tenge (the deadline is regUntil)
  externalUrl: string | null;
  guestHost?: string | null;    // a partner's event: "With <host>", the link out instead of tickets
  price: number | null;
  regUntil?: Ts | null;         // registration closes; null = open until the start
  doorAt?: Ts | null;           // check-in opens: at T-30 by itself, earlier when the President or a Vice opened it
  lateSignup?: boolean;         // sign-up stays open from the start until the end (free, uncapped, public)
  guestList: boolean;            // tickets come from the imported guest list
  ageCheck: boolean;             // the door records whether a guest is 18+
  freeFirst?: number | null;    // a paid event: how many 1st-year students come free (the first to register)
  freeLeft?: number | null;     // ... of them still free
  my: MyRegistration | null;
  saved: boolean;
  friends: PersonRef[];         // friends going, privacy-filtered; empty for guests
  questions?: number;           // Studio, the club's Head+: students' comments since the club last answered
  toCheck?: number;             // Studio, the club's Head+: receipts that look wrong and nobody looked at yet
  savedBy?: number;             // Studio, the club's Head+: how many saved it ("Save" with a purpose)
  needsVolunteers?: number | null;  // how many volunteers it asks for; null: none
  volunteersAsked?: number;     // Studio, the organizers: applications waiting for an answer
  fromPost?: string;            // Studio, the club's Head+: a draft found in the club's channel (server autoev.py), its post's link
  /** A draft, in Studio and its editor: mine (I made it: a member's own stays theirs to edit until approved), askedAt:
   *  sent to the club's President and Vices and waiting, reason: why it came back. */
  review?: { mine: boolean; askedAt: number | null; reason: ReviewReason | null };
  teamMin?: number;             // a team event (server evteams.py): its teams' size; left out: not one
  teamMax?: number;
  teamCap?: number | null;      // at most this many teams; null: no cap
}

/** A team of a team event (server evteams.py): its people in the order they came, the first the captain; the invite
 *  token to the captain alone */
export interface EventTeam { id: Id; name: string; open: boolean; captain: Id | null; members: PersonRef[]; token?: string }
/** The event sheet's part: the sizes for everyone, my team once I'm in one; count: the organizers' */
/** want: on a paid seat on hold, the team its invite link was for (joined once the receipt is in; null: gone since);
 *  missed: paid by a link whose team had no room left by then */
export interface EventTeams { min: number; max: number; cap: number | null; locked: boolean; team: EventTeam | null; count?: number; want?: string | null; missed?: boolean }
/** The organizer's teams screen: every team, then those with none yet (sign-up order); placed/left: after Form teams */
/** unchecked: paid players whose receipt nobody checked yet (Form teams waits for them) */
export interface TeamsBoard { min: number; max: number; cap: number | null; unchecked: Id[]; locked: boolean; teams: EventTeam[]; solo: (PersonRef & { consent: boolean; off?: boolean /* withdrew it: never reminded */ })[]; placed?: number; left?: number; noConsent?: number; regShut?: boolean; paid?: boolean } // regShut: sign-up closed, Form teams fills every short team
/** What an invite link opens to: the team's name, its captain and how many it has, never the other members */
export interface TeamInvite { event: Id; title: string; team: { name: string; captain: PersonRef | null; count: number }; min: number; max: number; room: boolean; mine: boolean; locked: boolean; paid: boolean }
/** The sign-up's choice on a team event: make one, join by its link; left out: "I have no team" */
export type TeamPick = { create: string } | { join: string };

export interface EventStanding {
  team_id: Id; name: string; played: number; won: number; drawn: number; lost: number;
  scored: number; conceded: number; diff: number; points: number; advance: boolean;
}
export interface MatchScore { home_score: number; away_score: number }
export interface EventMatch { id: Id; group_id: Id; home: Id; away: Id; home_score: number | null; away_score: number | null; played_at: Ts | null }
export interface EventGroup { id: Id; name: string; position: number; advance: number; standings: EventStanding[]; matches: EventMatch[] }
export interface EventGroups { groups: EventGroup[] }

export type BracketSeed = 'random' | Id[];
export interface BracketMatch {
  id: Id; stage: 'upper' | 'lower' | 'final'; round: number; slot: number;
  home: Id | null; away: Id | null; home_score: number | null; away_score: number | null; played_at: Ts | null;
  next_win: Id | null; next_lose: Id | null; winner: Id | null;
  status: 'pending' | 'ready' | 'bye' | 'empty' | 'played';
}
interface BracketRound { round: number; matches: BracketMatch[] }
export interface EventBracket {
  upper: BracketRound[]; lower: BracketRound[]; final: BracketRound[];
  teams: { id: Id; name: string }[]; winner: Id | null;
}

/** An event's one document (server organizing.put_doc): the PDF's pages rendered to pictures; title null: "Rules". */
interface EventDoc { title: string | null; pages: Media[] }

export interface EventFull extends EventCard {
  description: string;
  /** volunteers: `mine` my application's state; `asked` (organizers only) how many wait */
  volunteers?: { need: number; senior: boolean; taken: number; mine: 'asked' | 'yes' | 'no' | null; asked?: number } | null;
  teams?: EventTeams | null;    // a team event (server evteams.py)
  santaN?: number;              // Secret Santa, the organizers: how many play (never who gives to whom)
  /** Secret Santa before the draw, the organizers: who is in, who of the club not yet (names only, never a wishlist);
   *  remind: how many "Remind those not in yet" would reach now; remindAt: when the button works again (null: now) */
  santaTeam?: { in: PersonRef[]; out: PersonRef[]; remind: number; remindAt: Ts | null };
  santaTold?: number;           // santa.start's answer: how many of the team the invite went to (0: they had it within a day, not repeated)
  /** Secret Santa, mine while I'm going: my wishlist; after the draw `to`, my person and their wishlist (null: they left), and `chat` */
  mySanta?: { wish: string; to?: { person: PersonRef; wish: string } | null; chat?: boolean }; // chat: the pair's chat is on (false: a ring under four, or someone left it)
  chat?: string | null;         // the event's Telegram group (join by request): for those going, volunteers, the team
  chatLinked?: boolean | null;  // the organizers: a group is linked
  meetingTag?: Id | null;       // "for whom" on a team-only event: one of the club's tags; null = the whole team
  forBoard?: boolean;           // "for whom": the club's board (Head+, from roles), instead of a tag
  crew?: CrewMember[] | null;   // the door helpers, for the running clubs' Presidents and Vices (null for the rest)
  myCrew?: CrewKind | null;     // I help at this event's door
  payToName: string | null;
  payPhone: string | null;
  lentFull?: boolean;           // the creator from Admin on a club's event he made: its President's editor (server core.full)
  memo?: MemoAsks | null;       // the club's Head+: what this event asks DMP for in the weekly memo
  cohost?: { org: OrgRef; status: 'pending' | 'accepted' | 'declined' } | null;  // the host's Head+: the invited club
  badgeName: string | null;
  photos: AlbumPhoto[];          // the guests' album (students only), oldest first by when each was taken (EXIF), else uploaded
  wideVideo?: Video | null;      // a horizontal muted clip behind the sheet
  doc?: EventDoc | null;         // its rules (a PDF the club attached), as its pages' pictures
  canAddPhotos: boolean;        // came (checked in) or the team, from the start, room left
  updates: EventUpdate[];       // the organizer's updates, newest first (pinned under the title)
  comments: number;             // questions and comments under the event
  commentsOn: boolean;
  discuss: string | null;       // its channel post's comments in Telegram, where the talk goes when there is one
  myRating: number | null;      // 1..5, my one-tap rating after the event
  canRate: boolean;             // checked in, the event is over, within 7 days
  ratings: RatingSummary | null; // the club's Head+ only: anonymous
}

/** How attendees rated an event (Head+ only, anonymous): average, counts for 1..5, comments without names. */
interface RatingSummary { avg: number | null; count: number; dist: number[]; comments: { score: number; body: string; at: Ts }[] }

/** An organizer's update on an event (Head+ post it; the bot only says there is one). */
export interface EventUpdate { id: Id; body: string; at: Ts; canDelete: boolean }

/** What the Studio editor sends (create or edit). */
/** Casting: a club's recruitment round. Departments are the club's tags; up to six questions of its own. */
export type RoundKind = 'short' | 'long' | 'one' | 'many' | 'link';
export interface RoundQuestion { id?: Id; kind: RoundKind; text: string; options?: string[] | null; required: boolean; tagId?: Id | null }
interface RoundDepartment { tagId: Id; name?: string; color?: string; about: string; places?: number | null }
export interface RoundInput { title: string; picks: number; closesAt: Ts; resultsBy?: Ts | null; declineText?: string;
  /** the club's own "what's next" (≤ 300): auditions in person, dates, place; shown under the student's steps */
  nextText?: string; /** the group's invite (https://t.me/... only), shown in the app to the accepted */ groupLink?: string | null;
  departments: RoundDepartment[]; questions: RoundQuestion[] }
export type AppStage = 'new' | 'maybe' | 'next' | 'yes' | 'no';
/** The live round as I see it: a student its form and my application ('sent' until the results, then yes or no); the
 *  casting team its counts by stage too. */
export interface Round { id: Id; title: string; picks: number; closesAt: Ts; resultsBy: Ts | null; open: boolean; status: 'open' | 'closed' | 'done';
  nextText: string; interviews: boolean /* slots or a next-steps text: the student's steps show the audition */;
  departments: (RoundDepartment & { name: string; color: string })[]; questions: (RoundQuestion & { id: Id })[];
  mine: { departments: Id[]; answers: Record<string, string | string[]>; stage: 'sent' | 'yes' | 'no'; invited: boolean; canBook?: boolean;
    slot: { id: Id; startsAt: Ts; minutes: number; place: string } | null } | null;
  team?: boolean; counts?: Partial<Record<AppStage, number>>; declineText?: string; groupLink?: string | null /* the team, and me once accepted */ }
/** One application as the casting team sees it: the profile, picks and answers, the team's votes, and what only the app knows. */
export interface RoundApp { id: Id; person: PersonRef; fullName: string; course: number | null; school: string | null; email: string | null; username: string | null;
  departments: Id[]; answers: Record<string, string | string[]>; stage: AppStage; takenTag: Id | null; at: Ts; source: string | null;
  votes: { by: string; mine: boolean; verdict: 'no' | 'maybe' | 'next'; stars: number | null; note: string }[];
  came: number; lastEvent: string | null; friends: number; before: boolean; since: Ts;
  invited: boolean; slot: { id: Id; startsAt: Ts; minutes: number; place: string } | null; showed: boolean | null /* came to the interview */;
  sent: boolean /* their result went out: it stands */; notes?: MarkNote[] }
/** An interview time: the team sees who booked it; an invited applicant the ones with room, and theirs (`mine`). */
export interface RoundSlot { id: Id; startsAt: Ts; minutes: number; capacity: number; place: string; left: number; mine?: boolean;
  people?: { appId: Id; person: PersonRef; fullName: string; showed: boolean | null }[];
  /** the team, from two hours before the window until its end: its "come over" went to `tried` (Telegram took `told`,
   *  `waiting` still queued, the rest failed: no DMs, blocked), would reach `left` more */
  call?: { told: number; waiting: number; tried: number; left: number; opensAt?: number } }

/** What a club asks DMP for in its weekly memo (the server writes DMP's template from it).
 *  Every request is optional; dates are the form's 'YYYY-MM-DD', times 'HH:MM'. */
export type MemoSide = 'tole' | 'kazybek' | 'abylai' | 'turgut' | 'karimov';  // KBTU's entrances; the last two the dorm's gates
interface MemoSlot { date?: string; from?: string; to?: string }
export interface MemoAsks {
  /** a KBTU room (the event's place) or the dorm; more date/time slots besides the event's own */
  room?: { any?: boolean; projector?: boolean; board?: boolean; capacity?: number | null; dorm?: boolean; dormPlace?: string; slots?: MemoSlot[] };
  guests?: { side?: MemoSide; list?: string };          // one guest a line: "Name Surname, university or company"
  provide?: { jbl?: boolean; tables?: number | null; chairs?: number | null; mixer?: boolean; cooler?: number | null; other?: string };
  /** dates: several days (often 10-15 weekdays) with one time range; an older `date` reads as [date] */
  promo?: { place?: string; date?: string; dates?: string[]; from?: string; to?: string; extras?: string };
  gear?: { items?: string; outDate?: string; outTime?: string; inDate?: string; inTime?: string; location?: string; side?: MemoSide };
  print?: { items?: { name?: string; count?: number; format?: string; bw?: boolean; note?: string; density?: 0 | 1 | 2 }[] };
  film?: { date?: string; from?: string; to?: string; note?: string };   // the KBTU studio
}
interface MemoEvent { id: Id; title: string; startsAt: Ts; draft: boolean; sentAt?: Ts; sentBy?: string | null }
/** The week's memo, signed by me (the "memo" right): the text for Outlook (to `to`), the events in it, later ones (in it
 *  with `later`), those already sent, next week's asking for nothing; who opened it last; my signature's parts. */
export interface MemoDraft { to: string; subject: string; text: string; from: Ts; until: Ts; print: { to: string; subject: string; text: string } | null /* the Publishing Center's own letter */;
  guests: boolean; events: MemoEvent[]; later: MemoEvent[]; sent: MemoEvent[]; without: MemoEvent[]; canEdit: boolean;
  opened: { at: Ts; by: string | null } | null;
  sign: { name: string; nameEn: string; kk: string; ru: string; en: string; fixed: boolean };
  signFrom: string /* the signature's first line: items go in before it */ }
export interface MemoSign { nameEn: string; kk: string; ru: string; en: string }

/** an announcement that came in all three languages: the other two as the club wrote them (the fill's, server organizing._own_tr) */
export type OwnTr = { lang: 'ru' | 'kk' | 'en' } & Partial<Record<'ru' | 'kk' | 'en', { title: string; description: string }>>;
export interface EventInput {
  tr?: OwnTr;
  title: string;
  description: string;
  startsAt: Ts;
  endsAt: Ts | null;
  place: string;
  placeUrl: string | null;
  online?: boolean;            // on: the place is cleared; left out: kept
  onlineUrl?: string | null;   // its meeting link, https; null: none yet
  emoji: string;
  color: string;
  seats: number | null;        // capacity, always chosen: a number, or null for no limit (the server refuses it left out)
  regUntil?: Ts | null;        // registration closes (at most the start); null or left out = open until the start
  lateSignup?: boolean;        // open until the end instead (free, uncapped, public only); left out = off
  firstYear: boolean;
  schoolOnly?: boolean;        // only the host school's students see it (a school's own org alone); left out: kept
  needsPhone?: boolean;        // sign-up asks for the phone if none is kept
  santa?: boolean;             // Secret Santa: sign-up asks a wishlist, the organizer draws; left out: kept
  form?: Question[] | null;    // the questions at sign-up; left out: kept; [] or null: none
  volunteers?: number | null;  // how many volunteers it needs; null: none
  volunteersSenior?: boolean;  // not year 1
  teamMin?: number | null;     // a team event: both 2..10, min <= max; both null: off; left out: kept
  teamMax?: number | null;
  teamCap?: number | null;     // at most this many teams (2..500); null: no cap; a paid one needs seats <= cap x max
  visibility?: 'public' | 'members' | 'leaders';  // left out: kept as it is; leaders only from an oversight org
  meeting?: boolean;           // a club meeting: only team-only, no seats, no price
  meetingTag?: Id | null; forBoard?: boolean;
  guestHost?: string | null;   // a partner's event: the outside host; null turns it off, left out keeps it
  externalUrl?: string | null; // with guestHost: where people sign up (https)
  leadersFrom?: 'president' | 'vice' | 'head';
  /** A photo from uploadPhoto; null removes the photo; left out keeps whatever the event has. */
  coverId?: Id | null;
  /** A video from uploadVideo, like coverId. */
  videoId?: Id | null;
  /** The sheet's horizontal background clip (uploadVideo with wide). */
  wideVideoId?: Id | null;
  /** Photos after the cover, in order (at most 9); absent keeps them. */
  slideIds?: Id[];
  /** The cover's focus, [x, y] from 0 to 1; null = the middle; left out keeps it. */
  coverFocus?: [number, number] | null;
  /** A format's own crop ({focus}) or its own photo ({id, focus}) over the cover; a format's null: back to the cover;
   *  left out keeps them. */
  coverFormats?: Partial<Record<CoverFormat, { id?: Id | null; focus?: [number, number] | null } | null>>;
  /** Paid: tenge, null = free; with the name on the Kaspi receipt and the Kaspi phone. Only an official club's
   *  Vice+ send these, and they are fixed once someone has paid; left out keeps them. */
  price?: number | null;
  payToName?: string | null;
  payPhone?: string | null;
  freeFirst?: number | null;
  /** For the weekly memo to DMP; null clears it, left out keeps it. */
  memo?: MemoAsks | null;
}

/** One registration as the organizer sees it (full name for organizers). */
/** An event's own question at sign-up (server clean_questions): text, or a choice of 2-8 options. */
export interface Question { label: string; kind: 'text' | 'choice'; options?: string[]; required: boolean }
export interface Attendee { answers?: { q: string; a: string }[] | null; person: PersonRef; by?: PersonRef | null /* who brought them (a member): their link or "Bring a friend" */; byCame?: boolean /* came, checked in by someone else than who brought them */; fullName: string; status: RegStatus; checkedInAt: Ts | null; walkIn: boolean; manual: boolean; at: Ts; free?: boolean; receipt?: AttendeeReceipt | null; previousReceipts?: AttendeeReceipt[] }
/** A paid event's receipt as the organizer sees it: what OCR read off it (null: not read), `flags` from the
 *  server's checks ('duplicate' the same file or receipt number came before, 'amount_short', 'recipient_mismatch',
 *  'too_early' older than the event, 'unreadable'); `reviewed` by the app (`auto`) or an organizer. Flagged ones first. */
/** why the organizer rejected a receipt; the bot names it to the student (server seats.REJECT_WHY) */
export type RejectWhy = 'short' | 'other_event' | 'used' | 'unclear';
export interface AttendeeReceipt {
  id: Id; flags: string[]; reviewed: boolean; auto: boolean; at: Ts;
  amount?: number | null; no?: string | null; sender?: string | null; recipient?: string | null; paidAt?: Ts | null;
}
/** The door list for check-in by name (Member+, short names only): going people, the ones still to come first.
 *  `manual` = checked in by hand (no QR). */
/** a row of the organizers' list at the door (server guests.door_list): by name, not in the app; walkIn: added at the door */
export interface ListGuest { key: string; name: string; adult: boolean | null; came: boolean; at?: Ts | null; team?: string | null; walkIn?: boolean; theirs?: boolean /* their own scan, or (this phone only) another helper let them in: nothing of mine to undo */ }
/** what a guest list does (server guests.load), the same for its preview: rows kept, in the app already, by name on the list,
 *  repeated rows skipped, bad rows (1-based, why), app seats the first list ends, old list rows a corrected file drops */
export interface GuestListResult { rows: number; inApp: number; onList: number; dupes: number; bad: { row: number; why: 'name' | 'student_id' | 'adult' | 'username' | 'long'; value: string }[]; badCount: number; dropped: number; removed: number }
export interface DoorPerson { person: DoorRef; checkedInAt: Ts | null; walkIn: boolean; manual: boolean; adult?: boolean | null; team?: string | null }
/** An application to join, as the club's Vice+ see it: enough to write to the person first. */
/** Someone in a club, as its own team sees them (full names and @usernames inside the team). */
export interface TeamMember {
  person: PersonRef; fullName: string; username: string | null; role: OrgRole; joinedAt: Ts;
  quiet?: boolean;              // Vice+: 60 days without a check-in
  roleId?: Id | null; title?: string | null; titleKk?: string | null; titleEn?: string | null; titleColor?: string | null; // the club's own role
  tags?: Id[];                  // the club's tags on them
  depts?: Id[];                 // their departments: those of the tags marked department (a person may be in several)
  probation?: boolean; // for the club's Head+ and the person
  brought?: number;    // Head+: came by their link to the club's events in 60 days
}

/** Team 2.0: the club's own roles (a name on a level), tags, and for Vice+ the open removal requests and bans. */
export type ClubLevel = 'member' | 'head' | 'vice';
export interface ClubRole { id: Id; name: string; nameKk?: string | null; nameEn?: string | null; src?: 'ru' | 'kk' | 'en'; hand?: string[]; translating?: boolean; color: string; level: ClubLevel; rights: Right[]; count: number; fixed?: boolean /* Vice, Head: official */ }  // level: its highest right's
export interface ClubTag { id: Id; name: string; color: string; count: number; department?: boolean } // department: one per person
export interface RemovalRequest { id: Id; person: PersonRef; fullName: string; by: PersonRef | null; ban: boolean; note: string; at: Ts; canDecide: boolean }
interface ClubBan { person: PersonRef; fullName: string; at: Ts }
export interface TeamSetup { roles: ClubRole[]; tags: ClubTag[]; myDepts?: Id[]; inDept?: boolean; removals?: RemovalRequest[]; inGroup?: { person: PersonRef; fullName: string }[] /* out of the club, still in its Telegram group */; bans?: ClubBan[]; teamLink?: { expiresAt: Ts } | null }
/** One person in Team, only what is sent: a level or a club role (Vice+), tags (Head+), probation (on: Head+, off: Vice+). */
export interface MemberPatch { role?: OrgRole; roleId?: Id | null; tags?: Id[]; addDept?: Id; dropDept?: Id; probation?: boolean;
  undo?: true; // my last role change within ten minutes; optional role + roleId must match its recorded previous role
}

export interface JoinRequest { id: Id; person: PersonRef; fullName: string; course: number | null; school: string | null; username: string | null; createdAt: Ts;
  answers?: { q: string; a: string | string[] }[]; notes?: MarkNote[] } // to the club's questions, each with the question's text as it was
/** A club's word on a member (server logic/marks.py): qualities from a fixed list, no free text. */
export const QUALITIES = ['responsible', 'punctual', 'teamwork', 'initiative', 'organised', 'creative', 'people', 'languages'] as const;
export type Quality = (typeof QUALITIES)[number];
/** what an applicant's other clubs note, with the application: the club's word, never who marked */
export interface MarkNote { org: Id; club: string; marks: Quality[] }
/** a mark my club gave me: I may hide it (shown to nobody else then) */
export interface MyMark { org: OrgRef; quality: Quality; hidden: boolean }
/** mine, and my answer to showing them to clubs I apply to (server marks.CONSENT): null = never asked */
export interface MyMarks { marks: MyMark[]; shown: boolean | null }

/** Door scanner answer: a ticket or a badge QR. `walkIn` = registered at the door by their badge,
 *  `late` = minutes after the start. */
export type CheckinResult =
  | { result: 'ok' | 'already' | 'flagged' | 'ask_org' /* flagged: a receipt nobody checked, not let in yet (its organizer admits after a look); ask_org: the same, said to anyone else */; person: DoorRef; at: Ts; came: number; going: number; walkIn: boolean; late: number; adult?: boolean | null; flagged?: boolean /* a receipt to look at */ }
  | { result: 'cancelled' | 'not_found' | 'not_open' | 'closed' | 'paid' };

export interface ClassItem { weekday: number; begins: string; ends: string; subject: string; kind: string | null; room: string | null; teacher: string | null;
  names?: Partial<Record<'ru' | 'kk' | 'en', string>> | null /* the subject in each language the student's portal pages were in */;
  term?: string /* the term it is for ("2027-spring"); none in a copy the phone kept from before: autumn's */ }

/** A class my picture of the timetable said (GET /api/me/schedule/draft): `check` is what to look at; a day or a time out of view is null */
export type DraftClass = Pick<ClassItem, 'subject' | 'kind' | 'room' | 'teacher'> & { weekday: number | null; begins: string | null; ends: string | null; check: ('day' | 'time' | 'subject' | 'room' | 'teacher')[] };
/** what my pictures of the last day said, joined: the days a Save replaces, the term it is for, the other one it may be for, mine now and my saved week's, the last picture in it */
export interface ScheduleDraft { pictures: number; days: number[]; classes: DraftClass[]; term: string; other: string | null; now: string; saved: string | null; upto: number; reads: number[]; revision: number }

export type TextEntity = [kind: 'bold' | 'italic' | 'underline' | 'strike' | 'spoiler' | 'code' | 'pre' | 'blockquote' | 'text_link' | 'url',
  offset: number, length: number, url?: string | null];

export interface Post {
  id: Id;
  org: OrgRef;
  audience: 'public' | 'clubs';
  title: string;
  body: string;
  titleFmt?: TextEntity[] | null;
  fmt?: TextEntity[] | null;
  tag: string | null;
  photo: Media | null;
  pinned: boolean;
  featured: boolean;
  commentsOn: boolean;
  comments: number;
  reactions: { fire: number; heart: number };
  mine: { fire: boolean; heart: boolean };
  read: boolean;
  createdAt: Ts;
  canDelete: boolean;           // the club's Head+ (or the admin) may take it down
  canEdit: boolean;             // the club's Head+: edit it, pin it
  editedAt: Ts | null;          // the text, label or photo changed after it went out
  /** a post of the club's Telegram channel: Telegram's views and reactions instead of ours, comments
   *  there; `media`: a video plays in Telegram's post widget (News), a file is only linked to; a tap opens the post in Telegram */
  tg?: { url: string; views: number | null; reactions: [string, number][]; media: 'video' | 'file' | null } | null;
  /** where a club's post came from when the server read it off the club's links (feeds.py, mirror.py); null: written in the app */
  sourceKind?: 'telegram' | 'youtube' | 'instagram' | 'tiktok' | null;
  /** a channel's post in the other languages: the channel's own (folded posts, its comments) or our AI's; applied by api/client.ts */
  i18n?: Partial<Record<'ru' | 'kk' | 'en', Partial<Pick<Post, 'title' | 'body' | 'titleFmt' | 'fmt'>>>>;
  orig?: Record<string, string | TextEntity[] | null>;
  /** an offline casting: people just come (no sign-up); its state is computed (lib/posts castingState). A club's page may
   *  hold one its club deleted before the end: no title then, cancelled */
  casting?: Casting | null;
  importantUntil?: Ts | null; // an "Important" post's last day (its end); its club's followers hear of it till then
}
export interface Casting { from: Ts; to: Ts; place: string; cancelled: boolean }

/** The composer's chips (the UI names them per language). Older posts may carry a free-text tag. */
export type PostTag = 'important' | 'recruiting' | 'results' | 'news';
/** A new post (Head+): `clubs` only for broadcast orgs (DMP, KBTU App); the photo is one of my uploads. */
/** Editing a post (its club's Head+): only what is sent changes; who sees it stays. */
export interface PostPatch { title?: string; body?: string; tag?: PostTag | string | null; photoId?: Id | null; pinned?: boolean; casting?: Omit<Casting, 'cancelled'>; importantUntil?: Ts }
export interface PostInput { title: string; body: string; tag: PostTag | null; photoId?: Id | null; audience?: 'public' | 'clubs'; pinned?: boolean; casting?: Omit<Casting, 'cancelled'>; importantUntil?: Ts }

interface AwardLevel { need: number; reached: boolean; rarity: number; events?: number }
export interface Achievement {
  code: string;
  emoji: string;
  secret: boolean;
  count: number;
  level: number;                // 0 = not earned, else 1..levels.length: I, II, ..., the last of 4+ Legend
  levels: AwardLevel[];
  rarity: number;               // share of students with level ≥ 1, 0..1
  parts?: { posts: number; events: number }; // Chief activist, visible only to the medal owner
  season?: string;              // season medals: '2026-fall'
  at?: Ts | null;               // when its current level was reached (null: before the dates were kept)
  now?: number;                 // the streak only: weeks in a row up to this one
  org?: OrgRef | null;          // Club founder only: the club founded (to those who see someone's clubs)
  /** a badge with variants (the initiation's: guest, volunteer, performer): mine, the highest I hold, its medal in `emoji` */
  variant?: string | null;
  variants?: BadgeVariant[];     // all of them, the highest first
}
interface BadgeVariant { code: string; emoji: string; have: boolean; rarity: number }
/** Admin → Badges: a student found, with the badge variants they hold */
export interface BadgeHolder { person: PersonRef; username: string | null; has: GrantItem['code'][] }
/** an award link (Admin → Awards): `max` people (null: no cap) until `until`; who used it, each undoable */
/** Admin → Awards → Show QR: the screen's current code (startapp param), seconds to the next, how many got it there */
export interface BadgeQr { token: string; code: GrantItem['code']; param: string; next: number; until: Ts; got: number }
export interface GrantLink { token: string; code: GrantItem['code']; at: Ts; until: Ts; max: number | null; used: number; people: GrantItem[] }
export interface BadgeSession { id: Id; title: string; at: Ts; done: number }
export interface Badge { eventId: Id; title: string; org: OrgRef; emoji: string; color: string; at: Ts }
export interface Awards { achievements: Achievement[]; badges: Badge[] }

/** Profile card — what the viewer is allowed to see. */
export interface RosterSpot { org: OrgRef; title: string | null; role: OrgRole }
/** "Yes, it's me" on a roster row under another name, for the club's President (or DMP) to confirm */
export interface RosterRequest { id: Id; org: OrgRef; person: PersonRef; name: string; sheetName: string | null; title: string | null; role: OrgRole; dept: string | null }

/** Admin → Inbox (server logic/inbox.py): everything waiting for the staff, by role; hidden: already out of sight,
 *  a person waits for the verdict. `flaws`: the map's open flaws, a count for Admin's quiet bottom row (the admin's). */
type InboxOf<K extends string, D> = { kind: K; key: string; at: Ts; hidden: boolean; data: D };
export type InboxItem = InboxOf<'report', ReportItem> | InboxOf<'capp', ClubApplication> | InboxOf<'opath', OfficialRequest & { org: OrgRef; members: number }> | InboxOf<'fpost', ChannelModPost>
  | InboxOf<'freply', ChannelModReply> | InboxOf<'chat', Chat & { at: Ts }> | InboxOf<'claim', RosterRequest> | InboxOf<'autoev', AutoEvent>;
/** An event found in a club's channel or a group (server autoev.py, groupfind.py): its draft, the post it came from.
 *  org null: found in a group, nobody's yet; its id is the find's own until the admin names the org. */
export interface AutoEvent { id: Id; org: OrgRef | null; title: string; startsAt: Ts; place: string; at: Ts; url: string | null;
  cover: EventCard['cover']; emoji: string; color: string; tint?: string } // cover: the post's picture (server autoev.cover)
/** A decision of the last 30 days: who (by), on what (kind: the audit target's, text), whether Undo still takes it back. */
export interface DoneRow { id: Id; action: string; target: string /* the audit's, 'comment:5' */; kind: string; text: string; by: string | null; mine: boolean; at: Ts; undone: boolean; undo: boolean }
export interface Inbox { items: InboxItem[]; done: DoneRow[]; flaws?: number; santa?: number; penpal?: number; voices?: number } // santa: open Secret Santa chat reports (their own row); voices: unread lines and offers to the creator

/** The birthday card (server logic/bday.py). A signature its owner sees; wish: 1..5, a ready one (lib/i18n/bday w1..w5). */
export interface BdaySign { id?: Id; name: string; photo: string | null; wish: number }
/** A card someone else may sign: day, a day number (lib/time dayNo), only on that day; wish: my own signature; never who else signed. */
export interface BdayCard { id: Id; userId: Id; name: string; photo: string | null; day: number | null; me: boolean; wish: number | null }
/** A chat that greets and has me in it. big: Mondays for the week; grew: my yes was for its other size. */
export interface BdayChat { id: number; title: string; big: boolean; yes: boolean; grew: boolean }
/** My date (MM-DD, no year) and its separate yeses; later: this year's card is over; card: today's or the last one; signed: my
 *  signatures on others' cards, mine to take off. */
export interface BdayMine { date: string | null; friends: boolean; offer: boolean; later: boolean; chats: BdayChat[]; card: { day: number; today: boolean; signs: BdaySign[] } | null;
  signed: (BdaySign & { card: Id })[] }
export interface BdayRun { id: number; title: string; on: boolean }

export interface PersonCard extends PersonRef {
  bday?: BdayCard; // a friend's birthday today, if they let friends know: a card to sign
  forum?: Pick<ForumMe, 'skills' | 'open'>;              // their skills and "open to projects", for those who see the forum
  no: number | null;            // the card number (as Me.no)
  course: number | null;
  master?: boolean; // the course is a master's year
  school: string | null;
  city?: string | null;         // from the club's roster, unless they hid it
  bio: string;
  flame?: number;               // days in a row in the Forum under their own name (as a post's flame)
  attended: number;
  clubs: (Omit<Membership, 'role'> & { role: OrgRole | null /* only to the club's own team */ })[];
  past: { org: OrgRef; role: OrgRole | null; since: Ts; until: Ts }[]; // where they were before, by itself (org_history); role as above
  showcase: Achievement[];
  /** The showcase as picked, in order: achievement codes and badges as `b<eventId>` (only earned ones); empty = never
   *  picked, so the badge shows a default (earned achievements, then badges). */
  shelf: string[];
  awards: Awards;
  friendship: 'none' | 'requested' | 'incoming' | 'friends';
  contactRequest?: Id;        // my pending question from this friend
  contactAllowed?: true;      // this friend answered Yes to my request
  contactGiven?: true;        // I answered Yes to theirs: mine to take back
  cvAvailable?: true;           // only for the recipient of a pending request with a shared CV
  friendsSince: Ts | null;
  going: EventCard[];           // only when friends and they allow it
  invited?: Id[];               // upcoming events I already invited them to ("Bring a friend"), only when friends
  skin?: Id | 'sower' | Archived | null;   // the badge they show (Me.skin)
  frame?: string | null;        // the frame over their photo (Me.frame)
  username?: string | null;     // their Telegram @username, only to their own club's team: "Message on Telegram"
  limited?: boolean;            // a stranger's view (audit M2): no clubs, past roles or event badges
  closed?: boolean;             // they take no friend requests (their setting, or a block either way): no "Add friend"
  blocked?: boolean;            // I blocked them (the card's Unblock)
}

/** A friend, or a person in a friend request, on the Friends page. `fullName`: the full one for friends only, the
 *  short one in a request. `at`: friends since, or when the request was made. `streak`: a friend's current weeks in a
 *  row (0: none; never on a request), `best`: their record. */
export interface FriendRow { person: PersonRef; fullName: string; course: number | null; school: string | null; at: Ts; streak?: number; best?: number;
  cvShared?: true }
type SharedCvSection = 'education' | 'experience' | 'skills' | 'languages';
export interface SharedCv {
  name: string;
  headline: string;
  contacts: string;
  sections: { key: SharedCvSection; items: { title: string; sub: string; description: string }[] }[];
}
/** The app-wide streak board (server logic/medals_board.py `board`): the first 50 by current weeks in a row, then by record;
 *  equals share a `place`. `me`: my place, null when I have no run alive or turned "Show me in the leaderboard" off.
 *  `total`: how many are on it. */
export interface StreakBoard { top: { person: PersonRef; now: number; best: number; place: number }[]; me: { place: number } | null; total: number }
export interface MedalRank { person: PersonRef; levels: number }
/** The Friends page: requests both ways, and the coming events friends go to (only those who let friends see
 *  it; each card's `friends` says who). A quietly declined request of mine stays in `outgoing` for 30 days. */
/** People you may know: both opted in; shared club and mutual friend counts (server logic/pymk.py). mutualNamed: only
 *  with ENABLE_MUTUAL_NAMES, the mutual friends who said yes themselves; the rest of mutualFriends stays a number. */
export interface Suggestion { person: PersonRef; course: number | null; school: string | null; clubs: number; mutualFriends: number; mutualNamed?: PersonRef[] }
/** `suggest`: null while I haven't turned "Suggest me" on (the page offers it), else up to 5 to show. */
export interface Friends { contactRequests?: { id: Id; person: PersonRef }[]; friends: FriendRow[]; incoming: FriendRow[]; outgoing: FriendRow[]; going: EventCard[]; suggest: Suggestion[] | null }
export type Friendship = PersonCard['friendship'];
/** A student found by @username, and where the two of us stand. */
export interface FoundStudent { person: PersonRef; course: number | null; school: string | null; friendship: Friendship; me: boolean; closed?: boolean }
/** The global search's server half (GET /api/search/more, server logic/search.more): people who made themselves
 *  findable (an exact @username; "open to projects" where the find-people forum is open to me), the channel's live posts. */
export interface SearchMore { people: { person: PersonRef; course: number | null; exactHandle?: string }[]; posts: ChannelFeedPost[] }
/** Opening someone's one-time friend link: friends at once, or why not. */
/** someone's invite link r_<code> opened: whose it is, and where we stand ('self': my own) */
export interface LinkCard { person: PersonRef; friendship: Friendship | 'self'; registered: boolean }


/** One application to volunteer, as the organizer sees it: full name and course, like applications to a club. */
export interface VolunteerApp { person: PersonRef; fullName: string; course: number | null; school: string | null; username: string | null;
  note: string; status: 'asked' | 'yes' | 'no'; at: Ts }

// ---- the forum: F1 find people (server logic/forum.py; staff only behind a flag for now)
/** public: in everyone's suggestions (a moderator's yes, or enough people have it) */
export interface Skill { id: Id; name: string; people?: number; public?: boolean }
export interface ForumMe { skills: Skill[]; open: boolean; pings: boolean }
/** A person before any contact: short name, year, skills; never their Telegram */
export interface ForumCard { person: PersonRef; name: string; course: number | null; skills: Skill[] }
interface ForumOffer extends ForumCard { id: Id; status: 'pending' | 'accepted' }
export interface Ask {
  id: Id; kind: 'project' | 'help'; title: string; body: string; skills: Skill[]; createdAt: Ts; expiresAt: Ts; mine: boolean;
  author: ForumCard; matches: number;
  status?: 'live' | 'held' | 'hidden' | 'closed'; why?: string | null; found?: number | null; offers?: ForumOffer[]; // mine
  offered?: 'pending' | 'accepted' | 'declined' | null;                                                         // others'
}
/** an offer either way; accepted: the other's Telegram to write to */
export interface Contact extends ForumCard { id: Id; token: string | null /* the offer's own: answered with it (server forum.decide_contact) */; status: 'pending' | 'accepted'; incoming: boolean; ask: string | null; telegram?: string }
/** What waits for a moderator: held requests (the AI said no or couldn't tell) and reported ones, each due a day on */
export interface ModAsk extends Omit<Ask, 'status' | 'why'> { status: 'held' | 'reported'; why: 'ai' | 'check' | 'reports'; dueAt: Ts }
export interface ForumMod { held: ModAsk[]; skills: Skill[] | null /* null: the forum is off, only subjects' listings wait here */; holds: SubjectHold[] }
// a moderator's take-down of a subject listing standing (server subjects.holds): lift it (Done's Undo makes it again)
export interface SubjectHold { id: Id; title: string; person: PersonRef; name: string; why: string; at: Ts; until: Ts }
export interface AskInput { kind: Ask['kind']; title: string; body: string; skills: Id[]; days: 1 | 3 | 7 | 30 }

/** The volunteers ledger of one club (server logic/vol.py). minutes: the starting balance + closed shifts (one never
 *  checked out counts 0); open: such shifts; misses: teambuildings that really ran without me, + / - the President's;
 *  unmarked: shifts I left without checking out of (someone answered for them after Finish). edit: the President or a Vice. */
interface VolMe { org: Id; ledger: boolean; edit: boolean; mine: { id: Id; minutes: number; open: number; misses: number; unmarked: number } | null }
interface VolRow { id: Id; name: string; tg: string | null; person: PersonRef | null; minutes: number; open: number; misses: number; unmarked: number }
export interface VolShift { id: Id; session: Id | null; title: string | null; inAt: Ts; outAt: Ts | null; byHand: boolean; gone: boolean; unmarked: boolean; team: boolean /* a teambuilding's: no hours */; goneReason?: string /* taken out: why, shown to its volunteer too */ }
/** One session's door, for who runs it (the President, a Vice, the hand-over link's holder). unmarked: after Finish, every
 *  shift nobody checked out of (outAt null: still to answer for; answered: the President or a Vice may change it), for a week. hand (lead only): the live link, and who opened it. */
export interface VolDoor { session: Id; lead: boolean; ended: Ts | null; hand: { holder: PersonRef | null } | null; by: PersonRef | null /* the holder's view: who handed the door to them */;
  unmarked: { id: Id; name: string; person: PersonRef | null; inAt: Ts; outAt: Ts | null; end: Ts /* the latest it may end: Finish, 12 h at most */ }[] }
interface VolEdit { what: string; ref: Id | null; old: unknown; new: unknown; reason: string; at: Ts; by: Id | null }
export interface VolPerson extends VolRow {
  balance: number;
  shifts: VolShift[];
  missed: { session: Id; title: string; at: Ts }[];        // the teambuildings counted as missed
  manual: { id: Id; n: 1 | -1; session: Id | null; at: Ts }[]; // the President's +1 / -1
  raw?: Record<string, Record<string, string>>;              // readers only: every imported column, by sheet, as given
  edits?: VolEdit[];
}
interface VolMeet { session: Id; title: string; at: Ts; ended: Ts | null; team: boolean; expected: number; marked: number; held: boolean; unresolved: number }
/** a question to the help desk, or an old appeal to the Student Government (server logic/appeals.py): new Received, work In progress, closed Closed (with an answer);
 *  overdue: no answer by `due` (5 working days), whatever the status since */
export type AppealTopic = 'study' | 'dorm' | 'food' | 'campus' | 'events' | 'money' | 'other';
export type AppealStatus = 'new' | 'work' | 'closed';
export interface Appeal { id: Id; topic: AppealTopic | null; text: string; anon: boolean; status: AppealStatus; answer: string | null;
  at: Ts; due: Ts; answeredAt: Ts | null; closedAt: Ts | null; overdue: boolean;
  author?: string | null }      // the desk's view of a named one: the short name only; an anonymous one never has it
export interface HelpQueue { items: Appeal[]; // a row: text is its first line only and no answer (server appeals._queue_row); the whole from the detail
  months: { month: string; total: number; topics: Partial<Record<AppealTopic, number>> }[] }
export interface VolLedger { edit: boolean; people: VolRow[]; meets: VolMeet[]; access: PersonRef[] }

// the subjects' cards (server logic/subjects.py): one per subject name (its codes), "looking for people to study it with"
export interface Subject { id: string; names: Record<'ru' | 'kk' | 'en', string>; alt: string[] /* other spellings, searched */; codes: string[]; credits: number | null; school: string | null }
export interface Subjects { subjects: Subject[]; counts: Record<string, number> /* others looking, by card */; mine: string[]; reviews?: Record<string, number> /* live reviews, by card */ }
export interface SubjectPerson { ask: Id; person: PersonRef; name: string; course: number | null; school: string | null; note: string | null;
  offered: 'pending' | 'accepted' | 'declined' | null /* my offer to them */; offerId: Id | null; telegram?: string /* accepted: where to write */ }
export interface SubjectCard extends Subject { people: SubjectPerson[]; mine: { note: string; status: 'live' | 'held' | 'hidden' | 'closed'; why: string | null; until: Ts } | null;
  restricted: Ts | null /* a moderator's take-down stands until then: listing again is refused */; reviews?: ChannelFeedPost[] /* forum posts on it (topic sj:<id>), the most useful first */ }

/** Secret Santa's chat (server santa.chat): a message says only whether it is mine, never who wrote it */
export interface SantaMsg { id: Id; mine: boolean; text: string; at: Ts }
interface SantaThread { closed: boolean; msgs: SantaMsg[] } // closed: one of the two reported it (its words are then the staff's to read)
/** a reported thread, for the app's staff alone (Admin): whole, with both its people; byGiver: the Santa reported it */
export interface SantaReport { id: Id; at: Ts; title: string; giver: PersonRef | null; to: PersonRef | null; byGiver: boolean; msgs: { id: Id; fromGiver: boolean; text: string; at: Ts }[] }
/** to: where I write as my person's Santa; from: with my own Santa (null: no such pair) */
export interface SantaChats { to: SantaThread | null; from: SantaThread | null }

/** The New Year pen pal as I see it (server logic/penpal.py view). why: I may not take part (need_student, staff,
 *  banned, young); waiting: when the day's batch runs; pair: two masks (indexes the app names, pp.mask0..15), never
 *  a person; ended: 'left' (the other side left, was banned or reported it) or 'reported' (I did), its words gone */
export interface Penpal { consent: boolean; joinsLeft: number; open: boolean; why?: 'need_student' | 'staff' | 'banned' | 'young'; waiting?: Ts; v?: string;
  pair?: { me: number; other: number; at: Ts; ended: null | 'left' | 'reported'; msgs: SantaMsg[]; reveal?: PenpalReveal } }
/** The Dec 31 question in my live pair: my answer (null: none) and its deadline; before it, whether I have a @username;
 *  from it, other: their @username (no @), '' if they have none, only when both said yes */
export interface PenpalReveal { mine: boolean | null; until: Ts; handle?: boolean; other?: string }
type PenpalSide = { person: PersonRef | null; mask: number; banned: boolean }
/** a reported pen pal thread, for the app's staff alone: both people and masks, by: the side that reported it */
export interface PenpalReport { id: Id; at: Ts; by: 'a' | 'b'; a: PenpalSide; b: PenpalSide; msgs: { id: Id; fromA: boolean; text: string; at: Ts }[] }

/** A game room as this player sees it (server logic/rooms.py; the game's own fields: logic/spy.py). v: its version (a
 *  poll sends it back and gets 204 until it moves); now: the server's clock (deadline - now = the time left, whatever
 *  the phone's clock says); live: a phase with a clock (poll every second, else every five); host: the host's id */
export interface Room {
  id: Id; game: 'spy'; code: string; v: number; now: Ts; me: Id; host: Id; live: boolean; players: PersonRef[];
  phase: 'lobby' | 'play' | 'vote' | 'guess' | 'reveal'; minutes: number; deadline: Ts | null;
  role?: 'spy' | 'local'; first?: Id;   // from the start: mine, and who asks the first question
  location?: string;                    // a local's place (never the spy's before the reveal); everyone's at the reveal
  calls?: Id[];                         // the talk: who has called the vote (more than half of the players start it)
  voted?: Id[]; myVote?: Id | null;     // the vote: who has confirmed theirs, and my pick (changeable until I confirm)
  accused?: Id;                         // the caught spy, naming the place
  result?: { spy: Id; accused: Id | null; guess: string | null; winner: 'spy' | 'locals'; why: 'guessed' | 'wrong_guess' | 'missed' | 'no_guess'; votes: { from: Id; to: Id }[] };
}
/** a move: start {minutes}, vote_now (any player's call for the vote), vote {target} (a pick), confirm (it is final), guess {location} (the spy), leave (the lobby only),
 *  again (the host, at the reveal: one more round in the same room, back to its lobby) */
export type RoomMove = { type: 'start'; minutes: number } | { type: 'vote_now' } | { type: 'vote'; target: Id } | { type: 'confirm' } | { type: 'guess'; location: string } | { type: 'leave' } | { type: 'again' };

/** Native surveys; answer content and identities are never returned to the student list. */
export interface ResearchQuestion {
  id: string; type: 'text' | 'long' | 'choice' | 'multi' | 'scale'; label: string;
  hint?: string; required?: boolean; options?: string[]; other?: boolean; low?: string; high?: string;
}
interface ResearchSpec {
  title: string; intro: string; thanks: string; lang: 'ru' | 'kk' | 'en';
  sections: { title: string; questions: ResearchQuestion[] }[];
}
export type ResearchAnswers = Record<string, string | string[]>;
/** mine/closed: only on my own surveys (I proposed them); my closed ones stay listed for their results */
export interface ResearchSurvey { slug: string; title: string; about: string; answers: number; answered: boolean; spec: ResearchSpec; mine?: boolean; closed?: boolean }
export type ResearchQuestionInput = Omit<ResearchQuestion, 'id' | 'hint'>;
/** a public Google or Microsoft form read by the server; skipped: questions the builder can't hold, by label */
export interface ResearchImport { title: string; goal: string; questions: ResearchQuestionInput[]; skipped: { label: string; why: 'type' | 'file' | 'scale' | 'options' | 'limit' }[] }
export interface ResearchInput { title: string; goal: string; questions: ResearchQuestionInput[]; organizer: string; consent: string; lang: string }
/** questions: the server's summary lines (label, then a choice's options) */
export interface ResearchRequest {
  id: Id; title: string; goal: string; questions: string; organizer: string; person: PersonRef; username: string | null; at: Ts; approved: boolean; closed?: boolean; // closed: by its author, nothing left to undo
}
/** the author's view: each answer sheet as given, nothing about who gave it */
export interface ResearchResults { answers: ResearchAnswers[]; closed: boolean; waiting: number } // waiting: sealed until a batch of 5

/** Private support data; never embedded in another person's card. */
export interface Support {
  total: number; tier: number; thresholds: number[]; starRate: number;
  version: string; amountVersion: string; receiptConsent: string; show: boolean; showAmount: boolean; rev: number | null;
  receipts: { id: Id; status: 'pending' | 'confirmed' | 'rejected'; amount: number | null; at: Ts }[];
}
/** amount: the confirmed total, unless they hid it (server donations.listing) */
export interface Sponsor { name: string; tier: number; amount?: number }
export interface DonationReview {
  id: Id; userId: Id; name: string; status: 'pending' | 'confirmed' | 'rejected'; amount: number | null;
  readAmount: number | null; recipient: string | null; sender: string | null; no: string | null; paidAt: Ts | null;
  flags: string[]; auto: boolean; image: boolean; at: Ts; revision: number; undo: boolean;
}

// ---- library seats (server logic/library.py, LIBRARY): seat states only, never who sits where
/** free, taken by someone, reported ("nobody here" waits for its answer), mine, or the one I reported */
export type LibSeat = 'free' | 'taken' | 'reported' | 'mine' | 'asked';
export interface LibTable { id: Id; label: string; room: string; seats: LibSeat[] }
interface LibMine { table: string; room: string; seat: number; since: Ts; until: Ts; asked: Ts | null }
/** my latest report: waiting for the holder (until), the holder answered (still not here? until), or the seat freed */
interface LibReport { id: Id; table: string; tableId: Id; seat: number; state: 'wait' | 'here' | 'freed'; until?: Ts }
export interface LibState {
  consent: boolean; legacy?: boolean; hold: number; confirm: number;
  rooms: { id: Id; name: string; free: number; total: number }[];
  mine: LibMine | null; report: LibReport | null; blockedUntil: Ts | null;
}
export interface LibAct { table: LibTable; state: LibState }
/** the admin's rooms: their tables with the stickers' codes and the seats' live states, the big screen's key */
export interface LibRoom {
  id: Id; name: string; screen: string; free: number; total: number;
  tables: { id: Id; label: string; seats: LibSeat[]; code: string }[];
}
/** the room's big screen (/show?lib=<key>): free or taken, nothing else */
export interface LibWall { name: string; free: number; total: number; tables: { label: string; seats: ('free' | 'taken')[] }[] }

// ---- admissions (server logic/ako.py): an org's programs, an applicant's package by its link, the team's desk
/** a document's key; its name, hint and how-to are UI strings (lib/i18n/ako.*.ts: ako.doc.<key>) */
export type AkoDoc = 'cv' | 'diploma' | 'application' | 'id' | 'photo' | 'med' | 'fluoro' | 'work' | 'extra';
interface AkoProgramInfo { title: string; sub: string; price: string; length: string; format: string }
/** first: asked before sending; later: needed for enrolment, may come after; optional: welcome */
interface AkoProgram {
  id: Id; key: string; kind: 'degree' | 'short'; info: Record<'ru' | 'kk' | 'en', AkoProgramInfo>; url: string;
  interview: boolean; first: AkoDoc[]; later: AkoDoc[]; optional: AkoDoc[];
}
export interface AkoFile { id: Id; doc: AkoDoc; mime: 'image/jpeg' | 'application/pdf'; bytes: number; at: Ts }
export type AkoStatus = 'draft' | 'sent' | 'review' | 'accepted' | 'declined';
interface AkoOrg { slug: string; name: Partial<Record<'ru' | 'kk' | 'en', string>> & { ru: string } }
/** the public start link (/ako/o/<slug>): nothing made until a program is picked */
export interface AkoStart { org: AkoOrg; programs: AkoProgram[] }
/** the applicant's page (/ako#<secret>): files by name only, never their contents; slots: the times free to book */
export interface AkoView extends AkoStart {
  program: string | null; name: string; phone: string; email: string; lang: 'ru' | 'kk' | 'en'; status: AkoStatus;
  consent: boolean; sentAt: Ts | null; rebook: string | null; files: AkoFile[];
  slot: { id: Id; at: Ts; minutes: number; teams: string | null } | null;
  slots: { id: Id; at: Ts; minutes: number }[];
  maxFiles: number; maxBytes: number;
}
/** an applicant in the team's list: what is still missing of first + later; mine: a manager made the link */
export interface AkoRow {
  id: Id; name: string; phone: string; program: string | null; status: AkoStatus; sentAt: Ts | null; updatedAt: Ts; mine: boolean;
  slot: { id: Id; at: Ts; minutes: number; who: string } | null; rebook: string | null; missing: AkoDoc[]; docs: number;
}
export interface AkoPackage extends AkoRow {
  email: string; lang: 'ru' | 'kk' | 'en'; note: string; consentAt: Ts | null; createdAt: Ts; by: PersonRef | null;
  teams: string | null; files: AkoFile[];
}
export interface AkoSlot { id: Id; at: Ts; minutes: number; cap: number; who: string; teams: string | null; apps: Id[] }
/** the team's desk in Studio: manage (head+) or read only (a reviewer); days: each day's Teams link by YYYY-MM-DD */
export interface AkoDesk { manage: boolean; programs: AkoProgram[]; apps: AkoRow[]; slots: AkoSlot[]; days: Record<string, string>; cutoff: number }

export interface MemberCounts { waiting: number; confirmed: number; added?: number; updated?: number; known?: number; bad?: number } // Admin's member list: still on the list, confirmed from it

/** KBTU's psychologist (server bookings.py): my appointment, or their free hours and what their form asks; slots null: their site is down */
export interface Slots { booked: Ts | null; slots?: Ts[] | null; questions?: { id: string; text: string; options: string[] }[]; needEmail?: boolean; name?: string; phone?: string; email?: string }

/** Seasonal SMP applications: memory only; the server enforces dates and ownership. */
export interface McApplication { nickname: string; discord: string; code: string }
export interface McState { open: boolean; eligible: boolean; closesAt: Ts; mine: McApplication | null }
export interface McApplicant { nickname: string; discord: string; name: string; year: number }
/** A graduate the club's team let in by nick; `by`: who added them, null once that account is deleted */
export interface McGraduate { id: Id; nickname: string; code: string; by: string | null }
/** The game server's whitelist token: `token` only in the answer that made it, shown once */
export interface McSync { since: Ts | null; fetchedAt: Ts | null; token?: string }
