import { api, type CoverFormat, type Id, type Media, type Video } from '../../lib/api';
import { autoFocus, shrink, videoWithoutPlace } from '../../lib/photoFile';
import { coverColor } from '../../lib/color';
import { t } from '../../lib/i18n/index.svelte';
import { sw } from '../../lib/i18n/staff';
import { say } from '../../lib/state/ui.svelte';
import { haptic } from '../../lib/tg';

// eleven around the colour wheel and night (10-12, no RGB picker); BRAND when nothing else is set
export const COLORS = ['#F2542D', '#FF8A3D', '#FFB23D', '#7CB518', '#2FBF71', '#14B8A6', '#18A9DB', '#3B6BFF', '#7C4DFF', '#AF52DE', '#FF4FA3', '#2A2340'];
export const BRAND = '#3B6BFF';
export const FORMATS = ['feed', 'card', 'list'] as const;
export const FMT_NAME = { feed: 'ed.inFeed', card: 'ed.inCard', list: 'ed.inList' } as const;

export const SLIDES = 9;

export type EventMediaForm = {
  cover: Media | null;
  formats: NonNullable<Media['formats']>;
  slides: Media[];
  videoId: Id | null;
  wideVideoId: Id | null;
  emoji: string;
  color: string;
};

// the files an input was given, the input emptied so the same file can be picked again
export function picked(ev: Event) { const el = ev.currentTarget as HTMLInputElement, files = [...(el.files ?? [])]; el.value = ''; return files; }

