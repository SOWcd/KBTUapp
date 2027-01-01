<script lang="ts">
  import Plus from '@lucide/svelte/icons/plus';
  import QrCode from '@lucide/svelte/icons/qr-code';
  import Crown from '@lucide/svelte/icons/crown';
  import ChevronDown from '@lucide/svelte/icons/chevron-down';
  import type { Membership } from '../../lib/api';
  import { creator, pickRole } from '../../lib/state/creator.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { haptic, openTelegramLink } from '../../lib/tg';
  import { botUrl } from '../../lib/links';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { roleName, roleLabel, titleOf } from '../../lib/perms';
  import { nameOf } from '../../lib/short';
  import { fold } from '../../ui/fold';
  import { fitTitle, largeTitle } from '../../ui/title';
  import { menuAction } from '../../ui/menu';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';

  let { m, mine, onTitle, members, staff, asCreator, showRoll, onClub, onRole }: {
    m: Membership; mine: Membership[]; onTitle?: (gone: boolean) => void;
    members: number; staff: boolean; asCreator: boolean; showRoll: boolean;
    onClub: (org: number) => void; onRole: () => void;
  } = $props();
  const multi = $derived(!onTitle && mine.length > 1);
  let picking = $state(false);
  const newEvent = () => { haptic.tap(); sheets.editor(m.org.id); };
  const viewAs = $derived(menuAction(creator.roles.map((r) => ({
    label: roleName(r.level, titleOf(r)), checked: r.key === creator.role, onselect: () => { haptic.tap(); pickRole(r.key); onRole(); },
  }))));
</script>

<header class="hd">
  {#snippet who()}
    <OrgLogo org={m.org} size={52} />
    <span class="name"><span class="h"><h1 class="ellipsis" use:fitTitle use:largeTitle={onTitle ?? 'club'}>{nameOf(m.org)}</h1>{#if multi}<ChevronDown size={20} strokeWidth={2.6} class="chev" />{/if}</span>
      {#if asCreator}
        <button class="role as" onclick={viewAs?.run} disabled={!viewAs} aria-haspopup={viewAs?.haspopup}>{t('studio.asCreator')} ·
          {viewAs && !viewAs.haspopup ? viewAs.label : roleLabel(m)}{#if viewAs?.haspopup}<ChevronDown size={14} strokeWidth={2.6} />{/if}
        </button>
      {:else}
        <span class="role">{#if m.role === 'president'}<Crown size={14} strokeWidth={2.4} />{/if}{roleLabel(m)}{members ? ' · ' + tn('studio.members', members) : ''}</span>
      {/if}</span>
  {/snippet}
  <div class="top">
    {#if multi}
      <button class="title" aria-expanded={picking} onclick={() => { haptic.tap(); picking = !picking; }}>{@render who()}</button>
    {:else}<div class="title">{@render who()}</div>{/if}
    <!-- the screen's one way to make something: a new event, at once (the door's button is the main one on its day) -->
    <IconButton icon={Plus} kind={staff ? 'gray' : 'primary'} label={t('studio.create')} onclick={newEvent} />
  </div>
  <a class="forward-hint" href={botUrl} onclick={(e) => { e.preventDefault(); haptic.tap(); openTelegramLink(botUrl); }}>{sw('studio.forwardHint')}</a>
  {#if picking}
    <div class="pick" transition:fold>
      <Group>
        {#each mine.filter((x) => x.org.id !== m.org.id) as x (x.org.id)}
          <Row dense title={nameOf(x.org)} subtitle={roleLabel(x)} onclick={() => { onClub(x.org.id); picking = false; }}>
            {#snippet lead()}<OrgLogo org={x.org} size={30} />{/snippet}
          </Row>
        {/each}
      </Group>
    </div>
  {/if}
  <!-- The one Check-in: today's own event's (CheckIn.svelte: Guests | Team, QR | Scanner), under its cover below; any
       other day the club's own roll call (Roll.svelte): a tap and its QR is on this phone -->
  {#if showRoll}<div class="roll"><Button kind="primary" size="l" full onclick={() => sheets.roll({ org: m.org.id })}>{#snippet icon()}<QrCode size={19} />{/snippet}{sw('roll.title')}</Button></div>{/if}
</header>

<style>
  .roll { margin-top: var(--s-4); }
  .top { display: flex; align-items: center; gap: var(--s-3); }
  .forward-hint { display: flex; align-items: center; justify-content: flex-start; min-height: var(--tap); margin-top: var(--s-2); font: var(--type-sub); color: var(--text); text-align: start; text-decoration: underline; }
  .title { flex: 1; min-width: 0; display: flex; align-items: center; gap: var(--s-3); }
  button.title { text-align: left; }
  button.title:active { opacity: 0.7; transform: none; }
  .name { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .name h1 { font: var(--type-section); letter-spacing: var(--track-section); }
  .h { display: flex; align-items: center; gap: 4px; min-width: 0; }
  .h :global(.chev) { flex: none; color: var(--text-3); transition: transform var(--t-base) var(--ease); }
  [aria-expanded='true'] .h :global(.chev) { transform: rotate(180deg); }
  .pick { margin-top: var(--s-3); }
  .role { display: flex; align-items: center; gap: 5px; font: var(--type-sub); color: var(--text-3); }
  .role :global(svg) { flex: none; color: var(--text-2); }
  .as { padding: 0; border: 0; background: none; color: var(--accent-text); cursor: pointer; }
  .as :global(svg) { color: currentColor; }

</style>
