<script lang="ts">
  // One choice among previews, then independent switches. Shared by Menu and the web bar's existing glass shelf.
  import Check from '@lucide/svelte/icons/check';
  import type { MenuChoices, MenuItem } from './menu';

  let { items, title, switchesLabel, onpick }: MenuChoices & { items: MenuItem[]; onpick: (item: MenuItem) => void } = $props();
  const uid = $props.id();
  const versions = $derived(items.filter((item) => !item.toggle));
  // each row's place, for the shelf that brings them in one after another (StandaloneBar .rise)
  const switches = $derived(items.filter((item) => item.toggle));
</script>

<div class="choices-content">
  <div class="heading rise" style:--i={0}><h3>{title}</h3></div>
  <div role="group" aria-label={title}>
    {#each versions as item, i (item.label)}
      <button class="choice rise" style:--i={i + 1} class:on={item.checked} role="menuitemradio" aria-label={item.label} aria-describedby={item.detail ? `${uid}-${i}` : undefined} aria-checked={item.checked}
        disabled={item.disabled} onclick={() => onpick(item)}>
        {#if item.preview}<span class="preview" aria-hidden="true"><img src={item.preview.src} class:inverted={item.preview.invert} alt="" loading="lazy" decoding="async" width="64" height="64" /></span>{/if}
        <span class="words"><span class="lb">{item.label}</span>{#if item.detail}<span class="detail" id="{uid}-{i}">{item.detail}</span>{/if}</span>
        <span class="mark" aria-hidden="true">{#if item.checked}<Check size={16} strokeWidth={2.4} />{/if}</span>
      </button>
    {/each}
  </div>
  <div class="settings rise" style:--i={versions.length + 1} role="group" aria-label={switchesLabel}>
    <h3>{switchesLabel}</h3>
    {#each switches as item (item.label)}
      <label class="option sw-on" class:off={item.disabled}>
        <span class="lb">{item.label}</span>
        <input type="checkbox" role="menuitemcheckbox" aria-label={item.label} aria-checked={!!item.checked} checked={item.checked}
          disabled={item.disabled} onchange={() => onpick(item)}
          onkeydown={(e) => { if (e.key === 'Enter') { e.preventDefault(); onpick(item); } }} />
      </label>
    {/each}
  </div>
</div>

<style>
  .choices-content { padding: var(--s-2); color: var(--text); }
  .heading { padding: var(--s-2) var(--s-2) var(--s-3); }
  h3 { margin: 0; font: var(--type-body); font-weight: 600; }
  .choice { display: flex; align-items: center; gap: var(--s-3); width: 100%; min-height: var(--ctl-m); padding: var(--s-2); border-radius: var(--r-m); text-align: left; }
  .choice.on { background: var(--fill-2); }
  .choice:active { transform: none; background: var(--fill); }
  .choice:disabled, .option.off { opacity: .45; }
  .choice:focus-visible { outline: 2px solid var(--text); outline-offset: -2px; }
  .preview { flex: none; width: 64px; height: 64px; overflow: hidden; border-radius: var(--r-xs); background: var(--surface-2); border: .5px solid var(--separator); }
  .preview img { display: block; width: 100%; height: 100%; object-fit: cover; transform: scale(1.12); }
  .preview img.inverted { filter: invert(1) brightness(.95) hue-rotate(180deg); }
  .words { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: var(--s-1); }
  .lb { font: var(--type-body); font-weight: 600; overflow-wrap: anywhere; }
  .detail { font: var(--type-sub); color: var(--text-2); overflow-wrap: anywhere; }
  .mark { flex: none; width: 22px; height: 22px; border: 1px solid var(--text-3); border-radius: var(--r-full); display: grid; place-items: center; }
  .on .mark { background: var(--text); border-color: var(--text); color: var(--bg); }
  .settings { margin-top: var(--s-2); padding: var(--s-3) var(--s-2) 0; border-top: .5px solid var(--separator); }
  .settings h3 { font: var(--type-cap); color: var(--text-2); margin-bottom: var(--s-1); }
  .option { display: flex; align-items: center; gap: var(--s-3); min-height: var(--ctl-m); padding-block: var(--s-2); cursor: pointer; }
  .option .lb { flex: 1; font-weight: 450; }
</style>
