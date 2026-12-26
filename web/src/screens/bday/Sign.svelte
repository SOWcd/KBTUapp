<script lang="ts">
  // Signing: from the button under a chat's greeting (post: its key, one card or the week's), or a friend's card on
  // their profile. One tap on a ready wish is the signature, another tap changes it. How many signed, or who, is never
  // shown to anyone but the card's owner. After a signature: the same card offered to me, unless I said no.
  import Cake from '@lucide/svelte/icons/cake';
  import { untrack } from 'svelte';
  import { ApiErr, type BdayCard } from '../../lib/api';
  import { bdayApi } from '../../lib/api/bday';
  import { bw, type BdayWord } from '../../lib/i18n/bday';
  import { t } from '../../lib/i18n/index.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { say, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import { dayMonth } from '../../lib/time';
  import ActionCard from '../../ui/ActionCard.svelte';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';

  let { overlay, post, card, onsign }: { overlay: Overlay; post?: string; card?: BdayCard; onsign?: (wish: number | null) => void } = $props();
  let cards = $state<BdayCard[] | null>(untrack(() => (card ? [{ ...card }] : null)));
  let failed = $state<'' | 'closed' | 'error'>(''), offer = $state(false);
  const WISHES = [1, 2, 3, 4, 5];

  function load() {
    if (!post) return;
    failed = '';
    bdayApi.bdayCards(post).then((r) => (cards = r), (e) => (failed = e instanceof ApiErr && e.code === 'not_found' ? 'closed' : 'error'));
  }
  $effect(load);

  let line: Promise<unknown> = Promise.resolve(); // taps are sent in their order
  function sign(c: BdayCard, wish: number | null) {
    const was = c.wish;
    if (was === wish) return;
    c.wish = wish;
    haptic.select();
    line = line.then(() => bdayApi.signBday(c.id, wish, post)).then((r) => { offer = r.offer; onsign?.(r.wish); }).catch((e) => {
      if (c.wish === wish) c.wish = was;
      haptic.error();
      say(e instanceof ApiErr && e.code === 'not_found' ? bw('closed') : t('common.error'), 'warning_3d');
    });
  }
</script>

<Sheet {overlay} icon={Cake} title={t('cap.bday')} heading={bw('sign')} tall={!!post}>
  {#if failed === 'closed'}<EmptyState title={bw('closed')} />
  {:else if failed}<EmptyState onretry={load} />
  {:else if !cards}<Skeleton n={5} />
  {:else}
    <div class="bd">
      {#if cards.some((c) => !c.me)}<p class="t-body">{bw('signNote')}</p>{/if}
      {#each cards as c (c.id)}
        <Group>
          <Row title={c.name} subtitle={c.me ? bw('yours') : c.day == null ? bw('week') : dayMonth(c.day * 86400)}>
            {#snippet lead()}<Avatar person={{ id: c.userId, name: c.name, avatar: c.photo }} size={40} />{/snippet}
            {#snippet trailing()}
              {#if c.me}<Button kind="secondary" size="s" onclick={() => { haptic.tap(); sheets.bday(); }}>{bw('open')}</Button>{/if}
            {/snippet}
          </Row>
          {#if !c.me}
            {#each WISHES as w (w)}<Row title={bw(`w${w}` as BdayWord)} accessory="check" checked={c.wish === w} onclick={() => sign(c, w)} />{/each}
            {#if c.wish}<Row title={bw('takeBack')} tone="destructive" onclick={() => sign(c, null)} />{/if}
          {/if}
        </Group>
      {/each}
      {#if offer && session.me?.bday?.offer}<ActionCard icon={Cake} title={bw('want')} action={bw('wantGo')} onclick={() => { haptic.tap(); sheets.bday(); }} />{/if}
    </div>
  {/if}
</Sheet>

<style>
  .bd { display: flex; flex-direction: column; gap: var(--gap-group); }
</style>
