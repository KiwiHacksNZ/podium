import { env } from "$env/dynamic/private";
import type { Handle } from "@sveltejs/kit";

// Sentry hooks are intentionally disabled in this app.
// Re-enable with environment-based config if needed in future.

// Only used where the API has no public address of its own (staging): set
// API_PROXY_TARGET and /api/* is passed to the backend. Production leaves it unset.
// The backend then needs PODIUM_PUBLIC_API_URL, or image links use the internal address.
const PROXY_PREFIX = "/api";
const HOP_BY_HOP = ["connection", "keep-alive", "transfer-encoding", "upgrade"];

export const handle: Handle = async ({ event, resolve }) => {
  const target = env.API_PROXY_TARGET;
  const { pathname, search } = event.url;
  if (!target || !pathname.startsWith(`${PROXY_PREFIX}/`)) return resolve(event);

  const { request } = event;
  const headers = new Headers(request.headers);
  for (const name of [...HOP_BY_HOP, "host", "content-length"]) headers.delete(name);

  const init: RequestInit & { duplex?: "half" } = {
    method: request.method,
    headers,
    body: request.body,
    redirect: "manual",
    duplex: "half",
  };
  const upstream = await fetch(
    target.replace(/\/$/, "") + pathname.slice(PROXY_PREFIX.length) + search,
    init,
  );

  const responseHeaders = new Headers(upstream.headers);
  // fetch has already decompressed the body, so these no longer describe it.
  for (const name of [...HOP_BY_HOP, "content-encoding", "content-length"])
    responseHeaders.delete(name);
  return new Response(upstream.body, {
    status: upstream.status,
    headers: responseHeaders,
  });
};
