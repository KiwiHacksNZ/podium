<script lang="ts">
  import { onMount } from "svelte";
  import { ProjectsService } from "$lib/client/sdk.gen";
  import { keepScreenAwake } from "$lib/wake-lock";
  import type { PageData } from "./$types";

  // A table sign for events without a printer: the team leaves this up on a
  // laptop or phone so judges can spot their number from across the room.
  let { data }: { data: PageData } = $props();

  // svelte-ignore state_referenced_locally
  let project = $state(data.project);

  // The organiser may move this team while the sign is up. Fetched directly, not
  // by re-running load: if the wifi drops, the sign must stay up as it is rather
  // than turn into an error page.
  async function refresh() {
    if (document.visibilityState !== "visible") return;
    const { data: latest } = await ProjectsService.getProjectEndpointProjectsProjectIdGet({
      path: { project_id: project.id },
      throwOnError: false,
    }).catch(() => ({ data: undefined }));
    if (latest) project = latest;
  }

  onMount(() => {
    const letScreenSleep = keepScreenAwake();
    const poll = setInterval(refresh, 30_000);

    return () => {
      letScreenSleep();
      clearInterval(poll);
    };
  });
</script>

<div
  class="fixed inset-0 z-[100] flex flex-col items-center justify-center overflow-hidden bg-white p-6 text-center text-black"
>
  <a href="/events/{data.event.slug}/stations" class="absolute left-4 top-4 text-sm underline">
    Close
  </a>
  {#if project.station != null}
    <p class="text-[4vmin] font-bold">Station</p>
    <p data-testid="sign-number" class="text-[55vmin] font-black leading-none tabular-nums">
      {project.station}
    </p>
  {/if}
  <p class="line-clamp-2 max-w-full break-words text-[7vmin] font-bold leading-tight">
    {project.name}
  </p>
  {#if project.team_name}
    <p class="max-w-full truncate text-[5vmin]">{project.team_name}</p>
  {/if}
</div>
