<script lang="ts">
  import { onMount } from "svelte";
  import { keepScreenAwake } from "$lib/wake-lock";
  import type { ProjectPublic } from "$lib/client/types.gen";

  // Every team and its station on one screen, for a projector. Nobody is there to
  // scroll it, so the text is sized to whatever makes the whole list fit.
  let {
    eventName,
    stations,
    closeHref,
  }: { eventName: string; stations: ProjectPublic[]; closeHref: string } = $props();

  function label(p: ProjectPublic): string {
    return p.team_name || p.name;
  }

  // People look for their own name, not a number, so list A-Z
  const entries = $derived(
    [...stations].sort((a, b) => label(a).localeCompare(label(b), "en-NZ", { numeric: true })),
  );

  let width = $state(0);
  let height = $state(0);

  /** The column count that allows the biggest text. A row needs about 2.4x the
      text size in height, and 14x in width for a number and a typical name. */
  const layout = $derived.by(() => {
    let best = { columns: 1, rows: Math.max(1, entries.length), size: 0 };
    for (let columns = 1; columns <= 8; columns++) {
      const rows = Math.max(1, Math.ceil(entries.length / columns));
      const size = Math.min(height / rows / 2.4, width / columns / 14);
      if (size > best.size) best = { columns, rows, size };
    }
    return best;
  });

  onMount(() => {
    const letScreenSleep = keepScreenAwake();
    return () => {
      letScreenSleep();
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    };
  });
</script>

<div
  data-testid="projector"
  class="no-print fixed inset-0 z-[100] flex flex-col gap-[2vh] overflow-hidden bg-white p-[3vmin] text-black"
>
  <header class="flex items-baseline justify-between gap-6">
    <!-- !important: themes colour every h1 for a dark background -->
    <h1 class="truncate text-[5vmin] font-black leading-tight !text-black">Find your station</h1>
    <p class="flex shrink-0 items-baseline gap-4 text-[2.5vmin]">
      {eventName}
      <a href={closeHref} class="text-sm underline">Close</a>
    </p>
  </header>

  <div class="min-h-0 grow" bind:clientWidth={width} bind:clientHeight={height}>
    {#if entries.length === 0}
      <p class="pt-[20vh] text-center text-[5vmin]">Stations are coming soon.</p>
    {:else}
      <ol
        class="grid h-full grid-flow-col"
        style="grid-template-columns: repeat({layout.columns}, minmax(0, 1fr)); grid-template-rows: repeat({layout.rows}, minmax(0, 1fr)); font-size: {layout.size}px;"
      >
        {#each entries as project (project.id)}
          <li
            data-testid="projector-entry"
            class="flex min-w-0 items-center gap-[0.5em] border-b border-black/15 pr-[0.8em]"
          >
            <span class="w-[2em] shrink-0 text-right text-[1.5em] font-black leading-none tabular-nums">
              {project.station}
            </span>
            <span class="min-w-0 leading-tight">
              <span class="block truncate font-bold">{label(project)}</span>
              {#if project.team_name}
                <span class="block truncate text-[0.6em]">{project.name}</span>
              {/if}
            </span>
          </li>
        {/each}
      </ol>
    {/if}
  </div>
</div>
