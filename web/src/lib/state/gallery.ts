// The Afisha's Gallery: its pages read into data.gallery, my own photos posted one after another.
import { api, type AlbumPhoto, type Id } from '../api';
import { session } from './session.svelte';
import { data, warm } from './data.svelte';

/** The Gallery in the background; its card's photos fetched ahead. all: the pages after the first too (as it opens, so the
 *  viewer swipes across all of it). galleryState says where the first page stands, so the screen can tell "empty" from
 *  "not yet" and "failed". ponytail: up to 600 rows at once, thumbnails lazy; page on scroll if it ever outgrows that. */
let galleryRead = 0, galleryEdits = 0, galleryPaging = false;
export const galleryStudent = () => session.me?.student && !session.me.student.manual && !session.banned && !session.revoked ? session.me : null;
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
/** The Gallery's photos changed here (galleryPost.ts too): a page still on its way is asked for again. */
export const galleryEdited = (): void => { galleryEdits++; };
/** Reported from the Gallery: gone for me at once. */
export const galleryGone = (p: AlbumPhoto): void => { galleryEdits++; data.gallery = data.gallery.filter((x) => x.id !== p.id); };
