// The few sheets App opens itself (lib/state/openers.ts has the rest): the sign-in, the question sheet, the assistant,
// DMP's registry, the consent's ask again, an achievement's celebration, a deep link.
import type { Component } from 'svelte';
import { t } from '../i18n/index.svelte';
import { count } from '../stats';
import { deepLink, resume } from './links';
import { celebrate } from './moments';
import { lazy } from './openers';
import { areaOn, asStudent, session, setLoginHook, onlyOpen, wanted } from './session.svelte';
import { sheets } from './sheets';
import { open, overlays, say } from './ui.svelte';

// one sign-in sheet at a time, and none once Microsoft has confirmed me: a second one (Microsoft's return opening its
// own over the waiting one) stayed under the first and asked a new student to sign in with Microsoft again (Nov 14)
// The sign-in sheet and the question sheet are chunks with the Sheet they draw on: the first Afisha frame needs neither
// (issue 339). They are fetched right after the first paint (App's warmNavigation), so a tap opens them in its frame.
// Which one: the university's (LoginSheet) or, on a client's deployment, the organiser's member list by an e-mail
// code (MemberLoginSheet). The warm-up may fetch one before /api/me says which, so the choice is kept beside it.
let Login: Component<any> | null = null, loginList = false;
export const loginSheet = () => { const list = !!session.me?.memberList; return (list ? import('../../screens/sheets/MemberLoginSheet.svelte') : import('../../screens/sheets/LoginSheet.svelte')).then((m) => { Login = m.default; loginList = list; }); };
export const askSheet = () => import('../../ui/Ask.svelte').then((m) => m.default);
const offline = () => say(t('common.offline'), 'pleading_face_3d');
// the keyboard stays down on opening (owner's recordings, Nov 17: the sheet settled in three jumps as the keyboard
// squeezed it, twice); the greeting and the ready questions show whole, a tap on the field raises it
const assistant = () => import('../../screens/assistant/Assistant.svelte');
let registryOpened = false; // in this launch, by any path: the desk's auto-open stays off after it (lib/desk.ts)
export const registryWasOpened = () => registryOpened;

// consent: the policy gate asks again (App's own state)
export function setShellSheets(consent: () => void) {
  sheets.login = (after, lock) => {
    if (session.me?.student?.ms || session.me?.demo) { after?.(); return; }
    const list = !!session.me?.memberList;
    if (!areaOn('portal') && !list) { say(t('login.closed'), 'locked_3d'); return; } // no sign-in of any kind here: nothing to open
    if (!after) onlyOpen();
    // (asked twice while the chunk comes: the second finds the first open)
    const go = () => { if (Login && !overlays.some((o) => o.component === Login && !o.closing)) open(Login, { after: after ?? (() => resume()), again: after ? wanted() : null, lock }); };
    if (Login && loginList === list) go(); else return loginSheet().then(go, offline);
  };
  sheets.ask = (q) => new Promise((done) => { void askSheet().then((Ask) => open(Ask, { ...q, done }), () => { offline(); done(false); }); });
  sheets.choose = (q) => new Promise((done) => {
    void askSheet().then((Ask) => open(Ask, { ...q, even: true, done: (yes: boolean, _: string, gone?: boolean) => done(gone ? null : yes) }), () => { offline(); done(null); });
  });
  sheets.askText = ({ placeholder, max, tel, value, line, exact, count, ...q }) => new Promise((done) => {
    void askSheet().then((Ask) => open(Ask, { ...q, input: { placeholder, max, tel, value, line, exact, count }, done: (yes: boolean, text: string) => done(yes ? text : null) }), () => { offline(); done(null); });
  });
  sheets.deepLink = (p) => deepLink(p);
  sheets.assistant = (ctx) => asStudent(() => {
    const opener = document.activeElement as HTMLElement | null;
    void lazy(assistant, { ctx, opener }, 'sheet.assistant', ctx ? `${ctx.kind}:${ctx.id}` : '');
  });
  sheets.consent = consent;
  sheets.registry = (focus?: 'memos') => { registryOpened = true; return lazy(() => import('../../screens/dmp/RegistrySheet.svelte'), { focus }); };
  sheets.celebrate = () => void celebrate();
  setLoginHook((after, lock) => {
    const again = wanted();
    if (again) count('intent.want');
    void sheets.login(() => { if (again) count('intent.complete'); after(); }, lock);
  });
}
