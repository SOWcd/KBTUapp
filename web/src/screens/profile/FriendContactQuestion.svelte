<script lang="ts">
  import { untrack } from 'svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import { answerContact } from '../../lib/api/friendContact';
  import { session } from '../../lib/state/session.svelte';
  import { friendsChanged } from '../../lib/state/lists';
  import { say } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';

  let { id, asker, name, done }: { id: number; asker: number; name: string; done?: () => void } = $props();
  const viewer = untrack(() => session.me?.id);
  let answered = $state(false);
  async function answer(yes: boolean) {
    if (answered || viewer !== session.me?.id) return;
    answered = true; haptic.tap();
    try {
      await answerContact(id, asker, yes);
      if (viewer === session.me?.id) { friendsChanged(); done?.(); }
    }
    catch { if (viewer === session.me?.id) { answered = false; say(t('common.error'), 'warning_3d'); } }
  }
</script>

{#if !answered}
  <Group caption={t('fr.writeAskTitle')}>
    <p class="question">{t('fr.writeAskText', { name })}</p>
    <div class="answers">
      <Button kind="neutral" size="m" full onclick={() => answer(true)}>{t('fr.writeYes')}</Button>
      <Button kind="secondary" size="m" full onclick={() => answer(false)}>{t('fr.writeNo')}</Button>
    </div>
  </Group>
{/if}

<style>
  .question { margin: 0; padding: var(--s-4) var(--s-4) var(--s-1); font: var(--type-body); }
  .answers { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-2); padding: var(--s-3); }
</style>
