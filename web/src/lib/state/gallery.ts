// The Afisha's Gallery: its pages read into data.gallery, my own photos posted one after another.
import { api, ApiErr, type AlbumPhoto, type Id } from '../api';
import { t, tn } from '../i18n/index.svelte';
import { galleryJpeg } from '../photo';
import { sited, type Place } from '../place';
import { say } from './ui.svelte';
import { session } from './session.svelte';
import { sheets } from './sheets';
import { haptic } from '../tg';
import { burst } from '../../ui/burst';
import { data, warm } from './data.svelte';

/** The Gallery in the background; its card's photos fetched ahead. all: the pages after the first too (as it opens, so the
 *  viewer swipes across all of it). galleryState says where the first page stands, so the screen can tell "empty" from
 *  "not yet" and "failed". ponytail: up to 600 rows at once, thumbnails lazy; page on scroll if it ever outgrows that. */
let galleryRead = 0, galleryEdits = 0, galleryPaging = false;
const galleryStudent = () => session.me?.student && !session.me.student.manual && !session.banned && !session.revoked ? session.me : null;
export async function loadGallery(all = false): Promise<void> {
  const read = ++galleryRead, viewer = galleryStudent(), uid = viewer?.id, role = viewer?.role;
  all ||= galleryPaging; // a first-page refresh during pagination still needs to finish the gallery
  galleryPaging = all && !!viewer;
  if (!viewer) { data.gallery = []; data.galleryAlbums = []; data.galleryPost = null; return; }
  if (data.galleryState === 'failed') data.galleryState = 'new';
  let before: Id | undefined, loaded = 0;
  const current = () => {
    const me = galleryStudent();
    return read === galleryRead && me?.id === uid && me?.role === role;
  };
  try {
    for (;;) {
      const edits = galleryEdits, cursor = before;
      const page = await (cursor === undefined ? api.gallery() : api.gallery(cursor));
      if (!current()) return;
      if (edits !== galleryEdits) continue; // a photo changed while this page was on its way
      const photos = cursor === undefined ? page.photos : page.photos.filter((p) => p.id < cursor);
      const last = photos[photos.length - 1]?.id;
      loaded += photos.length;
      const keepTail = page.more && last !== undefined && loaded < 600;
      if (cursor === undefined) {
        data.galleryPost = page.post ? { placeConsent: page.post.placeConsent } : null;
        data.galleryAlbums = page.albums ?? [];
        warm(photos.slice(0, 4).map((p) => p.thumb));
      }
      // Refresh only the IDs covered by this page. Keep drafts, earlier pages and the loaded tail until the end.
      const head = data.gallery.filter((p) => p.pending || p.failed || (cursor !== undefined && p.id >= cursor));
      const tail = keepTail && last !== undefined ? data.gallery.filter((p) => !p.pending && !p.failed && p.id < last) : [];
      data.gallery = [...head, ...photos, ...tail];
      data.galleryState = 'ready';
      if (!all || !keepTail) break;
      before = last;
    }
  } catch { if (current() && data.galleryState === 'new') data.galleryState = 'failed'; }
  finally { if (read === galleryRead) galleryPaging = false; }
}
/** Reported from the Gallery: gone for me at once. */
export const galleryGone = (p: AlbumPhoto): void => { galleryEdits++; data.gallery = data.gallery.filter((x) => x.id !== p.id); };

/** My photos into the Gallery: each in the grid as it is picked, from the phone's own copy, under the place its EXIF
 *  names (lib/place.ts: the word alone goes up, the upload itself is redrawn without EXIF), marked while it uploads
 *  (one after another); the server's then takes its tile over (key: the same element, no flash). A refused one goes,
 *  with a toast; one the network dropped stays with Retry and Remove. */
