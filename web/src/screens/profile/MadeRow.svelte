<script lang="ts">
  // Who made the app, the last line of Profile: the creator and the idea's author; a tap: Made together (People.svelte;
  // his contact is there).
  import UsersRound from '@lucide/svelte/icons/users-round';
  import type { PersonRef } from '../../lib/api';
  import { data } from '../../lib/state/data.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';

  // the creator as the server names him (his face and name) and the idea's author once she said yes (data.credits)
  const creator = $derived(data.credits?.founder ?? session.support.find((p) => p.founder));
  const muse = $derived(data.credits?.idea?.person ?? null);
  const plain = (p: PersonRef) => ({ id: p.id, name: p.name, avatar: p.avatar, birthdayToday: p.birthdayToday }); // two faces close together: without their seals (the screen has them)
  const nameOf = (p: PersonRef) => p.realName ?? p.name;
  const names = $derived(creator && muse ? t('cr.two', { a: nameOf(creator), b: nameOf(muse) }) : creator ? nameOf(creator) : muse ? nameOf(muse) : undefined);
</script>

<Group>
  <!-- who made it: the creator and the idea's author (named after her own yes), and the way to everyone else -->
  <Row title={t('cr.title')} subtitle={names} accessory="chevron" onclick={() => { haptic.tap(); sheets.credits(); }}>
    {#snippet lead()}<span class="two">{#if creator}<Avatar person={plain(creator)} size={36} tappable={false} />{/if}{#if muse}<span class="b"><Avatar person={plain(muse)} size={36} tappable={false} /></span>{/if}{#if !creator && !muse}<span class="none"><UsersRound size={20} /></span>{/if}</span>{/snippet}
  </Row>
</Group>

<style>
  .two { display: inline-flex; align-items: center; }
  .b { display: inline-flex; margin-left: -12px; border-radius: 50%; box-shadow: 0 0 0 2px var(--surface-solid); }
  .none { display: grid; place-items: center; width: 36px; height: 36px; border-radius: 50%; background: var(--fill); color: var(--text-3); }
</style>
