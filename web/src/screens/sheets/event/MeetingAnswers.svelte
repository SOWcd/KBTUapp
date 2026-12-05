<script lang="ts">
  // A club meeting for its Head+: everyone expected by their answer ("can't" says why), and after it who came.
  import Section from '../../../ui/Section.svelte';
  import Group from '../../../ui/Group.svelte';
  import Row from '../../../ui/Row.svelte';
  import { api, type Id, type MeetingAnswer } from '../../../lib/api';
  import { withNick } from '../../../lib/perms';
  import { t, type Key } from '../../../lib/i18n/index.svelte';

  let { id, over }: { id: Id; over: boolean } = $props();

  let meet = $state<MeetingAnswer[] | null>(null);
  $effect(() => { api.meetingAnswers(id).then((l) => (meet = l)).catch(() => {}); });
  const groups = $derived.by(() => {
    if (!meet) return [];
    const excused = (a: MeetingAnswer) => a.answer === 'no' && !!a.note;
    return (over
      ? [['meet.came', meet.filter((a) => a.came)], ['meet.excused', meet.filter((a) => !a.came && excused(a))], ['meet.missed', meet.filter((a) => !a.came && !excused(a))]]
      : [['meet.yes', meet.filter((a) => a.answer === 'yes')], ['meet.no', meet.filter((a) => a.answer === 'no')], ['meet.none', meet.filter((a) => a.answer === 'none')]]
    ).filter(([, l]) => (l as MeetingAnswer[]).length) as [Key, MeetingAnswer[]][];
  });
</script>

{#if meet}
  <Section title="{over ? t('meet.after') : t('meet.answers')} · {meet.filter((a) => (over ? a.came : a.answer === 'yes')).length} / {meet.length}">
    {#each groups as [title, list] (title)}
      <Group caption="{t(title)} · {list.length}">
        {#each list as a (a.person.id)}
          <Row dense title={withNick(a.fullName, a.person)} subtitle={a.answer === 'no' ? (a.note ?? t('meet.noWhy')) : a.note ? t('meet.saidNo', { why: a.note }) : undefined} />
        {/each}
      </Group>
    {/each}
  </Section>
{/if}
