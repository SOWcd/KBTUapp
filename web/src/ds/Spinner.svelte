<script lang="ts">
  // a busy wheel: the loading Button, pull to refresh
</script>

<span class="spin" role="progressbar" aria-busy="true"></span>

<style>
  .spin {
    display: inline-block; width: var(--icon-m); height: var(--icon-m); border-radius: var(--radius-full);
    border: calc(var(--hairline) * 2) solid currentColor; border-right-color: transparent;
    animation: turn calc(var(--dur-base) * 3) linear infinite;
  }
  @keyframes turn { to { transform: rotate(1turn); } }
</style>
