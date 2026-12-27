import { wins } from './stats';

// A local snapshot taken before the readout opens. Only layout and public build identifiers: no URL, account,
// storage values, cookies or DOM text. Nothing is logged, persisted or sent to a server.
function entranceReadout() {
  const root = document.documentElement;
  const probe = document.createElement('div');
  probe.style.cssText = 'position:fixed;visibility:hidden;pointer-events:none;width:0;height:100lvh;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)';
  document.body.append(probe);
  const inset = getComputedStyle(probe);
  const safeArea = { top: inset.paddingTop, bottom: inset.paddingBottom }, lvh = inset.height;
  probe.remove();

  const selectors = ['html', 'body', '#app', '#boot', 'main.entrance', '#app .dock'] as const;
  const boxes = Object.fromEntries(selectors.map((selector) => {
    const node = document.querySelector(selector);
    if (!node) return [selector, null];
    const r = node.getBoundingClientRect(), css = getComputedStyle(node);
    return [selector, {
      rect: { x: r.x, y: r.y, width: r.width, height: r.height, top: r.top, right: r.right, bottom: r.bottom, left: r.left },
      css: { height: css.height, minHeight: css.minHeight, maxHeight: css.maxHeight, position: css.position,
        overflow: css.overflow, contain: css.contain, transform: css.transform, display: css.display,
        opacity: css.opacity, backgroundColor: css.backgroundColor, backgroundImage: css.backgroundImage },
    }];
  }));
  // Keep only the hashed entry filename; never include the origin, page URL, query or fragment.
  const entry = document.querySelector<HTMLScriptElement>('script[type="module"][src]')?.getAttribute('src') ?? '';
  const buildShell = document.querySelector<HTMLMetaElement>('meta[name="kb-shell"]')?.content ?? '';
  const boot = document.getElementById('boot');
  return {
    navigatorStandalone: (navigator as Navigator & { standalone?: boolean }).standalone ?? null,
    dataIosApp: root.hasAttribute('data-ios-app'),
    screen: { width: screen.width, height: screen.height },
    window: { innerWidth, innerHeight },
    // [screen - window, window - visual viewport, window - #app's bottom]: at launch, then after the first resize
    launch: wins,
    lvh, scrollY,
    visualViewportHeight: window.visualViewport?.height ?? null,
    documentElementClientHeight: root.clientHeight,
    safeArea,
    kbScr: getComputedStyle(root).getPropertyValue('--kb-scr').trim(),
    displayModeStandalone: matchMedia('(display-mode: standalone)').matches,
    theme: root.dataset.theme ?? null,
    bootTheme: root.dataset.boot ?? null,
    bootUnder: boot?.classList.contains('u') ?? false,
    bootOut: boot?.classList.contains('o') ?? false,
    boxes,
    // The entrance has no separate ground: #boot remains underneath it after bootUnder().
    ground: { selector: '#boot', box: boxes['#boot'] },
    build: { shell: /^kb-shell-[a-z0-9]+$/.test(buildShell) ? buildShell : null,
      entry: /(?:^|\/)(assets\/[\w-]+\.js)$/.exec(entry)?.[1] ?? null },
    serviceWorker: { controlled: !!navigator.serviceWorker?.controller,
      storedShellCaches: null as string[] | null, cacheRead: 'pending' },
  };
}

async function readShellCaches(snapshot: ReturnType<typeof entranceReadout>): Promise<void> {
  try {
    // These are stored builds, not a claim about which worker controls this page during an update.
    snapshot.serviceWorker.storedShellCaches = (await caches.keys()).filter((k) => /^kb-shell-[a-z0-9]+$/.test(k));
    snapshot.serviceWorker.cacheRead = 'ok';
  } catch {
    snapshot.serviceWorker.cacheRead = 'unavailable';
  }
}

/** The snapshot as text to copy; measured at the call, before whatever shows it. */
export async function layoutText(): Promise<string> {
  const snapshot = entranceReadout();
  await readShellCaches(snapshot);
  return JSON.stringify(snapshot, null, 2);
}

/** A tap handler that runs `then` on the fifth tap in a row. */
export function fiveTaps(then: () => void): () => void {
  let taps = 0, last = 0;
  return () => {
    const now = performance.now();
    taps = now - last < 1500 ? taps + 1 : 1;
    last = now;
    if (taps === 5) { taps = 0; then(); }
  };
}
