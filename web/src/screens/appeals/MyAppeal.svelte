<script lang="ts">
  // One of my questions to a person: its status, by when the answer is due (overdue stays overdue), the answer first, my
  // words, Delete. desk 'sg': one of my old appeals to the Student Government, the same way, with no answer promised.
  import { onMount, untrack } from 'svelte';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import MessageCircleQuestion from '@lucide/svelte/icons/message-circle-question-mark';
  import { api, type Appeal, type Id } from '../../lib/api';
  import { data } from '../../lib/state/data.svelte';
  import { loadAppeals } from '../../lib/state/lists';
  import { sheets } from '../../lib/state/sheets';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { dayMonth } from '../../lib/time';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Tag from '../../ui/Tag.svelte';
  import { statusOf, lineOf } from './Appeals.svelte';

  let { overlay, id, desk = 'sg' }: { overlay: Overlay; id: Id; desk?: 'sg' | 'help' } = $props();
  const sg = untrack(() => desk === 'sg');
  const k = (key: 'gone' | 'deleteQ' | 'delete' | 'deleted' | 'mine' | 'answer') => t(sg ? `apl.${key}` : `ask.${key}`);
  const mine = $derived(sg ? data.appeals : data.asks);
  const a = $derived(mine?.find((x) => x.id === id));
  onMount(() => { if (sg && !data.appeals) void loadAppeals(); }); // opened by the bot's link before the app's own load
  // gone elsewhere (my own delete closes it itself); untracked: close and say write what they read, the effect would loop
  $effect(() => { if (mine && !a) untrack(() => { if (overlay.closing) return; say(k('gone'), 'pleading_face_3d'); close(overlay.id, false); }); });

  async function drop() {
    if (!a) return;
    if (!(await sheets.ask({ title: k('deleteQ'), text: sg ? undefined : t('apl.deleteText'), ok: k('delete'), cancel: t('common.cancel'), danger: true }))) return;
    const was = mine ?? [], set = (xs: Appeal[]) => { if (sg) data.appeals = xs; else data.asks = xs; };
    set(was.filter((x) => x.id !== id));
    close(overlay.id, false); haptic.ok(); say(k('deleted'), 'raising_hands_3d_default');
    try { await (sg ? api.dropAppeal(id) : api.dropAsk(id)); } catch { set(was); haptic.error(); say(t('common.error'), 'pleading_face_3d'); }
  }
</script>

<Sheet {overlay} title={t(sg ? 'cap.appeal' : 'cap.question')} icon={sg ? Megaphone : MessageCircleQuestion} tall>
  {#if a}
    <div class="page">
      <div class="hd">
        <Tag tone={a.overdue && a.status !== 'closed' ? 'danger' : a.status === 'closed' ? 'success' : 'accent'}>{statusOf(a)}</Tag>
        <p class="fs-sub faint">{lineOf(a)}{a.anon ? ' · ' + t('apl.anon') : ''}{!sg && a.status !== 'closed' ? ' · ' + t('apl.due', { date: dayMonth(a.due) }) : ''}</p>
      </div>
      {#if a.answer}
        <Group caption={k('answer')}><p class="body selectable ans">{a.answer}</p></Group>
      {/if}
      <p class="body selectable">{a.text}</p>
      <Group><Row title={k('delete')} tone="destructive" onclick={drop} /></Group>
    </div>
  {/if}
</Sheet>

<style>
  .page { display: flex; flex-direction: column; gap: var(--s-4); }
  .hd { display: flex; flex-direction: column; align-items: flex-start; gap: var(--s-2); padding: 0 var(--s-1); }
  .body { margin: 0; padding: 0 var(--s-1); white-space: pre-wrap; overflow-wrap: anywhere; font: 450 var(--fs-row)/1.4 var(--font-text); }
  .ans { padding: var(--s-3) var(--s-4); }
</style>
