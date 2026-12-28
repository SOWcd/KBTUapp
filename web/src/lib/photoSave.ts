import { canShareImage, downloadImage, shareImage } from './imageShare';
import { publicBaseUrl } from './links';
import { inApp } from './native';
import { inTelegram, tg } from './tg';

const name = 'kbtu-photo.jpg';
const probe = () => new File([], name, { type: 'image/jpeg' });

export const canSavePhoto = (): boolean => inTelegram ? tg.can('8.0') : !inApp || canShareImage(probe());

/** The existing metadata-free JPEG sibling, retaining any access signature. Never accept an external address. */
export function photoDownloadUrl(src: string): string | null {
  if (!/^media\/[a-f0-9]{2}\/[a-f0-9]{64}\.webp(?:\?|$)/.test(src)) return null;
  const url = new URL(src, `${publicBaseUrl}/`);
  url.pathname = url.pathname.replace(/\.webp$/, '.jpg');
  url.searchParams.set('download', '1');
  return url.pathname + url.search;
}

export async function preparePhoto(url: string, signal: AbortSignal): Promise<File> {
  const response = await fetch(url, { signal });
  if (!response.ok || response.headers.get('Content-Type')?.split(';')[0] !== 'image/jpeg') throw new Error('Photo unavailable');
  return new File([await response.blob()], name, { type: 'image/jpeg' });
}

/** The caller prepares the file before enabling Save: no fetch can consume the share sheet's tap. */
export function savePhoto(url: string, file: File | null): Promise<boolean> {
  if (!canSavePhoto()) return Promise.resolve(false);
  if (inTelegram) return downloadImage(new Blob(), name, async () => publicBaseUrl + url);
  if (!file) return Promise.resolve(false);
  if (inApp || canShareImage(file)) return shareImage(file);
  return downloadImage(file, name, async () => publicBaseUrl + url);
}
