<script lang="ts" module>
  let latest = 0; // the newest pane: a closing one gives the bars back only while no newer one has them
</script>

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
  // One move from the tap to the game (owner, Jan 1: the old opening "has to be completely redone"): the tapped thing itself
  // opens into the pane (Pane's door, `door` below): its shape (a clip from its rect and corners to past the screen's), its
  // picture onto the sign-in's art and its badge onto ours, while the game's ground fades in under them; the bars take the
  // game's colour once the shape covers the top. The words come only after the shape has settled. The answer: the words
  // leave first, then the two apps' icons join into the game's badge in the middle, which breathes while the game loads,
  // then opens into it (a circle out of the badge). Back: the same road into what was tapped, from wherever it stands.
  // The sign-in is a door of two apps, "KBTU App × GPA Quest", never a game of ours (owner, Dec 31).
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
  import Bell from '@lucide/svelte/icons/bell';
  import Flag from '@lucide/svelte/icons/flag';
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import Globe from '@lucide/svelte/icons/globe';
  import IdCard from '@lucide/svelte/icons/id-card';
  import Users from '@lucide/svelte/icons/users';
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
  import Pane, { type Door } from '../../ui/Pane.svelte';
  import { shown } from '../../ui/rise';
  import art from '../../assets/gpaquest/banner.webp';

  const GPAQUEST_URL = 'https://gpaquest.web.app/';
  const ORIGIN = 'https://gpaquest.web.app';
  const LINKS = [['gq.siPrivacy', `${GPAQUEST_URL}privacy/`], ['gq.siRules', `${GPAQUEST_URL}pravila/`]] as const;
  const FACTS = [[Globe, 'gq.siSite'], [IdCard, 'gq.siGets'], [Users, 'gq.siSeen'], [Bell, 'gq.siNotify']] as const; // every fact of the yes, one a row
  let { overlay, go: screen }: { overlay: Overlay; go?: string } = $props();
  let opening = untrack(() => screen); // the notice's screen, sent once
  let el: HTMLDivElement, mark: HTMLDivElement, pic: HTMLElement, ground: HTMLElement, veil: HTMLElement, frame = $state<HTMLIFrameElement>(), src = $state('');
  const me = ++latest;
  let settled = $state(true), topped = $state(true); // the opening over (the words may come); the shape over the top (the bars may turn)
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
  /** the answer: the words leave first, then KBTU App's icon slides into the game's and that one glides to the middle */
  function go(to: 'yes' | 'no') {
    const icons = [...el.querySelectorAll<HTMLElement>('.pair > *')], was = icons.map((n) => n.getBoundingClientRect());
    flushSync(() => { answer = to; });
    if (calm()) return;
    icons.forEach((n, i) => {
      const r = n.getBoundingClientRect();
      n.animate({ transform: [`translate(${was[i].left - r.left}px, ${was[i].top - r.top}px)`, 'none'], ...(n !== mark ? { opacity: [1, 0] } : {}) },
        { duration: motion().slow, delay: motion().fast, easing: motion().easeSpring, fill: 'backwards', id: 'glide' });
    });
  }
  function leave(node: HTMLElement) { // out of the layout where it stands: the badge has the middle at once, and they are gone before it moves
    Object.assign(node.style, { position: 'absolute', inset: 'auto 0 var(--safe-bottom)' });
    return { duration: calm() ? 0 : motion().fast + 40, css: (t: number, u: number) => `opacity: ${t * t}; transform: translateY(${u * 10}px)` };
  }

  // The door (ui/Pane): out of what was tapped (a Today card, a row's or a circle's badge) and back into it. Transforms,
  // opacity and clips alone; the pane's own box never moves, so the game's page in it (consent given) loads at its size.
  const D = () => motion().spring, OVER = 'inset(-18px round 44px)'; // past the edges with a phone's corners: no light line in its last frames
  const parts = (from: Element) => { const card = from.closest('.hc'); return { box: card ?? from, art: card?.querySelector('.top img') ?? null, face: card ? card.querySelector('.av img') : from }; };
  const inView = (r: { width: number; top: number; bottom: number; left: number; right: number }) => r.width > 0 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth;
  function round(n: Element | null): number { // the thing's corner: its own or a clipping parent's (a circle's ring, a print's frame)
    for (let i = 0; n && i < 4; i++, n = n.parentElement) {
      const r = getComputedStyle(n).borderTopLeftRadius;
      if (r && parseFloat(r)) return r.endsWith('%') ? (parseFloat(r) / 100) * n.getBoundingClientRect().width : parseFloat(r);
    }
    return 0;
  }
  /** the box of `n` as it stands now, against its own layout box: a transform onto `to` (top left corners together, its width) */
  const onto = (to: { left: number; top: number; width: number }, at: DOMRect) => `translate(${to.left - at.left}px, ${to.top - at.top}px) scale(${to.width / at.width})`;
  /** each part's keyframes between the thing and the pane at rest (out: the way back, from where each stands now);
   *  null: the thing is gone or off the screen */
  function flights(from: Element, pane: HTMLElement, out: boolean): [Element, Keyframe[]][] | null {
    const { box, art: thing, face } = parts(from), p = pane.getBoundingClientRect(), b = box.getBoundingClientRect();
    if (!inView(b)) return null;
    const way = (rest: Keyframe, there: Keyframe) => (out ? [rest, there] : [there, rest]);
    const cut = `inset(${b.top - p.top}px ${p.right - b.right}px ${p.bottom - b.bottom}px ${b.left - p.left}px round ${round(box)}px)`;
    const fade = out ? [{ opacity: 1 }, { opacity: 1, offset: 0.55 }, { opacity: 0 }] : [{ opacity: 0 }, { opacity: 1, offset: 0.35 }, { opacity: 1 }];
    const list: [Element, Keyframe[]][] = [[pane, way({ clipPath: OVER }, { clipPath: cut })], [ground, fade], [veil, fade]];
    for (const [ours, theirs, k] of [[pic, thing, 0], [mark, face, 0.26]] as const) {
      for (const a of ours.getAnimations()) { if (a.id === 'glide') a.commitStyles(); a.cancel(); } // the glide stops where it stands
      const now = ours.getBoundingClientRect(), was = ours.style.transform;
      ours.style.transform = '';
      const at = ours.getBoundingClientRect(), to = theirs && shown(theirs);
      ours.style.transform = was;
      if (!to || !inView(to)) { list.push([ours, fade]); continue; }
      const here = was ? onto(now, at) : 'none';
      list.push([ours, way({ transform: here, clipPath: `inset(0 round ${k * at.width}px)` }, { transform: onto(to, at), clipPath: `inset(0 round ${round(theirs) * (at.width / to.width)}px)` })]);
    }
    if (out) for (const n of el.querySelectorAll('[data-fade]')) if (+getComputedStyle(n).opacity) list.push([n, [{ opacity: 1 }, { opacity: 0, offset: 0.25 }, { opacity: 0 }]]);
    return list;
  }
  let flying: Animation[] = [];
  const fly = (list: [Element, Keyframe[]][], out: boolean) => (flying = list.map(([n, f]) => {
    (n as HTMLElement).style.transformOrigin = '0 0';
    return n.animate(f, { duration: D(), easing: motion().easeSpring, fill: out ? 'forwards' : 'none' });
  }));
  /** the bars turn once the shape covers the top (opening) or leaves it (back): never a strip of the game's colour over the page */
  function bars(pane: HTMLElement, on: boolean, at: number) {
    pane.dataset.behind = ''; // lib/statusColor: the Home Screen app's strip skips it meanwhile
    topped = false;
    setTimeout(() => { if (on) { delete pane.dataset.behind; topped = true; } else if (latest === me) paintFor(theme.current); }, at);
  }
  const door: Door = (from, pane) => {
    const list = flights(from, pane, false);
    if (!list) return null;
    settled = false;
    pane.classList.add('growing');
    const rise = fly(list, false)[0];
    rise.finished.then(() => { for (const n of [pic, mark]) n.style.transformOrigin = ''; }, () => {});
    const words = setTimeout(() => { settled = true; }, D() * 0.6); // the shape stands by then (its curve's long tail moves a few px)
    bars(pane, true, D() * 0.35);
    return { open: rise, shut: () => {
      if (rise.playState === 'running' || rise.pending) { // Back in the middle: the same animations, the other way, from where they are
        clearTimeout(words);
        for (const a of flying) { a.effect?.updateTiming({ fill: 'both' }); a.reverse(); }
        bars(pane, false, D() * 0.3);
        return rise;
      }
      const back = flights(from, pane, true);
      if (!back) return null;
      bars(pane, false, D() * 0.12);
      return fly(back, true)[0];
    } };
  };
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
  /** the frame in: reached, and the pane's opening over (a game that came at once waits under the growing shape) */
  async function loaded() {
    if (!(await reached)) return;
    await Promise.allSettled(el.closest('.pane')?.getAnimations().map((a) => a.finished) ?? []);
    if (phase === 'loading') phase = 'ready';
  }
  function retry() { heard = false; reload(); phase = globalThis.navigator?.onLine === false ? 'failed' : 'loading'; } // the frame comes back new
  // the capsule and our pills: dark, on its colour, and the phone's own bars take it, once the shape covers the top; they
  // are given back as the way back leaves it (bars), at once when Back goes the plain way
  $effect(() => { if (topped) { overlay.theme = 'dark'; overlay.tint = 'var(--gpaquest-head)'; } });
  $effect(() => {
    // Back as the icons glide: they stay where they are (the door measures them now, and they went on moving under the way back)
    if (overlay.closing) {
      // (the door's own flights, begun in this same flush, are left alone)
      for (const n of el.querySelectorAll('.pair > *')) for (const a of n.getAnimations()) { if (a.id === 'glide') { a.commitStyles(); a.cancel(); } else if (a.id === 'reveal') a.cancel(); }
      queueMicrotask(() => { if (topped) paintFor(theme.current); }); // the door's way back, if any, has begun: it turns them itself
      return;
    }
    if (!topped) return;
    // a page over the game (the map, News) has the bars; they come back once it has passed off the top (its door's
    // crossing, Overlay.front), and again after it is gone (its own teardown paints the app's colours)
    if (overlays.slice(overlays.indexOf(overlay) + 1).some((o) => o.front !== false)) return;
    const c = getComputedStyle(document.documentElement), of = (n: string) => c.getPropertyValue(n).trim();
    paint(of('--gpaquest-head'), of(opened ? '--gpaquest-foot' : '--gpaquest-head'));
  });
  onMount(() => () => { if (!overlay.closing) paintFor(theme.current); }); // taken away without a Back (after one, a pane opened since has the bars)
  onMount(holdSwipes); // every drag is the game's while it is open
  // ready: the badge opens into the game, a circle out of its middle over the whole screen; the scene goes once it is over
  // (a game that came while the icons still glide waits for them: it opens out of the badge where it lands)
  let opened = $state(false);
  $effect(() => {
    if (phase !== 'ready' || !frame) { opened = false; return; }
    if (calm()) { opened = true; return; }
    const f = frame;
    let live = true;
    void Promise.allSettled(mark.getAnimations().filter((a) => a.id === 'glide').map((a) => a.finished)).then(() => {
      if (!live || overlay.closing) return;
      const m = mark.getBoundingClientRect(), g = el.getBoundingClientRect();
      const x = m.left + m.width / 2 - g.left, y = m.top + m.height / 2 - g.top, r = Math.ceil(Math.hypot(Math.max(x, g.width - x), Math.max(y, g.height - y)));
      opened = true;
      f.animate({ clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] }, { duration: motion().slow + 80, easing: 'cubic-bezier(.55, 0, .25, 1)' });
      mark.animate({ transform: ['none', 'scale(1.16)'], opacity: [1, 0] }, { duration: motion().base, easing: motion().ease, fill: 'forwards', id: 'reveal' });
    });
    return () => { live = false; };
  });
