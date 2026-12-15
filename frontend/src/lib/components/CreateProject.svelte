<script lang="ts">
  import AiDeclarationFields from "./AiDeclarationFields.svelte";
  import SubmitChecklist from "./SubmitChecklist.svelte";
  import { untrack } from "svelte";
  import { EventsService, ProjectsService } from "$lib/client/sdk.gen";
  import type { ProjectCreate, EventPublic } from "$lib/client";
  import { toast } from "svelte-sonner";
  import { checklistItems, customInvalidateAll, handleError, withHttpsIfMissing } from "$lib/misc";
  import { asyncClick } from "$lib/actions/asyncClick";
  import Modal from "$lib/components/Modal.svelte";
  import { isValidItchUrl, isValidRepoUrl, isValidGitUrl } from "$lib/validation";
  import { authHeaders } from "$lib/user.svelte";
  import { env } from "$env/dynamic/public";

  // Accept callback prop for when project is successfully created
  // Accept optional event to pre-fill and hide the event selector
  let {
    onProjectCreated,
    preselectedEvent,
  }: {
    onProjectCreated?: () => void;
    preselectedEvent?: EventPublic;
  } = $props();

  let project: ProjectCreate = $state({
    name: "",
    team_name: "",
    ai_declaration: "",
    ai_under_limit: null,
    repo: "",
    demo: "",
    image_url: "",
    description: "",
    event_id: untrack(() => preselectedEvent?.id || ""),
    hours_spent: 0,
  });
  let events: EventPublic[] = $state([]);
  let fetchedEvents = false;
  let imageUploading = $state(false);

  // Track the selected event's settings
  let selectedEvent = $derived(
    preselectedEvent || events.find((e) => e.id === project.event_id)
  );
  let demoLinksOptional = $derived(selectedEvent?.demo_links_optional || false);
  const checklist = $derived(checklistItems(selectedEvent));
  let ticked = $state<string[]>([]);
  const checklistDone = $derived(checklist.every((item) => ticked.includes(item)));

  // Instant warnings driven by each event's validation config (non-blocking, user can bypass).
  // "itch" events warn if demo isn't a valid itch.io URL; repo settings warn for configured host shape.
  // No instant warning for "none" or "custom" (custom validation is background-only).
  let demoWarning = $derived(
    selectedEvent?.demo_validation === "itch" && project.demo?.trim() && !isValidItchUrl(project.demo)
      ? "Demo should be an itch.io game URL (e.g., username.itch.io/game-name)"
      : null
  );
  // Any host is fine — the backend verifies the ones it can and accepts the
  // rest — so this only warns when the link isn't shaped like a repo at all.
  let repoWarning = $derived(
    (selectedEvent?.repo_validation ?? "github") === "github" && project.repo?.trim() && !isValidRepoUrl(project.repo)
      ? "That doesn't look like a repository link — use the repo's main page, e.g. github.com/owner/repo"
      : selectedEvent?.repo_validation === "git" && project.repo?.trim() && !isValidGitUrl(project.repo)
      ? "Repository should be on a git host (GitHub, GitLab, Codeberg, Bitbucket, or a self-hosted git domain)"
      : null
  );


  async function fetchEvents() {
    toast.info("Fetching events; please wait");
    const { data: userEvents, error: err } =
      await EventsService.getAttendingEventsEventsGet({ throwOnError: false });
    if (err || !userEvents) {
      handleError(err);
      return;
    }
    events = userEvents.attending_events;
    fetchedEvents = true;
  }

  async function createProject(is_draft = false) {
    if (!is_draft && !checklistDone) {
      toast.error("Tick off the checklist before you submit");
      return;
    }
    const payload: ProjectCreate = {
      ...project,
      is_draft,
      checklist_confirmed: checklistDone,
      image_url: withHttpsIfMissing(project.image_url),
      demo: withHttpsIfMissing(project.demo),
      repo: withHttpsIfMissing(project.repo),
    };

    const { data, error: err } =
      await ProjectsService.createProjectProjectsPost({
        body: payload,
        throwOnError: false,
      });
    if (err) {
      handleError(err);
      return;
    }
    toast.success(is_draft ? "Draft saved — invite your team with the join code" : "Project created successfully");
    project = {
      name: "",
      team_name: "",
    ai_declaration: "",
    ai_under_limit: null,
      repo: "",
      demo: "",
      image_url: "",
      description: "",
      event_id: "",
      hours_spent: 0,
    };
    ticked = [];
    await customInvalidateAll();

    // Call the callback if provided (for auto-progression in SignupWizard)
    if (onProjectCreated) {
      onProjectCreated();
    }
  }

  async function uploadProjectImage(file: File | undefined) {
    if (!file) return;
    imageUploading = true;
    const formData = new FormData();
    formData.append("file", file);

    try {
      const response = await fetch(`${env.PUBLIC_API_URL}/projects/image-upload`, {
        method: "POST",
        headers: authHeaders(),
        credentials: "include",
        body: formData,
      });
      const body = await response.json();
      if (!response.ok) {
        toast.error(body?.detail || "Image upload failed");
        return;
      }
      project.image_url = body.url;
      toast.success("Image uploaded");
    } catch {
      toast.error("Image upload failed");
    } finally {
      imageUploading = false;
    }
  }

  let guidelinesModal: Modal = $state() as Modal;
</script>

