<script lang="ts">
  import UsersRound from '@lucide/svelte/icons/users-round';
  // Admin → Team (pushed from the right): the app's team with their roles, the banned under it with
  // the reason; a row opens the person (role, awards, ban). The creator adds someone from the search on top (no
  // invite link, a link forwarded would make anyone staff).
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import { api, type Staff, type StaffRow } from '../../lib/api';
  import { open, say, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { haptic } from '../../lib/tg';
  import { session } from '../../lib/state/session.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import Pane from '../../ui/Pane.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import PersonPane from './PersonPane.svelte';
  import { screenful } from '../../lib/screenful.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay);
  let staff = $state<Staff | null>(null);
  $effect(() => { api.staff().then((s) => (staff = s)).catch(() => say(t('common.error'), 'warning_3d')); });
  let q = $state(''), found = $state<StaffRow[] | null>(null);
  const k = $derived(q.trim());
  $effect(() => {
    found = null;
    if (k.length < 2) return;
    const want = k, id = setTimeout(() => api.staffSearch(want).then((l) => { if (k === want) found = l; }).catch(() => { if (k === want) found = []; }), 300);
    return () => clearTimeout(id);
  });
  const draw = screenful(() => staff?.banned.length ?? 0); // hundreds banned: a screenful with the pane, the rest after it paints
  const person = (row: StaffRow) => { haptic.tap(); open(PersonPane, { row, onchange: (s: Staff) => (staff = s) }); };
</script>

{#snippet rowOf(p: StaffRow, sub: string | undefined, value: string | undefined)}
  <Row dense title={p.person.name} subtitle={sub} {value} accessory="chevron" onclick={() => person(p)}>
    {#snippet lead()}<Avatar person={p.person} size={36} tappable={false} />{/snippet}
  </Row>
{/snippet}

<Pane {overlay} icon={UsersRound} title={sw('adm.team')}>
  {#if staff}
    <div class="page stagger">
      {#if session.me?.founder}<SearchField bind:value={q} placeholder={t('staff.addPh')} />{/if}
      {#if found?.length}
        <Group caption={sw('adm.people')}>
          {#each found as p (p.person.id)}{@render rowOf(p, p.username ? '@' + p.username : undefined, p.role !== 'user' ? t(`staff.role.${p.role}`) : undefined)}{/each}
        </Group>
      {/if}
      <Group caption={t('staff.now')}>
        {#each staff.team as p (p.person.id)}{@render rowOf(p, p.username ? '@' + p.username : undefined, p.owner ? t('staff.owner') : t(`staff.role.${p.role}`))}{/each}
      </Group>
      {#if staff.banned.length}
        <Group caption={t('staff.bannedList')}>
          {#each staff.banned.slice(0, draw.n) as p (p.person.id)}{@render rowOf(p, p.banReason ?? (p.username ? '@' + p.username : undefined), undefined)}{/each}
        </Group>
      {/if}
    </div>
  {:else}<Skeleton n={4} />{/if}
</Pane>

<style>
  .page { display: flex; flex-direction: column; gap: var(--s-6); }
</style>
