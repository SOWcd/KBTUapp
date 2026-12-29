<script lang="ts">
  import { untrack } from 'svelte';
  import Button from '../../ui/Button.svelte';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import { friendContact } from '../../lib/api/friendContact';
  import { ApiErr, type Id } from '../../lib/api';
  import { session } from '../../lib/state/session.svelte';
  import { say } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic, openLink } from '../../lib/tg';

  let { id, active }: { id: Id; active: () => boolean } = $props();
  const viewer = untrack(() => session.me?.id);
  let writing = $state(false);
  let waiting = $state(false);
  async function write() {
    if (writing || !active() || viewer !== session.me?.id) return;
    writing = true; haptic.tap();
    try {
      const result = await friendContact(id);
      if (!active() || viewer !== session.me?.id) return;
      waiting = result.state === 'waiting';
      if (result.state === 'ready') openLink(`https://t.me/${encodeURIComponent(result.username)}`);
      else say(t(result.state === 'waiting' ? 'fr.writeWaiting' : 'fr.writeUnavailable'));
    } catch (e) {
      if (!active() || viewer !== session.me?.id) return;
      const error = e instanceof ApiErr ? e : null;
      say(t(error?.code === 'rate_limited' ? 'fr.tooMany' : error?.message === 'contact_session' ? 'fr.writeSignIn'
        : error?.message === 'just_moved' ? 'fr.writeMoved' : 'common.error'), 'warning_3d');
    } finally { writing = false; }
  }
</script>

<Button kind="neutral" size="m" loading={writing} onclick={write}>
  {#snippet icon()}<TelegramMark size={18} />{/snippet}
  {t(waiting ? 'fr.writeWaitingShort' : 'person.writeShort')}
</Button>