// The editor owns the persisted form and creates this once, outside its keyed pages.
// Uploads and polling live here until the editor unmounts; getForm follows server form replacement.
export function createEventMedia(getForm: () => EventMediaForm, gone: () => boolean) {
  const f = $derived(getForm());
  // ---- the cover: one photo, shrunk on the phone and re-encoded by the server, aimed at its subject by itself; the emoji
  // and colour stay as the fallback. A format's own crop or own photo lives in f.formats (as the server gives it)
  let uploading = $state<'' | 'cover' | CoverFormat>('');
  async function sendPhoto(file: File): Promise<Media | null> {
    if (file.size > 30 * 1024 * 1024) { say(t('ed.photoBig'), 'pleading_face_3d'); return null; }
    try { return await api.uploadPhoto(await shrink(file)); }
    catch { haptic.error(); say(t('ed.photoBad'), 'pleading_face_3d'); return null; }
  }
  async function upload(ev: Event, k: 'cover' | CoverFormat): Promise<Media | null> {
    const [file] = picked(ev);
    if (!file) return null;
    uploading = k;
    const p = await sendPhoto(file);
    try { return p && { ...p, focus: await autoFocus(p.thumb) }; } finally { uploading = ''; }
  }
  async function pickPhoto(ev: Event) {
    const p = await upload(ev, 'cover');
    if (!p) return;
    f.cover = p;
    // the crops made for the old photo mean nothing on this one; a format's own photo stays, unless it is this very one
    // (the same picture is the same upload, and the server takes it in one role only)
    f.formats = Object.fromEntries(Object.entries(f.formats).filter(([, o]) => o.id && o.id !== p.id));
    f.slides = f.slides.filter((x) => x.id !== p.id);
    haptic.ok();
    const c = await readColor(p);
    if (c) f.color = c;
  }
  async function pickOwn(ev: Event, k: CoverFormat) {
    const p = await upload(ev, k);
    if (!p) return;
    if (p.id === f.cover?.id) { say(sw('ed.fmtSame'), 'thinking_face_3d'); return; } // the cover itself: its crop is one drag away
    f.formats = { ...f.formats, [k]: p }; haptic.ok();
  }
  const setCrop = (k: CoverFormat, focus: [number, number]) => { const o = f.formats[k]; f.formats = { ...f.formats, [k]: o?.id ? { ...o, focus } : { focus } }; };
  function resetFormat(k: CoverFormat) { haptic.soft(); f.formats = Object.fromEntries(Object.entries(f.formats).filter(([x]) => x !== k)); }
  // the event's picture as every Poster takes it: the cover with its formats
  const art = $derived({ cover: f.cover ? { ...f.cover, formats: f.formats } : null, emoji: f.emoji, color: f.color });
  const fmtTag = (k: CoverFormat) => (f.formats[k]?.id ? sw('ed.fmtPhoto') : f.formats[k] ? sw('ed.fmtCrop') : '');

  // the photo's own colour (around its focus) is the first dot and gets picked with a new photo
  let photoColor = $state<string | null>(null);
  async function readColor(cover: Media) {
    const c = await coverColor(cover);
    if (gone() || f.cover?.id !== cover.id) return; // another photo came meanwhile: this colour is stale
    return (photoColor = c);
  }
  function dropPhoto() {
    if (f.color === photoColor) f.color = BRAND;
    f.cover = null; f.formats = {}; photoColor = null;
  }

  // the event's videos (server video.py): the vertical one plays in the Feed, the horizontal one behind the event's
  // sheet. Sent in pieces with a progress bar, then compressed on the server while the form stays usable;
  // their status lives beside the form (f has only the ids), so the polling doesn't make it dirty
  type Slot = 'tall' | 'wide';
  const KEY = { tall: 'videoId', wide: 'wideVideoId' } as const;
  let vids = $state<Record<Slot, Video | null>>({ tall: null, wide: null });
  let vUp = $state<Record<Slot, number>>({ tall: -1, wide: -1 }); // the upload's share done, -1 when none is running
  const stop = new AbortController(); // the editor closed: a running upload stops
  async function pickVideo(ev: Event, slot: Slot) {
    const [file] = picked(ev);
    if (!file) return;
    if (file.size > 500 * 1024 * 1024) { say(sw('ed.videoBig'), 'pleading_face_3d'); return; }
    if (slot === 'tall' && (await seconds(file)) > 60.5) { haptic.error(); say(sw('ed.videoLong'), 'pleading_face_3d'); return; }
    vUp[slot] = 0;
    try { const x = await api.uploadVideo(await videoWithoutPlace(file), (d) => (vUp[slot] = d), slot === 'wide', stop.signal); vids[slot] = x; f[KEY[slot]] = x.id; haptic.ok(); }
    catch { if (!stop.signal.aborted) { haptic.error(); say(sw('ed.videoBad'), 'pleading_face_3d'); } }
    finally { vUp[slot] = -1; }
  }
  // the length before sending hundreds of megabytes (0 when the webview can't read it: the server checks again)
  function seconds(file: Blob): Promise<number> {
    const v = document.createElement('video'), url = URL.createObjectURL(file);
    return new Promise<number>((done) => {
      v.onloadedmetadata = () => done(Number.isFinite(v.duration) ? v.duration : 0);
      v.onerror = () => done(0);
      setTimeout(() => done(0), 4000);
      v.preload = 'metadata'; v.src = url;
    }).finally(() => URL.revokeObjectURL(url));
  }
  for (const slot of ['tall', 'wide'] as const) {
    $effect(() => {
      const x = vids[slot];
      if (!x || !['queued', 'working', 'uploading'].includes(x.status)) return;
      const id = x.id, timer = setInterval(() => api.video(id).then((y) => { if (vids[slot]?.id === id) vids[slot] = y; }).catch(() => {}), 3000);
      return () => clearInterval(timer);
    });
    $effect(() => { const x = vids[slot]; if (x?.status === 'failed') { say(sw(x.error === 'too_long' ? 'ed.videoLong' : 'ed.videoBad'), 'pleading_face_3d'); dropVideo(slot); } });
  }
  function dropVideo(slot: Slot) { vids[slot] = null; f[KEY[slot]] = null; }

  // more photos after the cover, swiped sideways in the Feed and the sheet: nine at most, in the order picked
  let slidesUp = $state(0); // how many are being sent
  // an upload still running is something to lose too: Back asks instead of dropping it unseen
  const uploads = $derived(vUp.tall >= 0 || vUp.wide >= 0 || slidesUp > 0 || !!uploading);
  async function pickSlides(ev: Event) {
    const files = picked(ev).slice(0, SLIDES - f.slides.length);
    if (!files.length) return;
    slidesUp = files.length;
    for (const file of files) {
      const p = await sendPhoto(file);
      // the same picture twice is the same upload: kept once, and never the cover again
      if (p && p.id !== f.cover?.id && !f.slides.some((x) => x.id === p.id)) f.slides = [...f.slides, p];
      slidesUp--;
    }
    haptic.ok();
  }

  return {
    get uploading() { return uploading; },
    get uploads() { return uploads; },
    get photoColor() { return photoColor; },
    get art() { return art; },
    get vids() { return vids; },
    set vids(value: Record<Slot, Video | null>) { vids = value; },
    get vUp() { return vUp; },
    get slidesUp() { return slidesUp; },
    pickPhoto, pickOwn, setCrop, resetFormat, fmtTag, readColor, dropPhoto,
    pickVideo, dropVideo, pickSlides, stop,
  };
}

export type EventMedia = ReturnType<typeof createEventMedia>;
