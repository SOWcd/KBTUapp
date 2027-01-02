<script lang="ts">
  // The subjects (Forum tab's row): a search over the university's ~500 (a name in any of the three languages or another
  // spelling, or a code; any case and keyboard), and
  // before a word is typed, mine (my timetable's classes and the ones I'm listed on) and the ones people are looking on
  // now. A row's end says how many are looking; a tap opens its card. The list came with the app (state/subjects).
  // reviews (the Forum's Reviews, the shared rv link): the same list as the reviews' home: counts of reviews, the most
  // reviewed, and the search also over the reviews' words (a teacher's name), with the older reviews channel in Telegram.
  import BookOpen from '@lucide/svelte/icons/book-open';
  import MessageSquareQuote from '@lucide/svelte/icons/message-square-quote';
  import { api, type ChannelFeedPost, type Subject } from '../../lib/api';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { data } from '../../lib/state/data.svelte';
  import { subj, subjIndex, subjectCard } from '../../lib/state/subjects.svelte';
  import { nameOf, reviewText, searchable, subjectOf } from '../../lib/subjects';
  import { hit } from '../../lib/search';
  import { i18n, t, tn } from '../../lib/i18n/index.svelte';
  import { haptic, openLink } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';

  let { overlay, reviews = false }: { overlay: Overlay; reviews?: boolean } = $props();
  const REVIEWS_TG = 'https://t.me/s/kbtu_reviews';  // the students' own reviews channel (the chats' Reviews section)
  let q = $state(''), said = $state<ChannelFeedPost[]>([]), saidFor = $state('');
  const all = $derived(subj.all?.subjects ?? []);
  const counts = $derived((reviews ? subj.all?.reviews : subj.all?.counts) ?? {});
  const byId = $derived(new Map(all.map((s) => [s.id, s])));
  const top = $derived(reviews ? all.filter((s) => counts[s.id]).sort((a, b) => counts[b.id] - counts[a.id]).slice(0, 30) : []);
  // the reviews' words: asked once the typing pauses, from three letters
  $effect(() => {
    const s = q.trim();
    if (!reviews || s.length < 3) { said = []; return; }
    const timer = setTimeout(() => api.subjectReviews(s).then((l) => { if (q.trim() === s) said = l; }).catch(() => {}).finally(() => (saidFor = s)), 350);
    return () => clearTimeout(timer);
  });
  const found = $derived(q.trim() ? all.filter((s) => hit(q, searchable(s))).slice(0, 60) : []);
  const mine = $derived.by(() => {
    const idx = subjIndex(), ids = [...(subj.all?.mine ?? []), ...data.schedule.map((c) => subjectOf(c, idx)?.id)];
    return all.filter((s) => ids.includes(s.id));
  });
  const looking = $derived(all.filter((s) => counts[s.id] && !mine.includes(s)).sort((a, b) => counts[b.id] - counts[a.id]).slice(0, 30));
  const go = (s: Subject) => { haptic.tap(); sheets.subject(s.id); };
</script>

{#snippet rows(list: Subject[], caption?: string)}
  <!-- the card's people asked for as the finger lands (the row under it, by its place: Rows stay siblings for their lines) -->
  <div class="g" role="group" onpointerdown={(e) => { const r = (e.target as Element).closest('.kb-row'), s = r && list[[...e.currentTarget.querySelectorAll('.kb-row')].indexOf(r)]; if (s) void subjectCard(s.id).catch(() => {}); }}>
    <Group {caption}>
      {#each list as s (s.id)}
        <Row dense title={nameOf(s, i18n.lang)} subtitle={s.codes.join(' · ') || undefined} value={counts[s.id] ? tn(reviews ? 'rv.n' : 'sj.n', counts[s.id]) : undefined} whole accessory="chevron" onclick={() => go(s)} />
      {/each}
    </Group>
  </div>
{/snippet}

<Sheet {overlay} tall title={t(reviews ? 'cap.reviews' : 'sj.title')} icon={reviews ? MessageSquareQuote : BookOpen}>
  <div class="col">
    <SearchField bind:value={q} placeholder={t(reviews ? 'rv.search' : 'sj.search')} />
    {#if q.trim()}
      {#if found.length}{@render rows(found)}{/if}
      {#if said.length}
        <Group caption={t('rv.inText')}>
          {#each said as r (r.id)}
            {@const s = r.topic ? byId.get(r.topic.slice(3)) : undefined}
            {#if s}<Row dense title={nameOf(s, i18n.lang)} subtitle={reviewText(r.body)} whole accessory="chevron" onclick={() => go(s)} />{/if}
          {/each}
        </Group>
      {/if}
      {#if !found.length && !said.length && (!reviews || q.trim().length < 3 || saidFor === q.trim())}<EmptyState inline text={t('sj.nothing')} />{/if}
    {:else}
      {#if mine.length}{@render rows(mine, t('sj.mine'))}{/if}
      {#if reviews}{#if top.length}{@render rows(top, t('rv.top'))}{/if}
      {:else if looking.length}{@render rows(looking, t('sj.looking'))}{/if}
      {#if !mine.length && !looking.length && !reviews}<EmptyState icon={BookOpen} text={t('sj.hint')} />{/if}
    {/if}
    {#if reviews && !__BRAND__}<!-- KBTU's students' channel: a client's app has none -->
      <Group><Row title={t('rv.tg')} accessory="chevron" onclick={() => { haptic.tap(); openLink(REVIEWS_TG); }} /></Group>
    {/if}
  </div>
</Sheet>

<style>
  .col { display: flex; flex-direction: column; gap: var(--gap-group); padding-bottom: var(--s-6); }
</style>
