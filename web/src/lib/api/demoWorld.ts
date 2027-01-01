// The store reviewer's world (demo.ts): a student, friends, clubs, events and a Forum, all made up here, in English. No row
// of it is on the server and no name is anyone's: ids start far past the database's, and no code opens a door.
import type { Achievement, ChannelComment, ChannelFeedPost, ClassItem, EventFull, Me, Org, OrgRef, PersonCard, PersonRef, Post } from './types';

const DAY = 86400, HOUR = 3600;
export const FIRST = 900_000_000; // the first made-up id; the tab's own posts and comments count from FIRST * 2

const medal = (code: string, emoji: string, needs: number[], count: number): Achievement => {
  const level = needs.filter((n) => n <= count).length;
  return { code, emoji, secret: false, count, level, rarity: 0.4, levels: needs.map((need, i) => ({ need, reached: i < level, rarity: 0.4 / (i + 1) })) };
};
const medals = (came: number) => [medal('regular', 'trophy_3d', [5, 15, 30, 50], came), { ...medal('streak', 'fire_3d', [2, 4, 8, 16], 5), now: 3 },
  medal('first_in', 'high_voltage_3d', [1, 3, 10], 2), medal('season', 'sparkles_3d', [3, 7, 12, 20], 4)];

export interface World {
  people: PersonCard[]; orgs: Org[]; events: EventFull[]; past: EventFull[]; posts: Post[]; forum: ChannelFeedPost[]; threads: Map<number, ChannelComment[]>;
  schedule: ClassItem[];
}

