// Not in lib/shell.ts: sw.ts imports that, and the worker must share no chunk with the app (vite.config.ts).
/** A lazy chunk failed to load (main.ts 'vite:preloadError'): reload into the new build, once in RELOAD_GAP at most (a
 *  real outage can't loop fast). Never offline: the chunk is missing because the network is, not because of a deploy, and
 *  a reload there tore down the open sheet and typed text (Telegram on iPhone, with no worker, showed its error page). */
export const RELOAD_GAP = 15_000;
export const reloadsOnChunkError = (online: boolean, lastReload: number, now: number): boolean => online && now - lastReload >= RELOAD_GAP;
