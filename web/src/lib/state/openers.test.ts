// The deep links' table (openDeepLink): every prefix App.deepLink took before it (main, Nov 25), and which opener each
// one calls, with what. The list was written from that deepLink before the refactor.
import { beforeEach, expect, it, vi } from 'vitest';

const h = vi.hoisted(() => {
  const log: unknown[][] = [];
  const rec = (name: string) => (...a: unknown[]) => { log.push([name, ...a]); };
  const answers: Record<string, unknown> = {};
  return {
    log, rec, answers,
    tg: { in: true },
    detailsFail: false, guest: false,
    session: { me: null as unknown, channel: true },
    ui: { tab: 'afisha', club: null as number | null },
    channel: { focus: undefined as number | null | undefined },
    sheets: new Proxy({}, { get: (_, k: string) => rec(`sheets.${k}`) }),
    api: new Proxy({}, { get: (_, k: string) => (...a: unknown[]) => { log.push([`api.${k}`, ...a]); return Promise.resolve(answers[k]); } }),
  };
});
vi.mock('./sheets', async (real) => ({ ...(await real<typeof import('./sheets')>()), sheets: h.sheets }));
// the chunks a link opens itself (lazy() is real: it opens them with their stat and key)
vi.mock('../../screens/sheets/EventSheet.svelte', () => ({ default: 'EventSheet' }));
vi.mock('../../screens/sheets/PersonSheet.svelte', () => ({ default: 'PersonSheet' }));
vi.mock('../../screens/sheets/AcademicSheet.svelte', () => ({ default: 'AcademicSheet' }));
vi.mock('../../screens/club/StudioPane.svelte', () => ({ default: 'StudioPane' }));
vi.mock('../../screens/profile/AwardsSheet.svelte', () => ({ default: 'AwardsSheet' }));
vi.mock('../../screens/sheets/PaySheet.svelte', () => ({ default: 'PaySheet' }));
vi.mock('../../screens/sheets/RoundApply.svelte', () => ({ default: 'RoundApply' }));
vi.mock('./session.svelte', () => ({
  session: h.session,
  loadMe: () => Promise.resolve(),
  areaOn: () => true,
  asStudent: (action: () => void, ...again: unknown[]) => { h.log.push(['asStudent', ...again]); if (!h.guest) action(); },
}));
// open's tap time (its 5th argument, for the counters) is left out: only what opens matters here
vi.mock('./ui.svelte', () => ({ ui: h.ui, coming: { n: 0 }, say: h.rec('say'), open: (...a: unknown[]) => h.rec('open')(...a.slice(0, 4)) }));
vi.mock('./subjects.svelte', () => ({ loadSubjects: () => Promise.resolve() }));
vi.mock('./channel.svelte', () => ({ channel: h.channel }));
vi.mock('./going', () => ({ keepRef: h.rec('keepRef'), askDm: h.rec('askDm') }));
vi.mock('./lists', () => ({ loadMyCard: () => Promise.resolve() }));
vi.mock('./data.svelte', () => ({
  loadAfisha: () => Promise.resolve(),
  data: { orgs: [{ id: 5, round: { id: 50, quick: true, applied: false } }] },
  eventDetails: (id: number) => { h.log.push(['eventDetails', id]); return h.detailsFail ? Promise.reject(new Error('gone')) : Promise.resolve(); },
}));
vi.mock('../api', async () => ({ api: h.api, ApiErr: (await import('../api/errors')).ApiErr, staffEvents: new Set() }));
vi.mock('../i18n/index.svelte', () => ({ t: (k: string) => k }));
vi.mock('../tg', () => ({ get inTelegram() { return h.tg.in; }, haptic: { ok: () => {}, error: () => {} }, tgTry: () => {} }));
vi.mock('../marks', () => ({ askMarks: () => Promise.resolve() }));
vi.mock('../teamConsent', () => ({ setTeamConsent: h.rec('setTeamConsent') }));
vi.mock('../perms', () => ({ may: (m: { role: string } | undefined) => m?.role === 'president' }));
vi.mock('../awards', () => ({ achItem: (a: { code: string }) => `item:${a.code}` }));
vi.mock('../clubchat', () => ({ joinClubChat: h.rec('joinClubChat') }));
vi.mock('../map', () => ({ warmMap: () => {} }));
vi.mock('../stats', () => ({ count: () => {}, timed: () => {} }));
vi.mock('../../ui/burst', () => ({ burst: () => {} }));

