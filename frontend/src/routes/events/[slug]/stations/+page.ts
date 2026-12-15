import { error } from "@sveltejs/kit";
import type { PageLoad } from "./$types";
import { client, EventsService } from "$lib/client/sdk.gen";
import { byStation } from "$lib/misc";

export const load: PageLoad = async ({ fetch, parent }) => {
  client.setConfig({ fetch });

  const { event } = await parent();
  const {
    data,
    response,
    error: err,
  } = await EventsService.getEventProjectsEventsEventIdProjectsGet({
    path: { event_id: event.id },
    query: { leaderboard: false, all_projects: true },
    throwOnError: false,
  });

  if (err || !data) {
    console.error(err, response);
    throw error(response?.status ?? 500, "Failed to load stations");
  }

  return {
    stations: byStation(data),
  };
};
