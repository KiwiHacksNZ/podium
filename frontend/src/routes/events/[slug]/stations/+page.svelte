<script lang="ts">
  import { onMount } from "svelte";
  import { page } from "$app/state";
  import { EventsService } from "$lib/client/sdk.gen";
  import { byStation } from "$lib/misc";
  import StationProjector from "$lib/components/StationProjector.svelte";
  import TeamMembers from "$lib/components/TeamMembers.svelte";
  import type { PageData } from "./$types";

  let { data }: { data: PageData } = $props();

  // svelte-ignore state_referenced_locally
  let stations = $state(data.stations);

  // In the URL so the venue's projector laptop can open or bookmark it directly
  const projecting = $derived(page.url.searchParams.has("projector"));

  // Left up on a projector during the expo, so pick up moves and late projects.
  // If the wifi drops, keep showing the last list rather than an error page.
  async function refresh() {
    if (document.visibilityState !== "visible") return;
    const { data: latest } = await EventsService.getEventProjectsEventsEventIdProjectsGet({
      path: { event_id: data.event.id },
      query: { leaderboard: false, all_projects: true },
      throwOnError: false,
    }).catch(() => ({ data: undefined }));
    if (latest) stations = byStation(latest);
  }

  onMount(() => {
    const poll = setInterval(refresh, 30_000);
    return () => clearInterval(poll);
  });
</script>

{#if projecting}
  <StationProjector eventName={data.event.name} {stations} closeHref={page.url.pathname} />
{/if}

<div class="no-print mx-auto max-w-6xl px-4 pb-10">
  <div class="mb-6 flex flex-wrap items-center justify-between gap-3">
    <h1 class="text-3xl font-black tracking-tight">Find your station</h1>
    <div class="flex flex-wrap gap-2">
      <a
        class="btn btn-primary btn-sm"
        href="?projector"
        onclick={() => document.documentElement.requestFullscreen?.().catch(() => {})}
      >
        Projector mode
      </a>
      {#if data.event.owned && stations.length > 0}
        <button class="btn btn-outline btn-sm" onclick={() => window.print()}>
          Print table signs
        </button>
      {/if}
    </div>
  </div>

  {#if stations.length === 0}
    <p class="py-12 text-center text-base-content/60">
      Stations haven't been assigned yet. Check back when the expo is about to start.
    </p>
  {:else}
    <ol class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {#each stations as project (project.id)}
        <li
          data-testid="station"
          class="flex items-center gap-4 rounded-box border border-base-content/10 bg-base-100 px-4 py-3"
        >
          <span class="w-14 shrink-0 text-center text-4xl font-black tabular-nums">
            {project.station}
          </span>
          <div class="min-w-0">
            <p class="truncate text-lg font-bold">{project.name}</p>
            <TeamMembers {project} />
          </div>
        </li>
      {/each}
    </ol>
  {/if}
</div>

<!-- Table signs: only ever seen on paper, two to a page -->
{#if data.event.owned}
  <div class="signs" aria-hidden="true">
    {#each stations as project (project.id)}
      <article class="sign">
        <p class="sign-number">{project.station}</p>
        <p class="sign-name">{project.name}</p>
        {#if project.team_name}
          <p class="sign-team">{project.team_name}</p>
        {/if}
      </article>
    {/each}
  </div>
{/if}

<style>
  .signs {
    display: none;
  }

  @media print {
    /* Same approach as the judge cards: hide the app shell, then pull the sheet
       to the top-left so hidden chrome doesn't push a blank first page. */
    :global(body *) {
      visibility: hidden !important;
    }
    .no-print {
      display: none !important;
    }
    .signs {
      display: block;
      position: absolute;
      top: 0;
      left: 0;
      width: 100%;
      color: #000;
      background: #fff;
    }
    .signs,
    .signs * {
      visibility: visible !important;
    }
    .sign {
      height: 13.2cm;
      overflow: hidden;
      break-inside: avoid;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      border-bottom: 1px dashed #999;
    }
    .sign:nth-child(even) {
      border-bottom: 0;
      break-after: page;
    }
    .sign:last-child {
      break-after: auto;
    }
    .sign-number {
      font-size: 6.5cm;
      font-weight: 900;
      line-height: 1;
    }
    .sign-name {
      font-size: 1cm;
      font-weight: 700;
      line-height: 1.2;
      overflow-wrap: anywhere;
    }
    .sign-team {
      font-size: 0.7cm;
    }
  }

  @page {
    margin: 1cm;
  }
</style>