</script>

<Pane {overlay} title={t('gq.name')} icon={Gamepad2} {door}>
  <div class="gq theme-dark" bind:this={el}>
    <div class="ground" bind:this={ground}></div>
    {#if answer !== 'ask' && src && phase !== 'failed'}
      <iframe {src} title={t('gq.name')} allow="clipboard-write; web-share; autoplay; fullscreen" referrerpolicy="no-referrer" bind:this={frame}
        sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox"
        class:on={opened} class:gone={overlay.closing} onload={() => { reload(); void loaded(); }}></iframe>
    {/if}
    <div class="scene" class:busy={answer !== 'ask' && phase === 'loading'} class:off={opened && !overlay.closing} class:in={settled} class:asked={answer !== 'ask'} class:closing={overlay.closing}>
      <div class="art" bind:this={pic} aria-hidden="true"><img src={art} alt="" width="1000" height="562" decoding="async" draggable="false" /><i class="melt" bind:this={veil}></i></div>
      <div class="room">
        <!-- the two apps' icons; on the answer KBTU App's slides into the game's -->
        <div class="pair" aria-hidden="true">
          <span class="kbtu" data-fade><img src="/icon-192.png" alt="" width="192" height="192" decoding="async" draggable="false" /></span>
          <span class="x" data-fade>×</span>
          <div class="mark" bind:this={mark}><i class="bar"></i><i class="stem"></i><i class="dot"></i><i class="dot two"></i></div>
        </div>
        {#if answer !== 'ask' && phase !== 'failed'}<p class="cred" data-fade>{t('gq.siWith')}</p>{/if}
      </div>
      {#if answer === 'ask'}
        <section class="ask" aria-labelledby="gq-ask" out:leave data-fade>
          <p class="with">{t('gq.siWith')}</p>
          <!-- the two names never break over a line -->
          <h2 id="gq-ask">{t('gq.siTitle').replace(/(GPA|KBTU) /g, '$1\u00a0')}</h2>
          <ul class="facts">{#each FACTS as [Icon, key]}<li><Icon size={18} strokeWidth={1.75} aria-hidden="true" /><span>{t(key)}</span></li>{/each}</ul>
          <p class="links">{#each LINKS as [key, url]}<a href={url} onclick={(e) => { e.preventDefault(); openLink(url); }}>{t(key)}</a>{/each}</p>
          <div class="acts">
            <Button kind="primary" size="l" full onclick={signIn}>{t('gq.siOk')}</Button>
            <Button kind="plain" size="l" full onclick={() => go('no')}>{t('gq.siGuest')}</Button>
          </div>
        </section>
      {:else if phase === 'failed'}<div class="failed" data-fade><EmptyState title={t('gq.failed')} onretry={retry} /></div>{/if}
    </div>
  </div>
</Pane>

<style>
  .gq { position: absolute; inset: 0; padding: calc(var(--head-bottom) + 6px) 0 var(--safe-bottom); }
  /* the pane is clear: its ground is .ground, so the tapped card shows through it for the first frames of the door */
  :global(.pane:has(.gq)) { --status-ground: var(--gpaquest-head); background: transparent; box-shadow: none; } /* the Home Screen app's strip (lib/statusColor.ts) */
  .ground { position: absolute; inset: 0; background: var(--gpaquest-glow), var(--gpaquest-head); }
  iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; opacity: 0; }
  iframe.on { z-index: 1; opacity: 1; } /* over the scene, opened out of the badge (the circle) */
  iframe.gone { opacity: 0; transition: opacity var(--t-fast) var(--ease); } /* Back: the scene again, on its way into the card */
  /* quiet fills lie on the scene's own ground */
  .scene { --mark: clamp(56px, 8.5vh, 72px); --surface-solid: var(--gpaquest-head); position: absolute; inset: 0; z-index: 0; padding: inherit; display: flex; flex-direction: column; overflow: hidden auto; }
  .scene.off { visibility: hidden; transition: visibility 0s calc(var(--t-slow) + 80ms); } /* under the game once its circle has opened */
  /* the game's art: the Today card's picture opens onto it; its foot melts into the ground */
  .art { position: absolute; top: 0; left: 0; width: 100%; aspect-ratio: 1000 / 562; pointer-events: none; transition: opacity var(--t-base) var(--ease); }
  .art img { display: block; width: 100%; height: 100%; }
  .melt { position: absolute; inset: 0; background: linear-gradient(var(--gpaquest-head-0) 30%, var(--gpaquest-head-70) 70%, var(--gpaquest-head)); }
  .asked:not(.closing) .art { opacity: 0; }
  /* the icons: just under the art's foot while it asks, alone in the middle after the answer */
  .room { position: relative; z-index: 1; flex: none; display: grid; justify-items: center; align-content: end; padding: max(var(--s-2), calc(56.2% - var(--head-bottom) - 6px - var(--mark) * 0.6)) var(--s-6) var(--s-4); }
  .asked .room { flex: 1 0 auto; align-content: center; padding: var(--s-2); }
  .asked .room:last-child { position: absolute; inset: 0; } /* alone: the middle of the whole screen, not of what the capsule leaves (owner, Jan 1) */
  .pair { position: relative; display: flex; align-items: center; gap: var(--s-3); }
  .kbtu, .mark { width: var(--mark); aspect-ratio: 1; clip-path: inset(0 round 26%); }
  .kbtu img { display: block; width: 100%; height: 100%; }
  .x { font: 450 var(--fs-t3)/1 var(--font-display); color: var(--text-2); }
  .asked .kbtu, .asked .x { position: absolute; left: 0; top: 0; opacity: 0; } /* joined into the game's badge */
  .asked .x { top: 50%; }
  .cred { position: absolute; left: 0; right: 0; top: calc(50% + var(--mark) / 2 + var(--s-4)); text-align: center; font: var(--type-cap); letter-spacing: 0.02em; color: var(--text-2);
    animation: rise var(--t-slow) var(--ease-spring) calc(var(--t-slow) + 80ms) backwards; }
  /* the game's badge in its own parts, so its dots can move; a light passes inside it while the game loads */
  .mark { position: relative; background: var(--gpaquest-tile); box-shadow: inset 0 0 0 1px var(--gpaquest-rim); }
  .mark i { position: absolute; background: var(--gpaquest-gold); }
  .mark .bar { left: 25.8%; top: 26.6%; width: 48.4%; height: 9%; }
  .mark .stem { left: 45.3%; top: 26.6%; width: 9.4%; height: 46.9%; }
  .mark .dot { left: 28.5%; top: 49.6%; width: 14.1%; height: 14.1%; border-radius: 50%; background: var(--gpaquest-dot); }
  .mark .two { left: 57.4%; }
  .mark::after { content: ''; position: absolute; inset: 0; background: var(--gpaquest-sheen); transform: translateX(-100%); }
  .busy .mark::after { animation: sheen 1.6s var(--ease) var(--t-slow) infinite; }
  .busy .dot { animation: hop 1s var(--t-base) infinite; }
  .busy .two { animation-delay: calc(var(--t-base) + 0.5s); }
  :global(html.lowfx) .busy .dot, :global(html.lowfx) .busy .mark::after { animation: none; } /* as strong as .busy .dot, or it never won */
  @keyframes hop {
    0%, 50%, 100% { transform: none; animation-timing-function: cubic-bezier(.2, .7, .4, 1); }
    25% { transform: translateY(-85%); animation-timing-function: cubic-bezier(.6, 0, .8, .3); }
  }
  @keyframes sheen { 0% { transform: translateX(-100%); } 60%, 100% { transform: translateX(100%); } }
  /* the words: only once the shape has settled, top to bottom, one short step each */
  .ask { position: relative; z-index: 1; flex: 1 0 auto; padding: 0 var(--s-5) var(--s-4); display: flex; flex-direction: column; align-items: center; text-align: center; }
  .ask > * { animation: rise var(--t-slow) var(--ease-spring) backwards; }
  .ask > :nth-child(2) { animation-delay: 40ms; }
  .ask > :nth-child(3) { animation-delay: 80ms; }
  .ask > :nth-child(4) { animation-delay: 120ms; }
  .ask > :nth-child(5) { animation-delay: 160ms; }
  .kbtu, .x { animation: join var(--t-slow) var(--ease-spring) backwards; }
  .scene:not(.in) :is(.ask > *, .kbtu, .x, .cred) { animation: none; opacity: 0; }
  @keyframes rise { from { opacity: 0; transform: translateY(8px); } }
  @keyframes join { from { opacity: 0; transform: translateX(calc(var(--mark) * 0.5)); } } /* out from behind the game's badge */
  .with { font: var(--type-cap); letter-spacing: 0.02em; color: var(--text-2); white-space: nowrap; }
  h2 { margin: var(--s-2) 0 var(--s-5); max-width: 340px; font: var(--type-title); letter-spacing: var(--track-title); text-wrap: balance; }
  /* every fact of the yes, one a row, on a quiet plate of the ground */
  .facts { width: min(100%, 360px); margin: 0; padding: var(--s-1) var(--s-4); list-style: none; text-align: start; border-radius: var(--r-l);
    background: var(--gpaquest-plate); box-shadow: inset 0 0 0 0.5px var(--separator); }
  .facts li { display: flex; gap: var(--s-3); align-items: flex-start; padding: var(--s-3) 0; font: var(--type-sub); color: var(--text); text-wrap: pretty; }
  .facts li + li { border-top: 0.5px solid var(--separator); }
  .facts :global(svg) { flex: none; margin-top: 1px; color: var(--text-2); }
  .links { display: flex; flex-wrap: wrap; justify-content: center; gap: 0 var(--s-5); margin: var(--s-1) 0 var(--s-2); }
  .links a { padding: var(--s-3) 0; font: var(--type-label); color: var(--text-2); text-decoration: underline; text-decoration-color: var(--separator); text-underline-offset: 3px; }
  .acts { width: min(100%, 360px); margin-top: auto; display: flex; flex-direction: column; gap: var(--s-1); --plain-ink: var(--text-2); }
  .failed { position: absolute; z-index: 1; /* .room fills the scene: it took the taps on Retry */ inset: calc(50% + (var(--head-bottom) + var(--mark)) / 2) 0 auto; }
  @media (prefers-reduced-motion: reduce) { .busy .dot, .busy .mark::after, .cred, .ask > *, .kbtu, .x { animation: none; } }
  @media (max-height: 640px) {
    .scene { --mark: 48px; } /* both buttons of the sheet stay whole on the smallest phone */
    .room { padding-top: max(var(--s-1), calc(56.2% - var(--head-bottom) - 6px - var(--mark) * 1.9)); padding-bottom: var(--s-2); }
    h2 { margin: var(--s-1) 0 var(--s-3); font: var(--type-section); letter-spacing: var(--track-section); }
    .facts { padding: 0 var(--s-3); }
    .facts li { padding: var(--s-2) 0; font: var(--type-cap); font-weight: 450; }
    .links { margin: 0; }
    .links a { padding: var(--s-2) 0; }
  }
</style>