/** t: now; the events and posts stand around it, so the review sees a living app on any day. */
export function world(t: number): World {
  const hour = t - (t % HOUR);
  const at = (days: number, h: number) => hour - ((hour + 5 * HOUR) % DAY) + days * DAY + h * HOUR; // Almaty's clock (UTC+5)

  const person = (n: number, name: string, course: number, bio: string, friendship: PersonCard['friendship'], came = 8): PersonCard => ({
    id: FIRST + n, name, avatar: null, founder: false, no: 400 + n, course, school: null, bio, attended: came, clubs: [], past: [], showcase: [], shelf: ['regular', 'streak'],
    awards: { achievements: medals(came), badges: [] }, friendship, friendsSince: friendship === 'friends' ? t - 40 * DAY : null, going: [],
  });
  const people = [
    person(1, 'Aruna T.', 3, 'Board games and long walks', 'friends', 17), person(2, 'Timur K.', 2, 'Robots, mostly', 'friends', 9),
    person(3, 'Maya L.', 4, 'I run the open mic', 'friends', 31), person(4, 'Daniel R.', 1, 'New here', 'incoming', 2),
    person(5, 'Sofia M.', 2, 'Film photography', 'none', 6),
  ];
  const ref = (n: number): PersonRef => ({ id: people[n - 1].id, name: people[n - 1].name, avatar: null, founder: false });

  const club = (n: number, name: string, short: string, emoji: string, category: Org['category'], description: string, more: Partial<Org> = {}): Org => ({
    id: FIRST + n, slug: `demo-${n}`, name, short, emoji, cover: n, kind: 'club', official: true, logo: null, description, links: [], subscribers: 40 + 12 * n, members: 18 + 5 * n,
    upcoming: 1, recruiting: true, membersHidden: false, myRequest: null, subscribed: false, myRole: null, canBroadcast: false, category, quiet: false, rank: n, friends: [], friendsN: 0,
    leaders: [], chats: [], round: null, ...more });
  const orgs = [
    club(1, 'Open Mic Club', 'Mic', 'microphone_3d', 'art', 'Songs, poems and stand-up on a small stage. Come to listen or to try it yourself.',
      { subscribed: true, leaders: [{ person: ref(3), role: 'president', title: null }], friends: [ref(3)], friendsN: 1 }),
    club(2, 'Robotics Club', 'Bots', 'robot_3d', 'it', 'We build small robots and race them. No experience needed: there is a kit for every beginner.',
      { leaders: [{ person: ref(2), role: 'president', title: null }], friends: [ref(2)], friendsN: 1, round: { id: FIRST + 1, closesAt: at(9, 23), applied: false, quick: true } }),
    club(3, 'Film Club', 'Film', 'clapper_board_3d', 'art', 'A film every week and a talk after it.'),
  ];
  const by = (i: number): OrgRef => {
    const { id, slug, name, short, emoji, cover, kind, official } = orgs[i];
    return { id, slug, name, short, emoji, cover, kind, official, logo: null };
  };

  const event = (n: number, o: number, title: string, startsAt: number, place: string, tint: string, description: string, more: Partial<EventFull> = {}): EventFull => ({
    id: FIRST + n, org: by(o), status: 'published', title, startsAt, endsAt: startsAt + 2 * HOUR, publishedAt: t - 3 * DAY, place, placeUrl: null, online: false, onlineUrl: null, cover: null,
    slides: [], emoji: orgs[o].emoji, color: tint, tint, seats: 60, taken: 20 + n, firstYear: false, externalUrl: null, price: null, guestList: false, ageCheck: false, my: null, saved: false,
    friends: [], description, payToName: null, payPhone: null, badgeName: null, photos: [], canAddPhotos: false, updates: [], comments: 0, commentsOn: true, discuss: null, myRating: null,
    canRate: false, ratings: null, ...more });
  const going = (checkedInAt: number | null = null): EventFull['my'] => ({ status: 'going', ticketCode: 'DEMO', cancelReason: null, holdUntil: null, checkedInAt, receipt: 'none' }); // the code: demo.ts ticket()
  const events = [
    event(1, 0, 'Board games night', at(1, 18), 'Room 305', '#6B4BD8', 'Bring a game or take one of ours. Tables for beginners and for people who read the rules twice.',
      { emoji: 'game_die_3d', my: going(), friends: [ref(1), ref(3)], updates: [{ id: FIRST + 1, body: 'We have two more tables, bring a friend.', at: t - 5 * HOUR, canDelete: false }] }),
    event(2, 1, 'Build your first robot', at(3, 16), 'Room 162', '#2C7BE5', 'Two hours, one kit per pair. You leave with a robot that follows a line.', { my: going(), friends: [ref(2)] }),
    event(3, 0, 'Open mic: a quiet evening', at(5, 19), 'Room 305', '#C2417C', 'Ten short sets. Sign up at the door if you want the stage.', { friends: [ref(3)] }),
    event(4, 2, 'Film and a talk', at(8, 18), 'Room 256', '#B7791F', 'A quiet film about a loud city, then tea and a talk.'),
  ];
  const past = [event(5, 2, 'Short films by students', at(-2, 18), 'Room 256', '#B7791F', 'Seven films, all under ten minutes.', { my: going(at(-2, 18)) })];

  const news = (n: number, o: number, title: string, body: string, ago: number): Post => ({
    id: FIRST + n, org: by(o), audience: 'public', title, body, tag: null, photo: null, pinned: false, featured: false, commentsOn: true, comments: 0, reactions: { fire: 4 + n, heart: 7 + n },
    mine: { fire: false, heart: false }, read: false, createdAt: t - ago, canDelete: false, canEdit: false, editedAt: null });
  const posts = [
    news(1, 1, 'Our robots finished the maze', 'Nine teams, one maze and forty seconds for the winner. The next race is in two weeks.', 4 * HOUR),
    news(2, 0, 'Who wants the stage?', 'We are looking for five people for the next evening. Songs, poems, jokes: anything up to six minutes.', DAY),
  ];

  // who: a person's number above, or a mask's nick
  const said = (n: number, who: number | [number, number], body: string, ago: number, tag: ChannelFeedPost['tag'], more: Partial<ChannelFeedPost> = {}): ChannelFeedPost => {
    const signed = typeof who === 'number' ? ref(who) : null;
    return { id: FIRST + n, body, status: 'live', at: t - ago, msg: 1, anon: !signed, /* msg: "out in the channel", so a poll takes votes; no link to it is drawn here */ nick: signed ? null : who as [number, number], sign: signed?.name ?? 'Anonymous', mine: false, person: signed,
      comments: 0, thread: null, faces: [], reactions: [], hearts: 0, hearted: false, picks: [], pick: null, hot: false, photos: [], tag, ...more };
  };
  const forum = [
    said(1, 1, 'Who is coming to the board games night? I am bringing two games and need a fourth player.', 2 * HOUR, 'events', { picks: [{ emoji: '\u{1F525}', n: 6 }], hearts: 6 }),
    said(2, [3, 7], 'Is it normal to change your mind about your major in the third year? Asking for myself.', 5 * HOUR, 'life', { picks: [{ emoji: '❤️', n: 14 }], hearts: 14 }),
    said(3, 2, 'Where do you study before exams?', 9 * HOUR, 'study',
      { poll: { options: ['The library', 'At home', 'A cafe'], days: 3, closes: t + 2 * DAY, closed: false, voted: false, total: 41, counts: null } }),
    said(4, 5, 'Found a grey scarf near room 256. It is at the front desk now.', 26 * HOUR, 'market'),
  ];
  const answer = (n: number, who: number | [number, number], body: string, ago: number): ChannelComment => {
    const signed = typeof who === 'number' ? ref(who) : null;
    return { id: FIRST + n, body, at: t - ago, state: 'sent', mine: false, anon: !signed, nick: signed ? null : who as [number, number], name: signed?.name ?? null, person: signed, tg: false, to: null };
  };
  const threads = new Map([
    [FIRST + 1, [answer(1, 3, 'Me, after the rehearsal', 1.5 * HOUR), answer(2, 4, 'Can a first-year join?', HOUR)]],
    [FIRST + 2, [answer(3, 1, 'Yes. I did, and it was the right call.', 4 * HOUR), answer(4, [5, 2], 'Talk to your adviser first, mine helped a lot', 3 * HOUR)]],
  ]);
  for (const p of forum) p.comments = threads.get(p.id)?.length ?? 0;

  const schedule: ClassItem[] = [1, 2, 3, 4, 5].flatMap((weekday) => [
    { weekday, begins: '09:00', ends: '09:50', subject: 'Linear algebra', kind: 'lecture', room: '305', teacher: null },
    { weekday, begins: '11:00', ends: '11:50', subject: weekday % 2 ? 'Physics' : 'Programming', kind: 'practice', room: '162', teacher: null },
  ]);
  return { people, orgs, events, past, posts, forum, threads, schedule };
}

