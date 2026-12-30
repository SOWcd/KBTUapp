// What a drawn ask says back (lib/state/join.svelte.ts decides whether there is one): apart from it, so that only the
// decision ships with the start and this comes with the card or the sheet.
import { api } from '../../lib/api';
import { joinAsk, olderJoinReady } from '../../lib/state/join.svelte';
import { coming, open, overlays, ui } from '../../lib/state/ui.svelte';

export type JoinKind = 'channel' | 'group' | 'forum';
export const JOIN_URL: Record<JoinKind, string> = { channel: 'https://t.me/KBTUappNews', group: 'https://t.me/KBTUappTop', forum: 'https://t.me/KBTUappForum' };

/** The server reserves today's place immediately before the ask is drawn. */
export async function joinDrawn(kind: JoinKind, visible: () => boolean): Promise<boolean> {
  if (!await olderJoinReady() || !visible() || (kind === 'forum' ? !joinAsk.forum : joinAsk.ask !== kind)) return false;
  const drawn = (await api.joinDraw(kind).catch((): string[] => [])).includes(kind);
  if (drawn) {
    if (kind === 'forum') delete joinAsk.ask; else delete joinAsk.forum;
  }
  return drawn;
}

export async function openJoinAsk(kind: JoinKind): Promise<void> {
  const tab = ui.tab;
  const clear = () => ui.tab === tab && !document.hidden && !ui.gate && !coming.n && !overlays.some((o) => !o.closing);
  try {
    const { default: Sheet } = await import('./JoinSheet.svelte');
    if (clear() && await joinDrawn(kind, clear) && clear()) open(Sheet, { kind });
  } catch { /* the ask can wait until next launch */ }
}
/** their answer; after it the ask is gone for this launch whatever the server heard */
export function joinSaid(kind: JoinKind, what: 'go' | 'no' | 'push'): void {
  if (kind === 'forum') delete joinAsk.forum; else delete joinAsk.ask;
  void api.joinSaid(kind, what).catch(() => {});
}
