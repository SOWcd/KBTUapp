<script lang="ts">
  // A suggestion's mutual friends (Friends → People you may know, its count tapped): by name only those who said yes
  // themselves (server logic/pymk.py NAMES), the rest a number. The list came with the card: nothing to wait for.
  import UsersRound from '@lucide/svelte/icons/users-round';
  import Sheet from '../../ui/Sheet.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import type { Suggestion } from '../../lib/api';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { prefetchPerson } from '../../lib/state/data.svelte';
  import { touchAhead } from '../../lib/touch';
  import { t, tn } from '../../lib/i18n/index.svelte';

  let { overlay, s }: { overlay: Overlay; s: Suggestion } = $props();
  const named = $derived(s.mutualNamed ?? []);
  const rest = $derived(Math.max(0, s.mutualFriends - named.length));
</script>

<Sheet {overlay} icon={UsersRound} title={t('pymk.mutualTitle')}>
  <div class="col">
    <p class="lead t-foot">{s.person.name} · {tn('pymk.mutualFriends', s.mutualFriends)}</p>
    {#if named.length}
      <!-- a row's person starts loading as the finger lands (lib/touch.ts); Row has no onpointerdown: the place finds it -->
      <div role="presentation" onpointerdown={(e) => { const row = (e.target as Element).closest('.kb-row'); const i = row ? [...row.parentElement!.children].indexOf(row) : -1;
        if (named[i]) touchAhead(e, () => prefetchPerson(named[i].id)); }}>
        <Group>
          {#each named as p (p.id)}
            <Row dense title={p.name} accessory="chevron" onclick={() => sheets.person(p.id)}>
              {#snippet lead()}<Avatar person={p} size={36} tappable={false} />{/snippet}
            </Row>
          {/each}
        </Group>
      </div>
    {/if}
    {#if rest}<p class="more">{t('pymk.andMore', { n: rest })}</p>{/if}
    <p class="hint t-foot">{t('pymk.namesHint')}</p>
  </div>
</Sheet>

<style>
  .col { display: flex; flex-direction: column; gap: var(--s-3); }
  .lead, .hint { color: var(--text-3); padding: 0 var(--s-2); }
  .more { font: 500 var(--fs-row)/1.3 var(--font-text); color: var(--text-2); padding: 0 var(--s-2); }
</style>
