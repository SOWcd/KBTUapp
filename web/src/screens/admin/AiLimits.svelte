<script lang="ts">
  // The creator's AI accounts and how much of each limit is spent (server logic/ailimits.py: one blob his own machine
  // pushes; nothing about the accounts is in the code). Mine, ours, borrowed: per account the 5-hour window, the week with
  // a tick at its target when that is under 100, a model's own weekly limit, and a calm line when the week won't be
  // spent by its reset at this pace (red once it is too late). An account turned off is greyed.
  import Gauge from '@lucide/svelte/icons/gauge';
  import { staffOnly } from '../../lib/state/staffGate.svelte';
  import { api } from '../../lib/api';
  import type { AiAccount, AiLimits } from '../../lib/api/types';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { ago, dayNo, nowTs, time, weekdayShort } from '../../lib/time';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  staffOnly(() => overlay);
  let got = $state<AiLimits | null>(null);
  api.aiLimits().then((l) => (got = l)).catch(() => (got = { at: null, accounts: [] }));
  const ts = (iso: string) => Math.floor(Date.parse(iso) / 1000);
  /** "18:00" today, "Thu 18:00" on another day */
  const at = (iso: string) => { const s = ts(iso); return (dayNo(s) === dayNo(nowTs()) ? '' : weekdayShort(s) + ' ') + time(s); };
  const groups = $derived((['me', 'ours', 'owned'] as const).map((g) => ({ g, list: (got?.accounts ?? []).filter((a) => a.group === g) })).filter((x) => x.list.length));
</script>

{#snippet meter(label: string, pct: number, reset?: string | null, a?: AiAccount)}
  {@const target = a?.target ?? 100}
  <div class={['m', a?.level]}>
    <span class="ml"><span>{label}{target < 100 ? ' · ' + sw('ail.target', { n: target }) : ''}</span>
      <span class="num"><b>{Math.round(pct)}%</b>{reset ? ' · ' + sw('ail.until', { when: at(reset) }) : ''}</span></span>
    <span class="bar" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)}>
      <i style:width="{Math.min(100, pct)}%"></i>{#if target < 100}<u style:left="{target}%"></u>{/if}</span>
  </div>
{/snippet}

<Sheet {overlay} icon={Gauge} tall heading={t('me.ai')}>
  {#if got}
    <p class="up t-foot">{got.at ? sw('ail.updated', { when: ago(ts(got.at)) }) : sw('ail.none')}</p>
    <div class="all">
      {#each groups as { g, list } (g)}
        <Group caption={sw(`ail.${g}`)} note={String(list.length)}>
          {#each list as a (a.name)}
            <div class="acc" class:off={a.status === 'off'}>
              <span class="hd"><b>{a.name}</b>{#if a.owner}<span>{a.owner}</span>{/if}
                {#if a.status === 'off'}<em>{sw('ail.off')}</em>{:else if !a.week && !a.five}<em>{sw('ail.error')}</em>{/if}</span>
              {#if a.five}{@render meter(sw('ail.five'), a.five.pct, a.five.reset)}{/if}
              {#if a.week}{@render meter(sw('ail.week'), a.week.pct, a.week.reset, a)}{/if}
              {#if a.extra}{@render meter(a.extra.label, a.extra.pct)}{/if}
              {#if a.level}<p class={['say', a.level]}>{sw(`ail.${a.level}`, { pct: a.projected ?? 0, by: a.start_by ? at(a.start_by) : '' })}</p>{/if}
            </div>
          {/each}
        </Group>
      {/each}
    </div>
  {/if}
</Sheet>

<style>
  .up { margin: 0 var(--s-1) var(--s-5); color: var(--text-3); }
  .all { display: flex; flex-direction: column; gap: var(--s-7); padding-bottom: var(--s-6); }
  .acc { display: flex; flex-direction: column; gap: var(--s-3); padding: var(--s-4); }
  .acc + .acc { border-top: 0.5px solid var(--separator); }
  .acc.off > * { opacity: 0.45; }
  .hd { display: flex; align-items: baseline; gap: var(--s-2); min-width: 0; }
  .hd b { font: 600 var(--fs-row)/1.25 var(--font-text); letter-spacing: var(--track-row); overflow-wrap: anywhere; }
  .hd span { font: var(--type-sub); color: var(--text-3); }
  .hd em { margin-left: auto; flex: none; font: var(--type-cap); font-style: normal; color: var(--text-3); }
  .m { display: flex; flex-direction: column; gap: var(--s-2); }
  .ml { display: flex; justify-content: space-between; align-items: baseline; gap: var(--s-2); font: var(--type-sub); color: var(--text-3); }
  .ml .num { flex: none; }
  .ml b { font-weight: 600; color: var(--text); }
  /* monochrome: ink on a quiet track; colour only as a warning's tint */
  .bar { position: relative; display: block; height: 6px; border-radius: var(--r-full); background: var(--fill); }
  .bar i { display: block; height: 100%; border-radius: inherit; background: var(--text); }
  .bar u { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; border-radius: var(--r-full); background: var(--text-2); }
  .pace .bar i, .act .bar i { background: var(--warning); }
  .late .bar i { background: var(--danger); }
  .say { margin: 0; font: var(--type-sub); color: var(--warning-text); }
  .say.late { color: var(--danger-text); }
</style>
