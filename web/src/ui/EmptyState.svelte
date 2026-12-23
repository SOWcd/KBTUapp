<script lang="ts">
  // Nothing here, or it failed to load: one quiet line, never a picture (no orb, no icon, no second paragraph).
  //   full     the line centred in the space it has, at most one small quiet button under it:
  //            title (else text), action { label, onclick }
  //   inline   the same grey line inside a Group or a list ("no new applications", "a free day"): inline + text
  //   error    onretry given: why it failed (or your title) and "Try again"
  // shortcut: icon, tone and a title's second line (text) are still accepted and not drawn, so 36 callers need no edit;
  // drop them from a screen's call when that screen is redone, then from Props.
  import type { Component } from 'svelte';
  import Button from './Button.svelte';
  import { t } from '../lib/i18n/index.svelte';
  import { failKey, lastFail } from '../lib/api/errors';

  type Props = { icon?: Component<any>; title?: string; text?: string; action?: { label: string; onclick: () => void };
    tone?: 'neutral' | 'success' | 'danger'; inline?: boolean; onretry?: () => void };
  let { title, text, action, inline = false, onretry }: Props = $props();
  // a failure's line says why when it can: offline, or the call that failed just before this screen drew
  // shortcut: the last failed call app-wide, not this screen's own; pass the error in if a screen's cause gets mixed up
  const failed = (): string => t((globalThis.navigator?.onLine === false ? 'common.offline' : Date.now() - lastFail.at < 15000 && failKey(lastFail.kind)) || 'common.error');
</script>

{#if inline}
  <p class="line">{text ?? title}</p>
{:else}
  <div class="empty" role={onretry ? 'alert' : undefined}>
    <p class="line">{title ?? text ?? (onretry ? failed() : '')}</p>
    {#if onretry}<Button kind="gray" size="s" onclick={onretry}>{t('common.retry')}</Button>
    {:else if action}<Button kind="gray" size="s" onclick={action.onclick}>{action.label}</Button>{/if}
  </div>
{/if}

<style>
  .empty { display: flex; flex-direction: column; align-items: center; gap: var(--s-3); padding: var(--s-10) var(--s-6); text-align: center; }
  .line { padding: 14px var(--s-4); font: var(--type-body); letter-spacing: var(--track-body); color: var(--text-3); overflow-wrap: break-word; }
  .empty .line { max-width: 300px; padding: 0; text-wrap: balance; }
</style>
