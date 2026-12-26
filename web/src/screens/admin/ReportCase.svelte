<script lang="ts">
  // A reported thing in Admin's queue: the post as the feed shows it (whose it is, its words, its photos), its reports
  // under a hairline. A forum post says whose it is, a signed one its author, an anonymous one the
  // mask, its random nick and the word (the server sends no author for it). The two answers weigh the same: neither is the screen's loud button, and
  // taking down is red ink only.
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
  import type { ReportItem } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw, swn } from '../../lib/i18n/staff';
  import { nickName } from '../../lib/i18n/nicks';
  import Avatar from '../../ui/Avatar.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Button from '../../ui/Button.svelte';
  import ForumPics from './ForumPics.svelte';

  type Act = [string, () => void];
  let { r, reasons, meta, look, lookLabel, remove, keep }: { r: ReportItem; reasons: { k: string; label: string; n: number }[];
    meta: string /* a Telegram comment: the AI's word, the reporters' record, the rule */; look?: () => void; lookLabel: string; remove: Act; keep: Act } = $props();
  const nick = $derived(r.anon ? nickName(r.nick) : null);
  const name = $derived(r.anon ? nick ?? t('fc.anon') : r.org ? r.org.name : r.author ? r.author.realName ?? r.author.name : '—');
  const sub = $derived(r.anon ? (nick ? t('fc.anon') : '') : t('fc.modNamed'));
</script>

{#if r.target === 'fpost'}
  <div class="who">
    {#if r.anon}<span class="mask" aria-hidden="true"><VenetianMask size={18} strokeWidth={1.9} /></span>
    {:else if r.org}<OrgLogo org={r.org} size={36} />
    {:else if r.author}<Avatar person={r.author} size={36} />{/if}
    <span class="nm"><b class="ellipsis">{name}</b>{#if sub}<i>{sub}</i>{/if}</span>
  </div>
{/if}
{#if r.was}<p class="was selectable"><i>{t('fc.repWas')}</i>{r.was}</p>{/if}
{#if r.target === 'photo'}<button class="pic" onclick={look}><img src={r.text} alt={sw('adm.rep.photo')} /></button>
{:else if r.text}<p class="text selectable" class:cut={r.target !== 'fpost'}>{r.text}</p>{/if}
<ForumPics photos={r.photos} />
{#if look && r.target !== 'photo'}<button class="open" onclick={look}>{lookLabel}<ArrowUpRight size={15} strokeWidth={2.2} /></button>{/if}
<div class="rule"></div>
{#if meta}<p class="sum">{meta}</p>
{:else}<p class="sum"><b>{swn('adm.reports', r.count)}</b>{#each reasons as x (x.k)}{` · ${x.label}${x.n > 1 ? ' ' + x.n : ''}`}{/each}</p>{/if}
{#each r.notes ?? [] as n, i (i)}<p class="note selectable">{n.note}</p>{/each}
<div class="btns">
  <Button kind="gray" size="m" full onclick={keep[1]}>{keep[0]}</Button>
  <Button kind="destructive" size="m" full onclick={remove[1]}>{remove[0]}</Button>
</div>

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
</style>
