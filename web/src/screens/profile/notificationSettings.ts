import type { Me } from '../../lib/api';
import type { Key } from '../../lib/i18n/index.svelte';

type Switch = 'nRemind' | 'nDoor' | 'nNewEvents' | 'nOutside' | 'nForumComments' | 'nForumHot' | 'nBroadcasts' | 'nDigests' | 'nFriends' | 'nProjectPings';

/** The notification switches as their page shows them: a group's caption, its one line under it (only where the labels
 *  alone do not say it), its switches with their labels. */
export const notificationGroups: readonly (readonly [Key, Key | null, readonly (readonly [Switch, Key])[]])[] = [
  ['set.gReplies', null, [['nForumComments', 'set.forumComments'], ['nFriends', 'set.friendNotices'], ['nProjectPings', 'set.projectPings']]],
  ['set.gEvents', null, [['nRemind', 'set.remind'], ['nDoor', 'set.door'], ['nNewEvents', 'set.newEvents'], ['nOutside', 'set.outside']]],
  ['tab.forum', 'set.forumHotHint', [['nForumHot', 'set.forumHot']]],
  ['set.gNews', null, [['nBroadcasts', 'set.broadcasts'], ['nDigests', 'set.digests']]],
];
export const notificationSettings = notificationGroups.flatMap((g) => g[2]);

/** GPA Quest's notices (me.gqNotices): one main switch (nGpaQuest, its own row), then a switch per kind of the game's events;
 *  main off, the four keep their positions and nothing goes */
export const gpaQuestKinds = [['nGqDuel', 'gq.nDuel'], ['nGqClan', 'gq.nClan'], ['nGqFriend', 'gq.nFriend'], ['nGqStreak', 'gq.nStreak']] as const;

/** The switches I see: the outside events' one starts off and shows only once such an event is published (or while mine is on). */
export const shownNotifications = (me: Pick<Me, 'settings' | 'outsideEvents'> | null | undefined, list: readonly (readonly [Switch, Key])[] = notificationSettings) =>
  list.filter(([k]) => k !== 'nOutside' || me?.outsideEvents || me?.settings.nOutside);

/** My city's switch says "shown": on unless I hid it (the server keeps `hidden`; never saved reads as shown). */
export const cityShown = (city: { hidden?: boolean | null } | null | undefined) => !city?.hidden;
