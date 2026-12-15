<script lang="ts">
  import { untrack } from "svelte";
  import { EventsService } from "$lib/client/sdk.gen";
  import type { EventPrivate } from "$lib/client/types.gen";
  import { handleError } from "$lib/misc";
  import { asyncClick } from "$lib/actions/asyncClick";
  import { toast } from "svelte-sonner";

  let { event }: { event: EventPrivate } = $props();

  const SUGGESTED = [
    "Our demo works for someone who isn't on our team",
    "Our code is public, so judges can open it",
    "Everyone on our team has joined this project",
    "Our README says what the project does and how to run it",
  ].join("\n");

  let checklist = $state(untrack(() => event.checklist ?? ""));
  let maxTeamSize = $state<number | null>(untrack(() => event.max_team_size ?? null));

  async function save() {
    const { data, error } =
      await EventsService.updateEventAdminEventsAdminEventIdPatch({
        path: { event_id: event.id },
        // An emptied number input binds as null/undefined: no limit
        body: { checklist: checklist.trim(), max_team_size: maxTeamSize || null },
        throwOnError: false,
      });
    if (error || !data) {
      handleError(error);
      return;
    }
    event.checklist = checklist = data.checklist ?? "";
    event.max_team_size = maxTeamSize = data.max_team_size ?? null;
    toast.success("Submission rules saved");
  }
</script>

<div class="card bg-base-200">
  <div class="card-body">
    <h2 class="card-title">Submission rules</h2>

    <label class="font-medium mt-2" for="event_checklist">Checklist</label>
    <p class="text-sm text-base-content/70">
      Teams tick these off before they can submit. One per line; leave it empty for no checklist.
    </p>
    <textarea
      id="event_checklist"
      class="textarea textarea-bordered w-full"
      rows="5"
      maxlength="2000"
      placeholder="e.g. Our demo works"
      bind:value={checklist}
    ></textarea>
    {#if !checklist.trim()}
      <button type="button" class="link link-primary text-sm self-start" onclick={() => (checklist = SUGGESTED)}>
        Use our suggestions
      </button>
    {/if}

    <label class="font-medium mt-3" for="max_team_size">Team limit</label>
    <p class="text-sm text-base-content/70">
      Most people on one team. Leave it empty for no limit. Teams already over it stay as they are.
    </p>
    <input
      id="max_team_size"
      type="number"
      min="1"
      max="100"
      class="input input-bordered w-32"
      placeholder="No limit"
      bind:value={maxTeamSize}
    />

    <div class="card-actions justify-end">
      <button class="btn btn-primary btn-sm" use:asyncClick={save}>Save</button>
    </div>
  </div>
</div>
