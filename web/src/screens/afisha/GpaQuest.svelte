<script lang="ts">
  // GPA Quest, an outside study game, whole over the app in a frame (its entries on Today, for testers: me.gpaquest).
  // A pane like any other: the capsule names it, Back (Telegram's, else ours) closes it and lands where it was opened.
  // The page gets two numbers in its address, no referrer: how many px of its top our capsule covers and of its foot the
  // home line (it reads up to 140 and 80). The sandbox leaves it its own storage and its sign-in window, never the app's
  // own window (no top navigation), `allow` only what its maker asked for.
  // Its sign-in (me.gqSignin, server logic/gpaquest.py): our sheet asks once, before the game loads (nothing of it behind,
  // no guest account flashing); then to each {type:'gpaquest-ready'} from that frame's window at that exact origin the
  // answer is {type:'kbtu-pass', pass}, a new pass for me after my yes, else null, posted to that origin alone. The pass
  // is never kept. "Play without signing in" holds while the pane is open. Off: no listener, no sheet, nothing sent.
  // The game has the whole screen, edge to edge, and keeps its own words clear of both; Telegram's row and the status bar
  // take its header's colour (owner, Dec 30).
  // One scene from the tap to the game: the badge tapped on Today is the badge here (data-rise, ui/rise.ts), on the game's
  // own colour from the first frame; the answer sends the words away and the badge to the middle, its dots hop while the
  // game loads under it, then the scene fades off the game. Back: the scene again, into the badge on Today.
  // Over the question a quiet "KBTU App × GPA Quest": a joint door, never a game of ours (owner, Dec 31).
  // Back and the menu (owner, Dec 31), the same window and origin checks as the sign-in's: the game says
  // {type:'gpaquest-back', can} on load and on each change; while can, every Back (ours, Telegram's, Android's, the
  // browser's, Escape) posts {type:'kbtu-back'} and the game answers with gpaquest-back again, the same can included (its
  // "really leave?" or a countdown). No answer within 1 s: the next Back closes. An iPhone's edge swipe has already slid the
  // screen under into view: it closes (lib/tg.ts). {type:'gpaquest-menu', items} puts the game's items in our four dots'
  // shelf; a tap posts {type:'kbtu-menu', id}. A new load of the frame starts at can false and our own menu.
  // Opened from its notice (go, server gpaquest_notices.py): after the first gpaquest-ready (and its pass) the game gets
  // {type:'kbtu-open', go}, once. {type:'gpaquest-notify-settings'} opens our switches for its notices over the game
  // (me.gqNotices; Back returns to it): the browser lets no frame of another site ask for notifications itself.
  import BookOpen from '@lucide/svelte/icons/book-open';
  import ChartColumn from '@lucide/svelte/icons/chart-no-axes-column';
  import CircleHelp from '@lucide/svelte/icons/circle-help';
  import CircleSmall from '@lucide/svelte/icons/circle-small';
  import Flag from '@lucide/svelte/icons/flag';
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import House from '@lucide/svelte/icons/house';
  import Settings from '@lucide/svelte/icons/settings';
  import Trophy from '@lucide/svelte/icons/trophy';
  import User from '@lucide/svelte/icons/user';
  import { flushSync, onMount, untrack } from 'svelte';
  import { api, ApiErr } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { paintFor, theme } from '../../lib/state/theme.svelte';
  import { overlays, ui } from '../../lib/state/ui.svelte';
  import { holdSwipes, openLink, paint } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import { calm } from '../../ui/fold';
  import { motion } from '../../ui/motion';
  import Pane from '../../ui/Pane.svelte';

  const GPAQUEST_URL = 'https://gpaquest.web.app/';
  const ORIGIN = 'https://gpaquest.web.app';
  const LINKS = [['gq.siPrivacy', `${GPAQUEST_URL}privacy/`], ['gq.siRules', `${GPAQUEST_URL}pravila/`]] as const;
  let { overlay, go: screen }: { overlay: Overlay; go?: string } = $props();
  let opening = untrack(() => screen); // the notice's screen, sent once
  let el: HTMLDivElement, mark: HTMLDivElement, frame = $state<HTMLIFrameElement>(), src = $state('');
  const signin = !!session.me?.gqSignin; // as the pane opened
  // a yes read from the launch copy is asked again: it may have been taken back, restored away or reworded since
  let answer = $state<'ask' | 'yes' | 'no'>(!signin ? 'no' : session.boardKnown && session.me?.gqConsent === true ? 'yes' : 'ask');
  let agreed: Promise<unknown> = Promise.resolve();
  let held: Window | null = null; // the frame that already has a pass
  let asking: Promise<string | null> | null = null; // readies close together share one pass request

  onMount(() => { // this phone's own insets, as .gq's padding resolves them; once: a new address would start the game over
    const c = getComputedStyle(el), px = (v: string, max: number) => Math.min(max, Math.ceil(parseFloat(v) || 0));
    src = `${GPAQUEST_URL}?top=${px(c.paddingTop, 140)}&bottom=${px(c.paddingBottom, 80)}`;
  });
  let can = false, asked = 0, heard = false; // a screen to step back to; when our oldest unanswered kbtu-back went; a word since the last load
  let items = $state<{ id: string; label: string; icon: string }[]>([]);
  onMount(() => { // before the frame exists, gone with the pane
    const onMessage = (e: MessageEvent) => {
      const win = frame?.contentWindow, d = e.data as { type?: unknown; can?: unknown; items?: unknown } | null;
      if (e.origin !== ORIGIN || !win || e.source !== win) return;
      if (d?.type === 'gpaquest-ready') void (signin ? give(win) : Promise.resolve()).then(() => open(win));
      else if (d?.type === 'gpaquest-notify-settings' && session.me?.gqNotices) void sheets.settings('gq');
      else if (d?.type === 'gpaquest-back') { can = d.can === true; asked = 0; heard = true; }
      else if (d?.type === 'gpaquest-menu') { items = menuOf(d.items); heard = true; }
    };
    addEventListener('message', onMessage);
    return () => removeEventListener('message', onMessage);
  });
  /** Back on this pane: true when the game takes it (a step inside), false when the pane closes */
  overlay.back = () => {
    const win = frame?.contentWindow, now = performance.now();
    if (!can || !win || (asked && now - asked > 1000)) return false; // its first screen, or it never answered the last one
    asked ||= now;
    win.postMessage({ type: 'kbtu-back' }, ORIGIN);
    return true;
  };
  // ponytail: a cross-origin frame tells no navigation's start, so a word the old page sent after its load keeps its state
  // for a new page that says nothing: a stale can costs one silent Back (1 s), a stale menu stays. Upgrade: a hello per load.
  function reload() { if (!heard) { can = false; items = []; } heard = false; asked = 0; }
  const ICONS: Record<string, typeof BookOpen> = { book: BookOpen, trophy: Trophy, settings: Settings, flag: Flag, user: User, help: CircleHelp, home: House, chart: ChartColumn };
  /** the game's items, each checked alone: a bad one is dropped, at most 6 stay */
  function menuOf(v: unknown): { id: string; label: string; icon: string }[] {
    const ok = (x: unknown): x is { id: string; label: string; icon?: unknown } => !!x && typeof x === 'object'
      && typeof (x as { id?: unknown }).id === 'string' && /^[a-z0-9-]{1,32}$/.test((x as { id: string }).id)
      && typeof (x as { label?: unknown }).label === 'string' && /^[^\p{Cc}]{1,24}$/u.test((x as { label: string }).label) && !!(x as { label: string }).label.trim();
    return (Array.isArray(v) ? v : []).filter(ok).slice(0, 6).map((x) => ({ id: x.id, label: x.label, icon: typeof x.icon === 'string' ? x.icon : '' }));
  }
  // the game's items in our four dots' shelf (the web app's pills; inside Telegram on a phone there are none); until then, ours.
  // A new list is put into the same action: the shelf stays open with the new words
  $effect(() => {
    const tiles = items.map((x) => ({ label: x.label, icon: ICONS[x.icon] ?? CircleSmall, onselect: () => frame?.contentWindow?.postMessage({ type: 'kbtu-menu', id: x.id }, ORIGIN) }));
    if (!ui.pills || !tiles.length) { overlay.action = undefined; return; }
    untrack(() => { if (overlay.action?.tiles) overlay.action.tiles = tiles; else overlay.action = { label: t('web.menu'), haspopup: 'menu', tiles, run: () => {} }; });
  });
  async function give(win: Window) {
    let pass: string | null = null;
    if (answer === 'yes') {
      try { pass = await (asking ??= agreed.then(() => api.gqPass()).then((r) => r.pass).finally(() => { asking = null; })); } catch (e) {
        if (e instanceof ApiErr && e.code === 'rate_limited' && held === win) return; // too many asks: the pass already given stands, never a guest after it
        pass = null; // any other failure: a guest
      }
    }
    // the same frame, the pane open (a navigation inside the frame keeps its window: postMessage's origin is the guard)
    if (frame?.contentWindow === win) { if (pass) held = win; win.postMessage({ type: 'kbtu-pass', pass }, ORIGIN); }
  }
  function open(win: Window) {
    if (!opening || frame?.contentWindow !== win) return;
    win.postMessage({ type: 'kbtu-open', go: opening }, ORIGIN);
    opening = undefined;
  }
  /** the answer: the words leave and the badge glides to the middle, in one movement */
  function go(to: 'yes' | 'no') {
    const top = () => mark.getBoundingClientRect().top, was = top();
    flushSync(() => { answer = to; });
    if (!calm()) mark.animate({ transform: [`translateY(${was - top()}px)`, 'none'] }, { duration: motion().slow, easing: motion().easeSpring });
  }
  function leave(node: HTMLElement) { // out of the layout where it stands: the badge has the middle at once, and they are gone before it comes
    Object.assign(node.style, { position: 'absolute', inset: 'auto 0 var(--safe-bottom)' });
    return { duration: calm() ? 0 : motion().base, css: (t: number, u: number) => `opacity: ${1 - u * 2.5}; transform: translateY(${u * 12}px)` };
  }
  function signIn() {
    go('yes');
    if (session.me) session.me.gqConsent = true;
    agreed = api.gqAgree().catch(() => { if (session.me) delete session.me.gqConsent; });
  }

  let phase = $state<'loading' | 'ready' | 'failed'>(globalThis.navigator?.onLine === false ? 'failed' : 'loading');
  let reached: Promise<boolean> = new Promise(() => {});
  // a frame from another site tells no failure (its error page loads too, and the scene faded onto it): a quiet ask for
  // the same address beside it does (no-cors: it fails only when nothing answers). That, no network, or no load in 20 s
  // of the app in view (time away in another app is no chance to load) is "could not open"
  $effect(() => {
    if (phase !== 'loading' || answer === 'ask' || !src) return;
    let live = true, id: ReturnType<typeof setTimeout> | undefined;
    const fail = () => { if (live && phase === 'loading') phase = 'failed'; };
    reached = fetch(src, { mode: 'no-cors', cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer' }).then(() => true, () => { fail(); return false; });
    const count = () => { clearTimeout(id); if (!document.hidden) id = setTimeout(fail, 20_000); };
    count();
    document.addEventListener('visibilitychange', count);
    return () => { live = false; clearTimeout(id); document.removeEventListener('visibilitychange', count); };
  });
  /** the frame in: reached, and the pane's opening over (a game that came at once stood in the growing box, scaled) */
  async function loaded() {
    if (!(await reached)) return;
    await Promise.allSettled(el.closest('.pane')?.getAnimations().map((a) => a.finished) ?? []);
    if (phase === 'loading') phase = 'ready';
  }
  function retry() { heard = false; reload(); phase = globalThis.navigator?.onLine === false ? 'failed' : 'loading'; } // the frame comes back new
  // the capsule and our pills: dark, on its colour; the phone's own bars take it with the tap and give it back as Back starts
  $effect(() => { overlay.theme = 'dark'; overlay.tint = 'var(--gpaquest-head)'; });
  $effect(() => {
    // Back as the badge glides: it stays where it is (Pane measures it now, and it went on moving under the way back)
    if (overlay.closing) { for (const a of mark.getAnimations()) { a.commitStyles(); a.cancel(); } paintFor(theme.current); return; }
    // a page over the game (the map, News) has the bars; they come back once it has passed off the top (its door's
    // crossing, Overlay.front), and again after it is gone (its own teardown paints the app's colours)
    if (overlays.slice(overlays.indexOf(overlay) + 1).some((o) => o.front !== false)) return;
    const c = getComputedStyle(document.documentElement), of = (n: string) => c.getPropertyValue(n).trim();
    paint(of('--gpaquest-head'), of(phase === 'ready' ? '--gpaquest-foot' : '--gpaquest-head'));
  });
  onMount(() => () => { if (!overlay.closing) paintFor(theme.current); }); // taken away without a Back (after one, a pane opened since has the bars)
  onMount(holdSwipes); // every drag is the game's while it is open
</script>

<Pane {overlay} title={t('gq.name')} icon={Gamepad2} grows>
  <div class="gq theme-dark" bind:this={el}>
    {#if answer !== 'ask' && src && phase !== 'failed'}
      <iframe {src} title={t('gq.name')} allow="clipboard-write; web-share; autoplay; fullscreen" referrerpolicy="no-referrer" bind:this={frame}
        sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox"
        class:on={phase === 'ready'} onload={() => { reload(); void loaded(); }}></iframe>
    {/if}
    <div class="scene" class:busy={answer !== 'ask' && phase === 'loading'} class:off={phase === 'ready' && !overlay.closing}>
      <div class="room"><div class="mark" data-rise aria-hidden="true" bind:this={mark}><i class="bar"></i><i class="stem"></i><i class="dot"></i><i class="dot two"></i></div></div>
      {#if answer === 'ask'}
        <section class="ask stagger" aria-labelledby="gq-ask" out:leave>
          <p class="with">{t('gq.siWith')}</p>
          <!-- the two names never break over a line -->
          <h2 id="gq-ask">{t('gq.siTitle').replace(/(GPA|KBTU) /g, '$1\u00a0')}</h2>
          <p>{t('gq.siText')}</p>
          <p class="links">{#each LINKS as [key, url]}<a href={url} onclick={(e) => { e.preventDefault(); openLink(url); }}>{t(key)}</a>{/each}</p>
          <div class="acts">
            <Button kind="primary" size="l" full onclick={signIn}>{t('gq.siOk')}</Button>
            <Button kind="secondary" size="l" full onclick={() => go('no')}>{t('gq.siGuest')}</Button>
          </div>
        </section>
      {:else if phase === 'failed'}<div class="failed"><EmptyState title={t('gq.failed')} onretry={retry} /></div>{/if}
    </div>
  </div>
</Pane>

<style>
  .gq { position: absolute; inset: 0; padding: calc(var(--head-bottom) + 6px) 0 var(--safe-bottom); }
  :global(.pane:has(.gq)) { --status-ground: var(--gpaquest-head); background: var(--gpaquest-head); } /* the Home Screen app's strip (lib/statusColor.ts) */
  iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; opacity: 0; }
  iframe.on { opacity: 1; } /* whole at once: the scene over it is what fades */
  /* quiet fills lie on the scene's own ground */
  .scene { --mark: clamp(64px, 16vh, 132px); --surface-solid: var(--gpaquest-head); position: absolute; inset: 0; padding: inherit; display: flex; flex-direction: column; overflow: hidden auto;
    background: var(--gpaquest-head); transition: opacity var(--t-base) var(--ease); }
  .scene.off { opacity: 0; visibility: hidden; pointer-events: none; transition: opacity var(--t-slow) var(--ease-spring), visibility 0s var(--t-slow); }
  .room { flex: 1 0 auto; display: grid; place-items: center; padding: var(--s-2); }
  .off .room { transform: scale(1.12); transition: transform var(--t-slow) var(--ease-spring); } /* back at once: Pane measures the badge as Back starts */
  /* the game's badge in its own parts, so its dots can move */
  .mark { position: relative; width: var(--mark); aspect-ratio: 1; border-radius: 26%; background: var(--gpaquest-tile); box-shadow: var(--elev-4); }
  .mark i { position: absolute; background: var(--gpaquest-gold); }
  .mark .bar { left: 25.8%; top: 26.6%; width: 48.4%; height: 9%; }
  .mark .stem { left: 45.3%; top: 26.6%; width: 9.4%; height: 46.9%; }
  .mark .dot { left: 28.5%; top: 49.6%; width: 14.1%; height: 14.1%; border-radius: 50%; background: var(--gpaquest-dot); }
  .mark .two { left: 57.4%; }
  .busy .dot { animation: hop 1s var(--t-base) infinite; }
  .busy .two { animation-delay: calc(var(--t-base) + 0.5s); }
  :global(html.lowfx) .busy .dot { animation: none; } /* as strong as .busy .dot, or it never won */
  @media (prefers-reduced-motion: reduce) { .busy .dot { animation: none; } .off .room { transform: none; } }
  :global(html.lowfx) .off .room { transform: none; }
  @keyframes hop {
    0%, 50%, 100% { transform: none; animation-timing-function: cubic-bezier(.2, .7, .4, 1); }
    25% { transform: translateY(-85%); animation-timing-function: cubic-bezier(.6, 0, .8, .3); }
  }
  .ask { flex: none; padding: 0 var(--s-6) var(--s-6); display: flex; flex-direction: column; align-items: center; gap: var(--s-3); text-align: center; }
  h2 { font: var(--type-title); letter-spacing: var(--track-title); text-wrap: balance; }
  .ask p { max-width: 340px; font: var(--type-body); letter-spacing: var(--track-body); color: var(--text-2); text-wrap: pretty; }
  .ask .with { font: var(--type-label); letter-spacing: 0.01em; color: var(--text-2); white-space: nowrap; }
  .ask .links { display: flex; flex-wrap: wrap; justify-content: center; gap: 0 var(--s-5); }
  .links a { padding: var(--s-4) 0; font: var(--type-label); color: var(--text); text-decoration: none; }
  .acts { width: min(100%, 280px); display: flex; flex-direction: column; gap: var(--s-2); }
  .failed { position: absolute; inset: calc(50% + (var(--head-bottom) + var(--mark)) / 2) 0 auto; }
  @media (max-height: 640px) {
    .scene { --mark: 56px; } /* both buttons of the sheet stay whole on the smallest phone */
    h2 { font: var(--type-section); letter-spacing: var(--track-section); }
    .ask { gap: var(--s-2); padding-bottom: var(--s-4); }
  }
</style>
