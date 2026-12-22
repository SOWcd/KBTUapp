<script lang="ts">
  // A reported thing in Admin's queue, in two looks for the owner to pick from (lib/ux.ts reportLook):
  //   1  the post as the feed shows it (whose it is, its words, its photos), its reports under a hairline
  //   2  the reports first (how many, why, what people wrote), the post quoted under them
  // Both: a forum post says whose it is, a signed one its author, an anonymous one the mask, its random nick and the
  // word (the server sends no author for it). The two answers weigh the same: neither is the screen's loud button, and
  // taking down is red ink only.
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
  import type { ReportItem } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw, swn } from '../../lib/i18n/staff';
  import { nickName } from '../../lib/i18n/nicks';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import Tag from '../../ui/Tag.svelte';
  import ForumPics from './ForumPics.svelte';

  type Act = [string, () => void];
  let { r, v, reasons, meta, look, lookLabel, remove, keep }: { r: ReportItem; v: '1' | '2'; reasons: { k: string; label: string; n: number }[];
    meta: string /* a Telegram comment: the AI's word, the reporters' record, the rule */; look?: () => void; lookLabel: string; remove: Act; keep: Act } = $props();
  const nick = $derived(r.anon ? nickName(r.nick) : null);
  const name = $derived(r.anon ? nick ?? t('fc.anon') : r.author ? r.author.realName ?? r.author.name : '—');
  const sub = $derived(r.anon ? (nick ? t('fc.anon') : '') : t('fc.modNamed'));
</script>

{#snippet who()}
  {#if r.target === 'fpost'}
    <div class="who">
      {#if r.anon}<span class="mask" aria-hidden="true"><VenetianMask size={18} strokeWidth={1.9} /></span>
      {:else if r.author}<Avatar person={r.author} size={36} />{/if}
      <span class="nm"><b class="ellipsis">{name}</b>{#if sub}<i>{sub}</i>{/if}</span>
    </div>
  {/if}
{/snippet}

{#snippet post()}
  {#if r.was}<p class="was selectable"><i>{t('fc.repWas')}</i>{r.was}</p>{/if}
  {#if r.target === 'photo'}<button class="pic" onclick={look}><img src={r.text} alt={sw('adm.rep.photo')} /></button>
  {:else}<p class="text selectable" class:cut={r.target !== 'fpost'}>{r.text}</p>{/if}
  <ForumPics photos={r.photos} />
  {#if look && r.target !== 'photo'}<button class="open" onclick={look}>{lookLabel}<ArrowUpRight size={15} strokeWidth={2.2} /></button>{/if}
{/snippet}

{#snippet notes()}
  {#each r.notes ?? [] as n, i (i)}<p class="note selectable">{n.note}</p>{/each}
{/snippet}

{#if v === '1'}
  {@render who()}
  {@render post()}
  <div class="rule"></div>
  {#if meta}<p class="sum">{meta}</p>
  {:else}<p class="sum"><b>{swn('adm.reports', r.count)}</b>{#each reasons as x (x.k)}<span> · {x.label}{x.n > 1 ? ' ' + x.n : ''}</span>{/each}</p>{/if}
  {@render notes()}
  <div class="btns">
    <Button kind="gray" size="m" full onclick={keep[1]}>{keep[0]}</Button>
    <Button kind="destructive" size="m" full onclick={remove[1]}>{remove[0]}</Button>
  </div>
{:else}
  {#if meta}<p class="sum">{meta}</p>
  {:else}
    <div class="top"><b class="n">{swn('adm.reports', r.count)}</b>
      <span class="tags">{#each reasons as x (x.k)}<Tag>{x.label}{x.n > 1 ? ' · ' + x.n : ''}</Tag>{/each}</span></div>
  {/if}
  {@render notes()}
  <div class="quoted">
    {@render who()}
    {@render post()}
  </div>
  <div class="bar">
    <button onclick={keep[1]}>{keep[0]}</button>
    <button class="rm" onclick={remove[1]}>{remove[0]}</button>
  </div>
{/if}

<style>
  .who { display: flex; align-items: center; gap: var(--s-3); min-width: 0; }
  .mask { flex: none; width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center; background: var(--fill-2); color: var(--text); }
  .nm { min-width: 0; display: flex; flex-direction: column; gap: 1px; }
  .nm b { font: 600 var(--fs-body)/1.25 var(--font-text); }
  .nm i { font: var(--type-sub); font-style: normal; color: var(--text-3); }
  .text { font: 450 var(--fs-body)/1.45 var(--font-text); overflow-wrap: anywhere; white-space: pre-line; }
  .cut { display: -webkit-box; -webkit-line-clamp: 6; line-clamp: 6; -webkit-box-orient: vertical; overflow: hidden; }
  .was { padding-left: var(--s-3); box-shadow: inset 2px 0 0 var(--line-2); font: var(--type-sub); color: var(--text-3); overflow-wrap: anywhere; }
  .was i { display: block; font-style: normal; font-weight: 600; }
  .pic { align-self: flex-start; display: flex; }
  .pic img { width: 132px; height: 132px; border-radius: var(--r-m); object-fit: cover; background: var(--surface-2); }
  .open { align-self: flex-start; display: inline-flex; align-items: center; gap: 2px; min-height: 28px; font: var(--type-label); color: var(--text-2); }
  .open:active { opacity: 0.5; }
  .rule { height: 1px; background: var(--line-2); }
  .sum { font: var(--type-sub); color: var(--text-2); }
  .sum b { font-weight: 600; color: var(--text); }
  .note { padding-left: var(--s-3); box-shadow: inset 2px 0 0 var(--line-2); font: var(--type-sub); color: var(--text-2); overflow-wrap: anywhere; white-space: pre-wrap; }
  /* 2: the count leads */
  .top { display: flex; flex-direction: column; gap: var(--s-2); }
  .n { font: var(--type-heading); font-variant-numeric: tabular-nums; }
  .tags { display: flex; flex-wrap: wrap; gap: 6px; }
  .quoted { display: flex; flex-direction: column; gap: var(--s-3); padding: var(--s-3) var(--s-4); border-radius: var(--r-m); background: var(--fill); }
  /* one capsule, two halves: neither answer is the louder one */
  .bar { display: flex; margin-top: 2px; border-radius: var(--r-full); background: var(--fill); overflow: hidden; }
  .bar button { flex: 1; min-width: 0; min-height: 44px; padding: 0 var(--s-3); font: var(--type-label); color: var(--text); }
  .bar button + button { box-shadow: inset 1px 0 0 var(--line-2); }
  .bar button:active { background: var(--fill); }
  .bar .rm { color: var(--danger-text); }
</style>
