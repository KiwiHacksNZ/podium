<script lang="ts">
  import type { EventAttendee, EventPublic } from "$lib/client/types.gen";
  import ConfirmationModal from "$lib/components/ConfirmationModal.svelte";
  import { getAuthenticatedUser } from "$lib/user.svelte";
  import { toast } from "svelte-sonner";

  interface Props {
    attendees: EventAttendee[];
    onRemoveAttendee: (userId: string) => Promise<void>;
    event: EventPublic & { owned: boolean; partOfEvent: boolean };
  }

  let { attendees, onRemoveAttendee, event }: Props = $props();
  let removeConfirmation: ConfirmationModal = $state() as ConfirmationModal;
  let attendeeToRemove: string = $state("");

  // Who to chase: anyone not yet on a team that has submitted
  let onlyWaiting = $state(false);
  const waiting = $derived(attendees.filter((a) => a.project_status !== "submitted"));
  const shown = $derived(onlyWaiting ? waiting : attendees);
  const submittedCount = $derived(attendees.length - waiting.length);

  async function copyEmails() {
    try {
      await navigator.clipboard.writeText(waiting.map((a) => a.email).join(", "));
      toast.success(`Copied ${waiting.length} ${waiting.length === 1 ? "email" : "emails"}`);
    } catch {
      toast.error("Couldn't copy the emails");
    }
  }

  function isEventOwner(userId: string): boolean {
    const currentUser = getAuthenticatedUser();
    return currentUser.user.id === userId;
  }

  function confirmRemoveAttendee(userId: string) {
    attendeeToRemove = userId;
    removeConfirmation.open();
  }

  async function handleRemoveAttendee() {
    await onRemoveAttendee(attendeeToRemove);
  }
</script>

<div class="card bg-base-200">
  <div class="card-body">
    <h2 class="card-title">Event Attendees ({attendees.length})</h2>

    {#if event.owned && !event.partOfEvent}
      <div class="alert alert-info mb-4">
        <svg
          xmlns="http://www.w3.org/2000/svg"
          fill="none"
          viewBox="0 0 24 24"
          class="stroke-current shrink-0 w-6 h-6"
          ><path
            stroke-linecap="round"
            stroke-linejoin="round"
            stroke-width="2"
            d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
          ></path></svg
        >
        <div>
          <h3 class="font-bold">
            You're not attending this event as a participant
          </h3>
          <div class="text-xs">
            You can <a
              href="/events/attend?referral=Event%20Owner"
              class="link link-primary">join the event</a
            > if you wish to also be able to act as an attendee.
          </div>
        </div>
      </div>
    {/if}

    {#if attendees.length === 0}
      <p class="text-base-content/70">No attendees yet.</p>
    {:else}
      <div>
        <p>
          <span class="text-2xl font-bold">{Math.round((submittedCount / attendees.length) * 100)}%</span>
          have submitted
          <span class="text-base-content/70">({submittedCount} of {attendees.length} people)</span>
        </p>
        <progress
          class="progress progress-success w-full"
          value={submittedCount}
          max={attendees.length}
          aria-label="People who have submitted"
        ></progress>
      </div>
      {#if waiting.length}
        <div class="flex flex-wrap items-center justify-between gap-2">
          <label class="flex items-center gap-2 cursor-pointer text-sm">
            <input type="checkbox" class="toggle toggle-sm" bind:checked={onlyWaiting} />
            Only show people who haven't submitted ({waiting.length})
          </label>
          <button type="button" class="btn btn-sm btn-outline" onclick={copyEmails}>
            Copy their emails
          </button>
        </div>
      {/if}
      <div class="overflow-x-auto">
        <table class="table table-zebra w-full">
          <thead>
            <tr>
              <th>Name</th>
              <th>Display Name</th>
              <th>Email</th>
              <th>Project</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {#each shown as attendee (attendee.id)}
              <tr>
                <td class="font-medium">
                  {attendee.first_name}
                  {attendee.last_name || ""}
                </td>
                <td>{attendee.display_name || "-"}</td>
                <td>{attendee.email}</td>
                <td>
                  {#if attendee.project_status === "submitted"}
                    <span class="badge badge-success badge-sm">Submitted</span>
                  {:else if attendee.project_status === "draft"}
                    <span class="badge badge-warning badge-sm">Draft</span>
                  {:else}
                    <span class="badge badge-ghost badge-sm">No project</span>
                  {/if}
                </td>
                <td>
                  <button
                    class="btn btn-sm btn-error"
                    onclick={() => confirmRemoveAttendee(attendee.id)}
                  >
                    Remove
                  </button>
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </div>
</div>

<ConfirmationModal
  bind:this={removeConfirmation}
  title="Remove Attendee"
  message="Are you sure you want to remove this attendee from the event?"
  confirmText="Remove"
  cancelText="Cancel"
  confirmClass="btn-error"
  onConfirm={handleRemoveAttendee}
  onCancel={() => {}}
/>
