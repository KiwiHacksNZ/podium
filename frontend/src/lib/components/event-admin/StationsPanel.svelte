<script lang="ts">
  import { onMount } from "svelte";
  import { EventsService } from "$lib/client/sdk.gen";
  import type {
    EventPrivate,
    JudgeRoute,
    RouteLayout,
    StationProject,
    StationsOverview,
  } from "$lib/client/types.gen";
  import ConfirmationModal from "$lib/components/ConfirmationModal.svelte";
  import { handleError } from "$lib/misc";
  import { toast } from "svelte-sonner";

  let { event }: { event: EventPrivate } = $props();

  const groupLetters = ["A", "B", "C", "D", "E", "F", "G", "H"];

  let overview = $state<StationsOverview | null>(null);
  let busy = $state(false);
  let renumberConfirmation: ConfirmationModal = $state() as ConfirmationModal;
  let clearConfirmation: ConfirmationModal = $state() as ConfirmationModal;

  const projects = $derived(overview?.projects ?? []);
  const judges = $derived(overview?.judges ?? []);
  const stations = $derived(
    projects.map((p) => p.station).filter((s): s is number => typeof s === "number"),
  );
  const assigned = $derived(stations.length > 0);
  const unnumbered = $derived(projects.length - stations.length);
  const path = $derived({ event_id: event.id });

  /** Every stations endpoint answers with the full overview; show whatever it says. */
  async function run(
    request: Promise<{ data?: StationsOverview; error?: unknown }>,
    success?: string,
  ) {
    busy = true;
    const { data, error } = await request;
    busy = false;
    if (error || !data) {
      handleError(error);
      // Put edited inputs back to what is actually stored
      if (overview) overview = { ...overview };
      return;
    }
    overview = data;
    if (success) toast.success(success);
  }

  function load() {
    return run(
      EventsService.getStationsEventsAdminEventIdStationsGet({ path, throwOnError: false }),
    );
  }

  function assign(renumber: boolean) {
    return run(
      EventsService.assignStationsEventsAdminEventIdStationsPost({
        path,
        body: { renumber },
        throwOnError: false,
      }),
      "Stations assigned",
    );
  }

  function clear() {
    return run(
      EventsService.clearStationsEventsAdminEventIdStationsDelete({ path, throwOnError: false }),
      "Stations cleared",
    );
  }

  async function move(project: StationProject, input: HTMLInputElement) {
    const station = input.valueAsNumber;
    if (!Number.isInteger(station) || station < 1 || station > 999) {
      toast.error("Station numbers go from 1 to 999");
      input.value = String(project.station ?? "");
      return;
    }
    if (station === project.station) return;
    const occupant = projects.find((p) => p.station === station);
    await run(
      EventsService.moveProjectEventsAdminEventIdStationsProjectIdPut({
        path: { ...path, project_id: project.id },
        body: { station },
        throwOnError: false,
      }),
      occupant ? `Swapped with ${title(occupant)}` : `Moved to station ${station}`,
    );
  }

  function layOut(layout: RouteLayout) {
    return run(
      EventsService.layOutRoutesEventsAdminEventIdJudgeRoutesPost({
        path,
        body: { layout },
        throwOnError: false,
      }),
      "Judge routes updated",
    );
  }

  function setRoute(judge: JudgeRoute, change: Partial<JudgeRoute>) {
    const next = { ...judge, ...change };
    return run(
      EventsService.updateJudgeRouteEventsAdminEventIdJudgeRoutesJudgeIdPut({
        path: { ...path, judge_id: judge.judge_id },
        body: {
          group: next.group,
          start_station: next.start_station,
          reverse: next.reverse,
        },
        throwOnError: false,
      }),
    );
  }

  function title(p: StationProject): string {
    return p.team_name || p.name;
  }

  onMount(load);
</script>

