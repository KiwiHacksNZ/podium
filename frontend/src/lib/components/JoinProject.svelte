<script lang="ts">
  import { toast } from "svelte-sonner";
  import { customInvalidateAll, handleError } from "$lib/misc";
  import { asyncClick } from "$lib/actions/asyncClick";

  import { ProjectsService } from "$lib/client";
  import type { JoinProjectProjectsJoinPostData } from "$lib/client";
  import { afterNavigate, goto } from "$app/navigation";
  import { onMount } from "svelte";
  import { isAuthenticated } from "$lib/user.svelte";
  import { loginUrlFor } from "$lib/redirect";

  // Accept callback prop for when project is successfully joined
  let { onProjectJoined }: { onProjectJoined?: () => void } = $props();

  let toSend: JoinProjectProjectsJoinPostData = $state({
    query: { join_code: "" },
  });

  async function joinProject(): Promise<boolean> {
    const { error: err } = await ProjectsService.joinProjectProjectsJoinPost({
      ...toSend,
      throwOnError: false,
    });
    if (err) {
      handleError(err);
      return false;
    }
    toast.success("Joined project successfully");
    await customInvalidateAll();
    // Reset
    toSend.query.join_code = "";

    // Call the callback if provided (for auto-progression in SignupWizard)
    if (onProjectJoined) {
      onProjectJoined();
    } else {
      // The standalone join page: show them the team they are now in
      await goto("/projects");
    }
    return true;
  }

  onMount(async () => {
    const urlParams = new URLSearchParams(window.location.search);
    const join_code = urlParams.get("join_code");
    if (!join_code) return;
    if (!isAuthenticated()) {
      // Keep the code in the address: signing in brings them straight back to it
      await goto(loginUrlFor(window.location.pathname + window.location.search), {
        replaceState: true,
      });
      return;
    }
    toSend.query.join_code = join_code;
    // Only drop the code once it has worked, so a failed join can be retried
    if ((await joinProject()) && onProjectJoined) {
      const url = new URL(window.location.href);
      url.searchParams.delete("join_code");
      await goto(url.toString(), { replaceState: true, noScroll: true });
    }
  });
</script>

<div class="p-4 max-w-md mx-auto">
  <!-- <form onsubmit={joinProject} class="space-y-4"> -->
  <div class="space-y-4">
    <label class="label" for="join_code">Join Code</label>
    <input
      id="join_code"
      type="text"
      bind:value={toSend.query.join_code}
      placeholder="~4 character case-insensitive join code"
      class="input input-bordered w-full"
    />
    <button class="btn-block btn btn-primary" use:asyncClick={async () => {
        await joinProject();
      }}>
      Join the development of something great!
    </button>
  </div>
  <!-- </form> -->
</div>