/** The reviewer's own account as a student: the server's answer (nobody in particular) with a made-up card over it. What
 *  has a provider, money or real people behind it is left out. */
export function student(me: Me): Me {
  const mine = { ...me };
  for (const k of ['library', 'appeals', 'ask', 'subjects', 'psych', 'vol', 'mcOrg', 'outsideEvents', 'wallet', 'claims', 'reports', 'kriVoice', 'timetablePhoto', 'kriGoogle', 'kriDislike', 'forumPlus', 'donate', 'chessInvites', 'game', 'logins'] as const) delete mine[k];
  return { ...mine, demo: true, name: 'Demo S.', nick: null, avatar: null, support: [], board: true, forumChannel: true, consentAccepted: true,
    off: [...new Set<NonNullable<Me['off']>[number]>([...(me.off ?? []), 'penpal', 'mc', 'chessTournaments', 'mutualNames'])],
    student: { studentId: '24B000000', firstName: 'Demo', lastName: 'Student', middleName: null, email: null, phone: null, course: 3, courseMin: 3, school: null, program: null, syncedAt: 0,
      ms: true, manual: false, consent: me.consentNow ?? '', lastLat: null, firstLat: null, middleLat: null, freeFirst: false, fixable: [] },
    no: 500, qr: `${me.id}_DEMO`, referrals: { count: 2, opens: 5, code: 'DEMO' }, bio: 'Looking around', showcase: ['regular', 'streak'], memberships: [], unlocked: [], roster: null, looks: [],
    counters: { tickets: 2, unreadBroadcasts: 0, friendRequests: 1, inbox: 0 } };
}

export const myCard = (me: Me): PersonCard => ({ id: me.id, name: me.name, avatar: null, founder: false, no: me.no, course: 3, school: null, bio: me.bio, attended: 7, clubs: [], past: [],
  showcase: medals(7).slice(0, 2), shelf: me.showcase, awards: { achievements: medals(7), badges: [] }, friendship: 'none', friendsSince: null, going: [] });