import { chunks, lazy, openDeepLink, openers, resumeGame, warm } from './openers';
import { riseFrom, takeRise } from './sheets';

const H10 = 'ABCDEFGHIJ', H16 = '0123456789abcdef', H24 = '0123456789abcdef01234567', H32 = H16 + H16;
const app = {
  join: h.rec('app.join'), president: h.rec('app.president'), msBack: h.rec('app.msBack'),
  checkIn: h.rec('app.checkIn'), takeDoor: h.rec('app.takeDoor'),
};
const tick = () => new Promise((r) => setTimeout(r));

it.each(['awards', 'pay'] as const)('%s opens synchronously after its startup warm-up', async (sheet) => {
  warm(chunks[sheet]);
  await vi.dynamicImportSettled();
  const opened = sheet === 'pay' ? openers.pay(12) : openers.awards();
  // No await: the first tap must reach open() in this task, with its own props and telemetry.
  expect(h.log).toEqual([['open', sheet === 'pay' ? 'PaySheet' : 'AwardsSheet', sheet === 'pay' ? { id: 12 } : {}, `sheet.${sheet}`, undefined]]);
  await opened;
});

async function run(p: string, afterSignIn = false) {
  const opened = openDeepLink(p, app, afterSignIn);
  await tick(); await tick();
  return { opened, log: h.log.splice(0) };
}

beforeEach(() => {
  h.log.splice(0);
  h.tg.in = true; h.detailsFail = false; h.guest = false;
  h.session.me = { id: 7, student: { ms: true }, memberships: [{ org: { id: 3 }, role: 'president' }, { org: { id: 6 }, role: 'member' }], appeals: {}, ask: {} };
  h.session.channel = true;
  h.ui.tab = 'afisha'; h.ui.club = null;
  h.channel.focus = undefined;
  Object.assign(h.answers, {
    event: { title: 'T' },
    person: { awards: { achievements: [{ code: 'init', level: 1, variants: [{ code: 'init26f' }] }] } },
    linkCard: { friendship: 'none', person: { id: 9 }, registered: true },
  });
});

