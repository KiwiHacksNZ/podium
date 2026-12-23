// Where to send someone once they have signed in, e.g. back to a team invite.
// Only paths on this site are ever accepted, so a crafted link cannot bounce
// someone to another origin after login.

const KEY = "podium:redirect-after-login";

/** The path if it stays on this site, otherwise an empty string. */
export function sameSitePath(value: string | null | undefined): string {
  if (!value || !value.startsWith("/") || value.startsWith("//") || value.startsWith("/\\")) {
    return "";
  }
  try {
    const url = new URL(value, window.location.origin);
    return url.origin === window.location.origin ? url.pathname + url.search + url.hash : "";
  } catch {
    return "";
  }
}

/** Survives the round trip to an SSO provider, which drops our query string. */
export function rememberRedirect(path: string): void {
  const safe = sameSitePath(path);
  if (safe) sessionStorage.setItem(KEY, safe);
}

/** One use: returns the remembered path and forgets it. */
export function takeRememberedRedirect(): string {
  const safe = sameSitePath(sessionStorage.getItem(KEY));
  sessionStorage.removeItem(KEY);
  return safe;
}

/** The login page address that comes back to `path` after signing in. */
export function loginUrlFor(path: string): string {
  return `/login?redirect=${encodeURIComponent(path)}`;
}
