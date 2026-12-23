<script lang="ts">
  import { toast } from "svelte-sonner";
  import { ProjectsService } from "$lib/client/sdk.gen";
  import type { EventPublic } from "$lib/client";
  import { customInvalidateAll, handleError, withHttpsIfMissing } from "$lib/misc";
  import { asyncClick } from "$lib/actions/asyncClick";
  import { isValidRepoUrl } from "$lib/validation";

  let {
    event,
    onTeamStarted,
  }: { event: EventPublic; onTeamStarted?: () => void } = $props();

  let teamName = $state("");
  let repo = $state("");

  // Never blocks: the team can add or fix the repo any time before they ship
  const repoWarning = $derived(
    repo.trim() && !isValidRepoUrl(repo)
      ? "That doesn't look like a repository link. Use the repo's main page, e.g. github.com/owner/repo"
      : null,
  );

  async function startTeam() {
    const name = teamName.trim();
    if (!name) {
      toast.error("Give your team a name");
      return;
    }
    // The team name is the project name until they change it
    const { error } = await ProjectsService.createProjectProjectsPost({
      body: {
        name,
        team_name: name,
        repo: withHttpsIfMissing(repo),
        event_id: event.id,
        is_draft: true,
      },
      throwOnError: false,
    });
    if (error) {
      handleError(error);
      return;
    }
    toast.success("Team started. Share the invite link with your teammates");
    teamName = "";
    repo = "";
    await customInvalidateAll();
    onTeamStarted?.();
  }
</script>

<div class="space-y-4">
  <p class="text-sm text-base-content/70">
    Start a team for <span class="underline">{event.name}</span>. You get an invite link to share,
    and you can fill in the rest later.
  </p>
  <div>
    <label class="label" for="team_name">Team name</label>
    <input
      id="team_name"
      type="text"
      class="input input-bordered w-full"
      placeholder="e.g. Team Kea"
      maxlength="100"
      bind:value={teamName}
    />
  </div>
  <div>
    <label class="label" for="team_repo">GitHub repo (optional)</label>
    <input
      id="team_repo"
      type="url"
      class="input input-bordered w-full"
      placeholder="github.com/owner/repo"
      bind:value={repo}
    />
    {#if repoWarning}
      <p class="mt-1 text-sm text-warning">{repoWarning}</p>
    {:else}
      <p class="mt-1 text-xs text-base-content/60">
        No repo yet? Add it later. Make it public so it can be checked.
      </p>
    {/if}
  </div>
  <button class="btn btn-primary btn-block" use:asyncClick={startTeam}>Start team</button>
</div>
