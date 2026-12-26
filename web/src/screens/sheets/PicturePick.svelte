<script lang="ts">
  // "From a picture": my own yes once, then up to six pictures, read one after another (lib/timetablePhoto.ts). The same
  // button starts the timetable (ScheduleHowTo) and adds pictures on the check screen (TimetableCheck).
  //   onread({ ok, n, why })  what came of it: pictures read, picked, and why the first of the others wasn't
  import { onDestroy } from 'svelte';
  import ImagePlus from '@lucide/svelte/icons/image-plus';
  import { MOST_PICTURES, readPictures } from '../../lib/timetablePhoto';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, type Key } from '../../lib/i18n/index.svelte';
  import Button from '../../ui/Button.svelte';

  //   reading                 pictures are on their way (the check screen waits with its Save)
  type Props = { label: string; reading?: boolean; kind?: 'primary' | 'secondary'; onread: (r: { ok: number; n: number; why: Key | null }) => void };
  let { label, reading = $bindable(false), kind = 'primary', onread }: Props = $props();
  let picker = $state<HTMLInputElement>(), at = $state(0), n = $state(0);
  let agreed = false, gone = false;
  onDestroy(() => (gone = true));

  async function pick() {
    if (!session.me?.timetablePhoto && !agreed) {
      if (!(await sheets.ask({ title: t('tt.askT'), text: t('tt.askText'), ok: t('tt.askOk'), cancel: t('common.cancel') })) || gone) return;
      agreed = true;
    }
    picker?.click();
  }
  async function read(ev: Event) {
    const el = ev.currentTarget as HTMLInputElement, files = [...(el.files ?? [])].slice(0, MOST_PICTURES);
    el.value = '';
    if (!files.length || n) return;
    n = files.length;
    reading = true;
    const r = await readPictures(files, agreed, (i) => (at = i), () => gone);
    agreed = false; // from here my yes is the server's word (session.me)
    const total = n;
    n = at = 0;
    reading = false;
    if (!gone) onread({ ...r, n: total });
  }
</script>

<Button {kind} size="l" full disabled={!!n} onclick={pick}>{#snippet icon()}<ImagePlus size={18} />{/snippet}{n ? t('tt.reading', { i: at, n }) : label}</Button>
<input type="file" accept="image/*" multiple hidden bind:this={picker} onchange={read} aria-label={label} />
