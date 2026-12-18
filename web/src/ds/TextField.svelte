<script lang="ts">
  let { label, value = $bindable(''), placeholder = '', helper = '', error = '', multiline = false, maxlength, disabled = false, autofocus = false }: {
    label: string; value?: string; placeholder?: string; helper?: string; error?: string; multiline?: boolean; maxlength?: number;
    disabled?: boolean; autofocus?: boolean;
  } = $props();
  const id = $props.id();
  // the composer grows with its text
  const grow = (el: HTMLTextAreaElement) => { el.style.height = 'auto'; el.style.height = `${el.scrollHeight}px`; };
</script>

<div class="tf" class:multiline class:invalid={!!error} class:disabled>
  <label for={id} class:sr={multiline}>{label}</label>
  {#if multiline}
    <!-- svelte-ignore a11y_autofocus -->
    <textarea {id} bind:value {placeholder} {maxlength} {disabled} {autofocus} oninput={(e) => grow(e.currentTarget)} aria-invalid={!!error || undefined}></textarea>
    {#if maxlength}<span class="count">{value.length}/{maxlength}</span>{/if}
  {:else}
    <!-- svelte-ignore a11y_autofocus -->
    <input {id} bind:value {placeholder} {maxlength} {disabled} {autofocus} aria-invalid={!!error || undefined} aria-describedby={error || helper ? `${id}-h` : undefined} />
  {/if}
  {#if error || helper}<span class="help" id="{id}-h">{error || helper}</span>{/if}
</div>

<style>
  .tf { display: flex; flex-direction: column; gap: var(--space-2); }
  label { font: var(--type-caption); color: var(--color-text-2); }
  .sr { position: absolute; width: var(--hairline); height: var(--hairline); overflow: hidden; clip-path: inset(50%); }
  input {
    height: var(--field-h); padding: 0 var(--space-4); margin: 0; border-radius: var(--radius-sm); font: var(--type-body); color: var(--color-text-1);
    background: var(--color-fill-1); border: var(--hairline) solid var(--color-border-control); -webkit-appearance: none; appearance: none;
  }
  input::placeholder, textarea::placeholder { color: var(--color-text-3); }
  /* focus: a 1.5 px accent line over the border, as an outline so it never shifts the text */
  input:focus { outline: var(--border-focus) solid var(--color-accent); outline-offset: calc(var(--hairline) * -1); }
  .invalid input { border-color: var(--color-danger); }
  .help { font: var(--type-caption); color: var(--color-text-2); }
  .invalid .help { color: var(--color-danger); }
  .disabled { opacity: var(--disabled-opacity); pointer-events: none; }
  textarea {
    min-height: calc(var(--space-16) * 2 - var(--space-2)); padding: 0; margin: 0; border: 0; resize: none; overflow: hidden;
    background: transparent; font: var(--type-body); color: var(--color-text-1);
  }
  textarea:focus { outline: none; caret-color: var(--color-accent); } /* the chrome-less composer: its caret is the focus */
  .count { align-self: flex-end; font: var(--type-caption); color: var(--color-text-3); font-variant-numeric: tabular-nums; }
</style>
