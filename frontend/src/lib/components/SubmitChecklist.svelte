<script lang="ts">
  // What a team confirms before submitting, for events with a checklist
  let { items, ticked = $bindable([]) }: { items: string[]; ticked?: string[] } = $props();
</script>

<fieldset class="rounded-box border border-base-content/15 bg-base-200/60 p-4 mt-4 flex flex-col gap-3">
  <legend class="sr-only">Before you submit</legend>
  <div>
    <span class="font-semibold">Before you submit</span>
    <p class="text-sm text-base-content/70">Check each of these, then tick it off.</p>
  </div>
  {#each items as item (item)}
    <label class="flex items-start gap-3 cursor-pointer text-sm">
      <input
        type="checkbox"
        class="checkbox checkbox-sm checkbox-primary shrink-0"
        value={item}
        bind:group={ticked}
      />
      <span>{item}</span>
    </label>
  {/each}
</fieldset>
