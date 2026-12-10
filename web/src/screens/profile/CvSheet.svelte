<script lang="ts">
  import Briefcase from '@lucide/svelte/icons/briefcase-business';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import FileText from '@lucide/svelte/icons/file-text';
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import Languages from '@lucide/svelte/icons/languages';
  import Plus from '@lucide/svelte/icons/plus';
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import UserRound from '@lucide/svelte/icons/user-round';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import { untrack } from 'svelte';
  import { cw } from '../../lib/i18n/cv';
  import { schoolOf } from '../../lib/short';
  import { session } from '../../lib/state/session.svelte';
  import { close, open, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import KbtuMark from '../../ui/KbtuMark.svelte';
  import Row from '../../ui/Row.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import { ADD, SECTIONS, entryLines, studySince, type CvDraft, type CvEntry, type CvSection } from './cv';
  import CvEdit from './CvEdit.svelte';
  import CvPreview from './CvPreview.svelte';
  import CvPeople from './CvPeople.svelte';

  const icons = { education: GraduationCap, experience: Briefcase, skills: Sparkles, languages: Languages };
  let { overlay, owner, initial, onupdate }: {
    overlay: Overlay; owner: number; initial: CvDraft | null; onupdate: (draft: CvDraft) => void;
  } = $props();
  let draft = $state.raw(untrack(() => initial));
  const student = $derived(session.me?.id === owner ? session.me.student : null);
  $effect(() => { if (!student) close(overlay.id); });

  function update(next: CvDraft) {
    if (!student) return;
    draft = next;
    onupdate(next);
  }

  function education(): CvEntry {
    const since = studySince(student?.course);
    return {
      kbtu: true,
      qualification: student?.program || schoolOf(student?.school)?.name || student?.school || '',
      ...(since ? { periodStart: since, periodEnd: 'present' } : {}),
    };
  }

  function start() {
    if (!student) return;
    update({
      basics: { name: [student.firstName, student.lastName].filter(Boolean).join(' ') },
      items: { education: [education()], experience: [], skills: [], languages: [] },
    });
  }

  function editBasics() {
    if (!draft) return;
    open(CvEdit, { owner, form: 'basics', initial: draft.basics, onsave: (basics) => {
      if (draft) update({ ...draft, basics });
    } }, undefined, 'cv-basics');
  }

  function edit(section: CvSection, index?: number, initial?: CvEntry) {
    if (!draft) return;
    const entry = initial ?? (index == null ? {} : draft.items[section][index]);
    function save(next: CvEntry | null) {
      if (!draft) return;
      const items = draft.items[section].slice();
      if (index == null) { if (next) items.push(next); }
      else if (next) items[index] = next;
      else items.splice(index, 1);
      update({ ...draft, items: { ...draft.items, [section]: items } });
    }
    open(CvEdit, {
      owner, form: section, initial: entry, onsave: save,
      onremove: index == null ? undefined : () => save(null),
      usedLanguages: section === 'languages' ? draft.items.languages.flatMap((item, i) => i !== index && item.language ? [item.language] : []) : undefined,
    }, undefined, 'cv-entry');
  }

  function preview() {
    if (draft) open(CvPreview, { owner, draft }, undefined, 'cv-preview');
  }
</script>

<Sheet {overlay} title={cw('title')} heading={cw(draft ? 'title' : 'consentTitle')} icon={FileText} tall={!!draft}>
  {#if student && draft}
    <div class="sections">
      <Group>
        <Row icon={UserRound} title={draft.basics.name || cw('basics')}
          subtitle={draft.basics.headline || cw('basics')} accessory="chevron" onclick={editBasics} />
      </Group>
      {#each SECTIONS as section (section)}
        {@const Icon = icons[section]}
        {@const entries = draft.items[section]}
        <Group>
          <div class="section-head">
            <Icon size={20} aria-hidden="true" />
            <h3 class="fs-card">{cw(section)}</h3>
            <IconButton icon={Plus} kind="gray" label={cw(ADD[section])} onclick={() => edit(section)} />
          </div>
          {#each entries as entry, index (entry)}
            {@const line = entryLines(section, entry, cw('kbtu'))}
            {#if entry.kbtu}
              <button class="kbtu kb-row" onclick={() => { haptic.tap(); edit(section, index); }}>
                <span class="crest"><KbtuMark size={24} /></span>
                <span class="kbtu-text">
                  <span class="fs-cap faint">{cw('fromProfile')}</span>
                  <span class="fs-card">{cw('kbtuShort')}</span>
                  <span class="fs-sub dim">{line.sub || line.title}</span>
                </span>
                <span class="faint"><ChevronRight size={18} aria-hidden="true" /></span>
              </button>
            {:else}
              <Row title={line.title} subtitle={line.sub || undefined} accessory="chevron" onclick={() => edit(section, index)} />
            {/if}
          {/each}
          {#if section === 'education' && !entries.some((entry) => entry.kbtu)}
            <Row title={cw('kbtuShort')} subtitle={cw('fromProfile')} icon={GraduationCap} accessory="chevron"
              onclick={() => edit(section, undefined, education())} />
          {/if}
        </Group>
      {/each}
    </div>
  {:else if student}
    <div class="intro">
      <p class="fs-body dim">{cw('consent')}</p>
    </div>
  {/if}
  <!-- Suggested people by career track (it was its own row on Profile): with a CV or without one -->
  {#if student}<div class="people"><Group><Row icon={UsersRound} title={cw('suggestedPeople')} subtitle={cw('careerTrack')} accessory="chevron"
    onclick={() => open(CvPeople, { owner }, undefined, 'cv-people')} /></Group></div>{/if}
  {#snippet footer()}
    <Button kind="primary" size="l" full disabled={!student} onclick={draft ? preview : start}>{cw(draft ? 'preview' : 'start')}</Button>
  {/snippet}
</Sheet>

<style>
  .sections, .intro { display: grid; gap: var(--s-3); }
  .intro { padding-block: var(--s-2) var(--s-3); }
  .people { margin-top: var(--s-3); }
  .section-head {
    min-height: var(--row-h2); display: flex; align-items: center; gap: var(--s-3); padding: var(--s-1) var(--s-3) var(--s-1) var(--s-4);
  }
  .section-head h3 { flex: 1; min-width: 0; overflow-wrap: break-word; }
  .kbtu {
    display: flex; align-items: center; gap: var(--s-3); width: calc(100% - var(--s-6)); margin: 0 var(--s-3) var(--s-3);
    padding: var(--s-3); border-radius: var(--r-m); background: var(--surface-2); transition: transform var(--t-fast);
  }
  .kbtu:active { transform: scale(0.98); }
  .crest {
    flex: none; display: grid; place-items: center; width: var(--ctl-m); height: var(--ctl-m); border-radius: var(--r-full);
    color: var(--accent-text); background: var(--accent-soft);
  }
  .kbtu-text { flex: 1; display: grid; gap: var(--s-1); min-width: 0; overflow-wrap: break-word; }
</style>
