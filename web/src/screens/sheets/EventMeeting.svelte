<script lang="ts">
  // A club meeting on the event sheet (EventSheet.svelte), for the club's Head+: everyone expected and their answers,
  // and after it who came.
  import { onMount } from 'svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Section from '../../ui/Section.svelte';
  import { api, type Id, type MeetingAnswer } from '../../lib/api';
  import { withNick } from '../../lib/perms';
  import { t, type Key } from '../../lib/i18n/index.svelte';

  let { id, over }: { id: Id; over: boolean } = $props();

  // ---- a club meeting: "can't" says why; the club's Head+ see everyone expected, and after it who came ----
  let meet = $state<MeetingAnswer[] | null>(null);
  const loadMeet = () => api.meetingAnswers(id).then((l) => (meet = l)).catch(() => {});
  const meetGroups = $derived.by(() => {
    if (!meet) return [];
    const excused = (a: MeetingAnswer) => a.answer === 'no' && !!a.note;
    return (over
      ? [['meet.came', meet.filter((a) => a.came)], ['meet.excused', meet.filter((a) => !a.came && excused(a))], ['meet.missed', meet.filter((a) => !a.came && !excused(a))]]
      : [['meet.yes', meet.filter((a) => a.answer === 'yes')], ['meet.no', meet.filter((a) => a.answer === 'no')], ['meet.none', meet.filter((a) => a.answer === 'none')]]
    ).filter(([, l]) => (l as MeetingAnswer[]).length) as [Key, MeetingAnswer[]][];
  });
  onMount(() => { void loadMeet(); });
</script>

{#if meet}
    <Section title="{over ? t('meet.after') : t('meet.answers')} · {meet.filter((a) => (over ? a.came : a.answer === 'yes')).length} / {meet.length}">
      {#each meetGroups as [title, list] (title)}
        <Group caption="{t(title)} · {list.length}">
          {#each list as a (a.person.id)}
            <Row dense title={withNick(a.fullName, a.person)} subtitle={a.answer === 'no' ? (a.note ?? t('meet.noWhy')) : a.note ? t('meet.saidNo', { why: a.note }) : undefined} />
          {/each}
        </Group>
      {/each}
    </Section>
{/if}