// [start parameter, what it calls, the tab it leaves] (in the order deepLink checked them)
const cases: [string, unknown[][], string?][] = [
  [`join_12_${H24}`, [['app.join', 12, H24]]],
  [`pres_12_${H24}`, [['app.president', 12, H24]]],
  [`gl_${H24}`, [['asStudent', `gl_${H24}`], ['api.useGrantLink', H24]], 'profile'],
  [`bq_${H24}_123_${H16}`, [['asStudent', `bq_${H24}_123_${H16}`], ['api.claimBadgeQr', `bq_${H24}_123_${H16}`]], 'profile'],
  [`gq_club.${H24}`, [['asStudent', `gq_club.${H24}`], ['api.guardJoin', `club.${H24}`], ['say', 'guard.in', 'party_popper_3d']]],
  [`ms_${H24}`, [['api.msClaim', H24], ['say', 'login.msDone', 'sparkles_3d'], ['app.msBack', true]]],
  ['apl_5', [['sheets.myAppeal', 5]], 'forum'],
  ['ask_5', [['sheets.myAsk', 5]], 'profile'],
  ['ph_5', [['sheets.event', 5, null, true]]],
  ['cp_5', [['asStudent', 'cp_5'], ['sheets.comments', 'post', 5, 'cm.title']]],
  ['cm_5', [['sheets.event', 5], ['asStudent', 'cm_5'], ['api.event', 5], ['sheets.comments', 'event', 5, 'T']]],
  ['aw_init26f', [['asStudent', 'aw_init26f'], ['sheets.awards'], ['api.person', 7], ['sheets.award', 'item:init', true]], 'profile'],
  [`aw_init26f_${H10}`, [['api.refer', H10, 'aw_init26f'], ['asStudent', 'aw_init26f'], ['sheets.awards'], ['api.person', 7], ['sheets.award', 'item:init', true]], 'profile'],
  [`aw_first_in_${H10}`, [['api.refer', H10, 'aw_first_in'], ['asStudent', 'aw_first_in'], ['sheets.awards'], ['api.person', 7]], 'profile'], // a code with _ in it
  [`ci_1_2_${H16}`, [['app.checkIn', `ci_1_2_${H16}`]]],
  [`et_${H24}`, [['sheets.teamInvite', H24]]],
  [`vh_${H32}`, [['asStudent', `vh_${H32}`], ['app.takeDoor', H32]]],
  ['newcomer_day2', [], 'afisha'],
  ['fp', [], 'forum'],
  ['fp_5', [], 'forum'],
  [`fp_5_${H10}`, [['api.refer', H10, 'fp_5']], 'forum'],
  ['sj_0123abcdef', [['asStudent', 'sj_0123abcdef'], ['sheets.subject', '0123abcdef']]],
  ['rv', [['asStudent', 'rv'], ['sheets.subjects', true]], 'forum'],
  ['fa_5', [['asStudent', 'fa_5'], ['sheets.forum', 5]]],
  [`l_${H10}`, [['api.refer', H10, 'l']]],
  [`r_${H10}`, [['api.refer', H10, 'r'], ['api.linkCard', H10], ['sheets.person', 9, { code: H10, card: { friendship: 'none', person: { id: 9 }, registered: true }, alreadyRegistered: true }]]],
  ['ce_5', [['asStudent', 'ce_5'], ['sheets.clubEdit', 5, 'chats']]],
  ['rc_5', [['asStudent', 'rc_5'], ['sheets.roundApply', 5, 'link']]],
  ['iv_5', [['asStudent', 'iv_5'], ['sheets.roundApply', 5, 'bot']]],
  ['tc_5', [['asStudent', 'tc_5'], ['open', 'EventSheet', { id: 5 }, 'sheet.event', undefined], ['setTeamConsent', true]]],
  ['memo_5', [['asStudent', 'memo_5'], ['sheets.memo', 5]]],
  ['ev_5', [['sheets.event', 5]]],
  [`ev_5_${H10}`, [['keepRef', 5, H10], ['api.refer', H10, 'ev_5'], ['sheets.event', 5]]],
  ['tk_5', [['sheets.ticket', 5]]],
  [`tk_5_${H10}`, [['sheets.ticket', 5]]],
  ['cl_5', [['sheets.club', 5]]],
  [`cl_5_${H10}`, [['sheets.club', 5]]],
  ['jr_5', [['sheets.joinInbox', 5]]],
  ['u_5', [['sheets.person', 5]]],
  [`u_5_${H10}`, [['api.refer', `5_${H10}`, 'u'], ['sheets.person', 5]]],
  ['tm_3', [['open', 'StudioPane', { org: 3 }, 'sheet.studio', undefined], ['sheets.team']], 'club'],
  ['tm_4', [['sheets.club', 4]]],
  ['st_3', [['open', 'StudioPane', { org: 3 }, 'sheet.studio', undefined]], 'club'],
  ['st_4', [['sheets.club', 4]]],
  ['ed_3_5', [['asStudent', 'ed_3_5'], ['open', 'StudioPane', { org: 3 }, 'sheet.studio', undefined], ['sheets.editor', 3, 5]], 'club'], // the bot's "draft ready"
  ['ed_4_5', [['asStudent', 'ed_4_5'], ['sheets.club', 4]]],
  ['sn_3', [['open', 'StudioPane', { org: 3 }, 'sheet.studio', undefined]], 'club'], // out of season (lib/santa.ts): the Studio alone
  ['sn_6', [['open', 'StudioPane', { org: 6 }, 'sheet.studio', undefined]], 'club'], // a member who may not start it: the Studio alone
  ['sn_4', [['sheets.club', 4]]],
  ['mg_5', [['asStudent'], ['eventDetails', 5], ['sheets.manage', 5]]],
  ['cj_5', [['asStudent', 'cj_5'], ['sheets.club', 5], ['joinClubChat', 5]]],
  ['g_0427', [['sheets.spy', '0427']]], // a game room's QR: its code as typed, leading zero kept
];

