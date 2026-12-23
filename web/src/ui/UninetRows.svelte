<script lang="ts">
  // One tap to Uninet: my exams' timetable (finals) and my classes' (idea: a student, Dec 23). Rows for a Group.
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import { UNINET } from '../lib/uninet';
  import { t } from '../lib/i18n/index.svelte';
  import { haptic, openLink } from '../lib/tg';
  import Row from './Row.svelte';

  const go = (url: string) => { haptic.tap(); openLink(url); };
</script>

<Row icon={GraduationCap} title={t('uni.finals')} accessory="external" onclick={() => go(UNINET.finals)} />
<Row icon={CalendarDays} title={t('uni.schedule')} accessory="external" onclick={() => go(UNINET.schedule)} />
