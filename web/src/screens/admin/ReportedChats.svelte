<script lang="ts" module>
  import type { Id, PersonRef } from '../../lib/api';
  /** one of a thread's two people. title: their row (none: no row); as: their name over a message;
   *  ban: the row under theirs that bans them or lifts it */
  export type ReportSide = { person: PersonRef | null; title?: string; subtitle?: string; as: string; ban?: { title: string; on: boolean; toggle: () => void } };
</script>

<script lang="ts" generics="R extends { id: Id; msgs: { id: Id; text: string }[] }">
  // The body of the staff's two lists of reported anonymous chats (SantaReports, PenpalReports): each thread whole, with
  // both its people (a tap opens the profile). "Handled" takes it off the list and off Admin's count (`inbox`).
  //   sides   the thread's two people, the first on the left;  first: whether the thread's message i is the first one's
  import type { Component } from 'svelte';
  import { data } from '../../lib/state/data.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { say } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';

  let { icon, none, handled, inbox, load, done, caption, sides, first }: { icon: Component<any>; none: string; handled: string; inbox: 'santa' | 'penpal';
    load: () => Promise<R[]>; done: (id: Id) => Promise<void>; caption: (r: R) => string; sides: (r: R) => [ReportSide, ReportSide]; first: (r: R, i: number) => boolean } = $props();
  let list = $state<R[] | null>(null), failed = $state(false);
  const read = () => { failed = false; load().then((l) => (list = l)).catch(() => (failed = true)); };
  $effect(read);
  async function finish(id: Id) {
    try {
      await done(id);
      list = (list ?? []).filter((r) => r.id !== id);
      if (data.inbox) data.inbox[inbox] = list.length;
      haptic.ok();
    } catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
</script>

{#if failed}<EmptyState onretry={read} />{:else if list && !list.length}<EmptyState {icon} title={none} />{/if}
{#each list ?? [] as r (r.id)}
  {@const two = sides(r)}
  <Group caption={caption(r)}>
    {#each two as s, i (i)}
      {@const p = s.person}
      {#if s.title !== undefined}
        <Row dense title={s.title} subtitle={s.subtitle} accessory={p ? 'chevron' : 'none'} onclick={p ? () => sheets.person(p.id) : undefined}>
          {#snippet lead()}{#if p}<Avatar person={p} size={36} tappable={false} />{/if}{/snippet}
        </Row>
      {/if}
      {#if s.ban}<Row dense title={s.ban.title} tone={s.ban.on ? 'action' : 'destructive'} onclick={s.ban.toggle} />{/if}
    {/each}
  </Group>
  <div class="log">
    {#each r.msgs as m, i (m.id)}<p class="selectable" class:to={!first(r, i)}><b>{two[first(r, i) ? 0 : 1].as}</b>{m.text}</p>{/each}
  </div>
  <div class="act"><Button kind="tinted" full onclick={() => finish(r.id)}>{handled}</Button></div>
{/each}

<style>
  .log { display: flex; flex-direction: column; align-items: flex-start; gap: var(--s-2); margin: var(--s-3) 0; }
  .log p { max-width: 86%; margin: 0; padding: var(--s-2) var(--s-3); border-radius: var(--r-l); background: var(--fill); font: 450 var(--fs-body)/1.45 var(--font-text); overflow-wrap: anywhere; }
  .log p.to { align-self: flex-end; background: var(--accent-soft); }
  .log b { display: block; color: var(--text-2); font: 600 var(--fs-cap)/1.3 var(--font-text); }
  .act { margin-bottom: var(--s-6); }
</style>
