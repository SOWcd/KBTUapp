import type { Me } from '../../lib/api';

export const notificationSettings = [
  ['nRemind', 'set.remind', 'set.remindHint'],
  ['nDoor', 'set.door', 'set.doorHint'],
  ['nNewEvents', 'set.newEvents', 'set.newEventsHint'],
  ['nOutside', 'set.outside', 'set.outsideHint'],
  ['nForumComments', 'set.forumComments', 'set.forumCommentsHint'],
  ['nForumDigest', 'set.forumDigest', 'set.forumDigestHint'],
  ['nForumHot', 'set.forumHot', 'set.forumHotHint'],
  ['nBroadcasts', 'set.broadcasts', 'set.broadcastsHint'],
  ['nDigests', 'set.digests', 'set.digestsHint'],
  ['nFriends', 'set.friendNotices', 'set.friendNoticesHint'],
  ['nProjectPings', 'set.projectPings', 'fo.pingsNote'],
] as const;

/** The switches I see: the outside events' one starts off and shows only once such an event is published (or while mine is on). */
export const shownNotifications = (me: Pick<Me, 'settings' | 'outsideEvents'> | null | undefined) =>
  notificationSettings.filter(([k]) => k !== 'nOutside' || me?.outsideEvents || me?.settings.nOutside);