<div class="card bg-base-200">
  <div class="card-body gap-4">
    <div class="flex flex-wrap items-baseline justify-between gap-2">
      <h2 class="card-title">Expo stations</h2>
      {#if assigned}
        <a class="link link-hover text-sm" href="/events/{event.slug}/stations">
          Station list and projector mode &rarr;
        </a>
      {/if}
    </div>

    {#if !overview}
      <span class="loading loading-spinner loading-sm"></span>
    {:else if !assigned}
      <p class="text-sm text-base-content/70">
        Give every submitted project a numbered table. Teams see their number, and
        judges are told which station to visit next.
        {#if projects.length > 0}
          {projects.length === 1
            ? "1 project is in, so you'll need one table."
            : `${projects.length} projects are in, so label your tables 1 to ${projects.length}.`}
        {/if}
      </p>
      <div>
        <button
          class="btn btn-primary btn-sm"
          disabled={busy || projects.length === 0}
          onclick={() => assign(false)}
        >
          Assign stations
        </button>
        {#if projects.length === 0}
          <span class="ml-2 text-sm text-base-content/70">No submitted projects yet.</span>
        {/if}
      </div>
    {:else}
      <p class="text-sm text-base-content/70">
        Change a number to move a project. If that station is taken, the two swap.
        Projects submitted from now on get the next number.
      </p>

      <ul class="grid max-h-96 grid-cols-1 gap-2 overflow-y-auto sm:grid-cols-2">
        {#each projects as project (project.id)}
          <li class="flex items-center gap-3 rounded-box bg-base-100 px-3 py-2">
            {#key overview}
              <input
                class="input input-bordered input-sm w-20 text-center font-bold"
                type="number"
                min="1"
                max="999"
                aria-label="Station for {project.name}"
                value={project.station}
                disabled={busy}
                onchange={(e) => move(project, e.currentTarget)}
              />
            {/key}
            <div class="min-w-0">
              <p class="truncate font-semibold">{title(project)}</p>
              {#if project.team_name}
                <p class="truncate text-xs text-base-content/60">{project.name}</p>
              {/if}
            </div>
          </li>
        {/each}
      </ul>

      <div class="flex flex-wrap gap-2">
        {#if unnumbered > 0}
          <button class="btn btn-primary btn-sm" disabled={busy} onclick={() => assign(false)}>
            Number the other {unnumbered}
          </button>
        {/if}
        <button
          class="btn btn-outline btn-sm"
          disabled={busy}
          onclick={() => renumberConfirmation.open()}>Renumber from 1</button
        >
        <button
          class="btn btn-ghost btn-sm"
          disabled={busy}
          onclick={() => clearConfirmation.open()}>Stop using stations</button
        >
      </div>

      <div class="divider my-0"></div>

      <div class="flex flex-wrap items-center justify-between gap-2">
        <h3 class="font-semibold">Judge routes</h3>
        {#if judges.length > 0}
          <div class="flex flex-wrap gap-2">
            <button class="btn btn-outline btn-xs" disabled={busy} onclick={() => layOut("spread")}>
              Spread round the room
            </button>
            <button class="btn btn-outline btn-xs" disabled={busy} onclick={() => layOut("ends")}>
              Start from both ends
            </button>
          </div>
        {/if}
      </div>

      {#if judges.length === 0}
        <p class="text-sm text-base-content/70">
          No judges yet. Each one gets a starting station when they join.
        </p>
      {:else}
        <p class="text-sm text-base-content/70">
          Every judge visits every station, looping round from where they start. Put
          judges going round together in the same group; they still score separately.
        </p>
        <div class="overflow-x-auto">
          <table class="table table-sm w-full">
            <thead>
              <tr><th>Judge</th><th>Group</th><th>Starts at</th><th>Direction</th></tr>
            </thead>
            <tbody>
              {#each judges as judge (judge.judge_id)}
                <tr>
                  <td>{judge.name || "—"}</td>
                  <td>
                    <select
                      class="select select-bordered select-xs min-w-20"
                      aria-label="Group for {judge.name}"
                      value={judge.group ?? ""}
                      disabled={busy}
                      onchange={(e) => setRoute(judge, { group: e.currentTarget.value || null })}
                    >
                      <option value="">Solo</option>
                      {#each groupLetters as letter}
                        <option value={letter}>Group {letter}</option>
                      {/each}
                    </select>
                  </td>
                  <td>
                    <select
                      class="select select-bordered select-xs min-w-20"
                      aria-label="Starting station for {judge.name}"
                      value={judge.start_station}
                      disabled={busy}
                      onchange={(e) =>
                        setRoute(judge, { start_station: Number(e.currentTarget.value) })}
                    >
                      {#if judge.start_station == null || !stations.includes(judge.start_station)}
                        <option value={judge.start_station}>{judge.start_station ?? "—"}</option>
                      {/if}
                      {#each stations as station}
                        <option value={station}>{station}</option>
                      {/each}
                    </select>
                  </td>
                  <td>
                    <select
                      class="select select-bordered select-xs min-w-28"
                      aria-label="Direction for {judge.name}"
                      value={judge.reverse ? "down" : "up"}
                      disabled={busy}
                      onchange={(e) =>
                        setRoute(judge, { reverse: e.currentTarget.value === "down" })}
                    >
                      <option value="up">Counting up</option>
                      <option value="down">Counting down</option>
                    </select>
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      {/if}
    {/if}
  </div>
</div>

<ConfirmationModal
  bind:this={renumberConfirmation}
  title="Renumber from 1"
  message="Every project gets a new number and judges' starting points are spread out again. Teams already at their tables will have to move."
  confirmText="Renumber"
  onConfirm={() => assign(true)}
/>

<ConfirmationModal
  bind:this={clearConfirmation}
  title="Stop using stations"
  message="Station numbers and judge routes are removed. Scores are kept."
  confirmText="Remove stations"
  onConfirm={clear}
/>
