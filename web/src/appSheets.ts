import type { Component } from 'svelte';
import { t } from './lib/i18n/index.svelte';
import { fresh } from './lib/state/assistant.svelte';
import { chunks, lazy, warm } from './lib/state/openers';
import { asStudent, session, setLoginHook } from './lib/state/session.svelte';
import { sheets } from './lib/state/sheets';
import { open, overlays, say } from './lib/state/ui.svelte';
import { inTelegram, onIos } from './lib/tg';
import { deepLink } from './appLinks';
import { dmSheet } from './appLaunch';

// These sheets need the shell's per-launch state or their own chunk loaders.
export function installSheetOpeners() {
  // one sign-in sheet at a time, and none once Microsoft has confirmed me: a second one (Microsoft's return opening its
  // own over the waiting one) stayed under the first and asked a new student to sign in with Microsoft again (Nov 14)
  // The sign-in sheet and the question sheet are chunks with the Sheet they draw on: the first Afisha frame needs neither
  // (issue 339). They are fetched right after the first paint (warmNavigation), so a tap opens them in its frame.
  let Login: Component<any> | null = null;
  const loginSheet = () => import('./screens/sheets/LoginSheet.svelte').then((m) => (Login = m.default));
  const askSheet = () => import('./ui/Ask.svelte').then((m) => m.default);
  const offline = () => say(t('common.offline'), 'pleading_face_3d');
  sheets.login = (after, lock) => {
    if (session.me?.student?.ms) { after?.(); return; }
    // (asked twice while the chunk comes: the second finds the first open)
    const go = () => { if (Login && !overlays.some((o) => o.component === Login && !o.closing)) open(Login, { after, why: after ? 'go' : 'other', lock }); };
    if (Login) go(); else void loginSheet().then(go, offline);
  };
  sheets.ask = (q) => new Promise((done) => { void askSheet().then((Ask) => open(Ask, { ...q, done }), () => { offline(); done(false); }); });
  sheets.askText = ({ placeholder, max, tel, value, line, ...q }) => new Promise((done) => {
    void askSheet().then((Ask) => open(Ask, { ...q, input: { placeholder, max, tel, value, line }, done: (yes: boolean, text: string) => done(yes ? text : null) }), () => { offline(); done(null); });
  });
  sheets.deepLink = (p) => deepLink(p);

  // a new conversation opens with the keyboard up, as every AI app does. iOS raises it only for a focus inside the tap,
  // and the chunk may come later: a stand-in field takes the focus now, the assistant's own field takes it over as it
  // mounts (iOS keeps the keyboard across the move) with any words typed meanwhile; a reopened conversation keeps the
  // keyboard down to read it. The stand-in goes as it loses the focus, or soon after a failed load.
  const assistant = () => import('./screens/assistant/Assistant.svelte');
  sheets.assistant = (ctx) => asStudent(() => {
    // the keyboard stays down on opening (owner's recordings, Nov 17: the sheet settled in three jumps as the keyboard
    // squeezed it, twice); the greeting and the ready questions show whole, a tap on the field raises it. `fresh(ctx) &&`
    // brings the old way back
    const opener = document.activeElement as HTMLElement | null, focus = false && fresh(ctx);
    const keyboard = focus && onIos ? standIn() : null;
    void lazy(assistant, { ctx, focus, keyboard, opener }, 'sheet.assistant', ctx ? `${ctx.kind}:${ctx.id}` : '').then(() => setTimeout(() => keyboard?.remove(), 600));
  });
  function standIn(): HTMLInputElement {
    const f = document.createElement('input');
    f.tabIndex = -1; f.maxLength = 300; f.autocomplete = 'off'; f.setAttribute('aria-hidden', 'true');
    f.style.cssText = 'position:fixed;top:0;left:-10000px;width:1px;height:1px;opacity:0;border:0;padding:0;pointer-events:none';
    f.style.fontSize = '16px'; // iOS zooms into a smaller one
    document.body.append(f);
    f.focus({ preventScroll: true });
    f.addEventListener('blur', () => f.remove(), { once: true });
    return f;
  }

  setLoginHook((after, lock) => sheets.login(after, lock));

  function warmNavigation() {
    if (session.banned || session.revoked) return;
    void loginSheet().catch(() => {}); void askSheet().catch(() => {});
    warm(chunks.person); warm(chunks.club);
    if (inTelegram && session.me && !session.me.canDm) warm(dmSheet);
    // (the tabs' chunks: prebuild and warmChannel fetch them one per idle moment, not all in the first frame)
  }

  return warmNavigation;
}
