<script lang="ts">
  // The event sheet's volunteers (EventSheet.svelte): a student applies with a short "why", the organizers answer;
  // the team sees the count.
  import HandHeart from '@lucide/svelte/icons/hand-heart';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Field from '../../ui/Field.svelte';
  import Button from '../../ui/Button.svelte';
  import { api, ApiErr, type EventFull, type Id } from '../../lib/api';
  import { say } from '../../lib/state/ui.svelte';
  import { phrase } from '../../lib/state/data.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';

  let { id, detail, crew, head, onchange }: { id: Id; detail: EventFull; crew: boolean; head: boolean; onchange: (d: EventFull) => void } = $props();

  const vo = $derived(detail.volunteers!); // the sheet shows this only when the event takes volunteers
  const canAsk = $derived(!crew && vo.mine !== 'asked' && vo.mine !== 'yes' && vo.mine !== 'no' && vo.taken < vo.need);
  // volunteering: a short "why", then the organizers answer
  let volWriting = $state(false), volNote = $state('');
  async function volApply() {
    if (!session.me?.student) { sheets.login(); return; }
    try { onchange(await api.volunteer(id, volNote)); volWriting = false; haptic.ok(); say(t('vol.sentSay'), 'raising_hands_3d_default'); }
    catch (x) { haptic.error(); say(t(x instanceof ApiErr && x.message === 'first_year' ? 'vol.noFirst' : x instanceof ApiErr && x.message === 'full' ? 'vol.full' : 'common.error'), 'pleading_face_3d'); }
  }
  async function volLeave() {
    try { onchange(await api.volunteerLeave(id)); haptic.soft(); say(phrase('say.volLeft'), 'waving_hand_3d_default'); } catch { haptic.error(); }
  }
</script>

  <Group>
    <Row icon={HandHeart} title={t('vol.title')} subtitle="{t('vol.left', { n: Math.max(0, vo.need - vo.taken), of: vo.need })}{vo.senior ? ' · ' + t('vol.senior') : ''}" />
    {#if head && crew}
      <Row title={t('vol.open')} value={vo.asked ? String(vo.asked) : undefined} accessory="chevron" onclick={() => sheets.volunteers(id, vo.need)} />
    {:else if !crew}
      {#if vo.mine === 'asked' || vo.mine === 'yes'}
        <Row dense title={t(vo.mine === 'yes' ? 'vol.youAre' : 'vol.sent')}>{#snippet trailing()}<Button kind="gray" size="s" onclick={volLeave}>{t(vo.mine === 'yes' ? 'vol.stepDown' : 'vol.leave')}</Button>{/snippet}</Row>
      {:else if vo.mine === 'no'}
        <Row dense title={t('vol.notThisTime')} />
      {:else if canAsk && !volWriting}
        <Row tone="action" title={t('vol.want')} onclick={() => { haptic.tap(); volWriting = true; }} />
      {/if}
    {/if}
  </Group>
  {#if canAsk && volWriting}
    <Field label={t('vol.whyPh')} bind:value={volNote} multiline rows={2} maxlength={300} />
    <Button kind="primary" size="m" full onclick={volApply}>{t('vol.send')}</Button>
  {/if}
