<script lang="ts">
  import BookOpen from '@lucide/svelte/icons/book-open';
  import FileText from '@lucide/svelte/icons/file-text';
  import Link from '@lucide/svelte/icons/link';
  import AiBadge from '../../ui/AiBadge.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Linked from '../../ui/Linked.svelte';
  import Notice from '../../ui/Notice.svelte';
  import Row from '../../ui/Row.svelte';
  import Section from '../../ui/Section.svelte';
  import { translated, type EventCard, type EventFull } from '../../lib/api';
  import { eventLinks } from '../../lib/eventLinks';
  import { t, tn, subjectOf } from '../../lib/i18n/index.svelte';
  import { data } from '../../lib/state/data.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { openLink } from '../../lib/tg';
  import { duration } from '../../lib/time';
  import { classesAroundEvent } from './eventSheetDetails';

  let { e, detail, preview, meetUrl, cancelled, over }: {
    e: EventCard; detail: EventFull | null; preview?: EventFull; meetUrl: string | null; cancelled: boolean; over: boolean;
  } = $props();

  const day = $derived(classesAroundEvent(e, data.schedule));
  const about = $derived(preview ? preview.description : detail?.description);
  let raw = $state(false); // the description as typed, not the AI's translation
  const aiAbout = $derived(!preview && !!detail && translated(detail, 'description'));
  // the description's addresses as typed (a translation may mangle one), less those with a row of their own
  const links = $derived(eventLinks(preview ? preview.description : detail?.orig?.description ?? detail?.description,
    [meetUrl, e.externalUrl, detail?.chat, detail?.discuss]));
</script>

{#if day && !cancelled && !over}
  <Notice tone={day.clash.length ? 'warning' : 'neutral'} icon={BookOpen} title={t('day.title')}>
    {#if day.before}<p class="fs-body">{t('day.before', { subject: subjectOf(day.before.c), end: day.before.c.ends, gap: duration(e.startsAt - day.before.en) })}</p>{/if}
    {#each day.clash as x (x.c.begins + x.c.subject)}<p class="fs-body warn">{t('day.clash', { subject: subjectOf(x.c), from: x.c.begins, to: x.c.ends })}</p>{/each}
    {#if day.after}<p class="fs-body">{e.endsAt ? t('day.after', { subject: subjectOf(day.after.c), from: day.after.c.begins, gap: duration(day.after.b - e.endsAt) }) : t('day.afterOpen', { subject: subjectOf(day.after.c), from: day.after.c.begins })}</p>{/if}
  </Notice>
{/if}

{#if about}
  <Section title={t('event.about')}>
    <p class="fs-body desc selectable"><Linked text={(aiAbout && raw ? detail?.orig?.description : about) ?? ''} /></p><!-- addresses tappable: a tournament's rules, a form -->
    {#if aiAbout}<span class="lnk trn"><Button kind="plain" size="s" onclick={() => (raw = !raw)}>{#snippet icon()}<AiBadge />{/snippet}{raw ? t('ai.showTr') : t('ai.showOrig')}</Button></span>{/if}
  </Section>
{/if}

<!-- links and documents: its rules (a PDF the club attached, the pages as pictures in the photo viewer) and the
     description's addresses, each with its host; nothing when it has neither -->
{#if detail?.doc || links.length}
  <div class="links"><Group caption={t('event.links')}>
    {#if detail?.doc}{@const d = detail.doc}<Row icon={FileText} title={d.title ?? t('event.doc')} subtitle={tn('ed.docPages', d.pages.length)} accessory="chevron" onclick={() => sheets.photos(d.pages.map((x, k) => ({ ...x, id: -k - 1, by: null, mine: true, canDelete: false })), 0)} />{/if}
    {#each links as l (l.url)}<Row icon={Link} title={l.host} subtitle={l.rest || undefined} accessory="external" onclick={() => openLink(l.url)} />{/each}
  </Group></div>
{/if}

<style>
  .links :global(.st) { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; } /* an address's path: one line, never past the screen */
  .trn { align-self: flex-start; margin: -6px 0 0 -8px; --plain-ink: var(--text-3); }
  .warn { color: var(--warning-text); font-weight: 600; }
  .desc { color: var(--text); white-space: pre-line; padding: 0 var(--s-1); }
</style>