it("a person's card asks a guest to sign in first and comes back to it; an invite's landing doesn't", async () => {
  openers.person(5);
  await tick();
  expect(h.log.splice(0)).toEqual([['asStudent', 'u_5'], ['open', 'PersonSheet', { id: 5 }, 'sheet.person', 5]]);
  const invite = { code: H10 } as Parameters<typeof openers.person>[1];
  openers.person(5, invite);
  await tick();
  expect(h.log.splice(0)).toEqual([['open', 'PersonSheet', { id: 5, invite }, 'sheet.person', `invite:5:${H10}`]]);
});

it('the academic calendar reopens in the same tap once its chunk has loaded', async () => {
  await openers.academic();
  expect(h.log.splice(0)).toEqual([['open', 'AcademicSheet', {}, undefined, undefined]]);
  const opened = openers.academic();
  expect(h.log.splice(0)).toEqual([['open', 'AcademicSheet', {}, undefined, undefined]]);
  await opened;
  expect(h.log).toEqual([]);
});

it("the bot's result message (iv_) only opens the round, never sends a one-tap application to a new one", async () => {
  openers.roundApply(5, 'bot');
  await vi.dynamicImportSettled();
  expect(h.log.some((x) => x[0] === 'api.applyRound')).toBe(false);
  expect(h.log).toContainEqual(['open', 'RoundApply', { org: 5, source: 'bot' }, undefined, undefined]);
  h.log.splice(0);
});

it('a one-tap application then asks to let the bot write: its answer comes there', async () => {
  vi.useFakeTimers();
  try {
    openers.roundApply(5);
    await vi.advanceTimersByTimeAsync(5999);
    expect(h.log).toContainEqual(['api.applyRound', 50, { departments: [], answers: {}, source: 'club' }]);
    expect(h.log).not.toContainEqual(['askDm', undefined, false, 'join']);
    await vi.advanceTimersByTimeAsync(1);
    await vi.dynamicImportSettled();
    expect(h.log).toContainEqual(['askDm', undefined, false, 'join']);
  } finally { vi.useRealTimers(); h.log.splice(0); }
});

it.each(cases)('%s opens what it did before', async (p, calls, tab = 'afisha') => {
  const { opened, log } = await run(p);
  expect(opened).toBe(true);
  expect(log).toEqual(calls);
  expect(h.ui.tab).toBe(tab);
});

it('tm_ and st_ put the club in front of its Studio', async () => {
  await run('tm_3');
  expect(h.ui.club).toBe(3);
  h.ui.club = null;
  await run('st_3');
  expect(h.ui.club).toBe(3);
});

it('fp_<id> brings that post into view; bare fp only the tab', async () => {
  await run('fp_5');
  expect(h.channel.focus).toBe(5);
  await run('fp');
  expect(h.channel.focus).toBe(null);
  h.session.channel = false; h.ui.tab = 'afisha';
  await run('fp_6');
  expect(h.channel.focus).toBe(6);
  expect(h.ui.tab).toBe('afisha');
});

it('apl_ goes to Profile without the forum, and opens nothing without appeals; ask_ the same without the desk', async () => {
  h.session.channel = false;
  (h.session.me as { appeals?: unknown; ask?: unknown }).appeals = undefined;
  (h.session.me as { appeals?: unknown; ask?: unknown }).ask = undefined;
  expect(await run('apl_5')).toEqual({ opened: true, log: [] });
  expect(h.ui.tab).toBe('profile');
  expect(await run('ask_5')).toEqual({ opened: true, log: [] });
});

it('ms_ lands only in Telegram: elsewhere it is a link the app does not know', async () => {
  h.tg.in = false;
  expect(await run(`ms_${H24}`)).toEqual({ opened: false, log: [] });
});

