<script lang="ts">
  import FileText from '@lucide/svelte/icons/file-text';
  import { onMount } from 'svelte';
  import { cw } from '../../lib/i18n/cv';
  import { t } from '../../lib/i18n/index.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { close, open, type Overlay } from '../../lib/state/ui.svelte';
  import { inTelegram } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import { copyText } from '../../ui/copy';
  import { singleAction } from '../../ui/guard';
  import { cvDocument, type CvDraft } from './cv';
  import CvContents from './CvContents.svelte';
  import CvPeople from './CvPeople.svelte';

  let { overlay, owner, draft }: { overlay: Overlay; owner: number; draft: CvDraft } = $props();
  const mine = $derived(session.me?.id === owner && !!session.me.student);
  const doc = $derived(cvDocument(draft));
  const sections = $derived(doc.sections.map((section) => ({ title: cw(section.key), items: section.items })));
  let file = $state<File>();
  let error = $state(false);
  let working = $state(false);
  let copyOnly = $state(false);
  let selectManually = $state(false);
  let gone = false;
  $effect(() => { if (!mine) close(overlay.id); });
  onMount(() => {
    if (inTelegram && (!navigator.share || !navigator.canShare)) copyOnly = true;
    else void prepare();
    return () => { gone = true; };
  });

  async function prepare() {
    working = true;
    error = false;
    try {
      const { cvPdf } = await import('./cvPdf');
      if (!mine || gone) return;
      const pdf = await cvPdf(doc.name, doc.headline, doc.contacts, sections);
      if (mine && !gone) {
        copyOnly = inTelegram && !navigator.canShare?.({ files: [pdf] });
        file = pdf;
      }
    } catch {
      if (!gone) error = true;
    } finally {
      if (!gone) working = false;
    }
  }

  const save = singleAction(async () => {
    if (!file || !mine) return;
    const files = [file];
    try {
      if (navigator.canShare?.({ files })) { await navigator.share({ files }); return; }
    } catch (e) {
      if ((e as Error)?.name === 'AbortError') return;
    }
    if (!mine || gone) return;
    if (inTelegram) { copyOnly = true; return; }
    const url = URL.createObjectURL(file);
    const link = document.createElement('a');
    link.href = url;
    link.download = file.name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  async function copy() {
    if (!mine) return;
    const text = [
      [doc.name, doc.headline, doc.contacts].filter(Boolean).join('\n'),
      ...sections.map((section) => [section.title,
        ...section.items.map((item) => [item.title, item.sub, item.description].filter(Boolean).join('\n')),
      ].join('\n')),
    ].join('\n\n');
    if (!(await copyText(text, cw('copied')))) selectManually = true;
  }
</script>

<Sheet {overlay} title={cw('title')} heading={cw('preview')} icon={FileText} tall>
  {#if mine}
    <div class="preview">
      <CvContents document={doc} />
      {#if error}<p class="fs-body dim" role="status">{cw('pdfError')}</p>{/if}
      {#if copyOnly}<p class="fs-sub dim" role="status">{cw(selectManually ? 'selectText' : 'noPdf')}</p>{/if}
    </div>
  {/if}
  {#snippet footer()}
    <div class="actions">
      <Button kind="gray" size="l" full disabled={!mine} onclick={() => open(CvPeople, { owner }, undefined, 'cv-people')}>{cw('suggestedPeople')}</Button>
      <Button kind="primary" size="l" full loading={working} disabled={!mine || (!file && !error && !copyOnly)} onclick={error ? prepare : copyOnly ? copy : save}>
        {error ? t('common.retry') : cw(copyOnly ? 'copy' : 'savePdf')}
      </Button>
    </div>
  {/snippet}
</Sheet>

<style>
  .preview { display: grid; gap: var(--s-3); }
  .actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s-2); }
</style>
