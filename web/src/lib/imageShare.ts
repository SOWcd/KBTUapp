// Ready pictures leave through the same platform paths in the recap and Gallery. Call shareImage in the tap itself.
import { inApp } from './native';
import { downloadFile, inTelegram } from './tg';

export const canShareImage = (file: File): boolean => !!navigator.canShare?.({ files: [file] });

/** Telegram needs an HTTPS address; a browser downloads the already prepared bytes. */
export async function downloadImage(p: Blob, name: string, address: () => Promise<string>): Promise<boolean> {
  if (inTelegram) return downloadFile(await address(), name);
  const url = URL.createObjectURL(p);
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
  return downloadFile(url, name);
}

/** A cancelled sheet is quiet. The iPhone web view must never fall back to an anchor download. */
export async function shareImage(file: File): Promise<boolean> {
  try { await navigator.share({ files: [file] }); }
  catch (e) {
    if ((e as Error)?.name === 'AbortError') return false;
    if (inApp) throw e;
    return downloadImage(file, file.name, async () => { throw new Error('No public image address'); });
  }
  return true;
}