it('r_ right after the sign-in: not "already registered"; my own link opens nothing', async () => {
  const { log } = await run(`r_${H10}`, true);
  expect(log.at(-1)).toEqual(['sheets.person', 9, { code: H10, card: h.answers.linkCard, alreadyRegistered: false }]);
  h.answers.linkCard = { friendship: 'self', person: { id: 7 }, registered: true };
  expect((await run(`r_${H10}`)).log).toEqual([['api.refer', H10, 'r'], ['api.linkCard', H10]]);
});

it('np_ opens the important post itself, or its club when it is gone', async () => {
  const post = { id: 9, org: { id: 5 } };
  h.answers.post = post;
  expect((await run('np_5_9')).log).toEqual([['api.post', 9], ['sheets.stories', [{ org: post.org, items: [{ post }], unread: false, cast: false }], 0]]);
  h.answers.post = Promise.reject(new Error('gone'));
  expect((await run('np_5_9')).log).toEqual([['api.post', 9], ['sheets.club', 5]]);
  expect(await run('np_5')).toEqual({ opened: false, log: [] });
});

it('mg_ falls back to the event when its details fail', async () => {
  h.detailsFail = true;
  expect((await run('mg_5')).log).toEqual([['asStudent'], ['eventDetails', 5], ['sheets.event', 5]]);
});

it.each([
  'zz_1', 'ev_x', 'ev_', 'ev', 'ph_5_ABCDEFGHIJ', 'cp_x', `et_${H16}`, `sh_${H24}`, 'sj_0123', 'r_abcdefghij', `vh_${H24}`,
  `join_12_${H16}`, `bq_${H24}_123`, 'aw_', 'fp_', 'fp_x', 'ask', 'go_5', 'constructor_1', 'toString_1', '__proto___1', 'Ev_5', '',
])('%s is not a link the table knows', async (p) => {
  expect(await run(p)).toEqual({ opened: false, log: [] });
});

// main's own patterns, copied from its deepLink: what the table opens is exactly what they took
const MAIN = [
  /^join_(\d+)_([0-9a-f]{24})$/, /^pres_(\d+)_([0-9a-f]{24})$/, /^gl_([0-9a-f]{24})$/, /^bq_[0-9a-f]{24}_\d{1,12}_[0-9a-f]{16}$/,
  /^gq_([A-Za-z0-9_-]+\.[0-9a-f]{24})$/, /^ms_([\w-]{24})$/, /^apl_(\d+)$/, /^ask_(\d+)$/, /^ph_(\d+)$/, /^cp_(\d+)$/, /^cm_(\d+)$/,
  /^aw_([a-z0-9_]{1,40})(?:_[A-Z2-7]{10})?$/, /^ci_\d+_\d+_[0-9a-f]{16}$/, /^et_([0-9a-f]{24})$/, /^vh_([0-9a-f]{32})$/,
  /^fp(?:_(\d+)(?:_[A-Z2-7]{10})?)?$/, /^sj_([0-9a-f]{10})$/, /^rv$/, /^fa_(\d+)$/, /^r_([A-Z2-7]{10})$/, /^ce_(\d+)$/,
  /^rc_(\d+)$/, /^iv_(\d+)$/, /^tc_(\d+)$/, /^memo_(\d+)$/, /^(ev|tk|cl|jr|u|tm|st|sn|mg)_(\d+)(?:_[A-Z2-7]{10})?$/,
];
const PREFIXES = ['join', 'pres', 'gl', 'bq', 'gq', 'ms', 'apl', 'ask', 'ph', 'cp', 'cm', 'aw', 'ci', 'hq', 'et', 'vh', 'meet', 'sh', 'fp', 'sj', 'rv', 'fa', 'r',
  'ce', 'rc', 'iv', 'tc', 'memo', 'ev', 'tk', 'cl', 'jr', 'u', 'tm', 'st', 'sn', 'mg'];
