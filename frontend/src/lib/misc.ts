import type { HTTPValidationError } from "$lib/client/types.gen";
import { toast } from "svelte-sonner";
import { lightTheme, darkTheme, loadingTextOptions } from "$lib/consts";
import { invalidate, invalidateAll } from "$app/navigation";
import { getAuthenticatedUser, validateToken } from "./user.svelte";

const themeModeStorageKey = "theme-mode";

type ErrorWithDetail = {
  detail: string;
};

export function handleError(
  error: HTTPValidationError | ErrorWithDetail | Error | unknown,
) {
  console.error("Error", error);
  if (error && typeof error === "object") {
    if ("error" in error && typeof (error as any).error === "string") {
      const msg = (error as any).error as string;
      if (msg.toLowerCase().includes("rate limit")) {
        toast.error("Too many requests. Please wait a moment and try again.");
        return;
      }
    }
    if ("detail" in error) {
      if (Array.isArray(error?.detail)) {
        const invalidFields = (error as any).detail.map(
          (e: any) => `${e.loc.join(".")}: ${e.msg}`,
        );
        toast.error(invalidFields.join(" | "));
      } else if (typeof (error as any)?.detail === "string") {
        const detail = (error as any).detail as string;
        if (detail.toLowerCase().includes("rate limit")) {
          toast.error("Too many requests. Please wait a moment and try again.");
        } else {
          toast.error(detail);
        }
      }
      return;
    }
  }
  if (error instanceof Error) {
    toast.error(error.message);
  } else {
    toast.error("An error occurred, check the console for more details");
  }
}

function applySystemTheme() {
  if (window.matchMedia("(prefers-color-scheme: dark)").matches) {
    document.documentElement.setAttribute("data-theme", darkTheme);
  } else {
    document.documentElement.setAttribute("data-theme", lightTheme);
  }
}

export function applyStoredTheme() {
  const storedTheme = localStorage.getItem("theme");
  if (storedTheme) {
    document.documentElement.setAttribute("data-theme", storedTheme);
    return;
  }
  if (localStorage.getItem(themeModeStorageKey) === "system") {
    applySystemTheme();
    return;
  }
  // Nova is the active series, so new visitors start in its brand theme.
  // A saved manual choice or explicit system mode still takes precedence.
  document.documentElement.setAttribute("data-theme", darkTheme);
}

export function setSystemTheme() {
  localStorage.setItem(themeModeStorageKey, "system");
  localStorage.removeItem("theme");
  applySystemTheme();
}

export function setManualTheme(theme: string) {
  localStorage.removeItem(themeModeStorageKey);
  localStorage.setItem("theme", theme);
  document.documentElement.setAttribute("data-theme", theme);
}

export function returnLoadingText(): string {
  return loadingTextOptions[
    Math.floor(Math.random() * loadingTextOptions.length)
  ];
}

export async function invalidateEvents() {
  await invalidate((url) => url.pathname.startsWith("/events"));
}
export async function invalidateProjects() {
  await invalidate((url) => url.pathname.startsWith("/projects"));
}

/**
 * Reload the user's data.
 * This does not actually call a load function but rather re-requests user data by checking the token again.
 */
export function invalidateUser(): Promise<void> {
  return validateToken(getAuthenticatedUser().access_token);
}

/**
 * Custom invalidate all function that also invalidates the user data.
 */
export async function customInvalidateAll() {
  await invalidateAll();
  await invalidateUser();
}

const URL_SCHEME_REGEX = /^[a-z][a-z\d+\-.]*:\/\//i;

/**
 * Make pasted host/path links usable by adding https:// when scheme is missing.
 */
export function withHttpsIfMissing(url: string | null | undefined): string {
  const trimmed = (url ?? "").trim();
  if (!trimmed) return "";
  if (trimmed.startsWith("//")) return `https:${trimmed}`;
  if (URL_SCHEME_REGEX.test(trimmed)) return trimmed;
  return `https://${trimmed}`;
}

/**
 * Dates read as dd/mm/yy everywhere, not whatever the viewer's browser locale
 * defaults to — a US-defaulted browser renders 03/04 as April 3rd, which is the
 * wrong day for everyone here. The explicit numeric options pin the order, so
 * the locale tag alone is not doing the work.
 */
const DATE_PARTS = {
  day: "2-digit",
  month: "2-digit",
  year: "2-digit",
} as const;

export function formatDate(value: string | Date | null | undefined): string {
  if (!value) return "—";
  return new Date(value).toLocaleDateString("en-NZ", DATE_PARTS);
}

