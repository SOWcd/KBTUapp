// The instant re-open: show the last lists from this account while the server answers.
import type { AlbumPhoto, GalleryAlbum, ClassItem, EventCard, Friends, Me, Org, PersonCard, Post, TeamMember } from '../api';
import { CONSENT_VERSION } from '../legal';
import { tg } from '../tg';
import type { RatingCard } from './data.svelte';
import { DRAFT_AGE, recovery } from './recovery';

interface Snapshot { me: Me | null; policy?: string /* the version in force when it was kept */; events: EventCard[]; orgs: Org[]; schedule: ClassItem[]; posts: Post[]; castings?: Post[]; friends?: Friends | null; myCard?: PersonCard | null; news?: { casts: Post[]; posts: Post[] } | null;
  scheduleReady?: boolean; ratings?: RatingCard[]; gallery?: AlbumPhoto[]; galleryAlbums?: GalleryAlbum[]; studio?: Record<number, EventCard[]>; team?: Record<number, TeamMember[]> }
const KEY = 'snapshot';

// Upload files and blob URLs live only for this launch; unfinished tiles cannot be retried after reopening.
export const savedGallery = (photos: AlbumPhoto[]): AlbumPhoto[] => photos.filter((p) => !p.pending && !p.failed).slice(0, 4);

export function readCache(tgId = tg.user?.id): Snapshot | null {
  const snap = recovery.read<Snapshot>(recovery.scope() ?? recovery.peek(tgId), KEY, DRAFT_AGE);
  if (!snap?.me?.tg || snap.me.tg.id !== tgId) return null;
  if (snap.gallery) snap.gallery = savedGallery(snap.gallery);
  return snap;
}

/** The copy alone says the policy gate is not due (a guest, a deletion pending, or this build's policy accepted): the app
 *  opens on it at once. Anything else waits for the server under the splash. */
export const policySettled = ({ me, policy }: Pick<Snapshot, 'me' | 'policy'>): boolean =>
  !!me && (!me.student || !!me.deleteAt || (me.consentAccepted === true && (policy ?? me.consentNow) === CONSENT_VERSION));

/** data: the Snapshot already as JSON (App serializes it anyway to watch for changes) */
export function writeCache(data: string): void {
  recovery.write(recovery.scope(), KEY, data);
}

export function clearCache(): void {
  recovery.clear(recovery.scope(), KEY);
}
