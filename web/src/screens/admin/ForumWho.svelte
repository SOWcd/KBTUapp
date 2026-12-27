<script lang="ts" module>
  import { t, type Key } from '../../lib/i18n/index.svelte';
  import type { ChannelModPost } from '../../lib/api';

  // why a forum post or reply is in the moderators' queue, as one line: an appeal says so first, then the
  // verdict's own word, always; the reason the AI gave its author (ai.explain, kept on the row) after it in quotes, never
  // in its place (the post's words steer that model, so an injected "a false alarm" could hide the verdict)
  const WHY: Record<string, Key> = { ai: 'fc.whyAi', person: 'fc.whyPerson', check: 'fc.whyCheck', busy: 'fc.whyBusy', lost: 'fc.whyLost',
    noise: 'fc.whyNoise', ad: 'fc.whyAd', reports: 'fcr.whyReports', photo: 'fc.whyPhoto', reported: 'fc.whyReported', tgno: 'fc.whyTg',
    threat: 'fc.hid.threat', sexual: 'fc.hid.sexual', private: 'fc.hid.private' };
  /** A post's words as the moderators judge them: a poll's options too, a line each. */
  export const modWords = (p: ChannelModPost) => [p.body, ...(p.poll?.options ?? []).map((o) => `\u2022 ${o}`)].join('\n');
  const AI = new Set(['ai', 'person', 'noise', 'ad', 'threat', 'sexual', 'private']);
  export function whyLine(why: string | null | undefined, aiWhy?: string | null, reply = false, appeal = false): string {
    if (!why) return '';
    const word = t(reply && why === 'lost' ? 'fcr.whyLost' : WHY[why] ?? 'fc.whyCheck');
    const said = aiWhy && AI.has(why) ? `${word} · «${aiWhy}»` : word;
    return appeal ? `${t('fc.modAppeal')} · ${said}` : said;
  }
</script>

<script lang="ts">
  // Whose a held forum post is, for the moderator deciding on it: a named one its author's avatar and short name with
  // "Signed"; an anonymous one the mask, its random nick and "Anonymous", nothing that identifies (the server sends no
  // author for it); a club's one the club.
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import type { Nick, OrgRef, PersonRef } from '../../lib/api';
  import { nickName } from '../../lib/i18n/nicks';
  import Avatar from '../../ui/Avatar.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Tag from '../../ui/Tag.svelte';

  let { anon, nick, author = null, org = null }: { anon: boolean; nick: Nick; author?: PersonRef | null; org?: OrgRef | null } = $props();
</script>

<div class="who">
  {#if anon}
    <span class="mask" aria-hidden="true"><VenetianMask size={17} strokeWidth={2} /></span>
    <b class="ellipsis">{nickName(nick) ?? t('fc.anon')}</b>
    <Tag>{t('fc.anon')}</Tag>
  {:else}
    {#if org}<OrgLogo {org} size={32} />{:else if author}<Avatar person={author} size={32} />{/if}
    <b class="ellipsis">{org ? org.name : author ? author.realName ?? author.name : '—'}</b>
    <Tag tone="accent">{t('fc.modNamed')}</Tag>
  {/if}
</div>

<style>
  .who { display: flex; align-items: center; gap: var(--s-2); min-width: 0; }
  .who b { flex: 0 1 auto; min-width: 0; font: 600 var(--fs-body)/1.25 var(--font-text); }
  .mask { flex: none; width: 32px; height: 32px; border-radius: 50%; display: grid; place-items: center; background: var(--fill-2); color: var(--text); }
</style>
