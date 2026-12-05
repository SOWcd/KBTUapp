<script lang="ts">
  // "Ask AI" on a card (no tab of its own, the assistant where the question comes up): opens it carrying
  // this card, its own suggestions first. Only with the assistant's switch (session.board), like the Afisha's sparkle.
  // One Row in its own Group, the look of the event's "Ask" row: a line icon, never a tinted tile.
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import Group from './Group.svelte';
  import Row from './Row.svelte';
  import { sheets } from '../lib/state/sheets';
  import { kriOn } from '../lib/state/session.svelte';
  import type { AskCtx } from '../lib/state/assistant.svelte';
  import { t } from '../lib/i18n/index.svelte';
  import { haptic } from '../lib/tg';

  let { ctx, hint }: { ctx: AskCtx; hint: string } = $props();
</script>

{#if kriOn()}
  <Group><Row icon={Sparkles} title={t('as.askAi')} subtitle={hint} accessory="chevron" onclick={() => { haptic.tap(); sheets.assistant(ctx); }} /></Group>
{/if}
