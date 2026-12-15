<script lang="ts">
  import type { PageData } from "./$types";
  import AdminPanel from "$lib/components/event-admin/AdminPanel.svelte";
  import type { EventPrivate } from "$lib/client/types.gen";
  import { getAuthenticatedUser, isAuthenticated } from "$lib/user.svelte";
  import { toast } from "svelte-sonner";
  import { handleError } from "$lib/misc";
  import { client } from "$lib/client/sdk.gen";
  import { goto } from "$app/navigation";

  let { data }: { data: PageData } = $props();

  let joining = $state(false);

  // Type assertion: owned events are always PrivateEvent
  function getPrivateEvent(
    event: any,
  ): EventPrivate & { owned: boolean; partOfEvent: boolean } {
    return event as EventPrivate & { owned: boolean; partOfEvent: boolean };
  }

  async function joinEvent() {
    joining = true;
    try {
      const response = await client.post<{ message: string; event_id: string }>(
        { url: `/events/${data.event.id}/attend` },
      );
      if (response.error) {
        handleError(response.error);
        return;
      }
      toast.success("Joined event!");
      // Go to home so the user can submit their project
      await goto("/");
    } catch (err) {
      handleError(err);
    } finally {
      joining = false;
    }
  }

  const isAuthed = $derived(isAuthenticated());
  const isJudge = $derived(
    !!getAuthenticatedUser().user.judge_event_ids?.includes(data.event.id),
  );
  const finalistCount = $derived(data.event.finalist_count ?? 0);

  // The one thing an attendee should do right now, if anything
  const now = $derived.by((): { text: string; href?: string; cta?: string } | null => {
    const e = data.event;
    if (e.owned) return null;
    const slug = e.slug;
    if (e.judging_open && isJudge)
      return { text: "Judging is open.", href: `/events/${slug}/judge`, cta: "Judge projects" };
    if (e.voting_open && e.partOfEvent)
      return {
        text: "Voting is open.",
        href: `/events/${slug}/rank`,
        cta: finalistCount > 0 ? "Rank the finalists" : "Vote now",
      };
    if (e.phase === "closed")
      return { text: "Results are out.", href: `/events/${slug}/leaderboard`, cta: "See the leaderboard" };
    if (!e.partOfEvent) return null;
    if (e.phase === "submission")
      return { text: "Submissions are open.", href: "/", cta: "Submit your project" };
    if (e.phase === "judging")
      return { text: "Judging is underway. Voting opens once the finalists are picked." };
    if (e.phase === "voting")
      return { text: "The finalists are in. Voting opens soon." };
    return null;
  });

  const accents = {
    primary: { border: "hover:border-primary/60", text: "text-primary" },
    secondary: { border: "hover:border-secondary/60", text: "text-secondary" },
    accent: { border: "hover:border-accent/60", text: "text-accent" },
    info: { border: "hover:border-info/60", text: "text-info" },
  };
</script>

<!-- Full class names so Tailwind can see them -->
{#snippet action(href: string, title: string, blurb: string, enabled: boolean, accent: keyof typeof accents)}
  {#if enabled}
    <a {href} class="card border border-base-content/10 bg-base-100 shadow-sm transition-colors {accents[accent].border}">
      <div class="card-body gap-1 p-5">
        <span class="flex items-center justify-between gap-2">
          <span class="text-lg font-bold">{title}</span>
          <span class={accents[accent].text} aria-hidden="true">&rarr;</span>
        </span>
        <span class="text-sm text-base-content/70">{blurb}</span>
      </div>
    </a>
  {:else}
    <div class="card border border-dashed border-base-content/15 bg-base-100/40" aria-disabled="true">
      <div class="card-body gap-1 p-5">
        <span class="text-lg font-bold text-base-content/50">{title}</span>
        <span class="text-sm text-base-content/50">{blurb}</span>
      </div>
    </div>
  {/if}
{/snippet}

{#if now}
  <div class="mx-auto mt-2 max-w-3xl px-4">
    <div class="flex flex-wrap items-center justify-between gap-3 rounded-box border border-primary/30 bg-base-100 px-5 py-4">
      <p class="font-semibold">{now.text}</p>
      {#if now.href}
        <a href={now.href} class="btn btn-primary btn-sm">{now.cta}</a>
      {/if}
    </div>
  </div>
{/if}

<div class="mx-auto mt-4 grid max-w-3xl grid-cols-1 gap-4 px-4 sm:grid-cols-2">
  {#if data.event.judging_open && isJudge}
    {@render action(
      `/events/${data.event.slug}/judge`,
      "Judge projects",
      "Score every project on all four criteria.",
      true,
      "accent",
    )}
  {/if}
  {#if data.event.partOfEvent}
    {@render action(
      `/events/${data.event.slug}/rank`,
      finalistCount > 0 ? "Rank the finalists" : "Vote",
      data.event.voting_open
        ? finalistCount > 0
          ? `Pick your top 3 of the ${finalistCount} finalists.`
          : "Pick your top 3 projects."
        : "Voting isn't open yet. Your organisers will open it.",
      data.event.voting_open,
      "primary",
    )}
  {/if}
  {@render action(
    `/events/${data.event.slug}/showcase`,
    "Showcase",
    "Browse every project built at this event.",
    true,
    "secondary",
  )}
  {#if data.event.phase === "judging"}
    {@render action(
      `/events/${data.event.slug}/stations`,
      "Expo stations",
      "Find which numbered table each project is at.",
      true,
      "info",
    )}
  {/if}
  {#if !data.event.owned}
    {@render action(
      `/events/${data.event.slug}/leaderboard`,
      "Leaderboard",
      data.event.phase === "closed"
        ? "See the final results."
        : "Results appear here once voting closes.",
      data.event.phase === "closed",
      "info",
    )}
  {/if}

  {#if !data.event.partOfEvent && !data.event.owned}
    <div class="card bg-base-200 text-center sm:col-span-2">
      <div class="card-body items-center gap-2 py-5">
        {#if isAuthed}
          <p class="text-base-content/70 text-sm">You're not attending this event yet.</p>
          <button class="btn btn-primary btn-sm" onclick={joinEvent} disabled={joining}>
            {#if joining}
              <span class="loading loading-spinner loading-xs"></span>
            {/if}
            Join this event
          </button>
        {:else}
          <p class="text-base-content/70 text-sm">Want to submit a project or vote?</p>
          <a href="/login?redirect=/events/{data.event.slug}" class="btn btn-primary btn-sm">
            Sign in to participate
          </a>
        {/if}
      </div>
    </div>
  {/if}
</div>

{#if data.event.owned}
  <AdminPanel event={getPrivateEvent(data.event)} />
{/if}
