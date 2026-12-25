// The recap's one picture, drawn on the phone, and its ways out. Make the picture before the tap: the phone's share sheet
// opens only within the tap's own moment.
import { call } from './api/client';
import { publicHost, telegramAppLink } from './links';
import { inApp } from './native';
import { count } from './stats';
import { canStory, downloadFile, inTelegram, openStory, shareCard, tg } from './tg';

export const W = 1080, H = 1920;

/** 1080x1920 JPEG: `paint` draws everything but the app's address, which is always on it. */
export async function picture(paint: (g: CanvasRenderingContext2D) => void): Promise<Blob> {
  await document.fonts.ready;
  const c = document.createElement('canvas');
  c.width = W; c.height = H;
  const g = c.getContext('2d')!;
  g.textAlign = 'center';
  paint(g);
  g.font = '600 44px system-ui, sans-serif'; g.fillStyle = 'white';
  g.fillText(publicHost, W / 2, H - 150);
  return new Promise((done, fail) => c.toBlob((b) => (b ? done(b) : fail(new Error('JPEG encode'))), 'image/jpeg', 0.92));
}

/** story: Telegram's story editor with the picture; send: in Telegram our bot's card (an invitation to one's own recap, no
 *  picture: the bot sends templates only), elsewhere the phone's share sheet with the picture; save: the file */
export type Way = 'story' | 'send' | 'save';
const file = (p: Blob) => new File([p], 'kbtu-recap.jpg', { type: 'image/jpeg' });
/** What this phone can do with the picture, the best first. */
export function ways(p: Blob): Way[] {
  if (inTelegram) return [...(canStory() ? ['story' as const] : []), 'send', ...(tg.can('8.0') ? ['save' as const] : [])];
  const sheet = !!navigator.canShare?.({ files: [file(p)] });
  if (inApp) return sheet ? ['send'] : []; // the iPhone app's web view downloads nothing: its share sheet saves the picture
  return sheet ? ['send', 'save'] : ['save'];
}

// one upload a picture, while its address lives (server recap.KEEP is 30 min)
let up: { p: Blob; at: number; url: Promise<string> } | null = null;
function address(p: Blob): Promise<string> {
  if (up && up.p === p && Date.now() - up.at < 20 * 60_000) return up.url;
  const made = { p, at: Date.now(), url: call<{ url: string }>('POST', '/recap/picture', p).then((r) => r.url) };
  up = made;
  made.url.catch(() => { if (up === made) up = null; });
  return made.url;
}

/** true: it went (as far as the phone tells); false: closed without sending. Throws when the network or the server failed. */
export async function share(way: Way, p: Blob): Promise<boolean> {
  let sent = true;
  if (way === 'story') openStory(await address(p), telegramAppLink('recap'));
  else if (way === 'save') sent = await save(p);
  else if (inTelegram) sent = await shareCard({ kind: 'recap' });
  else {
    try { await navigator.share({ files: [file(p)] }); }
    catch (e) {
      if ((e as Error)?.name === 'AbortError') return false; // closed the sheet
      if (inApp) throw e;
      sent = await save(p); // it refused the file after all
    }
  }
  if (sent) count('do.recapshare');
  return sent;
}

async function save(p: Blob): Promise<boolean> {
  if (inTelegram) return downloadFile(await address(p), 'kbtu-recap.jpg');
  const url = URL.createObjectURL(p);
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
  return downloadFile(url, 'kbtu-recap.jpg');
}
