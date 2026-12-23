<script lang="ts">
  import { EventsService } from "$lib/client/sdk.gen";
  import type { EventAttendee, EventPrivate, EventTeams, TeamMember } from "$lib/client/types.gen";
  import ConfirmationModal from "$lib/components/ConfirmationModal.svelte";
  import { handleError } from "$lib/misc";
  import { toast } from "svelte-sonner";

  let {
    event,
    attendees,
    teamData,
    onChange,
  }: {
    event: EventPrivate;
    attendees: EventAttendee[];
    teamData: EventTeams;
    onChange: () => Promise<void>;
  } = $props();

  let projectId = $state("");
  let attendeeId = $state("");
  let saving = $state(false);
  let confirmation: ConfirmationModal;
  let removing = $state<TeamMember>();
  const team = $derived(teamData.teams.find((t) => t.id === projectId));
  const size = $derived(1 + (team?.collaborators.length ?? 0));
  const full = $derived(event.max_team_size && size >= event.max_team_size);
  const available = $derived(
    attendees
      .filter((a) => a.id !== team?.owner.id && !team?.collaborators.some((c) => c.id === a.id))
      .sort((a, b) => a.display_name.localeCompare(b.display_name)),
  );
  const noRepo = $derived(teamData.teams.filter((t) => !t.repo));
  const emails = $derived(new Map(attendees.map((a) => [a.id, a.email])));

  async function edit(action: "add" | "remove", memberId: string) {
    if (!team || saving) return;
    saving = true;
    try {
      const { error } = await EventsService.editProjectTeam({
        path: { event_id: event.id, project_id: team.id },
        body: { action, member_id: memberId },
      });
      if (error) {
        handleError(error);
        return;
      }
      attendeeId = "";
      toast.success(action === "add" ? "Teammate added" : "Teammate removed");
      await onChange();
    } catch (err) {
      handleError(err);
    } finally {
      saving = false;
    }
  }
</script>

<div class="card bg-base-200">
  <div class="card-body">
    <h2 class="card-title">Project teams</h2>
    {#if teamData.teams.length}
      <p class="text-sm text-base-content/70">
        Correct a team even after judging starts. Removing a teammate keeps them in the event.
      </p>
      {#if noRepo.length}
        <div class="alert alert-warning block text-sm" data-testid="teams-without-repo">
          <p class="font-medium">
            {noRepo.length} of {teamData.teams.length}
            {teamData.teams.length === 1 ? "team has" : "teams have"} no repo
          </p>
          <p class="break-words">{noRepo.map((t) => t.name).join(", ")}</p>
        </div>
      {/if}
      <select
        class="select select-bordered w-full"
        aria-label="Select project"
        bind:value={projectId}
        disabled={saving}
        onchange={() => (attendeeId = "")}
      >
        <option value="">Select a project</option>
        {#each teamData.teams as t (t.id)}
          <option value={t.id}>{t.name}{t.is_draft ? " (draft)" : ""} — {t.owner.name}</option>
        {/each}
      </select>
      {#if team}
        <p class="font-medium mt-2">
          {size}
          {size === 1 ? "member" : "members"}{event.max_team_size
            ? " · Limit " + event.max_team_size
            : ""}
        </p>
        <ul class="divide-y divide-base-300">
          {#each [team.owner, ...team.collaborators] as member (member.id)}
            <li class="flex items-center justify-between gap-3 py-2">
              <div class="min-w-0 break-words">
                {member.name}
                {#if emails.get(member.id) && emails.get(member.id) !== member.name}
                  <div class="text-sm text-base-content/70">{emails.get(member.id)}</div>
                {/if}
              </div>
              {#if member.id === team.owner.id}
                <span class="badge badge-ghost">Owner</span>
              {:else}
                <button
                  class="btn btn-sm btn-outline btn-error"
                  disabled={saving}
                  onclick={() => {
                    removing = member;
                    confirmation.open();
                  }}>Remove</button
                >
              {/if}
            </li>
          {/each}
        </ul>
        {#if full}
          <p class="text-sm">This team is full.</p>
        {:else if available.length}
          <div class="flex flex-col sm:flex-row gap-2">
            <select
              class="select select-bordered flex-1 min-w-0 w-full"
              aria-label="Select attendee"
              bind:value={attendeeId}
              disabled={saving}
            >
              <option value="">Select an attendee</option>
              {#each available as a (a.id)}
                <option value={a.id}>{a.display_name} ({a.email})</option>
              {/each}
            </select>
            <button
              class="btn btn-primary"
              disabled={!attendeeId || saving}
              onclick={() => edit("add", attendeeId)}>Add teammate</button
            >
          </div>
        {:else}
          <p class="text-sm">No other attendees to add.</p>
        {/if}
      {/if}
    {:else}
      <p class="text-base-content/70">No projects yet.</p>
    {/if}

    {#if teamData.changes.length}
      <details class="mt-3">
        <summary class="cursor-pointer font-medium"
          >Organiser changes ({teamData.changes.length})</summary
        >
        <ul class="max-h-64 overflow-auto divide-y divide-base-300 text-sm">
          {#each teamData.changes as change}
            <li class="py-2 break-words">
              {change.actor_name}
              {change.action === "add" ? "added" : "removed"}
              <strong>{change.member_name}</strong>
              {change.action === "add" ? "to" : "from"}
              {change.project_name}
              {#if change.created_at}
                <time class="block text-base-content/70" datetime={change.created_at}>
                  {new Date(change.created_at).toLocaleString()}
                </time>
              {/if}
            </li>
          {/each}
        </ul>
      </details>
    {/if}
  </div>
</div>

<ConfirmationModal
  bind:this={confirmation}
  title="Remove teammate"
  message={`Remove ${removing?.name} from ${team?.name}? They’ll stay in the event.`}
  confirmText="Remove teammate"
  onConfirm={() => removing && edit("remove", removing.id)}
/>