let pendingId = -1;
const GALLERY_CONSENT = 'place1'; // gallery.CONSENT: the policy's place-label clause
let galleryChoice: { uid: Id; answer: Promise<boolean | null> } | undefined;
const waiting = new Map<Id, { uid: Id; file: File; place?: Place; consent?: string }>(); // my uploads not landed yet, by their tile
const keepGalleryDraft = (uid: Id) => galleryStudent()?.id === uid && data.galleryPost !== null;
const fetched = (url: string): Promise<void> => new Promise((done) => { const img = new Image(); img.onload = img.onerror = () => done(); img.src = url; });
export async function postGallery(files: File[]): Promise<void> {
  const uid = galleryStudent()?.id, post = data.galleryPost;
  if (uid === undefined || !post) return;
  const stored = post.placeConsent;
  if (stored == null && galleryChoice?.uid !== uid) {
    galleryChoice = { uid, answer: sheets.choose({ title: t('gallery.consentTitle'), text: t('gallery.consentText'),
      ok: t('gallery.consentYes'), cancel: t('gallery.consentNo') }) };
  }
  const pending = galleryChoice;
  const choice = stored == null ? await pending?.answer : undefined;
  if (choice === null) {
    if (galleryChoice === pending) galleryChoice = undefined;
    return;
  }
  if (!keepGalleryDraft(uid)) return;
  const consent = choice === undefined ? undefined : choice ? GALLERY_CONSENT : `${GALLERY_CONSENT}-no`;
  const batch = await Promise.all(files.slice(0, 10).map(async (file) => ({ file, place: (stored ?? choice) ? await sited(file) : undefined })));
  if (!keepGalleryDraft(uid)) return;
  const mine = batch.map(({ file, place }) => {
    const url = URL.createObjectURL(file), id = pendingId--;
    waiting.set(id, { uid, file, place, consent });
    return { id, key: id, url, thumb: url, w: 0, h: 0, blur: '', canDelete: false, by: session.me?.name ?? null, mine: true, pending: true,
      ...(place ? { place } : {}) } satisfies AlbumPhoto;
  });
  data.gallery = [...[...mine].reverse(), ...data.gallery]; // the last one uploads last: the newest, on top
  data.galleryPosted++;
  let added = 0;
  for (const p of mine) {
    const at = await upload(p);
    if (at === 'ok') added++;
    if (at === 'stop') { drop(mine.filter((x) => waiting.has(x.id) && data.gallery.some((y) => y.id === x.id && y.pending))); break; } // the rest of this batch goes too (the day's limit, the event)
  }
  if (added) { burst(); say(tn('album.added', added), 'camera_with_flash_3d'); }
}
function drop(ps: AlbumPhoto[]): void {
  const ids = new Set(ps.map((p) => p.id));
  for (const p of ps) { waiting.delete(p.id); URL.revokeObjectURL(p.url); }
  data.gallery = data.gallery.filter((x) => !ids.has(x.id));
}
let line: Promise<unknown> = Promise.resolve(); // one upload at a time, a Retry too (the server takes one per person)
const upload = (p: AlbumPhoto) => (line = line.then(() => send(p))) as Promise<'ok' | 'failed' | 'stop' | 'gone'>;
async function send(p: AlbumPhoto): Promise<'ok' | 'failed' | 'stop' | 'gone'> {
  const w = waiting.get(p.id);
  if (!w) return 'gone';
  const failed = () => {
    data.gallery = data.gallery.map((x) => (x.id === p.id ? { ...x, pending: false, failed: true } : x));
    return 'failed' as const;
  };
  try {
    const body = await galleryJpeg(w.file, p.url).catch(() => { throw new ApiErr('bad_input', 'image'); });
    if (!keepGalleryDraft(w.uid)) { drop([p]); return 'stop'; }
    if (!data.galleryPost) return failed(); // keep the draft while this role's permission is checked
    const got = await api.postGalleryPhoto(body, w.place, w.consent);
    await fetched(got.thumb); // fetched before it takes the tile over: the phone's copy never gives way to a blank
    galleryEdits++;
    data.gallery = data.gallery.filter((x) => x.id !== got.id).map((x) => (x.id === p.id ? { ...got, key: p.id } : x));
    waiting.delete(p.id);
    URL.revokeObjectURL(p.url);
    haptic.tap();
    return 'ok';
  } catch (err) {
    haptic.error();
    const code = err instanceof ApiErr ? err.code : '';
    if (!code || code === 'unavailable') return failed(); // never reached the server: the photo waits for another try
    drop([p]);
    say(t(code === 'rate_limited' ? 'gallery.tooMany' : code === 'bad_input' ? 'ed.photoBad' : 'common.error'), 'pleading_face_3d');
    return code === 'rate_limited' || code === 'forbidden' || code === 'not_found' ? 'stop' : 'gone';
  }
}
/** A failed upload again, or out of the grid. */
export async function retryGallery(p: AlbumPhoto): Promise<void> {
  if (!data.galleryPost) return;
  data.gallery = data.gallery.map((x) => (x.id === p.id ? { ...x, pending: true, failed: false } : x));
  if ((await upload(p)) === 'ok') say(tn('album.added', 1), 'camera_with_flash_3d');
}
export const dropGallery = (p: AlbumPhoto): void => drop([p]);
/** My own photo out of the Gallery (and the albums I put it in); null: it stays (the server said no). */
export async function deleteGallery(p: AlbumPhoto): Promise<AlbumPhoto[] | null> {
  try { await api.deleteGalleryPhoto(p.id); galleryGone(p); return data.gallery; }
  catch { haptic.error(); say(t('common.error'), 'warning_3d'); return null; }
}