export function formatDateTime(
  value: string | Date | null | undefined,
): string {
  if (!value) return "—";
  return new Date(value).toLocaleString("en-NZ", {
    ...DATE_PARTS,
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

/** A team's name exactly as they wrote it ("The Letter A", "&?"). */
export function teamLabel(teamName: string | undefined | null): string {
  return teamName?.trim() ?? "";
}

/** "12 votes · 5×1st 4×2nd 3×3rd" — shows why points and raw vote count disagree. */
export function voteBreakdown(rankCounts: number[] | undefined): string {
  const counts = (rankCounts ?? []).slice(0, 3);
  const total = counts.reduce((a, b) => a + b, 0);
  const ordinals = ["1st", "2nd", "3rd"];
  const parts = counts.map((n, i) => `${n}×${ordinals[i]}`);
  return `${total} vote${total === 1 ? "" : "s"} · ${parts.join(" ")}`;
}

/** Projects declare whether AI wrote less than this share of their code (matches the backend). */
export const AI_CODE_LIMIT_PERCENT = 30;

/** Short, human status for an event: what attendees can do right now. */
export function eventStatus(event: {
  phase: string;
  voting_open?: boolean;
  judging_open?: boolean;
}): { label: string; badge: string } {
  if (event.phase === "closed") return { label: "Results are out", badge: "badge-info" };
  if (event.voting_open) return { label: "Voting open", badge: "badge-warning" };
  if (event.judging_open) return { label: "Judging in progress", badge: "badge-accent" };
  if (event.phase === "submission") return { label: "Submissions open", badge: "badge-success" };
  if (event.phase === "judging" || event.phase === "voting") return { label: "Submissions closed", badge: "badge-neutral" };
  return { label: "Coming soon", badge: "badge-ghost" };
}

/** "Aroha T., Liam P. and Mere K." from a project's owner and collaborators. */
export function memberNames(project: {
  owner_display_name?: string | null;
  collaborator_display_names?: string[] | null;
  member_names?: string[] | null;
}): string {
  const names = (
    project.member_names ?? [project.owner_display_name, ...(project.collaborator_display_names ?? [])]
  ).filter((n): n is string => Boolean(n && n.trim()));
  // ListFormat handles the "and" before the last name, no manual joining.
  return new Intl.ListFormat("en-NZ", { style: "long", type: "conjunction" }).format(names);
}

type Ranked = { points: number; rank_counts?: number[] };

const CHOICE_ORDINALS = ["1st", "2nd", "3rd"];

function sameKey(a: Ranked, b: Ranked): boolean {
  if (a.points !== b.points) return false;
  const ac = a.rank_counts ?? [];
  const bc = b.rank_counts ?? [];
  return CHOICE_ORDINALS.every((_, i) => (ac[i] ?? 0) === (bc[i] ?? 0));
}

/**
 * Places for a leaderboard already sorted best first (points, then most 1st
 * choices, then 2nd, then 3rd — the backend's order). Projects level on every
 * count share a place ("=4"); a project that only edges the next one on the
 * tiebreak says so, rather than looking like it won outright.
 */
export function leaderboardPlaces(
  projects: Ranked[],
): { place: number; tied: boolean; tiebreak: string | null }[] {
  return projects.map((p, i) => {
    let first = i;
    while (first > 0 && sameKey(projects[first - 1], p)) first--;
    const prev = projects[i - 1];
    const next = projects[i + 1];
    const tied = (prev && sameKey(prev, p)) || (next && sameKey(next, p)) || false;
    let tiebreak: string | null = null;
    if (next && next.points === p.points && !sameKey(next, p)) {
      const pc = p.rank_counts ?? [];
      const nc = next.rank_counts ?? [];
      const at = CHOICE_ORDINALS.findIndex((_, k) => (pc[k] ?? 0) !== (nc[k] ?? 0));
      if (at !== -1) tiebreak = `Ahead on ${CHOICE_ORDINALS[at]} choices`;
    }
    return { place: first + 1, tied, tiebreak };
  });
}

/** "1st", "2nd", "3rd", "4th", "11th", "22nd" */
export function placeLabel(place: number): string {
  const tens = place % 100;
  // 11th, 12th, 13th break the 1st/2nd/3rd rule, so catch them first.
  if (tens >= 11 && tens <= 13) return `${place}th`;
  return `${place}${["th", "st", "nd", "rd"][place % 10] ?? "th"}`;
}

/** Up to two initials for a placeholder tile: "Rover Nova" -> "RN". */
export function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  const letters = words.length > 1 ? [words[0], words[1]] : [words[0] ?? ""];
  return letters
    .map((w) => Array.from(w.replace(/[^\p{L}\p{N}]/gu, ""))[0] ?? "")
    .join("")
    .toUpperCase();
}

/** A stable hue per project, so its placeholder looks the same everywhere. */
export function hueFor(seed: string): number {
  let h = 0;
  for (const ch of seed) h = (h * 31 + ch.codePointAt(0)!) % 360;
  return h;
}

/** Projects with a station, in table order. */
export function byStation<T extends { station?: number | null }>(projects: T[]): T[] {
  return projects
    .filter((p) => p.station != null)
    .sort((a, b) => (a.station ?? 0) - (b.station ?? 0));
}

/** An event's pre-submit checklist as separate items (stored one per line). */
export function checklistItems(event?: { checklist?: string } | null): string[] {
  const lines = (event?.checklist ?? "").split("\n").map((line) => line.trim());
  return [...new Set(lines.filter(Boolean))];
}
