<script lang="ts">
  import type { Snippet } from 'svelte';
  import Avatar from './Avatar.svelte';
  import Badge from './Badge.svelte';
  import Cover from './Cover.svelte';
  import Icon, { type IconName } from './Icon.svelte';

  // A forum post (DESIGN.md §10.10). Words that are UI strings (more, the action labels) come from the screen's i18n.
  let { author, time, topic, text, media, replies = 0, likes = 0, liked = $bindable(false), more, labels, onreply, onshare, onmore, extra }: {
    author: { name: string; src?: string }; time: string; topic?: string; text: string; media?: { src?: string; alt: string };
    replies?: number; likes?: number; liked?: boolean; more: string; labels: { reply: string; like: string; share: string; menu: string };
    onreply?: () => void; onshare?: () => void; onmore?: () => void; extra?: Snippet;
  } = $props();
  let body = $state<HTMLElement>();
  let open = $state(false);
  let clamped = $state(false);
  $effect(() => { if (body && !open) clamped = body.scrollHeight > body.clientHeight + 1; });
</script>

{#snippet act(icon: IconName, label: string, n: number | null, on?: () => void, pressed?: boolean)}
  <button type="button" class="ac" aria-label={label} aria-pressed={pressed} onclick={on}>
    <Icon name={icon} size="m" fill={pressed} />{#if n !== null}<span>{n}</span>{/if}
  </button>
{/snippet}

<article class="post">
  <header>
    <Avatar name={author.name} src={author.src} size="s" />
    <span class="who"><b>{author.name}</b><span class="time">· {time}</span></span>
    {#if topic}<Badge label={topic} />{/if}
    <button type="button" class="more" aria-label={labels.menu} onclick={onmore}><Icon name="more" size="m" /></button>
  </header>
  <p class="text" class:open bind:this={body}>{text}</p>
  {#if clamped && !open}<button type="button" class="expand" onclick={() => (open = true)}>{more}</button>{/if}
  {#if media}<div class="media"><Cover src={media.src} alt={media.alt} ratio="wide" round="sm" /></div>{/if}
  {@render extra?.()}
  <footer>
    {@render act('reply', labels.reply, replies, onreply)}
    {@render act('heart', labels.like, likes + (liked ? 1 : 0), () => (liked = !liked), liked)}
    {@render act('share', labels.share, null, onshare)}
  </footer>
</article>

<style>
  .post { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); border-bottom: var(--hairline) solid var(--color-separator); color: var(--color-text-1); }
  header { display: flex; align-items: center; gap: var(--space-2); min-width: 0; }
  .who { display: flex; gap: var(--space-1); align-items: baseline; flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; }
  b { font: var(--type-callout-strong); overflow: hidden; text-overflow: ellipsis; }
  .time { font: var(--type-caption); color: var(--color-text-3); }
  button { position: relative; border: 0; margin: 0; padding: 0; background: transparent; color: inherit; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  button::before { content: ''; position: absolute; inset: calc((var(--icon-m) - var(--size-hit)) / 2); }
  button:focus-visible { outline: none; box-shadow: var(--focus-ring); border-radius: var(--radius-xs); }
  .more { display: inline-grid; place-items: center; width: var(--control-s); height: var(--control-s); color: var(--color-text-2); }
  .more::before { inset: calc((var(--control-s) - var(--size-hit)) / 2); }
  .text { margin: 0; font: var(--type-body); white-space: pre-line; overflow-wrap: anywhere; display: -webkit-box; -webkit-line-clamp: 6; line-clamp: 6; -webkit-box-orient: vertical; overflow: hidden; }
  .text.open { display: block; }
  .expand { align-self: flex-start; font: var(--type-body-strong); color: var(--color-text-1); }
  .media { max-height: calc(var(--space-16) * 5); overflow: hidden; border-radius: var(--radius-sm); }
  footer { display: flex; gap: var(--space-6); color: var(--color-text-2); }
  .ac { display: inline-flex; align-items: center; gap: var(--space-1); font: var(--type-caption); font-variant-numeric: tabular-nums; }
  .ac[aria-pressed='true'] { color: var(--color-text-1); }
</style>
