<script lang="ts">
  // A date or a time in Field's look (Field has no date/time type): its label above, the phone's own picker in a --field
  // box, ringed red when `bad`. Every club form's dates (posts, events, rounds, memos) use this one.
  //   label, type date | time, value (bindable 'YYYY-MM-DD' | 'HH:MM'), min, bad, onchange
  type Props = { label: string; type?: 'date' | 'time'; value?: string; min?: string; bad?: boolean; onchange?: () => void };
  let { label, type = 'date', value = $bindable(''), min, bad = false, onchange }: Props = $props();
</script>

<label class="fl" class:bad><span>{label}</span><input {type} bind:value {min} {onchange} /></label>

<style>
  .fl { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
  .fl > span { padding: 0 var(--s-4); font: 450 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); }
  .fl > input { width: 100%; min-width: 0; min-height: var(--ctl-l); padding: 0 var(--s-4); border-radius: var(--r-m); background: var(--field); box-shadow: var(--field-rim); color: var(--text);
    font: 450 var(--fs-row)/1.35 var(--font-text); }
  .fl.bad > input { box-shadow: inset 0 0 0 1.5px var(--danger); }
</style>