<div class="w-full">
  <!-- <form onsubmit={createProject} class="space-y-4"> -->
  <fieldset class="fieldset">
    <div class="flex items-center gap-2 mb-4">
      <span class="text-sm text-base-content/70"
        >You can always edit this later! Not ready yet? Save a draft to get a join code for your team, then ship it when you're done.</span
      >
    </div>

    <label class="label" for="project_name">Project Name</label>
    <input
      id="project_name"
      type="text"
      bind:value={project.name}
      placeholder="A really cool project!"
      class="input input-bordered w-full"
    />

    <label class="label" for="team_name">Team Name</label>
    <input
      id="team_name"
      type="text"
      maxlength="100"
      bind:value={project.team_name}
      placeholder="Optional — judges use this to find you"
      class="input input-bordered w-full"
    />

    {#if !preselectedEvent}
      <label class="label" for="event">Event</label>
      <select
        id="event"
        bind:value={project.event_id}
        class="select select-bordered w-full"
        onfocus={() => {
          if (!fetchedEvents) fetchEvents();
        }}
      >
        <option value="" disabled selected>Select an event</option>
        {#each events as event}
          <option value={event.id}>{event.name}</option>
        {/each}
      </select>
    {/if}

    <label class="label" for="project_description">Project Description</label>
    <textarea
      id="project_description"
      bind:value={project.description}
      placeholder="Some cool description"
      class="textarea textarea-bordered w-full"
    ></textarea>

    <label class="label" for="project_image">Project thumbnail</label>
    <input
      id="project_image"
      type="file"
      accept="image/*"
      class="file-input file-input-bordered w-full"
      disabled={imageUploading}
      onchange={(event) => uploadProjectImage(event.currentTarget.files?.[0])}
    />
    {#if imageUploading}
      <div class="text-sm text-base-content/70 mt-1">Uploading image...</div>
    {/if}

    <label class="label" for="image_url">Image URL</label>
    <input
      id="image_url"
      type="text"
      bind:value={project.image_url}
      placeholder="Image URL"
      class="input input-bordered w-full"
    />

    <label class="label" for="demo_url">
      URL to a deployed version of your project
      {#if demoLinksOptional}
        <span class="text-sm text-base-content/70"
          >(Optional for this event)</span
        >
      {/if}
    </label>
    <input
      id="demo_url"
      type="text"
      bind:value={project.demo}
      placeholder="Demo URL"
      class="input input-bordered w-full"
      class:input-warning={demoWarning}
    />
    {#if demoWarning}
      <div class="text-sm text-warning mt-1">{demoWarning}</div>
    {:else if demoLinksOptional}
      <div class="text-sm text-base-content/70 mt-1">
        Demo links are optional for this event. Your project won't be marked as
        invalid if only the demo link fails validation.
      </div>
    {/if}
    <button
      type="button"
      class="btn-link label"
      onclick={() => {
        guidelinesModal.openModal();
      }}
    >
      What's allowed as a demo?
    </button>

    <label class="label" for="repo_url">Repository URL</label>
    <input
      id="repo_url"
      type="text"
      bind:value={project.repo}
      placeholder="Repository URL"
      class="input input-bordered w-full"
      class:input-warning={repoWarning}
    />
    {#if repoWarning}
      <div class="text-sm text-warning mt-1">{repoWarning}</div>
    {/if}

    {#if selectedEvent?.require_ai_declaration}
      <AiDeclarationFields
        bind:declaration={project.ai_declaration}
        bind:underLimit={project.ai_under_limit}
      />
    {/if}

    <label class="label" for="hours_spent">Rough estimate of hours spent</label>
    <input
      id="hours_spent"
      type="number"
      bind:value={project.hours_spent}
      placeholder="Hours spent"
      class="input input-bordered w-full"
      min="0"
    />

    {#if checklist.length}
      <SubmitChecklist items={checklist} bind:ticked />
    {/if}

    <button
      class="btn btn-accent btn-lg mt-4 btn-block hover:btn-xl transition-all duration-300"
      use:asyncClick={() => createProject()}
    >
      Ship it!
    </button>
    <button
      class="btn btn-outline btn-block mt-2"
      disabled={!project.name.trim() || !project.event_id}
      use:asyncClick={() => createProject(true)}
    >
      Save as draft
    </button>
  </fieldset>
  <!-- </form> -->
</div>

<Modal bind:this={guidelinesModal} title="Demo Guidelines">
  <div class="py-4 space-y-4">
    <p>You should probably check that:</p>
    <ul class="list-disc pl-6 space-y-1">
      <li>Your repo doesn't 404.</li>
      <li>Your demo link doesn't 404.</li>
      <li>Your demo link isn't a video unless it really has to be.</li>
    </ul>

    <p>Reasons to use a video demo:</p>
    <ul class="list-disc pl-6 space-y-2">
      <li>You build a website: ❌ nope! you gotta host it.</li>
      <li>You built a server and can't host it: ❌ nope! you gotta host it.</li>
      <li>You build something that relies on AI: ❌ nope! you still gotta host it (see a pattern?).</li>
      <li>
        You built a discord bot: ⚠️ maybe, if it's a really good video, but you
        still have to host it and include a discord bot install link.
      </li>
      <li>
        You built a physical robot: ✅ this is a good reason for a video, but
        your repo should include pics and all parts/code should be open-source.
      </li>
    </ul>
  </div>
</Modal>