// each prefix with good and bad arguments: not a number, signs and dots, spaces, a cut or a long code, the wrong case
const ARGS = ['', 'abc', '1x', 'x1', '-1', '+1', '1.5', '1e3', ' 1', '1 ', '0x1f', 'NaN', 'Infinity', '١', '5\n', '05', '5', '5_',
  `5_${H10}`, `5_${H10.toLowerCase()}`, `5_${H10.slice(1)}`, `5_${H10}K`, `5_${H10}_${H10}`, `12_${H24}`, `12_${H24}_`, H10, H16, H24, H32,
  H24.toUpperCase(), `${H24}_123_${H16}`, `${H24}_1234567890123_${H16}`, `1_2_${H16}`, `1_2_3_${H16}`, `club.${H24}`, `a_b-c.${H24}`,
  `.${H24}`, 'init26f', `init26f_${H10}`, `first_in_${H10}`, `init26f_${H10.toLowerCase()}`, 'Init', 'a'.repeat(40), 'a'.repeat(41), '0123abcdef', '0123ABCDEF', 'ABCDEFGH18', 'ABCDEFGH19'];
const corpus = PREFIXES.flatMap((k) => [k, ...ARGS.map((a) => `${k}_${a}`)]);

it(`the table opens exactly what main's patterns took (${corpus.length} links, in Telegram and outside)`, async () => {
  for (const inTg of [true, false]) {
    h.tg.in = inTg;
    for (const p of corpus) {
      const before = { tab: h.ui.tab, club: h.ui.club };
      const main = MAIN.some((re) => re.test(p)) && (inTg || !p.startsWith('ms_'));
      const opened = openDeepLink(p, app);
      if (opened) { await tick(); await tick(); } // what it opened settles; a link not taken scheduled nothing
      const log = h.log.splice(0);
      expect([p, inTg, opened]).toEqual([p, inTg, main]);
      if (!opened) expect([p, log, h.ui.tab, h.ui.club]).toEqual([p, [], before.tab, before.club]);
      // an id the opener gets is a whole number, never NaN from a suffix that slipped through
      for (const v of log.flat(2)) if (typeof v === 'number') expect([p, Number.isSafeInteger(v)]).toEqual([p, true]);
      h.ui.tab = 'afisha'; h.ui.club = null;
    }
  }
}, 30_000);

it('a game I am still in opens again at launch; a link or a failed /api/me leaves it', () => {
  h.log.splice(0);
  expect(resumeGame({ game: 'spy', id: 9 }, 'ev_5', false)).toBe(false);
  expect(resumeGame({ game: 'spy', id: 9 }, undefined, true)).toBe(false);
  expect(resumeGame(null, undefined, false)).toBe(false);
  expect(h.log).toEqual([]);
  expect(resumeGame({ game: 'spy', id: 9 }, '', false)).toBe(true);
  expect(h.log.splice(0)).toEqual([['sheets.spy', undefined, 9]]);
});

it('what was tapped is its own sheet\'s: a later tap that opens first does not grow out of it', async () => {
  const row = {} as Element, chunk = (name: string) => () => Promise.resolve({ default: name as never });
  h.log.splice(0);
  riseFrom(row);
  const lost = lazy(chunk('Club'), {}), won = lazy(chunk('Form'), {});
  await Promise.all([lost, won]);
  expect(h.log.splice(0).map((x) => x[1])).toEqual(['Form']);
  expect(takeRise()).toBe(null);
  riseFrom(row);
  await lazy(chunk('Club'), {});
  expect(h.log.splice(0).map((x) => x[1])).toEqual(['Club']);
  expect(takeRise()?.el).toBe(row);
});

// A redirect loses callbacks: the gate must receive the whole parameter to replay after sign-in.
it.each([
  ['sj_0123abcdef', ['sheets.subject', '0123abcdef']],
  ['rv', ['sheets.subjects', true]],
] as const)('%s waits for sign-in with a replayable destination', async (p, target) => {
  h.guest = true;
  h.session.me = null;
  expect(await run(p)).toEqual({ opened: true, log: [['asStudent', p]] });
  h.guest = false;
  h.session.me = { student: { ms: true } };
  expect((await run(p, true)).log).toEqual([['asStudent', p], [...target]]);
});
